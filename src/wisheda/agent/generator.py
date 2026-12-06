"""规格/器件清单 → 原理图（M2 实现）。

把一组器件依次放到目标图页的网格位置，返回放置结果。放置通过
`eda.schematic.place_by_key`（lib_Device.search + sch_SourcePrimitiveComponent.add）。
"""
from __future__ import annotations

from typing import Optional

from ..eda import schematic


def layout_positions(count: int, start_x: float = 100, start_y: float = 100, dx: float = 80, per_row: int = 6) -> list:
    """简单的网格排布：返回 count 个 (x, y)。纯函数，便于测试。"""
    positions = []
    for i in range(count):
        x = start_x + (i % per_row) * dx
        y = start_y + (i // per_row) * dx
        positions.append((x, y))
    return positions


def generate(
    parts: list,
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    session_id: str,
    start_x: float = 100,
    start_y: float = 100,
    dx: float = 80,
    per_row: int = 6,
    exe: Optional[str] = None,
) -> dict:
    """把 parts 依次放到图页。每个 part: {key, designator?}（key 为器件搜索关键词）。

    返回 {placed: [...], failed: [...]}。
    """
    placed, failed = [], []
    positions = layout_positions(len(parts), start_x, start_y, dx, per_row)
    for part, (x, y) in zip(parts, positions):
        key = part.get("key") or part.get("value") or part.get("name")
        designator = part.get("designator")
        res = schematic.place_by_key(
            project_id=project_id,
            schematic_name=schematic_name,
            page_name=page_name,
            key=key,
            x=x,
            y=y,
            designator=designator,
            session_id=session_id,
            exe=exe,
        )
        rec = {
            "key": key,
            "name": res.get("name"),
            "designator": res.get("designator"),
            "primitiveId": res.get("primitiveId"),
            "ok": bool(res.get("ok")),
        }
        if res.get("ok"):
            placed.append(rec)
        else:
            rec["error"] = res.get("error")
            failed.append(rec)
    return {"placed": placed, "failed": failed}
