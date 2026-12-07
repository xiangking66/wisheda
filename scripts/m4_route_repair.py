"""Run grid-router + DRC-driven repair on the open PCB and gate on DRC == 0.

Usage (repo root, with JiaLiChuang EDA open and logged in):
    PYTHONPATH=src python scripts/m4_route_repair.py [sessionId]

Exit code 0 only when the final DRC oracle reports zero errors (no
``No Connection`` and no ``Safe Spacing``).
"""
from __future__ import annotations

import json
import sys

sys.stdout.reconfigure(encoding="utf-8")

from wisheda.eda import conn_repair, route_grid, session  # noqa: E402


def _pick_session():
    alive = [s for s in session.list_sessions() if s.get("status") == "alive"]
    if not alive:
        return None
    for item in alive:
        if item.get("origin") == "user":
            return item.get("sessionId")
    return alive[0].get("sessionId")


def main(argv):
    session_id = argv[1] if len(argv) > 1 else _pick_session()
    if not session_id:
        print("No live editor session. Open JiaLiChuang EDA and log in first.")
        return 2

    result = route_grid.route_and_apply(session_id=session_id, verify_drc=True, drc_rounds=4)
    summary = {key: result.get(key) for key in ("ok", "segments", "vias", "failed", "drc", "pour", "outline")}
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))

    gate = conn_repair.drc_gate(session_id=session_id)
    print("DRC gate:", json.dumps(gate, ensure_ascii=False, default=str))
    return 0 if gate.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
