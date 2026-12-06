"""导出 BOM / 网表 / Gerber / STEP（骨架）。

对应 CLI 的导出命令（具体子命令以 `lceda-pro --search <keyword>` 与
`<command> --help` 为准）。M1 阶段实现。
"""
from __future__ import annotations


def export_bom(project: str, out_dir: str, *, exe: str | None = None) -> str:
    """导出 BOM，返回产物路径。TODO(M1)。"""
    raise NotImplementedError("导出将在 M1 实现")


def export_netlist(project: str, out_dir: str, *, exe: str | None = None) -> str:
    """导出网表，返回产物路径。TODO(M1)。"""
    raise NotImplementedError("导出将在 M1 实现")


def export_gerber(project: str, out_dir: str, *, exe: str | None = None) -> str:
    """导出 Gerber，返回产物路径。TODO(M1)。"""
    raise NotImplementedError("导出将在 M1 实现")


def export_step(project: str, out_dir: str, *, exe: str | None = None) -> str:
    """导出 STEP，返回产物路径。TODO(M1)。"""
    raise NotImplementedError("导出将在 M1 实现")
