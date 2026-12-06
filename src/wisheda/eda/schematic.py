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


# ---------------- 精确选型 ----------------

def get_device_by_lcsc(lcsc_id: str, *, session_id: str, exe: Optional[str] = None) -> dict:
    """按立创编号精确取器件，返回 {ok, uuid, libraryUuid, name}。"""
    code = f'''
const d = await eda.lib_Device.getByLcscIds({json.dumps(lcsc_id)});
if (!d) return {{ ok: false, err: "not found" }};
return {{ ok: true, uuid: d.uuid, libraryUuid: d.libraryUuid, name: d.name }};
'''
    return client.invoke_value(session_id, code, exe=exe) or {}


def select_device(
    key: str,
    *,
    session_id: str,
    footprint_hint: Optional[str] = None,
    exact: bool = False,
    limit: int = 10,
    exe: Optional[str] = None,
) -> Optional[dict]:
    """按关键词选器件：优先精确名匹配，其次封装包含匹配，否则取第一条。"""
    items = search_device(key, session_id=session_id, limit=limit, exe=exe)
    if not items:
        return None
    if exact:
        for it in items:
            if (it.get("name") or "").lower() == key.lower():
                return it
    if footprint_hint:
        hint = footprint_hint.lower()
        for it in items:
            if hint in (it.get("footprintName") or "").lower():
                return it
    return items[0]


def resolve_part(part: dict, *, session_id: str, exe: Optional[str] = None) -> Optional[dict]:
    """把 parts.json 条目解析成器件 {libraryUuid, name, key}。

    支持：{"lcsc"} 按立创编号；{"key","exact"} 精确名；{"key","footprint"} 关键词+封装。
    """
    if part.get("lcsc"):
        d = get_device_by_lcsc(part["lcsc"], session_id=session_id, exe=exe)
        if not d.get("ok"):
            return None
        return {"libraryUuid": d["libraryUuid"], "name": d["name"], "key": part.get("lcsc")}
    return select_device(
        part.get("key", ""),
        session_id=session_id,
        footprint_hint=part.get("footprint"),
        exact=bool(part.get("exact")),
        exe=exe,
    )


# ---------------- 连线 / 网络标号 ----------------

def pin_offset(side: Optional[str], offset: float = 25) -> tuple:
    """按引脚所在边给出引线外伸方向（纯函数）。y 轴向下。"""
    return {
        "right": (offset, 0),
        "left": (-offset, 0),
        "top": (0, -offset),
        "bottom": (0, offset),
    }.get(side or "", (offset, 0))


def get_pin_geometry(
    primitive_id: str,
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    session_id: str,
    exe: Optional[str] = None,
) -> list:
    """获取器件各引脚几何（含绝对连接点 x/y、pinNumber、pinName、side）。"""
    code = f'''
const r = await eda.sch_SourcePin.getGeometry({{ projectId:{json.dumps(project_id)}, schematicName:{json.dumps(schematic_name)}, pageName:{json.dumps(page_name)}, primitiveId:{json.dumps(primitive_id)} }});
if (!r || !r.ok) return {{ ok: false, error: r ? r.error : "no result" }};
return {{ ok: true, pins: r.value || [] }};
'''
    res = client.invoke_value(session_id, code, exe=exe) or {}
    return res.get("pins") or []


def add_wire(
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    line: list,
    net: str,
    session_id: str,
    exe: Optional[str] = None,
) -> dict:
    opts = {"projectId": project_id, "schematicName": schematic_name, "pageName": page_name, "line": line, "net": net}
    code = f'''
const r = await eda.sch_SourcePrimitiveWire.add({json.dumps(opts, ensure_ascii=False)});
if (!r || !r.ok) return {{ ok: false, error: r ? r.error : "no result" }};
return {{ ok: true, primitiveId: r.value ? r.value.primitiveId : null }};
'''
    return client.invoke_value(session_id, code, exe=exe) or {}


def add_net_label(
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    net: str,
    x: float,
    y: float,
    rotation: int = 0,
    mirror: bool = False,
    session_id: str,
    exe: Optional[str] = None,
) -> dict:
    opts = {
        "projectId": project_id, "schematicName": schematic_name, "pageName": page_name,
        "net": net, "x": x, "y": y, "rotation": rotation, "mirror": mirror,
    }
    code = f'''
const r = await eda.sch_SourcePrimitiveAttribute.addNetLabel({json.dumps(opts, ensure_ascii=False)});
if (!r || !r.ok) return {{ ok: false, error: r ? r.error : "no result" }};
return {{ ok: true, primitiveId: r.value ? r.value.primitiveId : null }};
'''
    return client.invoke_value(session_id, code, exe=exe) or {}


def wire_pin_to_net(
    pin: dict,
    net: str,
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    session_id: str,
    offset: float = 25,
    exe: Optional[str] = None,
) -> dict:
    """从引脚连接点拉一小段导线并打同名网络标号（同名网标即相连）。"""
    x, y = pin.get("x"), pin.get("y")
    dx, dy = pin_offset(pin.get("side"), offset)
    lx, ly = x + dx, y + dy
    w = add_wire(
        project_id=project_id, schematic_name=schematic_name, page_name=page_name,
        line=[[x, y], [lx, ly]], net=net, session_id=session_id, exe=exe,
    )
    lb = add_net_label(
        project_id=project_id, schematic_name=schematic_name, page_name=page_name,
        net=net, x=lx, y=ly, session_id=session_id, exe=exe,
    )
    return {"wire": w, "label": lb, "net": net, "pin": {"number": pin.get("pinNumber"), "name": pin.get("pinName")}}
