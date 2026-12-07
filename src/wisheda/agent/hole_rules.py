"""孔到孔（Hole-Hole）净空规则：单位换算、过孔禁布区、孔距审计与焊盘让位。

纯逻辑模块（不 import EDA 层），供 ``agent.grid_router`` 与 ``eda.route_grid`` 共用。
背景与实测结论见 ``docs/W014_NOTES.md``。

对外长度一律 **mil**（1mm = 39.3700787mil）；``unit="mm"`` 只在入口处换算一次，
布线内部不再出现 ``11.8`` / ``0.3mm`` 这类分散的魔法数。
"""
from __future__ import annotations

import math
import re

MM_TO_MIL = 39.37007874015748
MIL_TO_MM = 1.0 / MM_TO_MIL

# 嘉立创 2 层样板默认：过孔 12/24mil，孔到孔 12mil；本项目允许收紧到 5mil。
DEFAULT_VIA_HOLE = 12.0
DEFAULT_THT_HOLE = 12.0
DEFAULT_HOLE_CLEARANCE = 5.0
FLOOR_HOLE_CLEARANCE = 5.0
# THT 焊盘最小环宽（孔边到铜边），低于它孔壁会破铜。
DEFAULT_ANNULAR = 6.0
# 常见工艺档：0.2mm 细间距 / 0.4mm 常规。
CLEARANCE_CLASSES = {
    "fine": 0.2 * MM_TO_MIL,
    "standard": 0.4 * MM_TO_MIL,
}

_LEN_RE = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+))\s*(mil|mm|um|in)?\s*$", re.I)


# ---------------------------------------------------------------------------
# 单位
# ---------------------------------------------------------------------------
def to_mil(value, unit: str = "mil") -> float:
    """把 ``value`` 从 ``unit`` 换算成 mil（``unit`` 支持 mil/mm/um/in）。"""
    unit = (unit or "mil").strip().lower()
    if unit in ("mil", "mils", "th"):
        return float(value)
    if unit in ("mm", "millimeter", "millimetre"):
        return float(value) * MM_TO_MIL
    if unit in ("um", "µm", "micron"):
        return float(value) * MM_TO_MIL / 1000.0
    if unit in ("in", "inch"):
        return float(value) * 1000.0
    raise ValueError(f"未知长度单位: {unit!r}（支持 mil/mm/um/in）")


def to_mm(value_mil: float) -> float:
    return float(value_mil) * MIL_TO_MM


def parse_length(value, default_unit: str = "mil") -> float:
    """解析 ``5`` / ``"5mil"`` / ``"0.127 mm"`` / ``"127um"``，返回 mil。"""
    if isinstance(value, (int, float)):
        return to_mil(value, default_unit)
    text = str(value or "").strip()
    match = _LEN_RE.match(text)
    if not match:
        raise ValueError(f"无法解析长度: {value!r}")
    number, unit = match.group(1), (match.group(2) or default_unit)
    return to_mil(float(number), unit)


def format_length(value_mil: float) -> str:
    """把 mil 值同时给出 mm，便于日志对照。"""
    value_mil = float(value_mil)
    return f"{value_mil:.3f}mil ({to_mm(value_mil):.4f}mm)"


# ---------------------------------------------------------------------------
# 孔径解析
# ---------------------------------------------------------------------------
def hole_radius(aspect, default_diameter: float = DEFAULT_THT_HOLE) -> float:
    """从 EDA 孔径描述（``["ROUND", 12]`` / ``["SLOT", w, h]`` / 数字）取半径（mil）。

    无法识别时返回 ``default_diameter / 2``；显式无孔返回 0。
    """
    if aspect is None or aspect == "":
        return float(default_diameter) / 2.0
    if isinstance(aspect, (int, float)):
        return float(aspect) / 2.0
    if isinstance(aspect, dict):
        for key in ("diameter", "d", "hole", "size", "width"):
            if aspect.get(key) is not None:
                return hole_radius(aspect[key], default_diameter)
        return float(default_diameter) / 2.0
    if isinstance(aspect, (list, tuple)):
        nums = [float(v) for v in aspect[1:] if isinstance(v, (int, float))]
        if not nums:
            return float(default_diameter) / 2.0
        kind = str(aspect[0]).upper() if isinstance(aspect[0], str) else ""
        if kind in ("SLOT", "ROUND_RECT", "RECT", "RECTANGLE", "SQUARE", "OBLONG"):
            return max(nums) / 2.0
        return nums[0] / 2.0
    return float(default_diameter) / 2.0


