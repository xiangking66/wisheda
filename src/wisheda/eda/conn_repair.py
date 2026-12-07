"""DRC-driven connectivity repair for the grid router (task W010).

This module closes the loop between the pure-Python A* router
(``wisheda.agent.grid_router``) and EasyEDA's electrical design-rule checker.
It is the "oracle" side of routing: after a plan is drawn on the board we ask
EasyEDA for the *real* DRC verdict, turn every ``No Connection`` error into a
concrete copper-to-copper gap, and let A* bridge that gap with a new track
(plus a via when the two pieces live on different layers). The loop repeats a
handful of rounds until ``getDrcResult()`` reports zero errors.

Design
------
The module is split in two so the tricky part is unit-testable without a live
editor:

* Pure geometry / planning -- ``normalize_drc``, ``is_no_connection``,
  ``index_primitives``, ``net_components``, ``plan_bridges``,
  ``plan_violation_bridges``, ``evaluate_gate``. These take plain dicts and
  never touch EasyEDA.
* Thin JS bridge -- ``fetch_drc``, ``fetch_primitives``,
  ``repair_until_clean``, ``drc_gate``, which talk to a live editor via
  ``wisheda.eda.client`` and apply the plan through ``wisheda.eda.route2``.

All world coordinates are mil; layer ids follow JiaLiChuang EDA
(TOP = 1, BOTTOM = 2, 12/None = through hole).
"""
from __future__ import annotations

import dataclasses
import math
from typing import Optional

from ..agent import grid_router as gr
from . import client, route2

DEFAULT_PAD_RADIUS = 25.0
_CONNECT_TOL = 0.6


# ---------------------------------------------------------------------------
# DRC result normalisation (pure)
# ---------------------------------------------------------------------------
def _first(mapping, keys, default=None):
    if isinstance(mapping, dict):
        for key in keys:
            if mapping.get(key) is not None:
                return mapping[key]
    return default


def _obj_id(value):
    if value is None:
        return None
    if isinstance(value, dict):
        return _first(value, ("id", "primitiveId", "parentId", "parent", "uuid"))
    return value


def normalize_violation(violation):
    """Normalise one raw EasyEDA DRC violation into a flat dict."""
    if not isinstance(violation, dict):
        return {"errorType": str(violation), "net": None, "layer": None, "obj1": None, "obj2": None}
    error_type = _first(violation, ("errorType", "type", "rule", "ruleName", "name", "category"), "")
    return {
        "errorType": str(error_type or ""),
        "net": _first(violation, ("net", "netName", "network", "net_name")),
        "layer": _first(violation, ("layer", "layerId", "layer_id")),
        "obj1": _obj_id(_first(violation, ("obj1", "obj1Id", "id1", "object1", "primitive1"))),
        "obj2": _obj_id(_first(violation, ("obj2", "obj2Id", "id2", "object2", "primitive2"))),
        "x": _first(violation, ("x", "startX", "cx")),
        "y": _first(violation, ("y", "startY", "cy")),
        "minDistance": _first(violation, ("minDistance", "min_distance", "actual")),
        "clearance": _first(violation, ("clearance", "required", "minClearance")),
    }


def normalize_drc(raw):
    """Normalise a raw ``getDrcResult()`` payload.

    Accepts both the documented ``totalCount`` field and the ``totalErrors``
    name used by newer clients; ``total`` is the flat violation count.
    """
    raw = raw or {}
    violations = raw.get("violations")
    if violations is None:
        violations = raw.get("errors")
    violations = list(violations or [])
    errors = [normalize_violation(v) for v in violations]

    total = raw.get("totalErrors")
    if total is None:
        total = raw.get("totalCount")
    if total is None:
        total = len(errors)
    try:
        total = int(total)
    except (TypeError, ValueError):
        total = len(errors)

    by_type = {}
    for err in errors:
        key = err["errorType"] or "Unknown"
        by_type[key] = by_type.get(key, 0) + 1

    return {
        "ok": bool(raw.get("ok", True)),
        "error": raw.get("err") or raw.get("error"),
        "state": raw.get("state"),
        "total": total,
        "totalErrors": total,
        "failedItems": raw.get("failedItems"),
        "byType": by_type,
        "errors": errors,
    }


def is_no_connection(violation):
    """True when a violation describes an open circuit (``No Connection``)."""
    text = violation.get("errorType") if isinstance(violation, dict) else str(violation)
    text = str(text or "").lower().replace("_", " ").replace("-", " ")
    return "no connection" in text or "noconnection" in text or "unconnected" in text


def no_connection(violations):
    return [v for v in violations if is_no_connection(v)]


