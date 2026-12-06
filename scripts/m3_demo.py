"""M3 演示：对当前工程做一次增量改版（R1 改值）并闭环复验（ERC + DRC/DFM）。

不新建工程。前置：EDA 客户端已打开并登录、已打开一个工程（含器件）。

用法（仓库根目录）：
    PYTHONPATH=src python scripts/m3_demo.py
"""
from __future__ import annotations

import sys

sys.stdout.reconfigure(encoding="utf-8")

from wisheda.agent import revision as agent_revision  # noqa: E402
from wisheda.eda import project, revision, schematic, session  # noqa: E402
from wisheda.verify import dfm, erc  # noqa: E402


def _pick_session() -> str | None:
    alive = [s for s in session.list_sessions() if s.get("status") == "alive"]
    if not alive:
        return None
    for s in alive:
        if s.get("origin") == "user":
            return s.get("sessionId")
    return alive[0].get("sessionId")


def _find(proj: dict):
    sch_page = sch_name = pcb_uuid = None
    for b in proj.get("data", []):
        sch = b.get("schematic")
        if sch and sch.get("page") and not sch_page:
            sch_page = sch["page"][0]["uuid"]
            sch_name = sch.get("name")
        p = b.get("pcb")
        if isinstance(p, dict) and p.get("uuid") and not pcb_uuid:
            pcb_uuid = p["uuid"]
    return sch_page, sch_name, pcb_uuid


def main() -> int:
    sid = _pick_session()
    if not sid:
        print("未发现存活会话")
        return 2
    proj = project.get_current_project(session_id=sid)
    if not proj:
        print("当前没有打开的工程")
        return 2
    page = project.extract_default_page(proj)
    if not page:
        print("未找到图页")
        return 2
    pid = proj.get("uuid")
    sch_page, sch_name, pcb_uuid = _find(proj)
    print("工程:", proj.get("friendlyName"), "| 图页:", page["page_name"], "| pcb:", pcb_uuid)

    tab = schematic.open_document(page["page_uuid"], session_id=sid)
    schematic.wait_document_ready(page["page_uuid"], session_id=sid)

    base = erc.run_erc(session_id=sid)
    print("改版前 ERC:", {k: base.get(k) for k in ("ok", "passed", "count")})
    for v in (base.get("violations") or [])[:5]:
        print("   ERC:", v.get("type"), v.get("rule"))

    before = revision.get_component("R1", project_id=pid, schematic_name=page["schematic_name"], page_name=page["page_name"], session_id=sid)
    print("改版前 R1:", (before or {}).get("properties", {}).get("Value"), "| 位号:", (before or {}).get("designator"))

    result = agent_revision.apply(
        [{"op": "set_value", "designator": "R1", "value": "33k"}],
        project_id=pid,
        schematic_name=page["schematic_name"],
        page_name=page["page_name"],
        session_id=sid,
        locked=["U1", "R1"],
    )
    print("改版 applied:", len(result["applied"]), "failed:", len(result["failed"]), "| 约束锁定:", result["locked"])
    schematic.wait_docs_consistent(session_id=sid)

    after = revision.get_component("R1", project_id=pid, schematic_name=page["schematic_name"], page_name=page["page_name"], session_id=sid)
    print("改版后 R1 Value:", (after or {}).get("properties", {}).get("Value"))

    post = erc.run_erc(session_id=sid)
    print("改版后 ERC:", {k: post.get(k) for k in ("ok", "passed", "count")})

    if pcb_uuid:
        schematic.open_document(pcb_uuid, session_id=sid)
        schematic.wait_document_ready(pcb_uuid, session_id=sid)
        d = dfm.run_dfm(session_id=sid)
        print("DFM/DRC:", {k: d.get(k) for k in ("ok", "kind", "passed", "count", "failedItems")})
        schematic.close_document(pcb_uuid if False else (pcb_uuid + "@" + pid), session_id=sid)

    if tab:
        schematic.close_document(tab, session_id=sid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
