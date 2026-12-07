"""把纯算法网格 A* 布线（agent.grid_router）接入 EasyEDA：取真实焊盘几何 → 布线 → 批量画 Track/Via + 板框。

单位统一 mil（``unit="mm"`` 时在入口一次性换算）。孔到孔净空由
``agent.hole_rules`` 统一生成过孔禁布区，默认按实测 DRC 的 11.8mil 执行。
"""
from __future__ import annotations

import dataclasses as _dc
from typing import Optional

from ..agent import grid_router as gr
from ..agent import hole_rules as hr
from . import client, conn_repair, pcb_inspect, pcb_router as PR, pour as pour_mod, route2


def _shape_half(shape, fallback: float) -> float:
    try:
        if not isinstance(shape, (list, tuple)) or not shape:
            return fallback
        kind = shape[0]
        if kind in ("ELLIPSE", "OVAL", "RECT") and len(shape) >= 3:
            return max(float(shape[1]), float(shape[2])) / 2.0
        if kind == "NGON" and len(shape) >= 2:
            return float(shape[1]) / 2.0
    except Exception:
        pass
    return fallback


def fetch_pads(*, session_id: str, pad_radius: float = 25.0, exe: Optional[str] = None):
    """返回 ({net:[{x,y,half,layer?}]}, all_pads_raw)。焊盘尺寸用 defaultPadShapeAspect(mil)。"""
    code = '''
const nets = await eda.pcb_Net.getAllNets();
const names = (nets || []).map(n => (typeof n === "string") ? n : (n.name || n.net));
const out = {};
for (const nm of names) {
  let ps = [];
  try { ps = await eda.pcb_Net.getAllPrimitivesByNet(nm); } catch (e) { ps = []; }
  out[nm] = (ps || [])
    .filter(p => p && p.center && p.pcbItemPrimitiveType === "Pad")
    .map(p => ({ x: p.center.x, y: p.center.y, layer: p.layerId, shape: p.defaultPadShapeAspect || null, num: p.num, hole: (p.holeAspect || p.hole || (p.getState_Hole ? p.getState_Hole() : null)) }));
}
return { nets: out };
'''
    raw = (client.invoke_value(session_id, code, exe=exe) or {}).get("nets") or {}
    pads_by_net, allp = {}, []
    for net, ps in raw.items():
        arr = []
        for p in ps:
            d = {"x": p["x"], "y": p["y"], "half": _shape_half(p.get("shape"), pad_radius)}
            if p.get("layer") in (1, 2):
                d["layer"] = p["layer"]
            hole_r = hr.pad_hole_radius(
                {"layer": p.get("layer"), "hole": p.get("hole")},
                default_diameter=39.37,
            )
            if hole_r > 0:
                d["hole_r"] = hole_r
            arr.append(d)
            allp.append(p)
        pads_by_net[net] = arr
    return pads_by_net, allp


def _pad_components(pads, route, tol: float = 0.6):
    """返回该网络焊盘的连通分量列表（按焊盘→线段端点→过孔几何相接合并）。"""
    import math

    segs = route.get("segments") or []
    vias = route.get("vias") or []
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    ep = []
    for si, s in enumerate(segs):
        a, b = ("e", si, 0), ("e", si, 1)
        union(a, b)
        ep.append((a, s["x1"], s["y1"], s["layer"]))
        ep.append((b, s["x2"], s["y2"], s["layer"]))
    for vi, v in enumerate(vias):
        vn = ("v", vi)
        for node, x, y, _l in ep:
            if abs(x - v["x"]) <= tol and abs(y - v["y"]) <= tol:
                union(vn, node)
    comps = {}
    for pi, p in enumerate(pads):
        pn = ("p", pi)
        for node, x, y, l in ep:
            lyr_ok = (p.get("layer") not in (1, 2)) or (p.get("layer") == l)
            if lyr_ok and math.hypot(x - p["x"], y - p["y"]) <= p.get("half", 25.0) + tol:
                union(pn, node)
        comps.setdefault(find(pn), []).append(p)
    return list(comps.values())


