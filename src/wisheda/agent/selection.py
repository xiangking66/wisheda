"""器件选型（骨架）。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class BomItem:
    """BOM 行。"""

    designator: str
    value: str
    footprint: str = ""
    quantity: int = 1
    note: str = ""
    unit_price: float | None = None
    device_key: str = ""  # 器件搜索关键词（lib_Device.search 用）


@dataclass
class Bom:
    items: list = field(default_factory=list)

    def total_price(self) -> float:
        return sum((i.unit_price or 0) * i.quantity for i in self.items)


def select(spec) -> Bom:
    """TODO(M2): 在约束下完成器件选型，返回 BOM。当前返回空 BOM 占位。"""
    return Bom(items=[])