def evaluate_gate(drc, *, require_no_connection=True):
    """Turn a normalised DRC payload into a pass/fail verdict (the oracle)."""
    if drc.get("errors") is None:
        drc = normalize_drc(drc)
    nc = len(no_connection(drc["errors"]))
    passed = drc["total"] == 0
    if require_no_connection and nc != 0:
        passed = False
    return {
        "passed": passed,
        "total": drc["total"],
        "noConnection": nc,
        "byType": drc.get("byType", {}),
        "state": drc.get("state"),
    }


# ---------------------------------------------------------------------------
# Primitive geometry (pure)
# ---------------------------------------------------------------------------
def _shape_half(shape, fallback):
    try:
        if not isinstance(shape, (list, tuple)) or not shape:
            return fallback
        kind = str(shape[0]).upper()
        if kind in ("ELLIPSE", "OVAL", "RECT", "ROUND") and len(shape) >= 3:
            return max(float(shape[1]), float(shape[2])) / 2.0
        if kind == "NGON" and len(shape) >= 2:
            return float(shape[1]) / 2.0
    except Exception:
        pass
    return fallback


def primitive_feature(primitive, pad_radius=DEFAULT_PAD_RADIUS):
    """Turn a raw primitive dict into a connectivity feature.

    Returns ``{id, net, type, half, layers, points, raw}`` or ``None`` when the
    primitive has no usable geometry. ``points`` are ``(x, y)`` tuples in mil;
    ``layers`` is the set of copper layers it lives on.
    """
    kind = str(_first(primitive, ("type", "pcbItemPrimitiveType"), "") or "").lower()
    layer = _first(primitive, ("layer", "layerId"))
    net = primitive.get("net")
    pid = primitive.get("id")
    cx = _first(primitive, ("cx", "x"))
    cy = _first(primitive, ("cy", "y"))
    sx, sy = _first(primitive, ("sx", "startX")), _first(primitive, ("sy", "startY"))
    ex, ey = _first(primitive, ("ex", "endX")), _first(primitive, ("ey", "endY"))
    width = _first(primitive, ("w", "width"))
    radius = _first(primitive, ("radius",))

    points = []
    if "pad" in kind:
        half = _shape_half(primitive.get("shape"), radius if radius is not None else pad_radius)
        if cx is None and sx is not None:
            cx = (sx + ex) / 2.0 if ex is not None else sx
            cy = (sy + ey) / 2.0 if ey is not None else sy
        if cx is not None and cy is not None:
            points = [(float(cx), float(cy))]
        layers = {int(layer)} if layer in (gr.TOP, gr.BOTTOM) else {gr.TOP, gr.BOTTOM}
    elif "via" in kind:
        half = float(radius) if radius is not None else (float(width) / 2.0 if width else pad_radius)
        if cx is not None and cy is not None:
            points = [(float(cx), float(cy))]
        layers = {gr.TOP, gr.BOTTOM}
    elif "track" in kind or "line" in kind:
        half = (float(width) / 2.0) if width is not None else pad_radius / 2.0
        if None not in (sx, sy, ex, ey):
            points = [
                (float(sx), float(sy)),
                (float(ex), float(ey)),
                ((float(sx) + float(ex)) / 2.0, (float(sy) + float(ey)) / 2.0),
            ]
        elif cx is not None and cy is not None:
            points = [(float(cx), float(cy))]
        layers = {int(layer)} if layer in (gr.TOP, gr.BOTTOM) else {gr.TOP, gr.BOTTOM}
    else:
        half = float(radius) if radius is not None else pad_radius
        if cx is not None and cy is not None:
            points = [(float(cx), float(cy))]
        layers = {gr.TOP, gr.BOTTOM}

    if not points:
        return None
    return {
        "id": pid,
        "net": net,
        "type": kind,
        "half": float(half if half is not None else 0.0),
        "layers": layers or {gr.TOP, gr.BOTTOM},
        "points": points,
        "raw": primitive,
    }


def index_primitives(prims_by_net, pad_radius=DEFAULT_PAD_RADIUS):
    """Build ``{id: feature}`` (also keyed by ``str(id)``) from per-net primitives."""
    index = {}
    for net, primitives in (prims_by_net or {}).items():
        for primitive in primitives or []:
            item = dict(primitive)
            if item.get("net") is None:
                item["net"] = net
            feature = primitive_feature(item, pad_radius)
            if not feature or feature.get("id") is None:
                continue
            index[feature["id"]] = feature
            index[str(feature["id"])] = feature
    return index


def _seg_list(feature):
    if len(feature["points"]) >= 2:
        return [(feature["points"][0], feature["points"][1])]
    return []


