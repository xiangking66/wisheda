"""网表读取与解析（用于网络级约束锁定 / 差异比对）。

`sch_Netlist.getNetlist(type)` 返回网表文本；本模块解析 Protel2 格式的网络段：
    (
    VCC
    U1-8 NE555-VCC Passive
    R1-1 ... Input
    )
解析为 {netName: ["U1-8", "R1-1", ...]}。
"""
from __future__ import annotations

import json
import re
from typing import Optional

from . import client

_NET_BLOCK = re.compile(r"\(\s*\n\s*([^\s()]+)\s*\n(.*?)\n\s*\)", re.S)


def get_netlist_text(*, session_id: str, netlist_type: str = "Protel2", exe: Optional[str] = None) -> str:
    """取网表文本（需当前原理图图页已打开）。"""
    code = f'''
try {{
  const s = await eda.sch_Netlist.getNetlist({json.dumps(netlist_type)});
  return {{ ok: true, s: s || "" }};
}} catch (e) {{ return {{ ok: false, err: String(e) }}; }}
'''
    res = client.invoke_value(session_id, code, exe=exe) or {}
    if not res.get("ok"):
        raise client.EdaError(f"取网表失败: {res.get('err')}", code="NETLIST_FAILED")
    return res.get("s") or ""


def parse_nets(text: str) -> dict:
    """解析 Protel2 网络段为 {netName: [pin "DESIG-PIN", ...]}（纯函数）。"""
    nets = {}
    for m in _NET_BLOCK.finditer(text or ""):
        name = m.group(1).strip()
        pins = set()
        for line in m.group(2).splitlines():
            tok = line.strip().split()
            if tok:
                pins.add(tok[0])
        nets[name] = sorted(pins)
    return nets


def diff_nets(before: dict, after: dict) -> dict:
    """比对两份 nets 签名。"""
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    changed = sorted(n for n in (set(before) & set(after)) if before[n] != after[n])
    return {"added": added, "removed": removed, "changed": changed}


def check_locked(before: dict, after: dict, locked) -> dict:
    """校验锁定网络在改版后连接关系不变。"""
    ok = True
    detail = {}
    for n in locked:
        same = before.get(n) == after.get(n)
        detail[n] = {"ok": same, "before": before.get(n), "after": after.get(n)}
        ok = ok and same
    return {"ok": ok, "detail": detail}
