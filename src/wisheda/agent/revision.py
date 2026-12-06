"""增量改版 + 约束锁定（M3 实现）。

ops 为操作列表，例如：
    [{"op": "set_value", "designator": "R1", "value": "33k"},
     {"op": "remove", "designator": "D1"}]

`locked` 为改版后必须保持不变的位号列表；改版结束后逐一校验存在性。
（网络级锁定可后续通过网表比对扩展。）
"""
from __future__ import annotations

from typing import Optional

from ..eda import revision as eda_rev


def _ctx(project_id, schematic_name, page_name, session_id, exe):
    return dict(
        project_id=project_id,
        schematic_name=schematic_name,
        page_name=page_name,
        session_id=session_id,
        exe=exe,
    )


def verify_locked(locked, *, project_id: str, schematic_name: str, page_name: str, session_id: str, exe: Optional[str] = None) -> dict:
    """校验锁定位号在改版后仍存在。"""
    present, missing = [], []
    for d in locked:
        c = eda_rev.get_component(d, **_ctx(project_id, schematic_name, page_name, session_id, exe))
        (present if c else missing).append(d)
    return {"ok": not missing, "present": present, "missing": missing}


def apply(
    ops: list,
    *,
    project_id: str,
    schematic_name: str,
    page_name: str,
    session_id: str,
    locked: Optional[list] = None,
    locked_nets: Optional[list] = None,
    exe: Optional[str] = None,
) -> dict:
    """执行一组改版操作，并校验锁定约束（位号级 + 网络级）。"""
    from ..eda import netlist as eda_netlist

    ctx = _ctx(project_id, schematic_name, page_name, session_id, exe)
    before_nets = None
    if locked_nets is not None:
        before_nets = eda_netlist.parse_nets(eda_netlist.get_netlist_text(session_id=session_id, exe=exe))

    applied, failed = [], []
    for op in ops:
        kind = op.get("op")
        if kind == "set_value":
            r = eda_rev.set_value(op["designator"], op["value"], **ctx)
        elif kind == "remove":
            r = eda_rev.remove_component(op["designator"], **ctx)
        elif kind == "update":
            r = eda_rev.update_component(op["designator"], **ctx)
        else:
            r = {"ok": False, "error": f"unknown op: {kind}"}
        rec = dict(op)
        rec["result"] = r
        (applied if r.get("ok") else failed).append(rec)

    lock = verify_locked(locked or [], **ctx)

    netlock = None
    if locked_nets is not None:
        from ..eda import schematic as _sch
        _sch.wait_docs_consistent(session_id=session_id, exe=exe)
        after_nets = eda_netlist.parse_nets(eda_netlist.get_netlist_text(session_id=session_id, exe=exe))
        netlock = eda_netlist.check_locked(before_nets, after_nets, locked_nets)
        netlock["diff"] = eda_netlist.diff_nets(before_nets, after_nets)

    return {"applied": applied, "failed": failed, "locked": lock, "netlock": netlock}
