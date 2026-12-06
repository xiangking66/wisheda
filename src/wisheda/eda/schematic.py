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


def search_device(key: str, *, session_id: str, limit: int = 5, exe: Optional[str] = None) -> list:
    """在系统器件库按关键词搜索器件，返回 [{name, libraryUuid, footprintName, uuid}]。"""
    code = f'''
const items = await eda.lib_Device.search({json.dumps(key)}, undefined, undefined, undefined, {int(limit)}, 1);
return {{ items: (items || []).map(x => ({{ name: x.name, libraryUuid: x.libraryUuid, footprintName: x.footprintName, uuid: x.uuid }})) }};
'''
    res = client.invoke_value(session_id, code, exe=exe) or {}
    return res.get("items") or []


def add_component(
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    library_uuid: str,
    name: str,
    x: float,
    y: float,
    designator: Optional[str] = None,
    rotation: int = 0,
    mirror: bool = False,
    session_id: str,
    exe: Optional[str] = None,
) -> dict:
    """向图页放置一个器件（Source API）。返回 {ok, primitiveId, designator}。"""
    opts = {
        "projectId": project_id,
        "schematicName": schematic_name,
        "pageName": page_name,
        "libraryUuid": library_uuid,
        "name": name,
        "x": x,
        "y": y,
        "rotation": rotation,
        "mirror": mirror,
    }
    if designator:
        opts["designator"] = designator
    code = f'''
const res = await eda.sch_SourcePrimitiveComponent.add({json.dumps(opts, ensure_ascii=False)});
if (!res || !res.ok) return {{ ok: false, error: res ? res.error : "no result" }};
return {{ ok: true, primitiveId: res.value ? res.value.primitiveId : null, designator: res.value ? res.value.designator : null }};
'''
    return client.invoke_value(session_id, code, exe=exe) or {}


def place_by_key(
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    key: str,
    x: float,
    y: float,
    designator: Optional[str] = None,
    session_id: str,
    exe: Optional[str] = None,
) -> dict:
    """按关键词搜索器件并放置第一条结果。返回 {ok, name, primitiveId, designator, key}。"""
    items = search_device(key, session_id=session_id, limit=1, exe=exe)
    if not items:
        return {"ok": False, "error": f"未搜到器件: {key}", "key": key}
    it = items[0]
    res = add_component(
        project_id=project_id,
        schematic_name=schematic_name,
        page_name=page_name,
        library_uuid=it["libraryUuid"],
        name=it["name"],
        x=x,
        y=y,
        designator=designator,
        session_id=session_id,
        exe=exe,
    )
    res["name"] = it["name"]
    res["key"] = key
    return res


def wait_docs_consistent(*, session_id: str, timeout_ms: int = 60000, exe: Optional[str] = None) -> bool:
    """等待原理图画布/读模型一致（写后读网表/BOM 前调用）。"""
    code = f'''
const r = await eda.sch_Document.waitForAllDocsConsistent({{ timeoutMs: {int(timeout_ms)} }}).catch(()=>false);
return {{ ok: !!r }};
'''
    return bool((client.invoke_value(session_id, code, exe=exe) or {}).get("ok"))
