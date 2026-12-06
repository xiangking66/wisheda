"""规格/器件清单 → 原理图（M2 实现：放置 + 连线 + 网标）。

parts 条目支持：
- {"lcsc": "C25804", "designator": "R1", "nets": {"1": "VCC", "2": "RC"}}
- {"key": "NE555", "exact": true, "designator": "U1", "nets": {"VCC": "VCC", "GND": "GND", ...}}
- {"key": "LED", "footprint": "0603", "designator": "D1", "nets": {"A": "LED_A", "K": "GND"}}

nets 的键可为引脚名(pinName)或引脚号(pinNumber)；值为网络名，"NC" 表示跳过。
"""
from __future__ import annotations

from typing import Optional

from ..eda import schematic


def layout_positions(count: int, start_x: float = 100, start_y: float = 100, dx: float = 140, per_row: int = 4) -> list:
    """简单网格排布：返回 count 个 (x, y)。纯函数，便于测试。"""
    positions = []
    for i in range(count):
        x = start_x + (i % per_row) * dx
        y = start_y + (i // per_row) * dx
        positions.append((x, y))
    return positions


def _find_pin(pins: list, key: str):
    key = str(key)
    for p in pins:
        if str(p.get("pinName")) == key or str(p.get("pinNumber")) == key:
            return p
    return None


def generate(
    parts: list,
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    session_id: str,
    start_x: float = 100,
    start_y: float = 100,
    dx: float = 140,
    per_row: int = 4,
    wire: bool = True,
    exe: Optional[str] = None,
) -> dict:
    """放置并连线。返回 {placed, failed, wiring}。"""
    placed, failed, wiring = [], [], []
    positions = layout_positions(len(parts), start_x, start_y, dx, per_row)

    for part, (x, y) in zip(parts, positions):
        key = part.get("key") or part.get("lcsc") or "?"
        dev = schematic.resolve_part(part, session_id=session_id, exe=exe)
        if not dev:
            failed.append({"key": key, "error": "未选中器件"})
            continue
        res = schematic.add_component(
            project_id=project_id,
            schematic_name=schematic_name,
            page_name=page_name,
            library_uuid=dev["libraryUuid"],
            name=dev["name"],
            x=x,
            y=y,
            designator=part.get("designator"),
            session_id=session_id,
            exe=exe,
        )
        rec = {
            "key": key,
            "name": dev["name"],
            "designator": res.get("designator"),
            "primitiveId": res.get("primitiveId"),
            "ok": bool(res.get("ok")),
        }
        if not res.get("ok"):
            rec["error"] = res.get("error")
            failed.append(rec)
            continue
        placed.append(rec)

        nets = part.get("nets") or {}
        if not (wire and nets and res.get("primitiveId")):
            continue
        pins = schematic.get_pin_geometry(
            res["primitiveId"],
            project_id=project_id,
            schematic_name=schematic_name,
            page_name=page_name,
            session_id=session_id,
            exe=exe,
        )
        used = set()
        for pin_key, net in nets.items():
            if not net or net == "NC":
                continue
            p = _find_pin(pins, pin_key)
            if not p:
                wiring.append({"designator": rec["designator"], "pin": pin_key, "net": net, "ok": False, "error": "pin not found"})
                continue
            if p.get("pinId") in used:
                continue
            used.add(p.get("pinId"))
            w = schematic.wire_pin_to_net(
                p,
                net,
                project_id=project_id,
                schematic_name=schematic_name,
                page_name=page_name,
                session_id=session_id,
                exe=exe,
            )
            wiring.append(
                {
                    "designator": rec["designator"],
                    "pin": pin_key,
                    "net": net,
                    "ok": bool(w["wire"].get("ok") and w["label"].get("ok")),
                }
            )
    return {"placed": placed, "failed": failed, "wiring": wiring}
