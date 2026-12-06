"""增量改版 + 约束锁定（骨架）。

M3 阶段：用户追加/变更需求后，在原工程上做差异化编辑；
`locked` 中的约束（网络/器件/关键连接）在改版后必须保持不变。
"""
from __future__ import annotations


def apply_revision(spec, change_request, *, locked=None, exe: str | None = None) -> dict:
    """TODO(M3): 应用增量改版并返回差异摘要（含被锁定的约束）。"""
    raise NotImplementedError("增量改版将在 M3 实现")