def _closest_on_segment(point, a, b):
    ax, ay = a
    bx, by = b
    px, py = point
    dx, dy = bx - ax, by - ay
    seg2 = dx * dx + dy * dy
    if seg2 == 0.0:
        return a
    t = ((px - ax) * dx + (py - ay) * dy) / seg2
    t = max(0.0, min(1.0, t))
    return (ax + t * dx, ay + t * dy)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _feature_gap(fa, fb):
    """Return ``(distance, point_on_a, point_on_b)`` for the closest copper gap."""
    best = None
    for pa in fa["points"]:
        for pb in fb["points"]:
            d = _dist(pa, pb)
            if best is None or d < best[0]:
                best = (d, pa, pb)
    for pa in fa["points"]:
        for a, b in _seg_list(fb):
            q = _closest_on_segment(pa, a, b)
            d = _dist(pa, q)
            if d < best[0]:
                best = (d, pa, q)
    for pb in fb["points"]:
        for a, b in _seg_list(fa):
            q = _closest_on_segment(pb, a, b)
            d = _dist(pb, q)
            if d < best[0]:
                best = (d, q, pb)
    return best


def _layers_ok(fa, fb):
    return bool(set(fa["layers"]) & set(fb["layers"]))


def net_components(features, tol=_CONNECT_TOL):
    """Union-find over features; returns connected-component feature lists."""
    features = list(features)
    n = len(features)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        for j in range(i + 1, n):
            fa, fb = features[i], features[j]
            if not _layers_ok(fa, fb):
                continue
            gap = _feature_gap(fa, fb)
            if gap is None:
                continue
            if gap[0] <= fa["half"] + fb["half"] + tol:
                union(i, j)

    components = {}
    for i in range(n):
        components.setdefault(find(i), []).append(features[i])
    return list(components.values())


# ---------------------------------------------------------------------------
# Pure planning
# ---------------------------------------------------------------------------
def _common_layer(fa, fb):
    """两端锚点都存在的共同层；通孔焊盘/过孔含两层，故通常能同层桥接、免过孔。"""
    common = set(fa.get("layers") or ()) & set(fb.get("layers") or ())
    if gr.TOP in common:
        return gr.TOP
    if gr.BOTTOM in common:
        return gr.BOTTOM
    return None


def _pick_layer(feature, hint=None):
    layers = feature["layers"]
    if hint in layers:
        return hint
    if gr.TOP in layers:
        return gr.TOP
    if gr.BOTTOM in layers:
        return gr.BOTTOM
    return gr.TOP


def _block_spec(spec):
    """Inflate clearance a touch so grid-quantised tracks never nick a neighbour."""
    extra = max(1.0, 0.5 * float(getattr(spec, "pitch", 5.0) or 5.0))
    try:
        return dataclasses.replace(spec, clearance=float(spec.clearance) + extra)
    except Exception:
        return spec


def _pad_feature(pad, pad_radius):
    half = pad.get("half")
    if half is None:
        half = pad_radius
    layer = pad.get("layer")
    layers = {int(layer)} if layer in (gr.TOP, gr.BOTTOM) else {gr.TOP, gr.BOTTOM}
    return {
        "id": pad.get("id"),
        "net": pad.get("net"),
        "type": "pad",
        "half": float(half),
        "layers": layers,
        "points": [(float(pad["x"]), float(pad["y"]))],
        "raw": pad,
    }


def _track_feature(seg):
    width = seg.get("w", seg.get("width")) or 10.0
    layer = seg.get("layer", gr.TOP)
    return {
        "id": seg.get("id"),
        "net": seg.get("net"),
        "type": "track",
        "half": float(width) / 2.0,
        "layers": {int(layer)} if layer in (gr.TOP, gr.BOTTOM) else {gr.TOP, gr.BOTTOM},
        "points": [
            (float(seg["x1"]), float(seg["y1"])),
            (float(seg["x2"]), float(seg["y2"])),
            ((float(seg["x1"]) + float(seg["x2"])) / 2.0, (float(seg["y1"]) + float(seg["y2"])) / 2.0),
        ],
        "raw": seg,
    }


def _via_feature(via):
    radius = via.get("radius") or (via.get("w") or 10.0) / 2.0
    return {
        "id": via.get("id"),
        "net": via.get("net"),
        "type": "via",
        "half": float(radius),
        "layers": {gr.TOP, gr.BOTTOM},
        "points": [(float(via["x"]), float(via["y"]))],
        "raw": via,
    }