def pad_hole_radius(pad: dict, default_diameter: float = DEFAULT_THT_HOLE) -> float:
    """取焊盘的孔半径（mil）；SMD 焊盘返回 0。

    约定：``layer`` 为 1/2 是贴片焊盘；缺省层或 12 视为通孔（与 ``grid_router`` 一致）。
    """
    for key in ("hole_r", "drill_r", "hole_radius"):
        if pad.get(key) is not None:
            return max(0.0, float(pad[key]))
    for key in ("hole", "holeAspect", "drill"):
        if pad.get(key) not in (None, "", []):
            return max(0.0, hole_radius(pad[key], default_diameter))
    layer = pad.get("layer")
    if layer in (1, 2):
        return 0.0
    if layer in (None, 12):
        return float(default_diameter) / 2.0
    return 0.0


# ---------------------------------------------------------------------------
# 过孔禁布区 / 孔距审计
# ---------------------------------------------------------------------------
def build_via_keepouts(pads, *, hole_clearance: float = DEFAULT_HOLE_CLEARANCE,
                       via_hole: float = DEFAULT_VIA_HOLE) -> list:
    """按通孔焊盘生成过孔禁布圆 ``[(x, y, r)]``。

    判据：孔边到孔边 ≥ ``hole_clearance``，
    故 ``r = pad_hole_r + hole_clearance + via_hole/2``。
    """
    clearance = max(0.0, float(hole_clearance))
    via_r = max(0.0, float(via_hole)) / 2.0
    out = []
    for pad in pads or []:
        # 实测本板 THT 焊盘孔约 39.37mil；缺少 holeAspect 时不要把 39.37
        # 误当成 12mil 过孔孔径，否则禁布区会小一半以上。
        r = pad_hole_radius(pad, default_diameter=39.37)
        if r <= 0:
            continue
        if pad.get("x") is None or pad.get("y") is None:
            continue
        out.append((float(pad["x"]), float(pad["y"]), r + clearance + via_r))
    return out


def _hole_entry(item, default_diameter: float, label=None) -> dict:
    return {
        "x": float(item["x"]),
        "y": float(item["y"]),
        "hole_r": pad_hole_radius(item, default_diameter),
        "label": label if label is not None else item.get("num") or item.get("net"),
    }


