"""工程级操作（基于实测通过的 DMT_Project API）。

要点（4.1.126 实测）：
- `createProject` 走云端，需要**已登录账号的会话**（headless 会话无账号，会报 reading 'username'）。
- `createProject` 返回工程 UUID；随后 `openProject` 打开，`waitForReady` 等工程树刷新。
- 新建工程打开后自带 `Board1 → Schematic1 → 页 P1`（在线模板），可据此直接取默认图页。
"""
from __future__ import annotations

import json
from typing import Optional

from . import client


def create_project(
    friendly_name: str,
    description: str = "",
    *,
    session_id: str,
    exe: Optional[str] = None,
) -> dict:
    """新建工程（云端，需账号会话）。返回 {ok, uuid, friendlyName}。"""
    code = f'''
const uuid = await eda.dmt_Project.createProject({json.dumps(friendly_name)}, undefined, undefined, undefined, {json.dumps(description)});
if (!uuid) return {{ ok: false, err: "createProject returned undefined" }};
await eda.dmt_Project.waitForReady().catch(()=>false);
const info = await eda.dmt_Project.getProjectInfo(uuid).catch(()=>null);
return {{ ok: true, uuid: uuid, friendlyName: info ? info.friendlyName : null }};
'''
    return client.invoke_value(session_id, code, exe=exe)


def open_project(project_uuid: str, *, session_id: str, exe: Optional[str] = None) -> bool:
    """打开工程并等待工程树就绪。"""
    code = f'''
const opened = await eda.dmt_Project.openProject({json.dumps(project_uuid)});
await eda.dmt_Project.waitForReady().catch(()=>false);
return {{ opened: !!opened }};
'''
    return bool((client.invoke_value(session_id, code, exe=exe) or {}).get("opened"))


def get_current_project(*, session_id: str, exe: Optional[str] = None) -> Optional[dict]:
    """获取当前打开的工程完整属性（含 data 树）。"""
    code = "const c = await eda.dmt_Project.getCurrentProjectInfo(); return { project: c || null };"
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("project")


def get_project_info(project_uuid: str, *, session_id: str, exe: Optional[str] = None) -> Optional[dict]:
    code = f'const i = await eda.dmt_Project.getProjectInfo({json.dumps(project_uuid)}).catch(()=>null); return {{ info: i || null }};'
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("info")


def list_projects(*, session_id: str, exe: Optional[str] = None) -> list:
    """列出账号内所有工程 [{uuid, friendlyName}]。"""
    code = '''
const teams = await eda.dmt_Team.getAllTeamsInfo();
const out = [];
for (const t of (teams || [])) {
  const uuids = await eda.dmt_Project.getAllProjectsUuid(t.uuid);
  for (const u of (uuids || [])) {
    const info = await eda.dmt_Project.getProjectInfo(u);
    out.push({ uuid: u, friendlyName: info ? info.friendlyName : null });
  }
}
return { projects: out };
'''
    return (client.invoke_value(session_id, code, exe=exe) or {}).get("projects") or []


def ensure_project(*, session_id: str, name_hint: Optional[str] = None, exe: Optional[str] = None) -> Optional[dict]:
    """取当前工程；若名称提示与当前不符，则按提示挑一个工程打开后返回。

    - 无 name_hint：优先当前工程，没有则随机挑一个。
    - 有 name_hint：当前工程名称包含提示则用；否则在账号里找匹配的工程打开。
    """
    p = get_current_project(session_id=session_id, exe=exe)
    if p and (not name_hint or name_hint.lower() in (p.get("friendlyName") or "").lower()):
        return p

    projs = list_projects(session_id=session_id, exe=exe)
    cand = [x for x in projs if name_hint and name_hint.lower() in (x.get("friendlyName") or "").lower()]
    if not cand:
        return p  # 名称提示未命中：退回当前工程（不随便切）
    open_project(cand[0]["uuid"], session_id=session_id, exe=exe)
    return get_current_project(session_id=session_id, exe=exe)


def extract_default_page(project_info: Optional[dict]) -> Optional[dict]:
    """从工程结构里取第一个 board → schematic → page 的定位信息（纯函数，便于测试）。"""
    if not project_info:
        return None
    for board in project_info.get("data", []) or []:
        sch = board.get("schematic") if isinstance(board, dict) else None
        if not sch:
            continue
        pages = sch.get("page") or []
        if not pages:
            continue
        page = pages[0]
        return {
            "board": board.get("name"),
            "schematic_uuid": sch.get("uuid"),
            "schematic_name": sch.get("name"),
            "page_uuid": page.get("uuid"),
            "page_name": page.get("name"),
        }
    return None