def _build_bridge(net, anchor_a, anchor_b, pads_by_net, extra, spec, layer_hint=None):
    """A* a single bridge between two world anchors; returns geometry or None."""
    blocked = gr.build_blocked(pads_by_net, extra, None, _block_spec(spec)).for_net(net)
    start_tuple = (anchor_a[0], anchor_a[1], anchor_a[2])
    goal_tuple = (anchor_b[0], anchor_b[1], anchor_b[2])
    for start_layer in (anchor_a[2], anchor_b[2]):
        world = gr.astar_world(start_tuple, goal_tuple, blocked, spec, start_layer)
        if world:
            return gr.path_to_geometry(world)
    return None


def _hole_radius(hole):
    try:
        if not isinstance(hole, (list, tuple)) or not hole:
            return 0.0
        kind = str(hole[0]).upper()
        if kind == "ROUND":
            return float(hole[1]) / 2.0
        if kind in ("RECT", "RECTANGLE", "SQUARE"):
            return float(hole[1]) / 2.0
        if kind == "SLOT":
            return max(float(hole[1]), float(hole[2])) / 2.0
        if kind == "ROUND_RECT":
            return max(float(hole[1]), float(hole[2])) / 2.0
    except Exception:
        pass
    return 0.0


def _holes_from_prims(prims_by_net):
    holes = []
    for _net, prims in (prims_by_net or {}).items():
        for p in prims or []:
            if p.get("type") != "Pad" or p.get("cx") is None or p.get("cy") is None:
                continue
            r = _hole_radius(p.get("hole"))
            if r <= 0 and p.get("layer") in (12, None):
                r = 20.0  # 部分通孔焊盘 getState_Hole 返回 null；按默认孔半径兜底
            if r > 0:
                holes.append((float(p["cx"]), float(p["cy"]), r))
    return holes


def _nudge_bridge_vias(geometry, holes, *, via_hole_r=6.0, clearance=11.8):
    """把贴近焊盘孔的桥接过孔沿相邻走线挪开，并补一段同层线保持连通（纯函数）。"""
    import math

    if not holes or not geometry or not geometry.get("vias"):
        return geometry
    segs = [dict(s) for s in geometry.get("segments") or []]
    vias = [dict(v) for v in geometry.get("vias") or []]
    tol = 0.75

    def near(ax, ay, bx, by):
        return abs(ax - bx) <= tol and abs(ay - by) <= tol

    for vi, v in enumerate(vias):
        best = None
        for hx, hy, hr in holes:
            d = math.hypot(v["x"] - hx, v["y"] - hy)
            gap = d - hr - via_hole_r
            if gap < clearance and (best is None or d < best[0]):
                best = (d, hx, hy, hr)
        if best is None:
            continue
        d, hx, hy, hr = best
        need = hr + via_hole_r + clearance + 2.0 - d
        if need <= 0:
            continue
        adj = []
        for si, s in enumerate(segs):
            if near(s["x1"], s["y1"], v["x"], v["y"]):
                adj.append((si, "a", s))
            elif near(s["x2"], s["y2"], v["x"], v["y"]):
                adj.append((si, "b", s))
        if not adj:
            continue
        moved = False
        for si, endkey, s in adj:
            ax, ay = (s["x1"], s["y1"]) if endkey == "a" else (s["x2"], s["y2"])
            ox, oy = (s["x2"], s["y2"]) if endkey == "a" else (s["x1"], s["y1"])
            seg_len = math.hypot(ox - ax, oy - ay)
            if seg_len < 1e-6:
                continue  # 允许沿线延长越过原端点（不受段长限制）
            ux, uy = (ox - ax) / seg_len, (oy - ay) / seg_len
            if (ux * (v["x"] - hx) + uy * (v["y"] - hy)) < 0:
                continue
            nx, ny = v["x"] + ux * need, v["y"] + uy * need
            if endkey == "a":
                s["x1"], s["y1"] = nx, ny
            else:
                s["x2"], s["y2"] = nx, ny
            for si2, endkey2, s2 in adj:
                if si2 == si and endkey2 == endkey:
                    continue
                segs.append({"layer": s2.get("layer", 1), "x1": nx, "y1": ny, "x2": v["x"], "y2": v["y"]})
            vias[vi] = {"x": nx, "y": ny}
            moved = True
            break
        if not moved:
            continue
    return {"segments": segs, "vias": vias}


