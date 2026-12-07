"""把纯算法网格 A* 布线（agent.grid_router）接入 EasyEDA：取真实焊盘几何 → 布线 → 批量画 Track/Via + 板框。

单位统一 mil。参数默认按调研（信号 10mil、间距 8mil、过孔 12/24mil、板边 20mil）。
"""
from __future__ import annotations

from typing import Optional

from ..agent import grid_router as gr
from . import client, pcb_router as PR, route2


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
    .map(p => ({ x: p.center.x, y: p.center.y, layer: p.layerId, shape: p.defaultPadShapeAspect || null, num: p.num }));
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
            arr.append(d)
            allp.append(p)
        pads_by_net[net] = arr
    return pads_by_net, allp


def route_and_apply(
    *,
    session_id: str,
    pitch: float = 5.0,
    width: float = 10.0,
    clearance: float = 8.0,
    via_cost: float = 50.0,
    turn_cost: float = 2.0,
    pad_radius: float = 25.0,
    edge: float = 20.0,
    margin: float = 100.0,
    via_hole: float = 12,
    via_dia: float = 24,
    max_orders: int = 8,
    exe: Optional[str] = None,
) -> dict:
    pads_by_net, allp = fetch_pads(session_id=session_id, pad_radius=pad_radius, exe=exe)
    if not allp:
        return {"ok": False, "error": "没有可布线的焊盘（nets/焊盘为空）"}
    minx = min(p["x"] for p in allp) - margin
    maxx = max(p["x"] for p in allp) + margin
    miny = min(p["y"] for p in allp) - margin
    maxy = max(p["y"] for p in allp) + margin
    bounds = (minx, miny, maxx, maxy)
    spec = gr.GridSpec(
        origin_x=minx,
        origin_y=miny,
        pitch=pitch,
        width=width,
        clearance=clearance,
        via_cost=via_cost,
        turn_cost=turn_cost,
        layer_pref={1: "h", 2: "v"},
        pad_radius=pad_radius,
        edge=edge,
    )
    res = gr.route_all(pads_by_net, spec, bounds=bounds, max_orders=max_orders)

    segments, vias = [], []
    for net, r in (res.get("routes") or {}).items():
        for s in r.get("segments") or []:
            segments.append({"net": net, "layer": s.get("layer", 1), "x1": s["x1"], "y1": s["y1"], "x2": s["x2"], "y2": s["y2"], "w": width})
        for v in r.get("vias") or []:
            vias.append({"net": net, "x": v["x"], "y": v["y"]})

    # 焊盘逃逸段：焊盘中心 -> 最近网格点，保证网格路径端点与焊盘相连（消除 No Connection）
    stubs = []
    for net, pads in pads_by_net.items():
        for p in pads:
            gi = int(round((p["x"] - minx) / pitch))
            gj = int(round((p["y"] - miny) / pitch))
            nx = minx + gi * pitch
            ny = miny + gj * pitch
            if abs(nx - p["x"]) < 1e-6 and abs(ny - p["y"]) < 1e-6:
                continue
            layer = p.get("layer") if p.get("layer") in (1, 2) else 1
            stubs.append({"net": net, "layer": layer, "x1": p["x"], "y1": p["y"], "x2": nx, "y2": ny, "w": width})
    segments = stubs + segments

    outline = {"skipped": True}
    if not PR.has_outline(session_id=session_id, exe=exe):
        outline = PR.create_outline(minx, miny, maxx, maxy, session_id=session_id, exe=exe)

    applied = route2.apply_channel_plan({"segments": segments, "vias": vias}, session_id=session_id, via_hole=via_hole, via_dia=via_dia, exe=exe)
    return {
        "ok": bool(applied.get("okSeg") or applied.get("okVia")),
        "pads": {k: len(v) for k, v in pads_by_net.items()},
        "failed": res.get("failed"),
        "score": res.get("score"),
        "segments": len(segments),
        "vias": len(vias),
        "applied": applied,
        "outline": outline,
        "bounds": bounds,
    }