def audit_holes(pads=(), vias=(), *, clearance: float = DEFAULT_HOLE_CLEARANCE,
                via_hole: float = DEFAULT_VIA_HOLE) -> dict:
    """检查焊盘孔 / 过孔孔之间的实际孔边净空。

    ``pads`` 用 :func:`pad_hole_radius` 取孔；``vias`` 按 ``via_hole`` 或自带
    ``hole_r``。返回 ``{passed, count, min_gap, violations, checked}``，
    每项违规给出两端坐标、实际孔距与缺口，便于直接整改。
    """
    pads = list(pads or [])
    vias = list(vias or [])
    entries = [_hole_entry(p, 39.37) for p in pads]
    entries += [_hole_entry(v, float(via_hole), label="via") for v in vias]
    entries = [e for e in entries if e["hole_r"] > 0]

    violations = []
    min_gap = None
    checked = 0
    for i in range(len(entries)):
        a = entries[i]
        for j in range(i + 1, len(entries)):
            b = entries[j]
            # 同一物理孔（坐标完全重合）只算一次；这里按坐标去重邻居。
            if abs(a["x"] - b["x"]) < 1e-9 and abs(a["y"] - b["y"]) < 1e-9 and abs(a["hole_r"] - b["hole_r"]) < 1e-9:
                continue
            checked += 1
            center = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
            gap = center - a["hole_r"] - b["hole_r"]
            if min_gap is None or gap < min_gap:
                min_gap = gap
            if gap + 1e-9 < clearance:
                violations.append({
                    "a": {"x": a["x"], "y": a["y"], "hole_r": a["hole_r"], "label": a["label"]},
                    "b": {"x": b["x"], "y": b["y"], "hole_r": b["hole_r"], "label": b["label"]},
                    "center": center,
                    "gap": gap,
                    "shortfall": clearance - gap,
                })
    violations.sort(key=lambda v: v["gap"])
    return {
        "clearance": float(clearance),
        "passed": not violations,
        "count": len(violations),
        "min_gap": min_gap,
        "checked": checked,
        "violations": violations,
    }


def relief_clearance(requested: float, board_min_gap=None,
                     *, floor: float = FLOOR_HOLE_CLEARANCE) -> dict:
    """自适应净空：规则值可收可放，但不得低于工艺地板（默认 5mil）。

    - 板上实际最小孔距小于规则值时，**只把规则收到实际孔距**，避免"要求 12mil
      却发现成品只有 11.8mil"直接报错；
    - 实际孔距低于地板值时判为不可行（``feasible=False``），必须改孔/改封装，
      不能靠降规则掩盖。
    """
    requested = float(requested)
    floor = float(floor)
    if board_min_gap is None:
        return {
            "requested": requested,
            "effective": max(requested, floor),
            "clamped": requested < floor,
            "feasible": requested >= floor,
            "reason": "板上无通孔，按规则值",
        }
    gap = float(board_min_gap)
    feasible = gap + 1e-9 >= floor
    if gap + 1e-9 >= requested:
        effective = requested
        clamped = False
        reason = "实际孔距满足规则"
    else:
        effective = max(floor, gap)
        clamped = True
        reason = "实际孔距小于规则值，自适应收紧到实际孔距" if feasible else "实际孔距低于工艺地板，不可行"
    return {
        "requested": requested,
        "effective": effective,
        "clamped": clamped,
        "feasible": feasible,
        "board_min_gap": gap,
        "floor": floor,
        "reason": reason,
    }


# ---------------------------------------------------------------------------
# 焊盘让位（环宽收缩）
# ---------------------------------------------------------------------------
def pad_relief_plan(pads, *, min_annular: float = DEFAULT_ANNULAR,
                    hole_clearance: float = DEFAULT_HOLE_CLEARANCE) -> dict:
    """通孔焊盘"瘦身"方案：环宽收到 ``min_annular``，把铜让给走线通道。

    只计算、不改输入；返回可直接喂回布线的 ``pads``（``half`` 已更新）与明细。
    环宽已小于下限的焊盘不缩（标记 ``below_min_annular``），因为那是孔破铜风险。
    """
    pads = list(pads or [])
    out, shrunk = [], []
    for index, pad in enumerate(pads):
        item = dict(pad)
        hole_r = pad_hole_radius(item)
        half = item.get("half", item.get("radius"))
        if hole_r <= 0 or half is None:
            out.append(item)
            continue
        half = float(half)
        annular = half - hole_r
        if annular <= float(min_annular) + 1e-9:
            if annular < float(min_annular) - 1e-9:
                shrunk.append({
                    "index": index, "x": item.get("x"), "y": item.get("y"),
                    "action": "keep", "below_min_annular": True,
                    "annular": annular, "min_annular": float(min_annular),
                })
            out.append(item)
            continue
        new_half = hole_r + float(min_annular)
        item["half"] = new_half
        item["pad_relief"] = {"from_half": half, "to_half": new_half}
        out.append(item)
        shrunk.append({
            "index": index, "x": item.get("x"), "y": item.get("y"),
            "action": "shrink", "hole_r": hole_r,
            "old_half": half, "new_half": new_half,
            "annular_before": annular, "annular_after": float(min_annular),
            "freed_per_side": half - new_half,
        })
    # 缩盘后最近焊盘铜边间隙，用于判断是否真的让出了通道。
    min_edge_gap = None
    live = [p for p in out if p.get("x") is not None and p.get("half") is not None]
    for i in range(len(live)):
        for j in range(i + 1, len(live)):
            a, b = live[i], live[j]
            gap = math.hypot(a["x"] - b["x"], a["y"] - b["y"]) - float(a["half"]) - float(b["half"])
            if min_edge_gap is None or gap < min_edge_gap:
                min_edge_gap = gap
    return {
        "pads": out,
        "shrunk": shrunk,
        "count": sum(1 for s in shrunk if s.get("action") == "shrink"),
        "min_annular": float(min_annular),
        "hole_clearance": float(hole_clearance),
        "min_edge_gap": min_edge_gap,
    }