def plan_bridges(pads_by_net, segments, vias, spec, bounds=None, *, pad_radius=DEFAULT_PAD_RADIUS, max_bridges=64, tol=_CONNECT_TOL, holes=None):
    """Connect every net's copper islands with A* bridges (geometry only).

    Pure function: given pads/segments/vias already on the board, returns
    ``{"segments": [...], "vias": [...], "bridges": int}`` that would join all
    islands of each net. Used as a fallback when DRC primitive ids are
    unavailable, and exercised in the unit tests.
    """
    features_by_net = {}
    for net, pads in (pads_by_net or {}).items():
        features_by_net.setdefault(net, [])
        for pad in pads or []:
            item = dict(pad)
            if item.get("net") is None:
                item["net"] = net
            features_by_net[net].append(_pad_feature(item, pad_radius))
    for seg in segments or []:
        net = seg.get("net")
        if net is None:
            continue
        features_by_net.setdefault(net, []).append(_track_feature(seg))
    for via in vias or []:
        net = via.get("net")
        if net is None:
            continue
        features_by_net.setdefault(net, []).append(_via_feature(via))

    extra = []
    for seg in segments or []:
        extra.append({
            "net": seg.get("net"), "layer": seg.get("layer"),
            "x1": seg["x1"], "y1": seg["y1"], "x2": seg["x2"], "y2": seg["y2"],
            "w": seg.get("w", seg.get("width", 10.0)),
        })
    for via in vias or []:
        extra.append({"net": via.get("net"), "x": via["x"], "y": via["y"], "radius": via.get("radius", 6.0)})

    out_segments, out_vias, bridge_count = [], [], 0
    for net, features in features_by_net.items():
        if len(features) < 2:
            continue
        while bridge_count < max_bridges:
            components = net_components(features, tol)
            if len(components) <= 1:
                break
            best = None
            for ci in range(len(components)):
                for cj in range(ci + 1, len(components)):
                    for fa in components[ci]:
                        for fb in components[cj]:
                            gap = _feature_gap(fa, fb)
                            if gap is None:
                                continue
                            if best is None or gap[0] < best[0]:
                                best = (gap[0], fa, fb, gap[1], gap[2])
            if best is None:
                break
            _, fa, fb, pa, pb = best
            common = _common_layer(fa, fb)
            if common is not None:
                la = lb = common
            else:
                la = _pick_layer(fa)
                lb = _pick_layer(fb, la)
            geometry = _build_bridge(net, (pa[0], pa[1], la), (pb[0], pb[1], lb), pads_by_net, extra, spec)
            if holes and geometry:
                geometry = _nudge_bridge_vias(geometry, holes)
            if not geometry or not geometry["segments"]:
                break
            for seg in geometry["segments"]:
                out_segments.append(dict(seg, net=net))
                extra.append({"net": net, "layer": seg["layer"], "x1": seg["x1"], "y1": seg["y1"], "x2": seg["x2"], "y2": seg["y2"], "w": spec.width})
                features.append(_track_feature(dict(seg, net=net)))
            for via in geometry["vias"]:
                out_vias.append(dict(via, net=net))
                extra.append({"net": net, "x": via["x"], "y": via["y"], "radius": max(spec.width, spec.clearance) / 2.0})
                features.append(_via_feature(dict(via, net=net)))
            bridge_count += 1
    return {"segments": out_segments, "vias": out_vias, "bridges": bridge_count}


def _pads_and_extra_from_primitives(prims_by_net, pad_radius, default_width):
    pads_by_net, extra = {}, []
    for net, primitives in (prims_by_net or {}).items():
        pads = []
        for primitive in primitives or []:
            item = dict(primitive)
            if item.get("net") is None:
                item["net"] = net
            feature = primitive_feature(item, pad_radius)
            if not feature:
                continue
            kind = feature["type"]
            if "pad" in kind:
                layer = next(iter(feature["layers"])) if len(feature["layers"]) == 1 else None
                pads.append({
                    "x": feature["points"][0][0],
                    "y": feature["points"][0][1],
                    "half": feature["half"],
                    "layer": layer,
                    "id": feature["id"],
                })
            elif "track" in kind or "line" in kind:
                sx, sy = feature["points"][0]
                ex, ey = feature["points"][1]
                extra.append({
                    "net": net, "layer": _pick_layer(feature),
                    "x1": sx, "y1": sy, "x2": ex, "y2": ey,
                    "w": feature["half"] * 2.0 or default_width,
                })
            elif "via" in kind:
                extra.append({
                    "net": net, "x": feature["points"][0][0], "y": feature["points"][0][1],
                    "radius": feature["half"],
                })
        # 去重：同坐标焊盘优先保留“有 id / 双层(None)”的 typed 版本，避免桥接挑到单层副本而在焊盘孔旁打孔
        dedup = {}
        for pad in pads:
            key = (round(pad["x"] * 10), round(pad["y"] * 10))
            old = dedup.get(key)
            if old is None:
                dedup[key] = pad
                continue
            new_score = (1 if pad.get("id") else 0) + (1 if pad.get("layer") is None else 0)
            old_score = (1 if old.get("id") else 0) + (1 if old.get("layer") is None else 0)
            if new_score > old_score:
                dedup[key] = pad
        pads_by_net[net] = list(dedup.values())
    return pads_by_net, extra


