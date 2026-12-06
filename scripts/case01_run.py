"""case01 端到端：新建工程 → 精确选型放置 → 连线/网标 → 导出 BOM/网表 → 校验网络。

⚠️ 会在账号里新建一个测试工程（ONLINE 模式）。
前置：嘉立创EDA客户端已打开并登录。

用法（仓库根目录）：
    PYTHONPATH=src python scripts/case01_run.py [parts.json]
"""
from __future__ import annotations

import json
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

from wisheda.agent import generator  # noqa: E402
from wisheda.eda import export, pcb as eda_pcb, project, schematic, session  # noqa: E402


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

    name = "WishEDA_case01 " + time.strftime("%m%d-%H%M%S")
    created = project.create_project(name, "case01 555 呼吸灯板（M2 端到端）", session_id=sid)
    if not created.get("ok"):
        print("建工程失败:", created)
        return 1
    uuid = created["uuid"]
    project.open_project(uuid, session_id=sid)
    print("已建工程:", name, uuid)

    proj = project.get_current_project(session_id=sid)
    page = project.extract_default_page(proj)
    print("图页:", page)

    parts = json.load(open(parts_path, encoding="utf-8")).get("parts", [])

    tab = schematic.open_document(page["page_uuid"], session_id=sid)
    schematic.wait_document_ready(page["page_uuid"], session_id=sid)

    result = generator.generate(
        parts,
        project_id=uuid,
        schematic_name=page["schematic_name"],
        page_name=page["page_name"],
        session_id=sid,
    )
    print("放置成功:", len(result["placed"]), "失败:", len(result["failed"]))
    for r in result["placed"]:
        print("  +", r["key"], "->", r["name"], "designator=", r["designator"])
    for r in result["failed"]:
        print("  x", r["key"], r.get("error"))
    ok_wiring = [w for w in result["wiring"] if w.get("ok")]
    print("连线成功:", len(ok_wiring), "/", len(result["wiring"]))
    for w in result["wiring"]:
        if not w.get("ok"):
            print("   ! 连线失败", w)

    schematic.wait_docs_consistent(session_id=sid)

    bom = export.get_bom(session_id=sid)
    p_bom = export.save(bom["data"], "case01_BOM.csv")
    print("BOM:", bom["name"], bom["size"], "B ->", p_bom)

    net = export.get_netlist(session_id=sid)
    p_net = export.save(net["data"], "case01_netlist.txt")
    txt = _decode_text(net["data"])
    print("Netlist:", net["name"], net["size"], "B ->", p_net)
    for n in ("VCC", "GND", "RC", "LED_A"):
        print("  网络", n, "在网表中:", n in txt)

    # PCB + Gerber/STEP：复用工程自带 PCB（createProject 模板已含 Board1 + Schematic + PCB），避免生成多余 Board
    proj2 = project.get_current_project(session_id=sid) or proj
    pcb_uuid = None
    for b in proj2.get("data", []):
        pb = b.get("pcb")
        if isinstance(pb, dict) and pb.get("uuid"):
            pcb_uuid = pb["uuid"]
            break
    if not pcb_uuid:
        pcb_uuid = eda_pcb.create_pcb(session_id=sid)
        eda_pcb.create_board(page["schematic_uuid"], pcb_uuid, session_id=sid)
    print("使用 PCB:", pcb_uuid)
    sync = eda_pcb.sync_schematic_to_pcb(page["schematic_uuid"], pcb_uuid, session_id=sid)
    print("PCB 同步:", sync)
    gerber = export.get_gerber(session_id=sid)
    print("Gerber:", gerber["name"], gerber["size"], "B ->", export.save(gerber["data"], "case01_Gerber.zip"))
    step = export.get_step(session_id=sid)
    print("STEP:", step["name"], step["size"], "B ->", export.save(step["data"], "case01_3D.step"))
    if sync.get("tabId"):
        schematic.close_document(sync["tabId"], session_id=sid)

    if tab:
        schematic.close_document(tab, session_id=sid)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
