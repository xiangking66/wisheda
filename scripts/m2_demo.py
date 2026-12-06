"""M2 演示：把案例器件清单放到当前工程默认图页，导出 BOM/网表并核对。

⚠️ 会向**当前打开的工程**添加器件（请用测试工程运行）。
前置：嘉立创EDA客户端已打开并登录，且已打开一个工程。

用法（仓库根目录）：
    PYTHONPATH=src python scripts/m2_demo.py cases/case01_555_breath/parts.json
"""
from __future__ import annotations

import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

from wisheda.agent import generator  # noqa: E402
from wisheda.eda import export, project, schematic, session  # noqa: E402


def _pick_session() -> str | None:
    alive = [s for s in session.list_sessions() if s.get("status") == "alive"]
    if not alive:
        return None
    for s in alive:
        if s.get("origin") == "user":
            return s.get("sessionId")
    return alive[0].get("sessionId")


def _decode_text(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("gbk", errors="replace")


def main(argv: list) -> int:
    parts_path = argv[1] if len(argv) > 1 else "cases/case01_555_breath/parts.json"
    sid = _pick_session()
    if not sid:
        print("未发现存活会话：请打开嘉立创EDA客户端并登录")
        return 2
    proj = project.get_current_project(session_id=sid)
    if not proj:
        print("当前没有打开的工程：请先打开一个测试工程")
        return 2
    page = project.extract_default_page(proj)
    if not page:
        print("未找到默认图页")
        return 2
    print("工程:", proj.get("friendlyName"), "| 图页:", page)

    parts = json.load(open(parts_path, encoding="utf-8")).get("parts", [])

    tab = schematic.open_document(page["page_uuid"], session_id=sid)
    schematic.wait_document_ready(page["page_uuid"], session_id=sid)

    result = generator.generate(
        parts,
        project_id=proj.get("uuid"),
        schematic_name=page["schematic_name"],
        page_name=page["page_name"],
        session_id=sid,
    )
    print("放置成功:", len(result["placed"]), "失败:", len(result["failed"]))
    for r in result["placed"]:
        print("  +", r["key"], "->", r["name"], "designator=", r["designator"])
    for r in result["failed"]:
        print("  x", r["key"], r.get("error"))

    schematic.wait_docs_consistent(session_id=sid)

    bom = export.get_bom(session_id=sid)
    p_bom = export.save(bom["data"], "M2_demo_BOM.csv")
    text = _decode_text(bom["data"])
    print("BOM:", bom["name"], bom["size"], "B ->", p_bom)
    hits = [r["name"] for r in result["placed"] if r["name"] and r["name"] in text]
    print("BOM 命中已放置器件:", hits)

    net = export.get_netlist(session_id=sid)
    p_net = export.save(net["data"], "M2_demo_netlist.txt")
    print("Netlist:", net["name"], net["size"], "B ->", p_net)

    if tab:
        schematic.close_document(tab, session_id=sid)
    return 0 if result["placed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
