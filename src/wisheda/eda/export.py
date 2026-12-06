"""导出 BOM / 网表等制造数据（File→base64 回传，本地落盘）。

为什么不用 SYS_FileSystem.saveFile：该接口会弹出系统文件对话框，CLI 无法操作。
改为在会话里取到 File 对象，用 FileReader 转 base64 回传，再在本地按文件名写盘。
"""
from __future__ import annotations

import base64
import json
import os
from typing import Optional

from ..config import EXPORT_DIR
from . import client


def _get_file(session_id: str, call_expr: str, *, exe: Optional[str] = None) -> dict:
    code = f'''
try {{
  const f = await {call_expr};
  if (!f) return {{ ok: false, err: "file undefined" }};
  const b64 = await new Promise(res => {{
    const rd = new FileReader();
    rd.onload = () => res(String(rd.result).split(",")[1] || "");
    rd.readAsDataURL(f);
  }});
  return {{ ok: true, name: f.name, size: f.size, b64: b64 }};
}} catch (e) {{ return {{ ok: false, err: String(e) }}; }}
'''
    val = client.invoke_value(session_id, code, exe=exe) or {}
    if not val.get("ok"):
        raise client.EdaError(f"导出失败: {val.get('err')}", code="EXPORT_FAILED")
    data = base64.b64decode(val.get("b64") or "")
    return {"name": val.get("name"), "size": val.get("size"), "data": data}


def get_bom(*, session_id: str, file_type: str = "csv", file_name: str = "BOM", exe: Optional[str] = None) -> dict:
    """导出 BOM，返回 {name, size, data(bytes)}。file_type: 'csv' | 'xlsx'。"""
    call = f"eda.sch_ManufactureData.getBomFile({json.dumps(file_name)}, {json.dumps(file_type)})"
    return _get_file(session_id, call, exe=exe)


def get_netlist(
    *, session_id: str, netlist_type: str = "Protel2", file_name: str = "netlist", exe: Optional[str] = None
) -> dict:
    """导出网表，返回 {name, size, data(bytes)}。netlist_type 如 'Protel2' / 'PADS' / 'JLCEDA_PRO'。"""
    call = f"eda.sch_ManufactureData.getNetlistFile({json.dumps(file_name)}, {json.dumps(netlist_type)})"
    return _get_file(session_id, call, exe=exe)


def save(data: bytes, name: str, out_dir: Optional[str] = None) -> str:
    """把导出字节写到本地（默认 exports/），返回路径。"""
    out_dir = out_dir or EXPORT_DIR
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, name)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def get_gerber(*, session_id: str, file_name: str = "Gerber", exe: Optional[str] = None) -> dict:
    """导出 Gerber（PCB，需当前 PCB 文档打开），返回 {name,size,data}。"""
    call = f"eda.pcb_ManufactureData.getGerberFile({json.dumps(file_name)})"
    return _get_file(session_id, call, exe=exe)


def get_step(
    *,
    session_id: str,
    file_name: str = "3D",
    file_type: str = "step",
    elements: Optional[list] = None,
    model_mode: str = "Outfit",
    auto_generate: bool = True,
    exe: Optional[str] = None,
) -> dict:
    """导出 3D 文件（默认 STEP，需当前 PCB 文档打开），返回 {name,size,data}。"""
    els = json.dumps(elements or ["Component Model"])
    call = (
        f"eda.pcb_ManufactureData.get3DFile({json.dumps(file_name)}, {json.dumps(file_type)}, "
        f"{els}, {json.dumps(model_mode)}, {'true' if auto_generate else 'false'})"
    )
    return _get_file(session_id, call, exe=exe)
