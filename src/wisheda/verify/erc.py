"""电气规则检查 ERC（`sch_Drc.check`，需当前原理图图页已打开）。

返回 {ok, passed, count, violations}；violations 为原始违规项列表。
"""
from __future__ import annotations

from typing import Optional

from ..eda import client


def run_erc(*, session_id: str, strict: bool = True, include_verbose: bool = True, exe: Optional[str] = None) -> dict:
    code = f'''
try {{
  const v = await eda.sch_Drc.check({"true" if strict else "false"}, false, {"true" if include_verbose else "false"});
  if (Array.isArray(v)) return {{ ok: true, passed: v.length === 0, count: v.length, violations: v }};
  return {{ ok: true, passed: !!v, count: 0, violations: [] }};
}} catch (e) {{ return {{ ok: false, error: String(e) }}; }}
'''
    return client.invoke_value(session_id, code, exe=exe) or {}
