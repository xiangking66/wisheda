"""自动布局（PCB 元件摆放，基线版）+ 重建包住元件的板框。

策略：按"接口/主IC/阻容/输出"的设计ator 优先级把器件在框内排成一行，间距固定；
移动用 `pcb_PrimitiveComponent.modify(id, {x,y})`，再清掉旧板框、重建唯一大框。
"""
from __future__ import annotations

import json
from typing import Optional

from . import client, pcb_inspect


def _pri(designator: str) -> tuple:
    d = (designator or "?").strip()
    head = d[:1].upper()
    order = {"J": 0, "P": 0, "U": 1, "R": 2, "C": 3, "D": 4, "L": 4}
    return (order.get(head, 5), d)


def auto_layout(
    *,
    session_id: str,
    gap: float = 120.0,
    margin: float = 120.0,
    exe: Optional[str] = None,
) -> dict:
    data = pcb_inspect.fetch(session_id=session_id, exe=exe)
    comps = data.get("components") or []
    nets = data.get("nets") or {}

    # 每个器件的焊盘包围盒
    bbox = {}
    for _net, items in nets.items():
        for p in items:
            if p.get("t") != "Pad" or not p.get("parent"):
                continue
            h = pcb_inspect._half(p.get("shape"))
            x0, x1 = p["cx"] - h, p["cx"] + h
            y0, y1 = p["cy"] - h, p["cy"] + h
            if p["parent"] not in bbox:
                bbox[p["parent"]] = [x0, y0, x1, y1]
            else:
                b = bbox[p["parent"]]
                b[0], b[1], b[2], b[3] = min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)

    comps = [c for c in comps if c.get("id") and (c.get("x") is not None)]
    comps.sort(key=lambda c: _pri(c.get("designator") or ""))

    cursor = 0.0
    targets = []
    for c in comps:
        b = bbox.get(c["id"])
        if b:
            cw, ch = b[2] - b[0], b[3] - b[1]
            bcx, bcy = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
        else:
            cw, ch = 100.0, 100.0
            bcx, bcy = c["x"], c["y"]
        tcx = cursor + cw / 2.0 + gap / 2.0
        tcy = 0.0
        nx = tcx - (bcx - c["x"])
        ny = tcy - (bcy - c["y"])
        targets.append({"id": c["id"], "nx": nx, "ny": ny, "cx": tcx, "cy": tcy, "w": cw, "h": ch})
        cursor += cw + gap

    if not targets:
        return {"ok": False, "error": "没有可布局的器件"}

    code = '''
const t = %s;
let ok = 0; const errs = [];
for (const x of t) {
  try { await eda.pcb_PrimitiveComponent.modify(x.id, { x: x.nx, y: x.ny }); ok++; }
  catch (e) { errs.push(String(e)); }
}
await eda.pcb_Document.save().catch(()=>null);
return { ok: ok, errs: errs.slice(0, 5) };
''' % json.dumps(targets, ensure_ascii=False)
    moved = client.invoke_value(session_id, code, exe=exe) or {}

    minx = min(t["cx"] - t["w"] / 2 for t in targets) - margin
    maxx = max(t["cx"] + t["w"] / 2 for t in targets) + margin
    miny = min(t["cy"] - t["h"] / 2 for t in targets) - margin
    maxy = max(t["cy"] + t["h"] / 2 for t in targets) + margin
    w = maxx - minx
    h = maxy - miny

    clear = '''
try { const all = await eda.pcb_PrimitivePolyline.getAll(undefined, 11, false); const ids = (all||[]).map(p=>p.getState_PrimitiveId()); if (ids.length) await eda.pcb_PrimitivePolyline.delete(ids); return { ok:true, deleted: ids.length }; } catch(e) { return { ok:false, err:String(e) }; }
'''
    cleared = client.invoke_value(session_id, clear, exe=exe) or {}
    outline = f'''
try {{ const poly = eda.pcb_MathPolygon.createPolygon(['R', {minx}, {maxy}, {w}, {h}, 0, 0]); const pl = await eda.pcb_PrimitivePolyline.create('', 11, poly, 10, false); await eda.pcb_Document.save().catch(()=>null); return {{ ok:true, id: pl ? pl.getState_PrimitiveId() : null }}; }} catch(e) {{ return {{ ok:false, err:String(e) }}; }}
'''
    out = client.invoke_value(session_id, outline, exe=exe) or {}
    # 移动器件后必须重算鼠线/连通模型，否则后续布线/DRC 基于旧连通关系
    ratline = client.invoke_value(
        session_id,
        "try { const r = await eda.pcb_Document.startCalculatingRatline(); await new Promise(res=>eda.sys_Timer.setTimeoutTimer('w'+Math.random(),1000,res)); return { ok:!!r }; } catch(e) { return { ok:false, err:String(e) }; }",
        exe=exe,
    ) or {}

    return {
        "ok": bool(moved.get("ok")),
        "moved": moved.get("ok"),
        "move_errors": moved.get("errs"),
        "order": [t["id"] for t in targets],
        "board": {"minx": minx, "miny": miny, "w": w, "h": h},
        "outline_cleared": cleared,
        "outline": out,
        "ratline": ratline,
    }