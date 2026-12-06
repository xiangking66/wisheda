"""增量改版：读器件、改值/改属性、删除器件（基于实测通过的 Source API）。

约束锁定在调用方（agent.revision）里实现：改版前记录锁定项，改版后校验未变。
"""
from __future__ import annotations

import json
from typing import Optional

from . import client


def _ident(project_id: str, schematic_name: str, page_name: str) -> dict:
    return {"projectId": project_id, "schematicName": schematic_name, "pageName": page_name}


def get_component(
    designator: str, *, project_id: str, schematic_name: str, page_name: str, session_id: str, exe: Optional[str] = None
) -> Optional[dict]:
    """按位号取器件（含 primitiveId / properties）。"""
    code = f'''
const r = await eda.sch_SourcePrimitiveComponent.get(Object.assign({{}}, {json.dumps(_ident(project_id, schematic_name, page_name))}, {{ designator: {json.dumps(designator)} }}));
if (!r || !r.ok) return {{ ok: false, error: r ? r.error : null }};
return {{ ok: true, comp: r.value }};
'''
    res = client.invoke_value(session_id, code, exe=exe) or {}
    return res.get("comp") if res.get("ok") else None


def set_value(
    designator: str,
    value: str,
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    session_id: str,
    exe: Optional[str] = None,
) -> dict:
    """按位号修改器件 Value（返回 before/after 便于闭环复验）。"""
    comp = get_component(
        designator, project_id=project_id, schematic_name=schematic_name, page_name=page_name, session_id=session_id, exe=exe
    )
    if not comp:
        return {"ok": False, "error": "component not found", "designator": designator}
    pid = comp.get("primitiveId")
    code = f'''
const r = await eda.sch_SourcePrimitiveComponent.update(Object.assign({{}}, {json.dumps(_ident(project_id, schematic_name, page_name))}, {{ primitiveId: {json.dumps(pid)}, properties: {{ "Value": {json.dumps(value)} }} }}));
if (!r || !r.ok) return {{ ok: false, error: r ? r.error : null }};
return {{ ok: true }};
'''
    res = client.invoke_value(session_id, code, exe=exe) or {}
    after = get_component(
        designator, project_id=project_id, schematic_name=schematic_name, page_name=page_name, session_id=session_id, exe=exe
    ) or {}
    return {
        "ok": bool(res.get("ok")),
        "designator": designator,
        "primitiveId": pid,
        "before": (comp.get("properties") or {}).get("Value"),
        "after": (after.get("properties") or {}).get("Value"),
    }


def update_component(
    designator: str,
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    session_id: str,
    new_designator: Optional[str] = None,
    properties: Optional[dict] = None,
    x: Optional[float] = None,
    y: Optional[float] = None,
    rotation: Optional[int] = None,
    exe: Optional[str] = None,
) -> dict:
    """通用改器件（改名/属性/位置）。"""
    comp = get_component(
        designator, project_id=project_id, schematic_name=schematic_name, page_name=page_name, session_id=session_id, exe=exe
    )
    if not comp:
        return {"ok": False, "error": "component not found", "designator": designator}
    opts = dict(_ident(project_id, schematic_name, page_name))
    opts["primitiveId"] = comp.get("primitiveId")
    if new_designator is not None:
        opts["designator"] = new_designator
    if properties is not None:
        opts["properties"] = properties
    if x is not None:
        opts["x"] = x
    if y is not None:
        opts["y"] = y
    if rotation is not None:
        opts["rotation"] = rotation
    code = f'''
const r = await eda.sch_SourcePrimitiveComponent.update({json.dumps(opts, ensure_ascii=False)});
if (!r || !r.ok) return {{ ok: false, error: r ? r.error : null }};
return {{ ok: true }};
'''
    return client.invoke_value(session_id, code, exe=exe) or {}


def remove_component(
    designator: str, *, project_id: str, schematic_name: str, page_name: str, session_id: str, with_wires: bool = True, exe: Optional[str] = None
) -> dict:
    """按位号删除器件（可连带删除其连线）。"""
    comp = get_component(
        designator, project_id=project_id, schematic_name=schematic_name, page_name=page_name, session_id=session_id, exe=exe
    )
    if not comp:
        return {"ok": False, "error": "component not found", "designator": designator}
    opts = dict(_ident(project_id, schematic_name, page_name))
    opts["primitiveId"] = comp.get("primitiveId")
    opts["withWires"] = bool(with_wires)
    code = f'''
const r = await eda.sch_SourcePrimitiveComponent.remove({json.dumps(opts, ensure_ascii=False)});
if (!r || !r.ok) return {{ ok: false, error: r ? r.error : null }};
return {{ ok: true }};
'''
    return client.invoke_value(session_id, code, exe=exe) or {}