def _bridge_plan_from_primitives(prims_by_net, spec, pad_radius, default_width):
    """Fallback: build a component-based bridge plan straight from board copper."""
    pads_by_net, extra = _pads_and_extra_from_primitives(prims_by_net, pad_radius, default_width)
    segments = [item for item in extra if "x1" in item]
    vias = [item for item in extra if "x1" not in item]
    return plan_bridges(pads_by_net, segments, vias, spec, pad_radius=pad_radius, holes=_holes_from_prims(prims_by_net))


def plan_violation_bridges(violations, prims_by_net, spec, bounds=None, *, pad_radius=DEFAULT_PAD_RADIUS, default_width=None):
    """Bridge each ``No Connection`` violation using the DRC-reported primitive ids.

    For every violation, ``obj1``/``obj2`` are resolved through the per-net
    primitive list (exactly what ``pcb_Net.getAllPrimitivesByNet`` returns), the
    nearest copper points are chosen as anchors and A* draws a track (and via)
    between them. Returns ``{"segments", "vias", "details"}``.
    """
    default_width = default_width or getattr(spec, "width", 10.0)
    index = index_primitives(prims_by_net, pad_radius)
    pads_by_net, extra = _pads_and_extra_from_primitives(prims_by_net, pad_radius, default_width)
    holes = _holes_from_prims(prims_by_net)

    out_segments, out_vias, details = [], [], []
    for violation in violations:
        obj1, obj2 = violation.get("obj1"), violation.get("obj2")
        fa = index.get(obj1) or index.get(str(obj1))
        if fa is None:
            details.append({"net": violation.get("net"), "obj1": obj1, "obj2": obj2, "ok": False, "reason": "unresolved"})
            continue
        fb = index.get(obj2) or index.get(str(obj2)) if obj2 is not None else None
        net = violation.get("net") or fa.get("net")
        if fb is None:
            # No Connection 通常只有 obj1：桥到同网最近的其它铜
            if not is_no_connection(violation):
                details.append({"net": net, "obj1": obj1, "obj2": obj2, "ok": False, "reason": "unresolved"})
                continue
            best = None
            for feat in index.values():
                if feat is fa:
                    continue
                if net and feat.get("net") != net:
                    continue
                g = _feature_gap(fa, feat)
                if g is not None and (best is None or g[0] < best[0][0]):
                    best = (g, feat)
            if best is None:
                details.append({"net": net, "obj1": obj1, "obj2": obj2, "ok": False, "reason": "no peer copper"})
                continue
            gap, fb = best[0], best[1]
            net = net or fb.get("net")
        else:
            if net is None or fa.get("net") != fb.get("net"):
                net = fa.get("net") or fb.get("net") or net
            gap = _feature_gap(fa, fb)
        if gap is None:
            details.append({"net": net, "obj1": obj1, "obj2": obj2, "ok": False, "reason": "no geometry"})
            continue
        _, pa, pb = gap
        common = _common_layer(fa, fb)
        if common is not None:
            la = lb = common
        else:
            la = _pick_layer(fa)
            lb = _pick_layer(fb, la)
        geometry = _build_bridge(net, (pa[0], pa[1], la), (pb[0], pb[1], lb), pads_by_net, extra, spec)
        if holes and geometry:
            geometry = _nudge_bridge_vias(geometry, holes)
        if not geometry or not geometry["segments"]:
            details.append({"net": net, "obj1": obj1, "obj2": obj2, "ok": False, "reason": "no_path"})
            continue
        for seg in geometry["segments"]:
            out_segments.append(dict(seg, net=net, w=default_width))
            extra.append({"net": net, "layer": seg["layer"], "x1": seg["x1"], "y1": seg["y1"], "x2": seg["x2"], "y2": seg["y2"], "w": default_width})
        for via in geometry["vias"]:
            out_vias.append(dict(via, net=net))
            extra.append({"net": net, "x": via["x"], "y": via["y"], "radius": max(default_width, spec.clearance) / 2.0})
        details.append({"net": net, "obj1": obj1, "obj2": obj2, "ok": True,
                        "anchors": [pa, pb], "layers": [la, lb],
                        "segments": len(geometry["segments"]), "vias": len(geometry["vias"])})
    return {"segments": out_segments, "vias": out_vias, "details": details}


