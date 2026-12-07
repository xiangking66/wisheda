"""W014：5mil 孔到孔（Hole-Hole）净空下的自动布线 —— 可运行脚本。

两种模式：
    离线演示（无需打开 EDA，默认）：
        PYTHONPATH=src python scripts/w014_hole_spacing.py

    真机审计/布线（需嘉立创EDA专业版已打开并登录，当前 PCB 为待布线板）：
        PYTHONPATH=src python scripts/w014_hole_spacing.py --live [--session <id>]
        PYTHONPATH=src python scripts/w014_hole_spacing.py --live --audit-only

离线模式演示四件事：
  1) mil/mm 统一换算；2) 12mil → 5mil 规则下同一对孔的判定翻转；
  3) 过孔禁布区随 hole_clearance 收缩，过孔自动挪位；
  4) 网格 A* 在 5mil 规则下完成多网络布线，并对成品过孔做孔距审计。

真机模式：
  读取工程 hole2hole 规则（读不到则按 5mil）→ 审计现有通孔 → 5mil 策略布线
  → DRC 门禁 → 输出 JSON 报告。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

from wisheda.agent import grid_router as gr  # noqa: E402
from wisheda.agent import hole_rules as hr  # noqa: E402
from wisheda.config import EXPORT_DIR  # noqa: E402


# ---------------------------------------------------------------------------
# 离线演示
# ---------------------------------------------------------------------------
def _demo_units() -> dict:
    return {
        "5mil_to_mm": round(hr.to_mm(5.0), 6),
        "0.127mm_to_mil": round(hr.to_mil(0.127, "mm"), 6),
        "fine_class_mil": round(hr.CLEARANCE_CLASSES["fine"], 4),
        "standard_class_mil": round(hr.CLEARANCE_CLASSES["standard"], 4),
    }


def _demo_audit() -> dict:
    # 实测场景：THT 孔 39.37mil（1.0mm）与 12mil 过孔，孔边间距 11.8mil。
    pads = [{"x": 0, "y": 0, "hole_r": 39.37 / 2}]
    vias = [{"x": 39.37 / 2 + 6 + 11.8, "y": 0}]
    return {
        "gap": 11.8,
        "rule_12mil": hr.audit_holes(pads, vias, clearance=12.0, via_hole=12.0),
        "rule_5mil": hr.audit_holes(pads, vias, clearance=5.0, via_hole=12.0),
    }


def _demo_keepout() -> dict:
    pad = {"x": 0, "y": 0, "half": 35.0, "hole_r": 39.37 / 2}  # 1.0mm 孔 / 1.8mm 焊盘
    tight = hr.build_via_keepouts([pad], hole_clearance=5, via_hole=12)[0][2]
    loose = hr.build_via_keepouts([pad], hole_clearance=12, via_hole=12)[0][2]
    return {
        "pad": {"hole_d": 39.37, "pad_d": 70.87},
        "keepout_radius_5mil": round(tight, 3),
        "keepout_radius_12mil": round(loose, 3),
        "delta": round(loose - tight, 3),
    }


def _demo_nudge() -> dict:
    """过孔贴着 THT 孔时，按 hole_clearance 自动沿走线挪位。"""
    from wisheda.eda import conn_repair

    holes = [(0.0, 0.0, 39.37 / 2)]  # THT 孔 39.37mil → 半径 19.685mil
    via_x = 39.37 / 2 + 6 + 11.8    # 孔距 11.8mil
    geometry = {
        "segments": [{"layer": 1, "x1": via_x - 8.0, "y1": 0.0, "x2": via_x, "y2": 0.0}],
        "vias": [{"x": via_x, "y": 0.0}],
    }
    out = {}
    for clearance in (5.0, 12.0):
        nudged = conn_repair._nudge_bridge_vias(
            json.loads(json.dumps(geometry)),
            holes,
            via_hole_r=6.0,
            clearance=clearance,
        )
        out[f"clearance_{clearance:g}mil"] = {
            "via_x": round(nudged["vias"][0]["x"], 3),
            "moved": abs(nudged["vias"][0]["x"] - via_x) > 1e-9,
        }
    return out


def _demo_route() -> dict:
    """3 网络 + THT 焊盘的迷你板：5mil 规则下跑网格 A* 并审计过孔孔距。"""
    pad_d, hole_d = 70.87, 39.37
    pads_by_net = {
        "VCC": [{"x": 0, "y": 0, "half": pad_d / 2, "hole_r": hole_d / 2},
                {"x": 300, "y": 0, "half": pad_d / 2, "hole_r": hole_d / 2}],
        "GND": [{"x": 0, "y": 100, "half": pad_d / 2, "hole_r": hole_d / 2},
                {"x": 300, "y": 100, "half": pad_d / 2, "hole_r": hole_d / 2}],
        "SIG": [{"x": 150, "y": -80, "half": pad_d / 2, "hole_r": hole_d / 2},
                {"x": 150, "y": 180, "half": pad_d / 2, "hole_r": hole_d / 2}],
    }
    bounds = (-80.0, -200.0, 400.0, 300.0)
    # 顶层横墙：SIG 必须换层才能穿过，从而真实产生过孔，供孔距审计。
    wall = [{"net": "__wall__", "layer": 1, "x1": -80.0, "y1": 50.0, "x2": 400.0, "y2": 50.0, "w": 10.0}]
    reports = {}
    for clearance in (5.0, 12.0):
        spec = gr.GridSpec(
            origin_x=bounds[0], origin_y=bounds[1], pitch=5.0, width=10.0,
            clearance=8.0, via_cost=50.0, turn_cost=2.0,
            pad_radius=pad_d / 2, edge=20.0,
            hole_clearance=clearance, via_hole=hole_d,
        )
        result = gr.route_all(pads_by_net, spec, bounds=bounds, extra_tracks=wall, max_orders=8)
        vias = [dict(v, net=net) for net, route in result["routes"].items() for v in route["vias"]]
        audit = hr.audit_holes(
            [p for ps in pads_by_net.values() for p in ps], vias,
            clearance=clearance, via_hole=hole_d,
        )
        reports[f"clearance_{clearance:g}mil"] = {
            "failed": len(result.get("failed") or []),
            "segments": sum(len(r["segments"]) for r in result["routes"].values()),
            "vias": len(vias),
            "score": round(result.get("score", 0.0), 2),
            "hole_audit_passed": audit["passed"],
            "min_hole_gap": None if audit["min_gap"] is None else round(audit["min_gap"], 3),
        }
    return reports


def _demo_pad_relief() -> dict:
    pads = [{"x": 0, "y": 0, "half": 70.87 / 2, "hole_r": 39.37 / 2}]
    plan = hr.pad_relief_plan(pads, min_annular=hr.DEFAULT_ANNULAR)
    return {
        "before": {"pad_d": 70.87, "hole_d": 39.37, "annular": 15.315},
        "after": {"pad_d": round(plan["pads"][0]["half"] * 2, 3), "annular": hr.DEFAULT_ANNULAR},
        "freed_per_side": round(plan["shrunk"][0]["freed_per_side"], 3),
        "advisory_only": True,
    }


def run_demo() -> int:
    report = {
        "mode": "offline-demo",
        "units": _demo_units(),
        "audit_11_8mil": _demo_audit(),
        "keepout": _demo_keepout(),
        "via_nudge": _demo_nudge(),
        "route": _demo_route(),
        "pad_relief": _demo_pad_relief(),
    }
    os.makedirs(EXPORT_DIR, exist_ok=True)
    out_path = os.path.join(EXPORT_DIR, "w014_hole_demo.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(json.dumps({k: v for k, v in report.items() if k not in ("audit_11_8mil",)}, ensure_ascii=False, indent=2))
    audit = report["audit_11_8mil"]
    print("11.8mil 孔距：12mil 规则 -> "
          f"{audit['rule_12mil']['count']} 违规；5mil 规则 -> {audit['rule_5mil']['count']} 违规")
    print(f"报告已写入: {out_path}")
    ok = audit["rule_5mil"]["passed"] and report["route"]["clearance_5mil"]["failed"] == 0
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# 真机
# ---------------------------------------------------------------------------
_RULE_JS = r'''
try {
  const getters = [
    () => (eda.pcb_Drc && eda.pcb_Drc.getCurrentRuleConfiguration),
    () => (eda.pcb_Rule && eda.pcb_Rule.getCurrentRuleConfiguration),
    () => (eda.pcb_Document && eda.pcb_Document.getCurrentRuleConfiguration)
  ];
  for (const pick of getters) {
    const fn = pick();
    if (typeof fn !== "function") continue;
    try {
      const cfg = await fn.call(null);
      return { ok: true, config: (cfg && cfg.config) ? cfg.config : cfg };
    } catch (e) { /* try next */ }
  }
  return { ok: false, err: "no getCurrentRuleConfiguration" };
} catch (e) { return { ok: false, err: String(e) }; }
'''


def _pick_session() -> str | None:
    from wisheda.eda import session

    alive = [s for s in session.list_sessions() if s.get("status") == "alive"]
    if not alive:
        return None
    for item in alive:
        if item.get("origin") == "user":
            return item.get("sessionId")
    return alive[0].get("sessionId")


def run_live(session_id: str, audit_only: bool, hole_rule_mil: float | None) -> int:
    from wisheda.eda import client, conn_repair, route_grid

    raw = client.invoke_value(session_id, _RULE_JS) or {}
    if raw.get("ok") and raw.get("config"):
        rule = hr.parse_hole_rule(raw["config"])
    else:
        rule = {"found": False, "mil": hr.DEFAULT_HOLE_CLEARANCE, "mm": hr.to_mm(hr.DEFAULT_HOLE_CLEARANCE),
                "source": "default", "note": raw.get("err")}

    effective_rule = float(hole_rule_mil) if hole_rule_mil is not None else float(rule["mil"])

    pads_by_net, allp = route_grid.fetch_pads(session_id=session_id)
    hole_pads = [p for ps in pads_by_net.values() for p in ps if p.get("hole_r")]
    audit = hr.audit_holes(hole_pads, clearance=effective_rule)
    policy = hr.relief_clearance(effective_rule, audit["min_gap"])
    relief = hr.pad_relief_plan(hole_pads, hole_clearance=policy["effective"])

    summary = {
        "mode": "live-audit-only" if audit_only else "live-route",
        "session": session_id,
        "rule": rule,
        "rule_used_mil": effective_rule,
        "pads": {k: len(v) for k, v in pads_by_net.items()},
        "hole_pads": len(hole_pads),
        "policy": policy,
        "before": {k: audit[k] for k in ("passed", "count", "min_gap", "checked")},
        "pad_relief": {
            "count": relief["count"],
            "min_edge_gap": relief["min_edge_gap"],
            "samples": relief["shrunk"][:6],
        },
    }

    exit_code = 0 if audit["passed"] or policy["clamped"] else 1
    if not audit_only:
        result = route_grid.route_and_apply(
            session_id=session_id,
            unit="mil",
            hole_clearance=policy["effective"],
            via_hole=hr.DEFAULT_VIA_HOLE,
            verify_drc=True,
            drc_rounds=4,
            pad_relief=True,
        )
        summary["route"] = {
            k: result.get(k) for k in
            ("ok", "segments", "vias", "failed", "score", "hole_policy", "hole_audit", "pad_relief")
        }
        drc = result.get("drc") or {}
        summary["drc"] = {k: drc.get(k) for k in ("passed", "rounds", "final", "error")}
        gate = conn_repair.drc_gate(session_id=session_id)
        summary["drc_gate"] = gate
        hole_ok = (result.get("hole_audit") or {}).get("passed", False)
        exit_code = 0 if (hole_ok and gate.get("passed")) else 1

    os.makedirs(EXPORT_DIR, exist_ok=True)
    out_path = os.path.join(EXPORT_DIR, "w014_hole_live.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2, default=str)
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    print(f"报告已写入: {out_path}")
    return exit_code


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="W014 5mil 孔到孔净空自动布线")
    parser.add_argument("--live", action="store_true", help="在已打开的 EDA 工程上跑（默认离线演示）")
    parser.add_argument("--session", default=None, help="EDA CLI 会话 id；缺省自动挑选")
    parser.add_argument("--audit-only", action="store_true", help="真机模式只审计孔距，不布线")
    parser.add_argument("--hole-rule", default=None,
                        help='覆盖工程孔距规则，如 "5mil" / "0.127mm"')
    args = parser.parse_args(argv)

    if not args.live:
        return run_demo()

    session_id = args.session or _pick_session()
    if not session_id:
        print("没有存活的 EDA 会话：请先打开嘉立创EDA专业版并登录。")
        return 2
    rule_mil = hr.parse_length(args.hole_rule) if args.hole_rule else None
    return run_live(session_id, args.audit_only, rule_mil)


if __name__ == "__main__":
    sys.exit(main())