def _connectivity_repair(pads_by_net, res, spec, bounds, width: float, max_rounds: int = 8):
    """把每个网络的多个焊盘连通分量用 A* 桥接，直到每网络只剩一个连通体。"""
    routes = res.setdefault("routes", {})
    extra = []
    for net, r in routes.items():
        for s in r.get("segments") or []:
            extra.append({"net": net, "layer": s["layer"], "x1": s["x1"], "y1": s["y1"], "x2": s["x2"], "y2": s["y2"], "w": width})
        for v in r.get("vias") or []:
            extra.append({
                "net": net,
                "x": v["x"],
                "y": v["y"],
                "radius": 12.0,
                "hole_r": spec.via_hole / 2.0,
            })

    def d2(a, b):
        return (a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2

    for net, pads in pads_by_net.items():
        if len(pads) < 2:
            continue
        r = routes.setdefault(net, {"segments": [], "vias": []})
        for _ in range(max_rounds):
            comps = _pad_components(pads, r)
            if len(comps) <= 1:
                break
            best = None
            for i in range(len(comps)):
                for j in range(i + 1, len(comps)):
                    for pa in comps[i]:
                        for pb in comps[j]:
                            dd = d2(pa, pb)
                            if best is None or dd < best[0]:
                                best = (dd, pa, pb)
            if best is None:
                break
            _, pa, pb = best
            blocked = gr.build_blocked(pads_by_net, extra, bounds, spec).for_net(net)
            start = gr._to_grid(pa["x"], pa["y"], spec)
            goal = gr._to_grid(pb["x"], pb["y"], spec)
            start_layer = pa.get("layer") if pa.get("layer") in (1, 2) else 1
            goal_layer = pb.get("layer") if pb.get("layer") in (1, 2) else None
            path = gr.astar(
                start,
                goal,
                blocked,
                spec,
                start_layer,
                goal_layer=goal_layer,
                max_expand=2_000_000,
            )
            if path is None:
                break
            world = [(gr._to_world(i, j, spec)[0], gr._to_world(i, j, spec)[1], lyr) for i, j, lyr in path]
            geo = gr.path_to_geometry(world)
            r["segments"].extend(geo["segments"])
            r["vias"].extend(geo["vias"])
            for s in geo["segments"]:
                extra.append({"net": net, "layer": s["layer"], "x1": s["x1"], "y1": s["y1"], "x2": s["x2"], "y2": s["y2"], "w": width})
            for v in geo["vias"]:
                extra.append({
                    "net": net,
                    "x": v["x"],
                    "y": v["y"],
                    "radius": 12.0,
                    "hole_r": spec.via_hole / 2.0,
                })


def _orphan_pad_obstacles(pads_by_net, *, session_id: str, pad_radius: float = 25.0, exe: Optional[str] = None) -> list:
    """把**不在我们已路由焊盘坐标里**的焊盘（如 NC/悬空脚）也做成圆障碍，避免走线压到它。

    用坐标匹配而不是 `getState_Net()`（后者很多焊盘读出来是空，不可靠）。
    """
    code = '''
try {
  const pads = await eda.pcb_PrimitivePad.getAll();
  return { pads: (pads || []).map(p => ({
    x: p.getState_X ? p.getState_X() : null,
    y: p.getState_Y ? p.getState_Y() : null,
    shape: p.getState_Pad ? p.getState_Pad() : null,
    hole: p.getState_Hole ? p.getState_Hole() : null,
    layer: p.getState_Layer ? p.getState_Layer() : null
  })) };
} catch (e) { return { pads: [], err: String(e) }; }
'''
    raw = (client.invoke_value(session_id, code, exe=exe) or {}).get("pads") or []
    routed = [(p["x"], p["y"]) for ps in pads_by_net.values() for p in ps]
    out = []
    for p in raw:
        if p.get("x") is None or p.get("y") is None:
            continue
        if any(abs(p["x"] - x) <= 0.5 and abs(p["y"] - y) <= 0.5 for x, y in routed):
            continue
        h = pcb_inspect._half(p.get("shape"), pad_radius)
        item = {"net": "__orphan__", "x": p["x"], "y": p["y"], "radius": h}
        hole_r = hr.pad_hole_radius(
            {"layer": p.get("layer"), "hole": p.get("hole")},
            default_diameter=39.37,
        )
        if hole_r > 0:
            item["hole_r"] = hole_r
        out.append(item)
    return out


def _nudge_vias_off_tracks(segments, vias, *, clearance: float = 6.0, via_r: float = 12.0, margin: float = 2.0, rounds: int = 4):
    """把与异网走线间距不足的过孔推离，并同步移动自身线段端点保持连通。"""
    import math

    tol = 0.75
    for _ in range(max(1, rounds)):
        moved = False
        for v in vias:
            worst = None
            for s in segments:
                if s.get("net") == v.get("net"):
                    continue
                x1, y1, x2, y2 = s["x1"], s["y1"], s["x2"], s["y2"]
                dx, dy = x2 - x1, y2 - y1
                seg2 = dx * dx + dy * dy
                if seg2 <= 1e-9:
                    px, py = x1, y1
                else:
                    t = ((v["x"] - x1) * dx + (v["y"] - y1) * dy) / seg2
                    t = max(0.0, min(1.0, t))
                    px, py = x1 + t * dx, y1 + t * dy
                d = math.hypot(v["x"] - px, v["y"] - py)
                need = via_r + (s.get("w", 10.0) / 2.0) + clearance + margin
                if d < need and (worst is None or (need - d) > worst[0]):
                    worst = (need - d, px, py, need)
            if worst is None:
                continue
            _, px, py, need = worst
            ux, uy = v["x"] - px, v["y"] - py
            n = math.hypot(ux, uy)
            if n < 0.1:
                ux, uy = 0.0, 1.0
                n = 1.0
            nx, ny = px + (ux / n) * need, py + (uy / n) * need
            for s in segments:
                if s.get("net") != v.get("net"):
                    continue
                if abs(s["x1"] - v["x"]) <= tol and abs(s["y1"] - v["y"]) <= tol:
                    s["x1"], s["y1"] = nx, ny
                if abs(s["x2"] - v["x"]) <= tol and abs(s["y2"] - v["y"]) <= tol:
                    s["x2"], s["y2"] = nx, ny
            v["x"], v["y"] = nx, ny
            moved = True
        if not moved:
            break
    return segments, vias


def route_and_apply(
    *,
    session_id: str,
    unit: str = "mil",
    pitch: float = 5.0,
    width: float = 10.0,
    clearance: float = 8.0,
    hole_clearance: float = conn_repair.HOLE_TO_HOLE_CLEARANCE,
    via_hole: float = 12,
    via_dia: float = 24,
    via_cost: float = 50.0,
    turn_cost: float = 2.0,
    pad_radius: float = 25.0,
    edge: float = 20.0,
    margin: float = 100.0,
    max_orders: int = 8,
    verify_drc: bool = True,
    drc_rounds: int = 4,
    pad_relief: bool = False,
    exe: Optional[str] = None,
) -> dict:
    """在线 PCB 上跑网格 A* 布线并（可选）用 DRC 闭环校验。

    长度参数默认 mil；``unit="mm"`` 时全部按 mm 传入并在入口换算。
    ``hole_clearance`` 为孔到孔净空（默认 11.8mil），会按板上实际孔距自适应收紧；
    ``pad_relief=True`` 额外给出通孔焊盘缩环宽方案（只计算，不改工程）。
    """
    unit_norm = (unit or "mil").strip().lower()
    if unit_norm == "mm":
        pitch = hr.to_mil(pitch, "mm")
        width = hr.to_mil(width, "mm")
        clearance = hr.to_mil(clearance, "mm")
        hole_clearance = hr.to_mil(hole_clearance, "mm")
        via_hole = hr.to_mil(via_hole, "mm")
        via_dia = hr.to_mil(via_dia, "mm")
        pad_radius = hr.to_mil(pad_radius, "mm")
        edge = hr.to_mil(edge, "mm")
        margin = hr.to_mil(margin, "mm")
    elif unit_norm not in ("mil", "mils"):
        raise ValueError(f"未知长度单位: {unit!r}（支持 mil/mm）")

    pads_by_net, allp = fetch_pads(session_id=session_id, pad_radius=pad_radius, exe=exe)
    if not allp:
        return {"ok": False, "error": "没有可布线的焊盘（nets/焊盘为空）"}
    minx = min(p["x"] for p in allp) - margin
    maxx = max(p["x"] for p in allp) + margin
    miny = min(p["y"] for p in allp) - margin
    maxy = max(p["y"] for p in allp) + margin
    bounds = (minx, miny, maxx, maxy)
    orphans = _orphan_pad_obstacles(pads_by_net, session_id=session_id, pad_radius=pad_radius, exe=exe)

    # 孔到孔：先量板上真实最小孔距，再把规则值收紧到"实际可达"（不低于 5mil 地板）。
    hole_pads = [p for ps in pads_by_net.values() for p in ps if p.get("hole_r")]
    board_min_gap = hr.audit_holes(hole_pads, clearance=0.0, via_hole=via_hole)["min_gap"]
    hole_policy = hr.relief_clearance(hole_clearance, board_min_gap)
    # 板上既有孔距只能作为“可收紧”提示，不能把本次生成过孔的规则降到
    # 已知 DRC 要求以下。
    hole_clearance_eff = max(float(hole_clearance), float(hole_policy["effective"]))
    hole_policy = dict(hole_policy, effective=hole_clearance_eff)
    # 孤立焊盘（NC/悬空脚）的孔也要防过孔贴孔。
    orphan_keepouts = hr.build_via_keepouts(
        [o for o in orphans if o.get("hole_r")],
        hole_clearance=hole_clearance_eff,
        via_hole=via_hole,
    )
    # A* clearance is quantised to the grid; pad it so drawn tracks never dip
    # under the 6mil Track-SMD rule, which is what produced Safe Spacing errors.
    clearance_eff = max(float(clearance), 6.0 + 0.75 * float(pitch))
    spec = gr.GridSpec(
        origin_x=minx,
        origin_y=miny,
        pitch=pitch,
        width=width,
        clearance=clearance_eff,
        via_cost=via_cost,
        turn_cost=turn_cost,
        layer_pref={1: "h", 2: "v"},
        pad_radius=pad_radius,
        edge=edge,
        hole_clearance=hole_clearance_eff,
        via_hole=via_hole,
        via_keepouts=tuple(orphan_keepouts),
    )
    relief = hr.pad_relief_plan(hole_pads, hole_clearance=hole_clearance_eff) if pad_relief else None
    res = gr.route_all(pads_by_net, spec, bounds=bounds, extra_tracks=orphans, max_orders=max_orders)

    segments, vias = [], []
    for net, r in (res.get("routes") or {}).items():
        for s in r.get("segments") or []:
            segments.append({"net": net, "layer": s.get("layer", 1), "x1": s["x1"], "y1": s["y1"], "x2": s["x2"], "y2": s["y2"], "w": width})
        for v in r.get("vias") or []:
            vias.append({"net": net, "x": v["x"], "y": v["y"]})

    # 焊盘逃逸：从焊盘用**A*（硬障碍、必要时过孔）**接到该网络已布铜的最近端点
    endpoints_by_net = {}
    for s in segments:
        endpoints_by_net.setdefault(s["net"], []).append((s["x1"], s["y1"], s.get("layer", 1)))
        endpoints_by_net.setdefault(s["net"], []).append((s["x2"], s["y2"], s.get("layer", 1)))
    extra = list(orphans) + [
        {"net": s["net"], "layer": s["layer"], "x1": s["x1"], "y1": s["y1"], "x2": s["x2"], "y2": s["y2"], "w": s.get("w", width)}
        for s in segments
    ]
    for v in vias:
        extra.append({
            "net": v["net"],
            "x": v["x"],
            "y": v["y"],
            "radius": 12.0,
            "hole_r": via_hole / 2.0,
        })
    add_segs, add_vias = [], []
    for net, pads in pads_by_net.items():
        eps = endpoints_by_net.get(net, [])
        if not eps:
            continue
        for p in pads:
            # 优先同层/通孔兼容的最近端点；没有兼容端点时退回任意最近（A* 会过孔换层）
            best, bd, best_any, bd_any = None, None, None, None
            for e in eps:
                d = (e[0] - p["x"]) ** 2 + (e[1] - p["y"]) ** 2
                if bd_any is None or d < bd_any:
                    bd_any, best_any = d, e
                compatible = (p.get("layer") not in (1, 2)) or (e[2] == p.get("layer"))
                if compatible and (bd is None or d < bd):
                    bd, best = d, e
            if best is None:
                best, bd = best_any, bd_any
            if best is None:
                continue
            compatible_now = (p.get("layer") not in (1, 2)) or (best[2] == p.get("layer"))
            # 近端点：直接从焊盘中心画短 stub（焊盘中心必在焊盘内 → DRC 0 容差也相交）
            if compatible_now and bd is not None and bd <= (p.get("half", 25.0) + 5.0) ** 2:
                if bd > 1e-6:
                    stub = {"net": net, "layer": best[2], "x1": p["x"], "y1": p["y"], "x2": best[0], "y2": best[1], "w": width}
                    add_segs.append(stub)
                    extra.append({"net": net, "layer": stub["layer"], "x1": stub["x1"], "y1": stub["y1"], "x2": stub["x2"], "y2": stub["y2"], "w": width})
                continue
            blocked = gr.build_blocked(pads_by_net, extra, bounds, spec).for_net(net)
            start = gr._to_grid(p["x"], p["y"], spec)
            goal = gr._to_grid(best[0], best[1], spec)
            for lyr in (1, 2):
                blocked.get(lyr, set()).discard(start)
            if p.get("layer") in (1, 2):
                start_layer = p["layer"]
            else:
                # 通孔焊盘双面都有：跟随目标铜所在层，避免在焊盘孔旁换层打过孔
                start_layer = best[2] if best[2] in (1, 2) else 1
            # 焊盘中心 -> A* 起点网格点 的短 stub（保证与焊盘 0 容差相交）
            sx, sy = gr._to_world(start[0], start[1], spec)
            if (sx - p["x"]) ** 2 + (sy - p["y"]) ** 2 > 1e-6:
                cstub = {"net": net, "layer": start_layer, "x1": p["x"], "y1": p["y"], "x2": sx, "y2": sy, "w": width}
                add_segs.append(cstub)
                extra.append({"net": net, "layer": start_layer, "x1": cstub["x1"], "y1": cstub["y1"], "x2": cstub["x2"], "y2": cstub["y2"], "w": width})
            goal_layer = best[2] if best[2] in (1, 2) else None
            path = gr.astar(
                start,
                goal,
                blocked,
                spec,
                start_layer,
                goal_layer=goal_layer,
                max_expand=2_000_000,
            )
            if path is None:
                continue
            world = [(gr._to_world(i, j, spec)[0], gr._to_world(i, j, spec)[1], lyr) for i, j, lyr in path]
            geo = gr.path_to_geometry(world)
            add_segs.extend([dict(sg, net=net, w=width) for sg in geo["segments"]])
            add_vias.extend([dict(v, net=net) for v in geo["vias"]])
            for sg in geo["segments"]:
                extra.append({"net": net, "layer": sg["layer"], "x1": sg["x1"], "y1": sg["y1"], "x2": sg["x2"], "y2": sg["y2"], "w": width})
            for v in geo["vias"]:
                extra.append({
                    "net": net,
                    "x": v["x"],
                    "y": v["y"],
                    "radius": 12.0,
                    "hole_r": via_hole / 2.0,
                })
    segments.extend(add_segs)
    vias.extend(add_vias)

    outline = {"skipped": True}
    if not PR.has_outline(session_id=session_id, exe=exe):
        outline = PR.create_outline(minx, miny, maxx, maxy, session_id=session_id, exe=exe)

    # 全局过孔挪位：过孔孔边到焊盘孔边必须满足 hole_clearance（默认 11.8mil）。
    _holes = conn_repair.holes_from_pads(pads_by_net)
    _holes.extend(
        (float(_o["x"]), float(_o["y"]), float(_o["hole_r"]))
        for _o in orphans
        if _o.get("hole_r")
    )
    if vias:
        try:
            nudged = conn_repair._nudge_bridge_vias(
                {"segments": segments, "vias": vias},
                _holes,
                via_hole_r=via_hole / 2.0,
                clearance=hole_clearance_eff,
            )
            segments, vias = nudged["segments"], nudged["vias"]
        except Exception:
            pass

    audit_pads = list(hole_pads) + [o for o in orphans if o.get("hole_r")]
    hole_audit = hr.audit_holes(
        audit_pads,
        vias,
        clearance=hole_clearance_eff,
        via_hole=via_hole,
    )

    segments, vias = _nudge_vias_off_tracks(segments, vias)
    applied = route2.apply_channel_plan({"segments": segments, "vias": vias}, session_id=session_id, via_hole=via_hole, via_dia=via_dia, exe=exe)
    drc = None
    if verify_drc:
        try:
            bridge_clearance = max(clearance, 16.0)
            bridge_spec = _dc.replace(spec, clearance=bridge_clearance, via_cost=max(spec.via_cost, 300.0))
            drc = conn_repair.repair_until_clean(
                session_id=session_id,
                spec=bridge_spec,
                bounds=bounds,
                width=width,
                clearance=bridge_clearance,
                pad_radius=pad_radius,
                rounds=drc_rounds,
                via_hole=via_hole,
                exe=exe,
            )
        except Exception as exc:  # pragma: no cover - requires a live editor
            drc = {"passed": False, "error": str(exc)}
    pour_res = None
    try:
        pour_res = pour_mod.create_gnd_pour(minx=minx, miny=miny, maxx=maxx, maxy=maxy, session_id=session_id, exe=exe)
    except Exception as exc:  # 铺铜失败不影响布线结果，如实回报
        pour_res = {"ok": False, "error": str(exc)}
    return {
        "ok": bool(applied.get("okSeg") or applied.get("okVia")),
        "pour": pour_res,
        "pads": {k: len(v) for k, v in pads_by_net.items()},
        "failed": res.get("failed"),
        "score": res.get("score"),
        "segments": len(segments),
        "vias": len(vias),
        "drc": drc,
        "applied": applied,
        "outline": outline,
        "bounds": bounds,
        "unit": unit_norm,
        "hole_policy": hole_policy,
        "hole_audit": hole_audit,
        "pad_relief": relief,
    }
