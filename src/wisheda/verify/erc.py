"""电气规则检查 ERC（骨架）。

M3 阶段：调用编辑器 ERC，整理为可读报告（违规项、位置、严重级别）。
"""
from __future__ import annotations


def run_erc(project: str, *, exe: str | None = None) -> dict:
    """TODO(M3): 运行 ERC 并返回结构化报告。"""
    raise NotImplementedError("ERC 将在 M3 实现")
