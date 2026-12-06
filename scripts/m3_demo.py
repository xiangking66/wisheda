"""M3 演示：增量改版（改值）+ 位号级/网络级约束锁定 + ERC + DRC 闭环复验。

不新建工程。前置：EDA 客户端已打开并登录。

用法（仓库根目录）：
    PYTHONPATH=src python scripts/m3_demo.py
"""
from __future__ import annotations

import sys

sys.stdout.reconfigure(encoding="utf-8")

from wisheda.agent import revision as agent_revision  # noqa: E402
from wisheda.eda import project, revision, schematic, session  # noqa: E402
from wisheda.verify import dfm, erc  # noqa: E402

LOCKED_NETS = ["VCC", "GND", "RC", "LED_A"]


def _pick_session() -> str | None:
    alive = [s for s in session.list_sessions() if s.get("status") == "alive"]
    if not alive:
        return None
    for s in alive:
        if s.get("origin") == "user":
            return s.get("sessionId")
    return alive[0].get("sessionId")


def _find(proj: dict):
    pcb_uuid = None
    for b in proj.get("data", []):
        p = b.get("pcb")
        if isinstance(p, dict) and p.get("uuid") and not pcb_uuid:
            pcb_uuid = p["uuid"]
    return pcb_uuid


def _props(designator, pid, page, sid):
    c = revision.get_component(
        designator, project_id=pid, schematic_name=page["schematic_name"], page_name=page["page_name"], session_id=sid
    )
    p = (c or {}).get("properties") or {}
    return {k: p.get(k) for k in ("Value", "LCSC Part Name", "Supplier Part")}


def main() -> int:
    sid = _pick_session()
    if not sid:
        print("未发现存活会话")
        return 2
    proj = project.ensure_project(session_id=sid, name_hint="case01")
    if not proj:
        print("没有可打开的工程")
        return 2
    page = project.extract_default_page(proj)
    if not page:
        print("未找到图页")
        return 2
    pid = proj.get("uuid")
    pcb_uuid = _find(proj)
    print("工程:", proj.get("friendlyName"), "| 图页:", page["page_name"], "| pcb:", pcb_uuid)

    tab = schematic.open_document(page["page_uuid"], session_id=sid)
    schematic.wait_document_ready(page["page_uuid"], session_id=sid)
    schematic.wait_docs_consistent(session_id=sid)

    base = erc.run_erc(session_id=sid)
    print("改版前 ERC:", {k: base.get(k) for k in ("ok", "passed", "count")})
    print("改版前 R1:", _props("R1", pid, page, sid))

    result = agent_revision.apply(
        [{"op": "set_value", "designator": "R1", "value": "47k"}],
        project_id=pid,
        schematic_name=page["schematic_name"],
        page_name=page["page_name"],
        session_id=sid,
        locked=["U1", "R1"],
        locked_nets=LOCKED_NETS,
    )
    print("改版 applied:", len(result["applied"]), "failed:", len(result["failed"]))
    print("位号锁定:", result["locked"])
    nl = result["netlock"] or {}
    print("网络锁定(ok):", nl.get("ok"), "| 差异:", nl.get("diff"))

    print("改版后 R1:", _props("R1", pid, page, sid))

    post = erc.run_erc(session_id=sid)
    print("改版后 ERC:", {k: post.get(k) for k in ("ok", "passed", "count")})

    if pcb_uuid:
        ptab = schematic.open_document(pcb_uuid, session_id=sid)
        schematic.wait_document_ready(pcb_uuid, session_id=sid)
        d = dfm.run_dfm(session_id=sid)
        print("DFM/DRC:", {k: d.get(k) for k in ("ok", "kind", "passed", "count", "failedItems")})
        if ptab:
            schematic.close_document(ptab, session_id=sid)

    if tab:
        schematic.close_document(tab, session_id=sid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
