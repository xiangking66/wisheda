"""程序化 GND 铺铜（全自动，无需 GUI）。

关键：`PCB_PrimitivePour.create(...)` 只建铺铜边框，必须再调用
`pour.rebuildCopperRegion()` 才会真正重建填充铜（见 open-auto-router 的 pour.ts）。
矩形多边形用 SVG 坐标（Y 向下），'R' 起点取 maxy。
"""
from __future__ import annotations

import json
from typing import Optional

from . import client


def create_gnd_pour(
    *,
    minx: float,
    miny: float,
    maxx: float,
    maxy: float,
    session_id: str,
    layer: int = 2,
    net: str = "GND",
    fill_method: str = "EPCB_PrimitivePourFillMethod.SOLID",
    pour_name: str = "WishEDA_GND",
    line_width: float = 10,
    clear_existing: bool = True,
    exe: Optional[str] = None,
) -> dict:
    w = maxx - minx
    h = maxy - miny
    code = f'''
try {{
  if ({str(clear_existing).lower()}) {{
    const all = await eda.pcb_PrimitivePour.getAll();
    const ids = (all || []).map(p => p.getState_PrimitiveId());
    if (ids.length) await eda.pcb_PrimitivePour.delete(ids);
  }}
  const poly = eda.pcb_MathPolygon.createPolygon(['R', {minx}, {maxy}, {w}, {h}, 0, 0]);
  if (!poly) return {{ ok:false, err:"polygon undefined" }};
  const pf = await eda.pcb_PrimitivePour.create({json.dumps(net)}, {layer}, poly, {fill_method}, false, {json.dumps(pour_name)}, 0, {line_width}, false);
  if (!pf) return {{ ok:false, err:"pour rejected" }};
  let rebuilt = false, rebuildErr = null;
  try {{
    const rb = pf.rebuildCopperRegion();
    if (rb && typeof rb.then === "function") await rb;
    rebuilt = true;
  }} catch (e) {{ rebuildErr = String(e); }}
  await eda.pcb_Document.save().catch(()=>null);
  return {{ ok:true, id: pf.getState_PrimitiveId ? pf.getState_PrimitiveId() : null, rebuilt: rebuilt, rebuildErr: rebuildErr }};
}} catch (e) {{ return {{ ok:false, err:String(e) }}; }}
'''
    return client.invoke_value(session_id, code, exe=exe) or {}


def poured_count(*, session_id: str, exe: Optional[str] = None) -> int:
    code = "try { const pd = await eda.pcb_PrimitivePoured.getAll(); return { n: (pd||[]).length }; } catch(e) { return { n:-1, err:String(e) }; }"
    return int((client.invoke_value(session_id, code, exe=exe) or {}).get("n") or 0)