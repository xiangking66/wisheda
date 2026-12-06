"""可制造性检查。

优先用官方 DFM（`pcb_Dfm.checkDfm`）——**注意：公开客户端返回"仅私有化构建可用"**。
不可用时回退到 `pcb_Drc.check`（设计规则检查，作为可制造性的近似）并在 `kind` 中标注。
需当前 PCB 文档已打开。
"""
from __future__ import annotations

from typing import Optional

from ..eda import client


def run_dfm(*, session_id: str, exe: Optional[str] = None) -> dict:
    code = '''
try {
  const d = await eda.pcb_Dfm.checkDfm();
  if (d) return { ok: true, kind: "DFM", failedItems: d.failedItems, issues: d.issues || [], warnings: d.warnings || [] };
  return { ok: false, error: "pcb_Dfm returned undefined" };
} catch (e) {
  try {
    const v = await eda.pcb_Drc.check(true, false, true);
    const count = Array.isArray(v) ? v.length : (v ? 0 : -1);
    return { ok: true, kind: "PCB_DRC(~DFM;客户端无 pcb_Dfm)", passed: count === 0, count: count, violations: Array.isArray(v) ? v.slice(0, 20) : [] };
  } catch (e2) {
    return { ok: false, error: String(e) + " | " + String(e2) };
  }
}
'''
    return client.invoke_value(session_id, code, exe=exe) or {}
