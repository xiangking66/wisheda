"""规格 → 原理图（骨架）。

M2 阶段：根据 Spec 与 BOM，通过 eda.schematic 的 Source API 在 `.eprj3`
工程里放置器件、连线、网络标号，并等待持久化与文档一致性。
"""
from __future__ import annotations


def generate(spec, bom, page, *, exe: str | None = None) -> dict:
    """TODO(M2): 生成原理图并返回生成摘要。"""
    raise NotImplementedError("原理图生成将在 M2 实现")
