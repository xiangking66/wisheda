"""PCB 信息检视：抓取器件/焊盘/走线/过孔/网络，生成 HTML+SVG 可视化（便于人工查看）。

本机 `pcb_Document.getCurrentRenderedAreaImage` 不可用，这里改由图元数据自行绘制。
"""
from __future__ import annotations

import json
import os
from typing import Optional

from ..config import EXPORT_DIR
from . import client


def fetch(*, session_id: str, exe: Optional[str] = None) -> dict:
    """返回 {components:[...], nets:{net:[{t,...}]}}。"""
    code = '''
try {
  const comps = await eda.pcb_PrimitiveComponent.getAll();
  const cs = (comps || []).map(c => ({
    id: c.getState_PrimitiveId ? c.getState_PrimitiveId() : null,
    x: c.getState_X ? c.getState_X() : null,
    y: c.getState_Y ? c.getState_Y() : null,
    designator: c.getState_Designator ? c.getState_Designator() : null,
    name: c.getState_Name ? c.getState_Name() : null,
    rotation: c.getState_Rotation ? c.getState_Rotation() : 0
  }));
  const nets = await eda.pcb_Net.getAllNets();
  const names = (nets || []).map(n => (typeof n === "string") ? n : (n.name || n.net));
  const out = { components: cs, nets: {} };
  for (const nm of names) {
    let ps = [];
    try { ps = await eda.pcb_Net.getAllPrimitivesByNet(nm); } catch (e) { ps = []; }
    out.nets[nm] = (ps || []).map(p => ({
      t: p.pcbItemPrimitiveType, net: p.net, layer: p.layerId,
      cx: p.center ? p.center.x : null, cy: p.center ? p.center.y : null,
      shape: p.defaultPadShapeAspect || null, radius: p.radius,
      sx: p.startX, sy: p.startY, ex: p.endX, ey: p.endY, w: p.width, num: p.num, parent: p.parentId
    }));
  }
  return { ok: true, data: out };
} catch (e) { return { ok: false, err: String(e) }; }
'''
    return client.invoke_value(session_id, code, exe=exe).get("data") or {}


def _half(shape, fallback=25.0) -> float:
    try:
        if isinstance(shape, list) and len(shape) >= 3 and shape[0] in ("ELLIPSE", "OVAL", "RECT"):
            return max(float(shape[1]), float(shape[2])) / 2.0
        if isinstance(shape, list) and shape and shape[0] == "NGON" and len(shape) >= 2:
            return float(shape[1]) / 2.0
    except Exception:
        pass
    return fallback


def render_html(data: dict, *, margin: float = 1.0, out_path: Optional[str] = None) -> str:
    """把 fetch() 数据画成 HTML+SVG，返回文件路径。坐标 mil → SVG 像素（Y 翻转）。"""
    comps = data.get("components") or []
    nets = data.get("nets") or {}
    pads, tracks, vias = [], [], []
    for net, items in nets.items():
        for p in items:
            t = p.get("t")
            if t == "Pad":
                pads.append((net, p))
            elif t == "Track":
                tracks.append((net, p))
            elif t == "Via":
                vias.append((net, p))

    xs, ys = [], []
    for _n, p in pads:
        h = _half(p.get("shape"))
        xs += [p["cx"] - h, p["cx"] + h]
        ys += [p["cy"] - h, p["cy"] + h]
    for _n, t in tracks:
        xs += [t["sx"], t["ex"]]
        ys += [t["sy"], t["ey"]]
    for c in comps:
        if c.get("x") is not None:
            xs.append(c["x"])
            ys.append(c["y"])
    if not xs:
        xs, ys = [0, 1000], [0, 1000]
    minx, maxx = min(xs) - margin * 40, max(xs) + margin * 40
    miny, maxy = min(ys) - margin * 40, max(ys) + margin * 40
    w = max(maxx - minx, 1.0)
    h = max(maxy - miny, 1.0)
    scale = 900.0 / max(w, h)
    pad = 24

    def X(x):
        return pad + (x - minx) * scale

    def Y(y):
        return pad + (maxy - y) * scale  # PCB Y 向上 → SVG Y 向下

    parts = []
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(w*scale)+2*pad}" height="{int(h*scale)+2*pad}" style="background:#0f1115">')
    # 板框（按数据外框 + 余量）
    bx1, by1, bx2, by2 = X(minx + margin * 20), Y(maxy - margin * 20), X(maxx - margin * 20), Y(miny + margin * 20)
    parts.append(f'<rect x="{bx1:.1f}" y="{by1:.1f}" width="{bx2-bx1:.1f}" height="{by2-by1:.1f}" fill="none" stroke="#a855f7" stroke-width="2"/>')
    # 走线
    for net, t in tracks:
        color = "#ff5c5c" if t.get("layer") == 1 else "#4dabf7"
        wpx = max(1.0, (t.get("w") or 10) * scale)
        parts.append(f'<line x1="{X(t["sx"]):.1f}" y1="{Y(t["sy"]):.1f}" x2="{X(t["ex"]):.1f}" y2="{Y(t["ey"]):.1f}" stroke="{color}" stroke-width="{wpx:.1f}" stroke-linecap="round"/>')
    # 焊盘
    for net, p in pads:
        hh = _half(p.get("shape"))
        color = "#ffd43b"
        parts.append(f'<circle cx="{X(p["cx"]):.1f}" cy="{Y(p["cy"]):.1f}" r="{max(1.0, hh*scale):.1f}" fill="{color}" stroke="#111" stroke-width="0.5"/>')
    # 过孔
    for net, v in vias:
        r = max(1.0, (v.get("radius") or 12) * scale)
        parts.append(f'<circle cx="{X(v["cx"]):.1f}" cy="{Y(v["cy"]):.1f}" r="{r:.1f}" fill="#22c55e" stroke="#052e16" stroke-width="0.5"/>')
    # 器件位号
    for c in comps:
        if c.get("x") is None:
            continue
        parts.append(f'<text x="{X(c["x"]):.1f}" y="{Y(c["y"])-6:.1f}" fill="#e5e7eb" font-size="12" font-family="monospace">{c.get("designator") or ""}</text>')
    parts.append("</svg>")
    svg = "".join(parts)

    counts = {"pads": len(pads), "tracks": len(tracks), "vias": len(vias), "components": len(comps), "nets": list(nets)}
    info = json.dumps(counts, ensure_ascii=False, indent=2)
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>PCB 检视</title>
<style>body{{background:#0b0d12;color:#cbd5e1;font-family:system-ui;margin:16px}}
pre{{background:#151924;padding:12px;border-radius:8px}} .wrap{{display:flex;gap:24px;align-items:flex-start;flex-wrap:wrap}}</style></head>
<body><h2>PCB 检视（红=顶层走线 / 蓝=底层走线 / 黄=焊盘 / 绿=过孔 / 紫=板框）</h2>
<div class="wrap"><div>{svg}</div><pre>{info}</pre></div></body></html>"""
    out_path = out_path or os.path.join(EXPORT_DIR, "pcb_view.html")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(html)
    return out_path