# ---------------------------------------------------------------------------
# Live editor bridge
# ---------------------------------------------------------------------------
def fetch_drc(*, session_id: str, exe: Optional[str] = None) -> dict:
    """Run ``pcb_Drc.check`` + ``getDrcResult`` and return a flat, serialisable dict."""
    code = r"""
try {
  const chk = await eda.pcb_Drc.check(true, false, true);
  let r = null;
  try { r = await eda.pcb_Drc.getDrcResult(); } catch (e) {}
  if (!r) return { ok: false, err: "getDrcResult unavailable", checkCount: Array.isArray(chk) ? chk.length : null };
  const pickId = (o) => {
    if (o === null || o === undefined) return null;
    if (typeof o === "object") {
      if (o.id !== undefined) return o.id;
      if (o.primitiveId !== undefined) return o.primitiveId;
      if (o.parentId !== undefined) return o.parentId;
      return null;
    }
    return o;
  };
  const vs = (r.violations || r.errors || []) || [];
  const out = vs.map(v => ({
    errorType: v.errorType || v.type || v.rule || v.ruleName || v.name || "",
    net: v.net || v.netName || v.network || null,
    layer: (v.layer !== undefined ? v.layer : (v.layerId !== undefined ? v.layerId : null)),
    obj1: pickId(v.obj1 !== undefined ? v.obj1 : (v.obj1Id !== undefined ? v.obj1Id : v.id1)),
    obj2: pickId(v.obj2 !== undefined ? v.obj2 : (v.obj2Id !== undefined ? v.obj2Id : v.id2)),
    x: (v.x !== undefined ? v.x : null),
    y: (v.y !== undefined ? v.y : null),
    minDistance: (v.minDistance !== undefined ? v.minDistance : null),
    clearance: (v.clearance !== undefined ? v.clearance : null)
  }));
  return {
    ok: true,
    state: r.state || null,
    totalErrors: (r.totalErrors !== undefined ? r.totalErrors : (r.totalCount !== undefined ? r.totalCount : out.length)),
    totalCount: (r.totalCount !== undefined ? r.totalCount : null),
    failedItems: (r.failedItems !== undefined ? r.failedItems : null),
    checkCount: (Array.isArray(chk) ? chk.length : (chk ? 0 : null)),
    violations: out
  };
} catch (e) { return { ok: false, err: String(e) }; }
"""
    return client.invoke_value(session_id, code, exe=exe) or {}


def fetch_primitives(*, session_id: str, exe: Optional[str] = None) -> dict:
    """Return ``{net: [{id, type, layer, cx, cy, sx, sy, ex, ey, w, radius, num, shape}]}``."""
    code = r"""
try {
  const nets = await eda.pcb_Net.getAllNets();
  const names = (nets || []).map(n => (typeof n === "string") ? n : (n.name || n.net));
  const out = {};
  for (const nm of names) {
    let ps = [];
    try { ps = await eda.pcb_Net.getAllPrimitivesByNet(nm); } catch (e) { ps = []; }
    out[nm] = (ps || []).map(p => ({
      id: (p.getState_PrimitiveId ? p.getState_PrimitiveId() : (p.primitiveId !== undefined ? p.primitiveId : null)),
      type: p.pcbItemPrimitiveType || p.type || null,
      layer: (p.layerId !== undefined ? p.layerId : (p.layer !== undefined ? p.layer : null)),
      cx: p.center ? p.center.x : null,
      cy: p.center ? p.center.y : null,
      sx: (p.startX !== undefined ? p.startX : null),
      sy: (p.startY !== undefined ? p.startY : null),
      ex: (p.endX !== undefined ? p.endX : null),
      ey: (p.endY !== undefined ? p.endY : null),
      w: (p.width !== undefined ? p.width : null),
      radius: (p.radius !== undefined ? p.radius : null),
      num: (p.num !== undefined ? p.num : null),
      shape: p.defaultPadShapeAspect || null
    }));
  }
  // 补：pcb_PrimitivePad.getAll 的 pad id（DRC 的 obj1 用的是这个 id），并按坐标回填 net
  try {
    const padList = await eda.pcb_PrimitivePad.getAll();
    const coordNet = {};
    for (const nm in out) {
      for (const q of out[nm]) {
        if (q.type === "Pad" && q.cx != null && q.cy != null)
          coordNet[Math.round(q.cx * 10) + "," + Math.round(q.cy * 10)] = nm;
      }
    }
    for (const p of (padList || [])) {
      const id = p.getState_PrimitiveId ? p.getState_PrimitiveId() : null;
      if (!id) continue;
      const cx = p.getState_X ? p.getState_X() : null;
      const cy = p.getState_Y ? p.getState_Y() : null;
      if (cx == null || cy == null) continue;
      let nm = coordNet[Math.round(cx * 10) + "," + Math.round(cy * 10)] || null;
      if (!nm && p.getState_Net) nm = p.getState_Net() || null;
      const key = nm || "__orphan__";
      if (!out[key]) out[key] = [];
      out[key].push({ id: id, type: "Pad", layer: (p.getState_Layer ? p.getState_Layer() : null), cx: cx, cy: cy, sx: null, sy: null, ex: null, ey: null, w: null, radius: null, num: (p.getState_PadNumber ? p.getState_PadNumber() : null), shape: (p.getState_Pad ? p.getState_Pad() : null), hole: (p.getState_Hole ? p.getState_Hole() : null) });
    }
  } catch (e) {}
  return { ok: true, nets: out };
} catch (e) { return { ok: false, err: String(e) }; }
"""
    raw = client.invoke_value(session_id, code, exe=exe) or {}
    if not raw.get("ok", True):
        return {}
    return raw.get("nets") or {}


