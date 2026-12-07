"""自研 2 层布线（通道法，基线可避短路版本）。

思路（针对"器件一排/焊盘分散"的简单板）：
- 顶层(TOP=1)：每个焊盘向下引一条竖向短线到该网络的"通道 y"。
- 底层(BOTTOM=2)：每个网络在自己的通道 y 上走一条横向主干，连接该网络所有入线。
- 过孔：在 (入线x, 通道y) 处打孔，把顶层入线接到 底层主干。
- 不同网络的竖向入线 x 不同、横向主干 y 不同 => 两层分离，避免短路。
后续可升级为网格 A* 迷宫 + 45° 转角以更"拟人"。

注意：这是基线实现，必须用 `pcb_Drc.check` 校验；同 x 冲突会报告并侧移让位。
"""
from __future__ import annotations

import json
from typing import Optional

from . import client
from . import pcb_router as R


def build_channel_plan(
    nets: dict,
    *,
    lane_gap: float = 40,
    margin: float = 80,
    width: float = 10,
    clearance: float = 16,
) -> dict:
    """根据 {net:[pads]} 生成通道布线计划（纯函数）。

    同 x 冲突焊盘按 ``width + clearance + 1`` 的间距侧移，并补横向 jog。
    返回 {segments,vias,bbox,lane_y,conflicts}。
    """
    allp = [p for ps in nets.values() for p in ps]
    if not allp:
        return {"segments": [], "vias": [], "bbox": None, "lane_y": {}, "conflicts": []}
    minx = min(p["x"] for p in allp)
    maxx = max(p["x"] for p in allp)
    miny = min(p["y"] for p in allp)
    maxy = max(p["y"] for p in allp)

    # 检测不同网络是否有相同 x 的焊盘（竖向入线会重叠）
    x_owner = {}
    conflicts = []
    for net, pads in nets.items():
        for p in pads:
            key = round(p["x"], 3)
            if key in x_owner and x_owner[key] != net:
                conflicts.append({"x": p["x"], "nets": [x_owner[key], net]})
            x_owner[key] = net

    # 为每个 (net, 焊盘 x) 分配竖向入线 x。同 x 冲突时该组内所有网络都
    # 离开原线位、按固定间距向两侧让位。共享原始 x 全局禁用，避免任一
    # 网络的竖线仍穿过另一网络的焊盘。
    x_nets = {}
    for net, pads in nets.items():
        for p in pads:
            key = round(p["x"], 3)
            x_nets.setdefault(key, [])
            if net not in x_nets[key]:
                x_nets[key].append(net)

    pitch = width + clearance + 1
    blocked = {key for key, names in x_nets.items() if len(names) > 1}
    x_used = {
        key: names[0]
        for key, names in x_nets.items()
        if len(names) == 1
    }
    route_x = {}
    for key in sorted(x_nets):
        if len(x_nets[key]) == 1:
            net = x_nets[key][0]
            route_x[(net, key)] = key
            continue

        for net in x_nets[key]:
            slot = 1
            while True:
                if slot % 2:
                    cand = round(key + (slot + 1) // 2 * pitch, 3)
                else:
                    cand = round(key - slot // 2 * pitch, 3)
                if cand in blocked:
                    slot += 1
                    continue
                owner = x_used.get(cand)
                if owner in (None, net) and all(
                    other == net or abs(cand - ox) >= pitch
                    for ox, other in x_used.items()
                ):
                    break
                slot += 1

            route_x[(net, key)] = cand
            x_used[cand] = net

    segments, vias, lane_y = [], [], {}
    for i, (net, pads) in enumerate(nets.items()):
        ly = maxy + margin + (i + 1) * lane_gap
        lane_y[net] = ly
        if not pads:
            continue
        routed_xs = []
        for p in pads:
            rx = route_x[(net, round(p["x"], 3))]
            # 冲突焊盘先在顶层横移一小段，再从偏移后的 x 向下入线。
            if rx != round(p["x"], 3):
                segments.append({"net": net, "layer": 1, "x1": p["x"], "y1": p["y"], "x2": rx, "y2": p["y"], "w": width})
            segments.append({"net": net, "layer": 1, "x1": rx, "y1": p["y"], "x2": rx, "y2": ly, "w": width})
            # 过孔：顶层入线末端 -> 底层主干
            vias.append({"net": net, "x": rx, "y": ly})
            routed_xs.append(rx)
        # 底层横向主干
        segments.append({"net": net, "layer": 2, "x1": min(routed_xs), "y1": ly, "x2": max(routed_xs), "y2": ly, "w": width})

    return {
        "segments": segments,
        "vias": vias,
        "bbox": {"minx": minx, "miny": miny, "maxx": maxx, "maxy": maxy},
        "lane_y": lane_y,
        "conflicts": conflicts,
    }


def apply_channel_plan(plan: dict, *, session_id: str, via_hole: float = 12, via_dia: float = 24, exe: Optional[str] = None) -> dict:
    """把计划里的导线/过孔批量画到 PCB（一次 invoke 内批量创建）。"""
    segs = plan["segments"]
    vias = plan["vias"]
    code = f'''
const segs = {json.dumps(segs, ensure_ascii=False)};
const vias = {json.dumps(vias, ensure_ascii=False)};
let okSeg = 0, okVia = 0; const errs = [];
for (const s of segs) {{
  try {{ await eda.pcb_PrimitiveLine.create(s.net, s.layer, s.x1, s.y1, s.x2, s.y2, s.w || 10, false); okSeg++; }}
  catch (e) {{ errs.push("seg:" + String(e)); }}
}}
for (const v of vias) {{
  try {{ await eda.pcb_PrimitiveVia.create(v.net, v.x, v.y, {via_hole}, {via_dia}); okVia++; }}
  catch (e) {{ errs.push("via:" + String(e)); }}
}}
await eda.pcb_Document.save().catch(()=>null);
return {{ okSeg: okSeg, okVia: okVia, errs: errs.slice(0, 8) }};
'''
    return client.invoke_value(session_id, code, exe=exe) or {}


def route_channel_2layer(
    *,
    session_id: str,
    lane_gap: float = 40,
    margin: float = 80,
    width: float = 10,
    clearance: float = 16,
    via_hole: float = 12,
    via_dia: float = 24,
    exe: Optional[str] = None,
) -> dict:
    """完整 2 层通道布线：取网络焊盘 → 建板框(若无) → 生成并应用布线计划。"""
    nets = R.get_net_pads(session_id=session_id, exe=exe)
    plan = build_channel_plan(
        nets,
        lane_gap=lane_gap,
        margin=margin,
        width=width,
        clearance=clearance,
    )
    if not plan["segments"]:
        return {"ok": False, "error": "没有可布线的焊盘", "plan": plan}

    bbox = plan["bbox"]
    outline = {"skipped": True}
    if not R.has_outline(session_id=session_id, exe=exe):
        outline = R.create_outline(
            bbox["minx"] - margin, bbox["miny"] - margin, bbox["maxx"] + margin, bbox["maxy"] + margin + lane_gap * (len(nets) + 1),
            session_id=session_id, exe=exe,
        )

    applied = apply_channel_plan(plan, session_id=session_id, via_hole=via_hole, via_dia=via_dia, exe=exe)
    return {
        "ok": bool(applied.get("okSeg")),
        "nets": {k: len(v) for k, v in nets.items()},
        "segments": len(plan["segments"]),
        "vias": len(plan["vias"]),
        "applied": applied,
        "outline": outline,
        "conflicts": plan["conflicts"],
    }