# ---------------------------------------------------------------------------
# 设计规则读取（容错）
# ---------------------------------------------------------------------------
def _norm_key(key) -> str:
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def _is_hole_key(key: str) -> bool:
    norm = _norm_key(key)
    return norm.startswith("hole") and ("2hole" in norm or "tohole" in norm or norm in ("holehole", "holespacing"))


def parse_hole_rule(config, *, default_mm: float = 0.127) -> dict:
    """在 ``getCurrentRuleConfiguration().config`` 里找 hole2hole 规则。

    配置单位是 mm；结构随版本变化，故用容错遍历（键名归一后匹配
    ``hole2hole`` / ``hole-to-hole`` / ``holehole``）。找不到时回退
    ``default_mm``（默认 0.127mm = 5mil），并在 ``found=False`` 中说明。
    """
    candidates = []

    def walk(node, path="", depth=0):
        if depth > 12:
            return
        if isinstance(node, dict):
            for key, value in node.items():
                child = f"{path}.{key}" if path else str(key)
                if _is_hole_key(key) and not isinstance(value, (dict, list)):
                    candidates.append({"path": child, "raw": value})
                walk(value, child, depth + 1)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]", depth + 1)

    walk(config)

    values = []
    for cand in candidates:
        try:
            mm = parse_length(cand["raw"], "mm") * MIL_TO_MM if isinstance(cand["raw"], str) else float(cand["raw"])
        except Exception:
            continue
        if mm >= 0:
            cand["mm"] = mm
            cand["mil"] = to_mil(mm, "mm")
            values.append(cand)

    if not values:
        return {
            "found": False,
            "mil": to_mil(default_mm, "mm"),
            "mm": float(default_mm),
            "source": "default",
            "candidates": [],
        }
    # 多张表/多层可能给出不同值，取最小值作为"最宽松但仍合规"的布线约束。
    best = min(values, key=lambda c: c["mil"])
    return {
        "found": True,
        "mil": best["mil"],
        "mm": best["mm"],
        "path": best["path"],
        "source": "config",
        "candidates": values,
    }


__all__ = [
    "MM_TO_MIL",
    "MIL_TO_MM",
    "DEFAULT_HOLE_CLEARANCE",
    "FLOOR_HOLE_CLEARANCE",
    "DEFAULT_VIA_HOLE",
    "DEFAULT_THT_HOLE",
    "DEFAULT_ANNULAR",
    "CLEARANCE_CLASSES",
    "to_mil",
    "to_mm",
    "parse_length",
    "format_length",
    "hole_radius",
    "pad_hole_radius",
    "build_via_keepouts",
    "audit_holes",
    "relief_clearance",
    "pad_relief_plan",
    "parse_hole_rule",
]