def drc_gate(*, session_id: str, exe: Optional[str] = None) -> dict:
    """The acceptance oracle: normalised DRC verdict for the current board."""
    drc = normalize_drc(fetch_drc(session_id=session_id, exe=exe))
    gate = evaluate_gate(drc)
    gate["state"] = drc.get("state")
    gate["errors"] = drc.get("errors", [])
    return gate


def repair_until_clean(
    *,
    session_id: str,
    spec,
    bounds=None,
    width: Optional[float] = None,
    clearance: Optional[float] = None,
    pad_radius: float = DEFAULT_PAD_RADIUS,
    rounds: int = 4,
    max_bridges_per_round: int = 32,
    apply: bool = True,
    via_hole: float = 12,
    via_dia: float = 24,
    exe: Optional[str] = None,
) -> dict:
    """Drive No Connection to zero by repeated DRC -> A* bridge -> apply rounds.

    Returns ``{"passed", "rounds", "history", "final", "added", "error"?}``.
    """
    history = []
    added_segments = 0
    added_vias = 0
    try:
        for round_index in range(max(1, rounds)):
            drc = normalize_drc(fetch_drc(session_id=session_id, exe=exe))
            nc = no_connection(drc["errors"])
            history.append({
                "round": round_index,
                "total": drc["total"],
                "noConnection": len(nc),
                "byType": drc["byType"],
            })
            if drc["total"] == 0:
                break
            if not nc:
                break
            prims = fetch_primitives(session_id=session_id, exe=exe)
            if not prims:
                break
            plan = plan_violation_bridges(
                nc, prims, spec, bounds,
                pad_radius=pad_radius, default_width=width,
            )
            if not plan["segments"] and not plan["vias"]:
                plan = _bridge_plan_from_primitives(prims, spec, pad_radius, width)
            if not plan["segments"] and not plan["vias"]:
                break
            if apply:
                applied = route2.apply_channel_plan(
                    {"segments": plan["segments"], "vias": plan["vias"]},
                    session_id=session_id, via_hole=via_hole, via_dia=via_dia, exe=exe,
                )
                if not applied.get("okSeg") and not applied.get("okVia"):
                    history[-1]["apply_failed"] = applied
                    break
            added_segments += len(plan["segments"])
            added_vias += len(plan["vias"])

        final = normalize_drc(fetch_drc(session_id=session_id, exe=exe))
        gate = evaluate_gate(final)
        return {
            "passed": gate["passed"],
            "rounds": len(history),
            "history": history,
            "final": {
                "total": final["total"],
                "noConnection": gate["noConnection"],
                "byType": final["byType"],
                "state": final["state"],
            },
            "added": {"segments": added_segments, "vias": added_vias},
        }
    except Exception as exc:  # noqa: BLE001 - surface failures honestly
        return {
            "passed": False,
            "rounds": len(history),
            "history": history,
            "error": str(exc),
            "added": {"segments": added_segments, "vias": added_vias},
        }


__all__ = [
    "DEFAULT_PAD_RADIUS",
    "normalize_violation",
    "normalize_drc",
    "is_no_connection",
    "no_connection",
    "evaluate_gate",
    "primitive_feature",
    "index_primitives",
    "net_components",
    "plan_bridges",
    "plan_violation_bridges",
    "fetch_drc",
    "fetch_primitives",
    "drc_gate",
    "repair_until_clean",
]
