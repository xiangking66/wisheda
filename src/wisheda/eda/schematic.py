"""原理图与文档操作（基于实测通过的 API）。

实测要点（4.1.126）：
- `getAllSchematicsInfo()` 返回工程内全部原理图（含 `page` 数组）。
- 画布类操作（导出网表/BOM 等）前需 `openDocument(pageUuid)` + `waitForDocumentReady`。
- `createSchematic()` 在 4.1.126 实测报内部错误（reading 'Symbol'），暂标记实验性；
  新建的在线工程本身自带 `Schematic1 / P1`，M1 直接复用默认图页即可。
"""
from __future__ import annotations

import json
from typing import Optional

from . import client


def get_all_schematics(*, session_id: str, exe: Optional[str] = None) -> list:
    code = "const all = await eda.dmt_Schematic.getAllSchematicsInfo(); return { all: all || [] };"
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("all") or []


def open_document(document_uuid: str, *, session_id: str, exe: Optional[str] = None) -> Optional[str]:
    """打开文档（图页 uuid），返回 tabId。"""
    code = f'''
const t = await eda.dmt_EditorControl.openDocument({json.dumps(document_uuid)});
return {{ tabId: t || null }};
'''
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("tabId")


def wait_document_ready(
    document_uuid_or_tab: str, *, session_id: str, timeout_ms: int = 30000, exe: Optional[str] = None
) -> bool:
    code = f'''
const ok = await eda.dmt_EditorControl.waitForDocumentReady({json.dumps(document_uuid_or_tab)}, {int(timeout_ms)});
return {{ ok: !!ok }};
'''
    return bool((client.invoke_value(session_id, code, exe=exe) or {}).get("ok"))


def close_document(tab_id: str, *, session_id: str, exe: Optional[str] = None) -> bool:
    code = f'''
const ok = eda.dmt_EditorControl.closeDocument({json.dumps(tab_id)});
return {{ ok: !!ok }};
'''
    return bool((client.invoke_value(session_id, code, exe=exe) or {}).get("ok"))


def create_page(schematic_uuid: str, *, session_id: str, exe: Optional[str] = None) -> Optional[str]:
    """在指定原理图下新建图页（实验性，待进一步验证）。"""
    code = f'''
const p = await eda.dmt_Schematic.createSchematicPage({json.dumps(schematic_uuid)});
await eda.dmt_Project.waitForReady().catch(()=>false);
return {{ pageUuid: p || null }};
'''
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("pageUuid")


def create_schematic(*, session_id: str, exe: Optional[str] = None) -> Optional[str]:
    """新建原理图（实验性：4.1.126 实测报 internal error，暂不建议依赖）。"""
    code = '''
const s = await eda.dmt_Schematic.createSchematic();
await eda.dmt_Project.waitForReady().catch(()=>false);
return { schUuid: s || null };
'''
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("schUuid")
