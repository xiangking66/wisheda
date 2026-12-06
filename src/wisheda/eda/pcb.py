"""PCB 层：从原理图派生 PCB 并同步改动（基于实测通过的 API）。

流程（4.1.126 实测）：createPcb → createBoard(sch, pcb) → openDocument(pcb) → pcb_Document.importChanges(sch)。
之后用 eda.export.get_gerber / get_step 导出 Gerber / STEP。
"""
from __future__ import annotations

import json
from typing import Optional

from . import client, schematic


def create_pcb(*, session_id: str, exe: Optional[str] = None) -> Optional[str]:
    """新建 PCB 文档，返回 pcbUuid。"""
    code = '''
const u = await eda.dmt_Pcb.createPcb();
await eda.dmt_Project.waitForReady().catch(()=>false);
return { pcbUuid: u || null };
'''
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("pcbUuid")


def create_board(sch_uuid: str, pcb_uuid: str, *, session_id: str, exe: Optional[str] = None) -> Optional[str]:
    """把原理图与 PCB 关联成一个 Board，返回 Board 名。"""
    code = f'''
const n = await eda.dmt_Board.createBoard({json.dumps(sch_uuid)}, {json.dumps(pcb_uuid)});
await eda.dmt_Project.waitForReady().catch(()=>false);
return {{ board: n || null }};
'''
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("board")


def sync_schematic_to_pcb(
    sch_uuid: str, pcb_uuid: str, *, session_id: str, timeout_ms: int = 40000, exe: Optional[str] = None
) -> dict:
    """打开 PCB 文档并把原理图改动导入 PCB。返回 {tabId, ready, imported}。"""
    tab = schematic.open_document(pcb_uuid, session_id=session_id, exe=exe)
    ready = schematic.wait_document_ready(pcb_uuid, session_id=session_id, timeout_ms=timeout_ms, exe=exe)
    code = f'const ok = await eda.pcb_Document.importChanges({json.dumps(sch_uuid)}, false); return {{ imported: !!ok }};'
    imported = bool((client.invoke_value(session_id, code, exe=exe) or {}).get("imported"))
    return {"tabId": tab, "ready": ready, "imported": imported}
