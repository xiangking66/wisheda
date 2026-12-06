"""Gerber/STEP 导出演示：对当前工程已有 PCB（没有则新建）同步原理图并导出。

不新建工程；复用当前打开的工程。前置：EDA 客户端已打开并登录、已打开一个工程。

用法（仓库根目录）：
    PYTHONPATH=src python scripts/gerber_demo.py
"""
from __future__ import annotations

import sys

sys.stdout.reconfigure(encoding="utf-8")

from wisheda.eda import export, pcb as eda_pcb, project, schematic, session  # noqa: E402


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
        print("未发现存活会话")
        return 2
    proj = project.get_current_project(session_id=sid)
    if not proj:
        print("当前没有打开的工程")
        return 2

    sch_uuid, pcb_uuid = None, None
    for b in proj.get("data", []):
        if b.get("schematic"):
            sch_uuid = b["schematic"].get("uuid")
            pcb_uuid = (b.get("pcb") or {}).get("uuid") if isinstance(b.get("pcb"), dict) else None
            if sch_uuid:
                break
    print("工程:", proj.get("friendlyName"), "| sch:", sch_uuid, "| pcb:", pcb_uuid)
    if not sch_uuid:
        print("未找到原理图")
        return 2

    if not pcb_uuid:
        pcb_uuid = eda_pcb.create_pcb(session_id=sid)
        eda_pcb.create_board(sch_uuid, pcb_uuid, session_id=sid)
        print("已新建 PCB:", pcb_uuid)

    sync = eda_pcb.sync_schematic_to_pcb(sch_uuid, pcb_uuid, session_id=sid)
    print("PCB 同步:", sync)

    g = export.get_gerber(session_id=sid)
    print("Gerber:", g["name"], g["size"], "B ->", export.save(g["data"], "demo_Gerber.zip"))

    s = export.get_step(session_id=sid)
    print("STEP:", s["name"], s["size"], "B ->", export.save(s["data"], "demo_3D.step"))

    if sync.get("tabId"):
        schematic.close_document(sync["tabId"], session_id=sid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
