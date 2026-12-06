"""可制造性检查 DFM（骨架）。

M3 阶段：检查基础 DFM 项（间距、孔径、线宽等），输出可读报告。
"""
from __future__ import annotations


def run_dfm(project: str, *, exe: str | None = None) -> dict:
    """TODO(M3): 运行 DFM 检查并返回结构化报告。"""
    raise NotImplementedError("DFM 将在 M3 实现")
