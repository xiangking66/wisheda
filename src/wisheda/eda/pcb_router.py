"""PCB 布线基础设施（AI 布线，不依赖内置 autoRouter）。

- `get_net_pads`：取每个网络的焊盘坐标
- `has_outline` / `create_outline`：用 PCB_PrimitivePolyline 在板框层(11)建板框
- `add_track`：在铜层画一段导线
- `route_net_l`：把一个网络的焊盘用 L 形折线串起来（基线实现，可能与其他网络冲突）
- `check_drc`：PCB 设计规则检查，用于验证是否短路/违规

注意：单层 L 形基线布线**不保证无短路**，必须用 DRC 校验；真正无冲突需 2 层迷宫算法或现成布线器。
"""
from __future__ import annotations

import json
from typing import Optional

from . import client


def get_net_pads(*, session_id: str, exe: Optional[str] = None) -> dict:
    """返回 {net: [{x,y,layer,num}]}（只取焊盘）。"""
    code = '''
const nets = await eda.pcb_Net.getAllNets();
const names = (nets || []).map(n => (typeof n === "string") ? n : (n.name || n.net));
const out = {};
for (const nm of names) {
  let ps = [];
  try { ps = await eda.pcb_Net.getAllPrimitivesByNet(nm); } catch (e) { ps = []; }
  out[nm] = (ps || [])
    .filter(p => p && p.center && (p.pcbItemPrimitiveType === "Pad" || p.type === 1))
    .map(p => ({ x: p.center.x, y: p.center.y, layer: p.layerId, num: p.num }));
}
return { nets: out };
'''
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("nets") or {}


def has_outline(*, session_id: str, exe: Optional[str] = None) -> bool:
    code = '''
try { const ids = await eda.pcb_PrimitivePolyline.getAllPrimitiveId('', 11, false); return { n: (ids||[]).length }; }
catch (e) { return { n: 0 }; }
'''
    return int((client.invoke_value(session_id, code, exe=exe) or {}).get("n") or 0) > 0


def create_outline(minx: float, miny: float, maxx: float, maxy: float, *, session_id: str, width: int = 10, exe: Optional[str] = None) -> dict:
    """用 Polyline 在板框层(11)画矩形板框。"""
    w = maxx - minx
    h = maxy - miny
    code = f'''
try {{
  const poly = eda.pcb_MathPolygon.createPolygon(['R', {minx}, {miny}, {w}, {h}, 0, 0]);
  const pl = await eda.pcb_PrimitivePolyline.create('', 11, poly, {width}, false);
  await eda.pcb_Document.save().catch(()=>null);
  return {{ ok: true, id: pl ? pl.getState_PrimitiveId() : null }};
}} catch (e) {{ return {{ ok: false, err: String(e) }}; }}
'''
    return client.invoke_value(session_id, code, exe=exe) or {}


def add_track(net: str, x1: float, y1: float, x2: float, y2: float, *, session_id: str, layer: int = 1, width: int = 10, exe: Optional[str] = None) -> dict:
    code = f'''
try {{
  const ln = await eda.pcb_PrimitiveLine.create({json.dumps(net)}, {layer}, {x1}, {y1}, {x2}, {y2}, {width}, false);
  return {{ ok: true, id: ln ? ln.getState_PrimitiveId() : null }};
}} catch (e) {{ return {{ ok: false, err: String(e) }}; }}
'''
    return client.invoke_value(session_id, code, exe=exe) or {}


def route_net_l(net: str, pads: list, *, session_id: str, layer: int = 1, width: int = 10, exe: Optional[str] = None) -> dict:
    """把同网络焊盘按最近邻顺序用 L 形折线连接（单层基线）。"""
    if not pads:
        return {"net": net, "pads": 0, "segments": 0, "ok": 0}
    remaining = list(pads)
    order = [remaining.pop(0)]
    while remaining:
        last = order[-1]
        nxt = min(remaining, key=lambda p: (p["x"] - last["x"]) ** 2 + (p["y"] - last["y"]) ** 2)
        remaining.remove(nxt)
        order.append(nxt)
    segs = []
    for a, b in zip(order, order[1:]):
        if a["y"] != b["y"]:
            segs.append(add_track(net, a["x"], a["y"], b["x"], a["y"], session_id=session_id, layer=layer, width=width, exe=exe))
            segs.append(add_track(net, b["x"], a["y"], b["x"], b["y"], session_id=session_id, layer=layer, width=width, exe=exe))
        else:
            segs.append(add_track(net, a["x"], a["y"], b["x"], b["y"], session_id=session_id, layer=layer, width=width, exe=exe))
    ok = sum(1 for s in segs if s.get("ok"))
    return {"net": net, "pads": len(order), "segments": len(segs), "ok": ok}


def check_drc(*, session_id: str, exe: Optional[str] = None) -> dict:
    """运行 DRC 并返回**平铺违规数**（用 getDrcResult().totalCount；check(...,true) 的顶层长度是类别数，不能当违规数）。"""
    code = '''
try {
  await eda.pcb_Drc.check(true, false, true);
  let r = null;
  try { r = await eda.pcb_Drc.getDrcResult(); } catch (e) {}
  if (r) {
    return { ok: true, passed: r.state === "passed", state: r.state, count: r.totalCount || 0, failedItems: r.failedItems || 0, sample: (r.violations || []).slice(0, 10) };
  }
  return { ok: false, err: "getDrcResult unavailable" };
} catch (e) { return { ok: false, err: String(e) }; }
'''
    return client.invoke_value(session_id, code, exe=exe) or {}


def net_lengths(names, *, session_id: str, exe: Optional[str] = None) -> dict:
    code = f'''
const names = {json.dumps(list(names))};
const out = {{}};
for (const nm of names) {{ try {{ out[nm] = await eda.pcb_Net.getNetLength(nm); }} catch (e) {{ out[nm] = null; }} }}
return {{ lengths: out }};
'''
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("lengths") or {}