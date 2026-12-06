"""M1 冒烟：对当前已登录会话读取当前工程并导出 BOM/网表（**不建工程、不删除**）。

前置：
- 嘉立创EDA专业版客户端已打开且已登录账号
- 客户端里已打开一个工程

用法（仓库根目录）：
    PYTHONPATH=src python scripts/m1_smoke.py
"""
from __future__ import annotations

import sys

sys.stdout.reconfigure(encoding="utf-8")

from wisheda.eda import export, project, schematic, session  # noqa: E402


def _pick_session() -> str | None:
    alive = [s for s in session.list_sessions() if s.get("status") == "alive"]
    if not alive:
        return None
    for s in alive:
        if s.get("origin") == "user":
            return s.get("sessionId")
    return alive[0].get("sessionId")


def main() -> int:
    sid = _pick_session()
    if not sid:
        print("未发现存活会话：请打开嘉立创EDA客户端并登录")
        return 2
    print("使用会话:", sid)

    proj = project.get_current_project(session_id=sid)
    if not proj:
        print("当前没有打开的工程：请在客户端打开一个工程后重试")
        return 2
    print("当前工程:", proj.get("friendlyName"), "(", proj.get("uuid"), ")")

    page = project.extract_default_page(proj)
    print("默认图页:", page)
    if not page:
        print("未找到可用的原理图图页")
        return 2

    tab = schematic.open_document(page["page_uuid"], session_id=sid)
    ready = schematic.wait_document_ready(page["page_uuid"], session_id=sid)
    print("打开图页 tabId:", tab, "ready:", ready)

    bom = export.get_bom(session_id=sid)
    p_bom = export.save(bom["data"], "M1_smoke_BOM.csv")
    print("BOM:", bom["name"], bom["size"], "B ->", p_bom)

    net = export.get_netlist(session_id=sid)
    p_net = export.save(net["data"], "M1_smoke_netlist.txt")
    print("Netlist:", net["name"], net["size"], "B ->", p_net)

    if tab:
        schematic.close_document(tab, session_id=sid)
        print("已关闭图页")
    return 0


if __name__ == "__main__":
    sys.exit(main())
