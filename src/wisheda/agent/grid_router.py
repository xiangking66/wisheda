"""纯 Python 两层网格 A* 布线核心（EDA 布线前端，不依赖第三方库）。

设计参考 ``docs/ROUTING_RESEARCH.md`` 的"最小可行方案"：

- 栅格化障碍：其它网络的焊盘/过孔/走线，加上板边与已布铜线（硬障碍）；
- 8 邻域（0/45/90°）A\\* 迷宫搜索，转弯 / 过孔都计代价，octile 启发；
- 每个网络用 MST 拆成若干焊盘对，逐对布线；
- 枚举网络布线顺序，逐对硬障碍布线，取"评分最低 + 失败最少"的方案；
- 通孔焊盘的孔按 ``hole_clearance`` 膨胀成**过孔禁布区**，过孔不得贴孔；
  ``eda.route_grid`` 按实测 DRC 使用 11.8mil。

坐标系与单位
------------
对外的物理坐标一律用 **mil**；栅格索引由 :class:`GridSpec`
(``origin_x`` / ``origin_y`` / ``pitch``) 换算，只在内部使用。
层号沿用嘉立创 EDA：``TOP = 1``（顶层铜）、``BOTTOM = 2``（底层铜）。

各函数的分工
------------
- :func:`build_blocked` 把焊盘 / 走线 / 板边栅格化成 ``BlockedMap``；
- :func:`astar` 在栅格坐标系上做搜索，输入/输出都是 ``(i, j)`` 栅格索引；
- :func:`split_net_pairs` 用 MST 把多焊盘网络拆成焊盘对；
- :func:`route_all` 枚举网络顺序、逐对布线、评分；
- :func:`path_to_geometry` 把一条路径折线合并共线并抽出过孔。
"""
from __future__ import annotations

import heapq
import itertools
import math
from dataclasses import dataclass, field

from . import hole_rules as hr

TOP = 1
BOTTOM = 2
LAYERS = (TOP, BOTTOM)

MM_TO_MIL = 39.37007874015748

# 评分权重：参考调研 "score = 总长 + 12mm×过孔 + 0.5mm×拐弯 + 2mm×换层"（换算到 mil）。
VIA_PENALTY_MIL = 12.0 * MM_TO_MIL
TURN_PENALTY_MIL = 0.5 * MM_TO_MIL
LAYER_CHANGE_PENALTY_MIL = 2.0 * MM_TO_MIL
# 每个失败焊盘对的重罚，保证优先挑选失败更少的网络顺序。
FAIL_PENALTY_MIL = 1.0e6

_SQRT2 = math.sqrt(2.0)

# 8 邻域方向：(dx, dy, 是否对角)。
_DIRS = (
    (1, 0, False),
    (1, 1, True),
    (0, 1, False),
    (-1, 1, True),
    (-1, 0, False),
    (-1, -1, True),
    (0, -1, False),
    (1, -1, True),
)

# 板边障碍栅格化的规模上限；超过则退化为只封一圈边框，避免超大网格枚举。
_MAX_BAND_CELLS = 200_000


@dataclass
class GridSpec:
    """网格布线参数（长度单位 mil；``via_cost`` / ``turn_cost`` 为栅格代价单位）。"""

    origin_x: float = 0.0
    origin_y: float = 0.0
    pitch: float = 5.0
    width: float = 10.0
    clearance: float = 8.0
    via_cost: float = 50.0
    turn_cost: float = 2.0
    layer_pref: dict = field(default_factory=lambda: {TOP: "h", BOTTOM: "v"})
    # 焊盘缺省半径（mil）；同时用作默认板边距离（当 ``edge`` 未给出时）。
    pad_radius: float = 25.0
    # 板边安全距离（mil）；>0 时覆盖 pad_radius 作为板边距。
    edge: float = 0.0
    # 过孔禁放区：[(x, y, r)]，只限制换层过孔的落点，不阻挡走线。
    via_keepouts: tuple = ()
    # 过孔铜盘半径（mil）：换层时检查整个铜盘覆盖的格点是否让开障碍。
    via_radius: float = 12.0
    # 孔到孔净空（mil）：过孔孔边到焊盘孔边的最小距离；route_grid 默认 11.8mil。
    hole_clearance: float = hr.DEFAULT_HOLE_CLEARANCE
    # 过孔孔径（mil）：用于把焊盘孔膨胀成过孔禁布区。
    via_hole: float = hr.DEFAULT_VIA_HOLE
    # 是否按焊盘孔自动生成过孔禁布区（与 via_keepouts 取并集）。
    hole_keepout: bool = True


class BlockedCells(dict):
    """``{layer: set[(i, j)]}`` 的字典，附带 ``extents`` 记录可布线栅格范围。

    ``extents = (imin, imax, jmin, jmax)``（含端点）。``astar`` 会把范围外的
    栅格视为障碍，从而在不必逐格枚举的情况下封住板边以外的区域。
    """

    def __init__(self, *args, extents=None, via_blocked=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.extents = extents
        self.via_blocked = set(via_blocked or ())


@dataclass
class BlockedMap:
    """障碍栅格集合（按网络区分归属），支持为某个网络解析出可用障碍图。

    - ``static``：与网络无关的障碍（板边 + 无归属的外部走线/过孔）。
    - ``pads_by_net`` / ``tracks_by_net``：按网络归属的焊盘、已布铜线障碍。

    :meth:`for_net` 返回"当前网络可用"的 ``{layer: set}``：静态障碍 + 其它网络
    的焊盘/走线（**排除自身网络**，允许从自己的焊盘出发与到达）。
    """

    spec: GridSpec
    bounds: tuple
    layers: tuple
    static: dict
    pads_by_net: dict
    tracks_by_net: dict
    extents: tuple
    via_blocked: set = field(default_factory=set)

    def for_net(self, net) -> BlockedCells:
        out = {layer: set(self.static.get(layer, ())) for layer in self.layers}
        for other, per in self.pads_by_net.items():
            if other == net:
                continue
            for layer, cells in per.items():
                out.setdefault(layer, set()).update(cells)
        for other, per in self.tracks_by_net.items():
            if other == net:
                continue
            for layer, cells in per.items():
                out.setdefault(layer, set()).update(cells)
        return BlockedCells(out, extents=self.extents, via_blocked=self.via_blocked)

    def all_cells(self) -> BlockedCells:
        out = {layer: set(self.static.get(layer, ())) for layer in self.layers}
        for per in self.pads_by_net.values():
            for layer, cells in per.items():
                out.setdefault(layer, set()).update(cells)
        for per in self.tracks_by_net.values():
            for layer, cells in per.items():
                out.setdefault(layer, set()).update(cells)
        return BlockedCells(out, extents=self.extents, via_blocked=self.via_blocked)

    # —— 字典式便捷访问（等同于 all_cells，忽略网络归属）——
    def __getitem__(self, layer):
        return self.all_cells().get(layer, set())

    def get(self, layer, default=None):
        cells = self.all_cells().get(layer)
        if cells is not None:
            return cells
        return set() if default is None else default

    def __contains__(self, layer):
        return bool(self.all_cells().get(layer))

    def __iter__(self):
        return iter(self.all_cells())

    def keys(self):
        return self.all_cells().keys()

    def items(self):
        return self.all_cells().items()


# ---------------------------------------------------------------------------
# 坐标换算
# ---------------------------------------------------------------------------
def _to_grid(x: float, y: float, spec: GridSpec) -> tuple[int, int]:
    return (
        int(round((x - spec.origin_x) / spec.pitch)),
        int(round((y - spec.origin_y) / spec.pitch)),
    )


def _to_world(i: int, j: int, spec: GridSpec) -> tuple[float, float]:
    return (spec.origin_x + i * spec.pitch, spec.origin_y + j * spec.pitch)


def _norm_layers(spec: GridSpec) -> tuple:
    layers = tuple(sorted(spec.layer_pref)) if spec.layer_pref else LAYERS
    return layers or LAYERS


def _pref_axis(spec: GridSpec, layer):
    """返回该层首选方向：'h'（水平）、'v'（垂直）或 None（无偏好）。"""
    pref = (spec.layer_pref or {}).get(layer, "")
    pref = str(pref).lower()
    if pref.startswith("h"):
        return "h"
    if pref.startswith("v"):
        return "v"
    return None


def _norm_bounds(bounds):
    if bounds is None:
        return None
    if isinstance(bounds, dict):
        return (
            float(bounds["minx"]),
            float(bounds["miny"]),
            float(bounds["maxx"]),
            float(bounds["maxy"]),
        )
    vals = tuple(float(v) for v in bounds)
    if len(vals) != 4:
        raise ValueError("bounds 需为 (minx, miny, maxx, maxy) 或同名字典")
    return vals


def _pad_half(pad, spec: GridSpec) -> float:
    for key in ("half", "radius", "r"):
        if pad.get(key) is not None:
            return float(pad[key])
    if pad.get("size") is not None:
        return float(pad["size"]) / 2.0
    if pad.get("w") is not None:
        return float(pad["w"]) / 2.0
    return float(spec.pad_radius)


def _pad_layers(pad, layers: tuple) -> tuple:
    """焊盘所在层；未标注 / 未知层按通孔处理（封锁全部层）。"""
    layer = pad.get("layer")
    if layer in layers:
        return (layer,)
    return layers


def _track_layers(track, layers: tuple) -> tuple:
    layer = track.get("layer")
    if layer in layers:
        return (layer,)
    return layers


# ---------------------------------------------------------------------------
# 栅格化
# ---------------------------------------------------------------------------
def _raster_circle(center_x, center_y, radius, spec, target: dict, layers: tuple) -> None:
    """把半径 ``radius`` 的圆内所有栅格中心标记为障碍。"""
    radius = max(float(radius), 0.0)
    r2 = radius * radius
    imin = int(math.floor((center_x - radius - spec.origin_x) / spec.pitch))
    imax = int(math.ceil((center_x + radius - spec.origin_x) / spec.pitch))
    jmin = int(math.floor((center_y - radius - spec.origin_y) / spec.pitch))
    jmax = int(math.ceil((center_y + radius - spec.origin_y) / spec.pitch))
    for i in range(imin, imax + 1):
        gx = spec.origin_x + i * spec.pitch
        dx = gx - center_x
        for j in range(jmin, jmax + 1):
            gy = spec.origin_y + j * spec.pitch
            dy = gy - center_y
            if dx * dx + dy * dy <= r2:
                for layer in layers:
                    target.setdefault(layer, set()).add((i, j))


def _dist_point_segment(px, py, x1, y1, x2, y2) -> float:
    dx = x2 - x1
    dy = y2 - y1
    seg2 = dx * dx + dy * dy
    if seg2 == 0.0:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / seg2
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _raster_segment(x1, y1, x2, y2, radius, spec, target: dict, layers: tuple) -> None:
    """把离线段距离 <= radius 的所有栅格中心标记为障碍。"""
    radius = max(float(radius), 0.0)
    imin = int(math.floor((min(x1, x2) - radius - spec.origin_x) / spec.pitch))
    imax = int(math.ceil((max(x1, x2) + radius - spec.origin_x) / spec.pitch))
    jmin = int(math.floor((min(y1, y2) - radius - spec.origin_y) / spec.pitch))
    jmax = int(math.ceil((max(y1, y2) + radius - spec.origin_y) / spec.pitch))
    for i in range(imin, imax + 1):
        gx = spec.origin_x + i * spec.pitch
        for j in range(jmin, jmax + 1):
            gy = spec.origin_y + j * spec.pitch
            if _dist_point_segment(gx, gy, x1, y1, x2, y2) <= radius:
                for layer in layers:
                    target.setdefault(layer, set()).add((i, j))


def _add_boundary(static: dict, spec: GridSpec, bounds, layers: tuple) -> tuple:
    """封锁板边带，返回可布线栅格范围 ``(imin, imax, jmin, jmax)``。"""
    minx, miny, maxx, maxy = bounds
    margin = spec.edge if (spec.edge and spec.edge > 0) else spec.pad_radius
    imin = int(math.ceil((minx - spec.origin_x) / spec.pitch))
    imax = int(math.floor((maxx - spec.origin_x) / spec.pitch))
    jmin = int(math.ceil((miny - spec.origin_y) / spec.pitch))
    jmax = int(math.floor((maxy - spec.origin_y) / spec.pitch))
    if imin > imax or jmin > jmax:
        return (imin, imax, jmin, jmax)

    # 板边带所在的栅格索引阈值。
    blo_i = int(math.floor((minx + margin - spec.origin_x) / spec.pitch))
    bhi_i = int(math.ceil((maxx - margin - spec.origin_x) / spec.pitch))
    blo_j = int(math.floor((miny + margin - spec.origin_y) / spec.pitch))
    bhi_j = int(math.ceil((maxy - margin - spec.origin_y) / spec.pitch))

    area = (imax - imin + 1) * (jmax - jmin + 1)
    if area <= _MAX_BAND_CELLS:
        for i in range(imin, imax + 1):
            for j in range(jmin, jmax + 1):
                if i <= blo_i or i >= bhi_i or j <= blo_j or j >= bhi_j:
                    for layer in layers:
                        static.setdefault(layer, set()).add((i, j))
    else:
        # 超大网格：只封最外一圈，范围外由 extents 拦截。
        for i in range(imin, imax + 1):
            for j in (jmin, jmax):
                for layer in layers:
                    static.setdefault(layer, set()).add((i, j))
        for j in range(jmin, jmax + 1):
            for i in (imin, imax):
                for layer in layers:
                    static.setdefault(layer, set()).add((i, j))
    return (imin, imax, jmin, jmax)


def build_blocked(pads_by_net, extra_tracks, bounds, spec: GridSpec) -> BlockedMap:
    """把焊盘 / 走线 / 板边栅格化成障碍图。

    参数
    ----
    pads_by_net : {net: [ {x, y, layer?, half?/radius?/size?/w?}, ... ]}
        每个网络的焊盘。缺少尺寸字段时用 ``spec.pad_radius`` 作为半径；
        缺少 ``layer`` 视为通孔（封锁全部层）。
    extra_tracks : list[dict]
        额外障碍，支持两种：
        * 线段 ``{x1, y1, x2, y2, w?, layer?, net?}``；
        * 过孔/点 ``{x, y, radius?, layer?, net?}``。
        带 ``net`` 的会按网络归属，从而不会阻挡同网络自身布线。
    bounds : (minx, miny, maxx, maxy) | dict | None
        板框；None 时按焊盘包围盒自动外扩。
    spec : GridSpec

    障碍膨胀公式（对其它网络而言）：``w/2 + clearance + foreign_half``，
    其中 ``w = spec.width``，``foreign_half`` 为对方焊盘/走线半宽。
    注意：**自身网络**的焊盘不构成障碍——需用 :meth:`BlockedMap.for_net`
    按网络解析后再交给 :func:`astar`。
    """
    layers = _norm_layers(spec)

    norm_bounds = _norm_bounds(bounds)
    if norm_bounds is None:
        all_pads = [p for pads in pads_by_net.values() for p in pads]
        if all_pads:
            margin = spec.pad_radius + 20.0 * spec.pitch
            norm_bounds = (
                min(p["x"] for p in all_pads) - margin,
                min(p["y"] for p in all_pads) - margin,
                max(p["x"] for p in all_pads) + margin,
                max(p["y"] for p in all_pads) + margin,
            )
        else:
            norm_bounds = (0.0, 0.0, 10.0 * spec.pitch, 10.0 * spec.pitch)

    static: dict = {}
    extents = _add_boundary(static, spec, norm_bounds, layers)

    tracks_by_net: dict = {}
    base_halo = spec.width / 2.0 + spec.clearance
    for track in extra_tracks or []:
        net = track.get("net")
        target = static if net is None else tracks_by_net.setdefault(net, {})
        t_layers = _track_layers(track, layers)
        if all(k in track for k in ("x1", "y1", "x2", "y2")):
            half = float(track.get("w", spec.width)) / 2.0
            _raster_segment(
                float(track["x1"]),
                float(track["y1"]),
                float(track["x2"]),
                float(track["y2"]),
                base_halo + half,
                spec,
                target,
                t_layers,
            )
        elif "x" in track and "y" in track:
            half = float(track.get("radius", track.get("half", spec.pad_radius)))
            _raster_circle(
                float(track["x"]),
                float(track["y"]),
                base_halo + half,
                spec,
                target,
                t_layers,
            )

    pads_map: dict = {}
    for net, pads in pads_by_net.items():
        per = pads_map.setdefault(net, {})
        for pad in pads:
            half = _pad_half(pad, spec)
            _raster_circle(
                float(pad["x"]),
                float(pad["y"]),
                base_halo + half,
                spec,
                per,
                _pad_layers(pad, layers),
            )

    # 过孔禁布区 = 显式 via_keepouts ∪ 由焊盘孔自动生成的圆。
    # 半径 = 焊盘孔半径 + hole_clearance + 过孔孔半径，落在区内即视为孔到孔不达标。
    keepouts = list(getattr(spec, "via_keepouts", ()) or ())
    if getattr(spec, "hole_keepout", True):
        for per_pads in pads_by_net.values():
            keepouts.extend(
                hr.build_via_keepouts(
                    per_pads,
                    hole_clearance=spec.hole_clearance,
                    via_hole=spec.via_hole,
                )
            )
        for track in extra_tracks or []:
            hole_r = track.get("hole_r")
            if hole_r and track.get("x") is not None and track.get("y") is not None:
                keepouts.append(
                    (
                        float(track["x"]),
                        float(track["y"]),
                        float(hole_r) + float(spec.hole_clearance) + float(spec.via_hole) / 2.0,
                    )
                )
    via_blocked = set()
    if keepouts:
        _tmp = {0: set()}
        for kx, ky, kr in keepouts:
            _raster_circle(float(kx), float(ky), float(kr), spec, _tmp, (0,))
        via_blocked = _tmp[0]

    return BlockedMap(
        spec=spec,
        bounds=norm_bounds,
        layers=layers,
        static=static,
        pads_by_net=pads_map,
        tracks_by_net=tracks_by_net,
        extents=extents,
        via_blocked=via_blocked,
    )


# ---------------------------------------------------------------------------
# 分网络：MST 拆焊盘对
# ---------------------------------------------------------------------------
def split_net_pairs(pads):
    """用最小生成树（Prim）把同一网络的焊盘拆成 ``[(padA, padB), ...]``。

    返回的焊盘对只覆盖 MST 的 ``n-1`` 条边，避免同一网络过度布线；
    输入的焊盘列表不会被修改，返回的是原字典对象引用。
    """
    pads = list(pads)
    n = len(pads)
    if n <= 1:
        return []

    used = [False] * n
    used[0] = True
    dist = [float("inf")] * n
    parent = [0] * n
    for k in range(1, n):
        dx = pads[k]["x"] - pads[0]["x"]
        dy = pads[k]["y"] - pads[0]["y"]
        dist[k] = dx * dx + dy * dy
        parent[k] = 0

    pairs = []
    for _ in range(n - 1):
        best = -1
        best_d = float("inf")
        for k in range(n):
            if not used[k] and dist[k] < best_d:
                best_d = dist[k]
                best = k
        if best < 0:
            break
        used[best] = True
        pairs.append((pads[parent[best]], pads[best]))
        bx = pads[best]["x"]
        by = pads[best]["y"]
        for k in range(n):
            if not used[k]:
                dx = pads[k]["x"] - bx
                dy = pads[k]["y"] - by
                d = dx * dx + dy * dy
                if d < dist[k]:
                    dist[k] = d
                    parent[k] = best
    return pairs


# ---------------------------------------------------------------------------
# A* 搜索（栅格坐标系）
# ---------------------------------------------------------------------------
def _octile(a, b) -> float:
    dx = abs(a[0] - b[0])
    dy = abs(a[1] - b[1])
    return (dx + dy) + (_SQRT2 - 2.0) * min(dx, dy)


def _reconstruct(prev: dict, state) -> list:
    chain = [state]
    while state in prev:
        state = prev[state]
        chain.append(state)
    chain.reverse()
    out = []
    for i, j, layer, _direction in chain:
        node = (i, j, layer)
        if out and out[-1] == node:
            continue
        out.append(node)
    return out


def astar(
    start,
    goal,
    blocked,
    spec: GridSpec,
    layer=TOP,
    *,
    goal_layer=None,
    max_expand: int = 2_000_000,
):
    """8 邻域 A\\* 迷宫搜索。

    参数
    ----
    start, goal : (i, j)
        栅格索引（不是物理坐标）。
    blocked : BlockedCells | BlockedMap | dict
        ``{layer: set[(i, j)]}``；``BlockedMap`` 会按"全部网络"展开。
    spec : GridSpec
        提供 ``via_cost`` / ``turn_cost`` / ``layer_pref`` / 层集合。
    layer : 起始层。
    goal_layer : 可选目标层；若给出，路径必须在**真实换层**后到达该层。

    返回
    ----
    list[(i, j, layer)] | None
        路径节点序列（含端点）；无法连通返回 ``None``。

    代价
    ----
    直走 1、对角 √2；换方向叠加 ``turn_cost``；换层（过孔）叠加 ``via_cost``；
    与层首选方向垂直的移动代价 ×2；启发用 octile 距离（可采纳）。
    """
    if isinstance(blocked, BlockedMap):
        blocked = blocked.all_cells()

    layers = _norm_layers(spec)
    if layer not in layers:
        layer = layers[0]
    if goal_layer not in layers:
        goal_layer = None

    s = (int(start[0]), int(start[1]))
    g = (int(goal[0]), int(goal[1]))
    extents = getattr(blocked, "extents", None)
    if extents is None:
        # 没有板框信息时，用一个围绕起终点的搜索包络兜底，避免在
        # 无边界栅格上无限扩散（正常使用会传入带 extents 的 BlockedMap）。
        span = abs(g[0] - s[0]) + abs(g[1] - s[1])
        margin = max(64, 4 * span)
        extents = (
            min(s[0], g[0]) - margin,
            max(s[0], g[0]) + margin,
            min(s[1], g[1]) - margin,
            max(s[1], g[1]) + margin,
        )

    def out_of_board(cell) -> bool:
        if extents is None:
            return False
        imin, imax, jmin, jmax = extents
        i, j = cell
        return i < imin or i > imax or j < jmin or j > jmax

    def is_blocked(cell, lyr) -> bool:
        # 端点属于自身网络焊盘，始终视为自由。
        if cell == s or cell == g:
            return False
        if out_of_board(cell):
            return True
        return cell in blocked.get(lyr, ())

    start_state = (s[0], s[1], layer, -1)
    best = {start_state: 0.0}
    counter = itertools.count()
    heap = [(_octile(s, g), next(counter), start_state, 0.0)]
    prev: dict = {}

    while heap:
        _f, _tie, state, g_cost = heapq.heappop(heap)
        if g_cost > best.get(state, float("inf")) + 1e-9:
            continue
        i, j, lyr, incoming = state
        if (i, j) == g and (goal_layer is None or lyr == goal_layer):
            return _reconstruct(prev, state)
        if len(best) > max_expand:
            break

        # —— 同层 8 邻域移动 ——
        for ndir, (dx, dy, diagonal) in enumerate(_DIRS):
            nxt = (i + dx, j + dy)
            if is_blocked(nxt, lyr):
                continue
            if diagonal and is_blocked((i + dx, j), lyr) and is_blocked((i, j + dy), lyr):
                # 禁止从两个被堵的正交格之间斜穿（防切角）。
                continue

            step = _SQRT2 if diagonal else 1.0
            axis = _pref_axis(spec, lyr)
            if axis == "h" and dx == 0 and dy != 0:
                step *= 2.0
            elif axis == "v" and dy == 0 and dx != 0:
                step *= 2.0
            if incoming != -1 and ndir != incoming:
                step += spec.turn_cost

            new_cost = g_cost + step
            new_state = (nxt[0], nxt[1], lyr, ndir)
            if new_cost + 1e-9 < best.get(new_state, float("inf")):
                best[new_state] = new_cost
                prev[new_state] = state
                heapq.heappush(
                    heap,
                    (new_cost + _octile(nxt, g), next(counter), new_state, new_cost),
                )

        # —— 换层（过孔）——
        for other_layer in layers:
            if other_layer == lyr:
                continue
            if is_blocked((i, j), other_layer):
                continue
            if (i, j) in getattr(blocked, "via_blocked", ()):
                continue  # 过孔禁放区（孔到孔净空）
            new_cost = g_cost + spec.via_cost
            new_state = (i, j, other_layer, -1)
            if new_cost + 1e-9 < best.get(new_state, float("inf")):
                best[new_state] = new_cost
                prev[new_state] = state
                heapq.heappush(
                    heap,
                    (new_cost + _octile((i, j), g), next(counter), new_state, new_cost),
                )

    return None


# ---------------------------------------------------------------------------
# 路径 → 几何
# ---------------------------------------------------------------------------
def astar_world(start_world, goal_world, blocked, spec: GridSpec, layer=TOP, *, max_expand: int = 2_000_000):
    """Run :func:`astar` between two **world** points and keep exact endpoints.

    ``astar`` works on integer grid indices, so a naive conversion snaps the
    endpoints onto the nearest lattice node.  That leaves a tiny gap between the
    drawn copper and the real pad/track it was meant to touch, which EasyEDA
    reports as ``No Connection``.  This helper snaps the search itself to the
    lattice but then *replaces* the first/last node with the exact world
    coordinates (and appends the goal layer when it differs), so the produced
    geometry actually terminates on the requested anchor.

    Parameters
    ----------
    start_world, goal_world : (x, y[, layer]) in mil.
    blocked : BlockedCells | BlockedMap | dict  (same meaning as :func:`astar`).
    layer : search/starting layer (defaults to ``TOP``).

    Returns
    -------
    list[(x, y, layer)] | None  -- world-coordinate path with exact endpoints.
    """
    s = _to_grid(float(start_world[0]), float(start_world[1]), spec)
    g = _to_grid(float(goal_world[0]), float(goal_world[1]), spec)

    start_layer = int(start_world[2]) if len(start_world) >= 3 and start_world[2] in LAYERS else layer
    if start_layer not in _norm_layers(spec):
        start_layer = layer
    goal_layer = int(goal_world[2]) if len(goal_world) >= 3 and goal_world[2] in LAYERS else None
    if goal_layer not in _norm_layers(spec):
        goal_layer = None

    grid_path = astar(
        s,
        g,
        blocked,
        spec,
        start_layer,
        goal_layer=goal_layer,
        max_expand=max_expand,
    )
    if grid_path is None:
        return None
    if goal_layer is None:
        goal_layer = grid_path[-1][2]
    elif grid_path[-1][2] != goal_layer:
        return None

    world = [(_to_world(i, j, spec)[0], _to_world(i, j, spec)[1], lyr) for i, j, lyr in grid_path]
    if world and world[0][2] == start_layer:
        world[0] = (float(start_world[0]), float(start_world[1]), start_layer)
    else:
        world.insert(0, (float(start_world[0]), float(start_world[1]), start_layer))
    world[-1] = (float(goal_world[0]), float(goal_world[1]), goal_layer)

    deduped = []
    for point in world:
        if deduped and abs(deduped[-1][0] - point[0]) < 1e-9 and abs(deduped[-1][1] - point[1]) < 1e-9 and deduped[-1][2] == point[2]:
            continue
        deduped.append(point)
    return deduped


def _flush_run(run: list, segments: list) -> None:
    """把一段同层折线合并共线后写入 ``segments``。"""
    if len(run) < 2:
        return
    cur_start = run[0]
    cur_dir = None
    prev = run[0]
    for point in run[1:]:
        dx = point[0] - prev[0]
        dy = point[1] - prev[1]
        length = math.hypot(dx, dy)
        if length < 1e-12:
            prev = point
            continue
        direction = (dx / length, dy / length)
        if cur_dir is None:
            cur_dir = direction
            prev = point
            continue
        cross = cur_dir[0] * direction[1] - cur_dir[1] * direction[0]
        dot = cur_dir[0] * direction[0] + cur_dir[1] * direction[1]
        if abs(cross) < 1e-9 and dot > 0.0:
            prev = point
            continue
        if math.hypot(prev[0] - cur_start[0], prev[1] - cur_start[1]) > 1e-12:
            segments.append(
                {
                    "layer": cur_start[2],
                    "x1": cur_start[0],
                    "y1": cur_start[1],
                    "x2": prev[0],
                    "y2": prev[1],
                }
            )
        cur_start = prev
        cur_dir = direction
        prev = point
    if math.hypot(prev[0] - cur_start[0], prev[1] - cur_start[1]) > 1e-12:
        segments.append(
            {
                "layer": cur_start[2],
                "x1": cur_start[0],
                "y1": cur_start[1],
                "x2": prev[0],
                "y2": prev[1],
            }
        )


def _as_point(point) -> tuple:
    if isinstance(point, dict):
        return (float(point["x"]), float(point["y"]), int(point.get("layer", TOP)))
    if len(point) >= 3:
        return (float(point[0]), float(point[1]), int(point[2]))
    return (float(point[0]), float(point[1]), TOP)


def path_to_geometry(path) -> dict:
    """把一条路径折线转成几何：合并共线线段，抽出过孔。

    参数
    ----
    path : list
        物理坐标点 ``(x, y, layer)`` 或 ``{x, y, layer}`` 的序列（mil）。

    返回
    ----
    dict
        ``{"segments": [{"layer", "x1", "y1", "x2", "y2"}], "vias": [{"x", "y"}]}``
    """
    points = []
    for raw in path or []:
        x, y, lyr = _as_point(raw)
        if points and abs(points[-1][0] - x) < 1e-9 and abs(points[-1][1] - y) < 1e-9 and points[-1][2] == lyr:
            continue
        points.append((x, y, lyr))

    segments: list = []
    vias: list = []
    if not points:
        return {"segments": segments, "vias": vias}

    run = [points[0]]
    for prev, cur in zip(points, points[1:]):
        if cur[2] == prev[2]:
            run.append(cur)
        else:
            _flush_run(run, segments)
            vias.append({"x": prev[0], "y": prev[1]})
            run = [cur]
    _flush_run(run, segments)
    return {"segments": segments, "vias": vias}


def _count_turns(path) -> int:
    """统计路径内的拐弯数（同层方向变化；换层处不计拐弯）。"""
    turns = 0
    prev_dir = None
    for a, b in zip(path, path[1:]):
        if a[2] != b[2]:
            prev_dir = None
            continue
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        if dx == 0 and dy == 0:
            continue
        angle = math.atan2(dy, dx)
        if prev_dir is not None and abs(angle - prev_dir) > 1e-6:
            turns += 1
        prev_dir = angle
    return turns


# ---------------------------------------------------------------------------
# 整体布线
# ---------------------------------------------------------------------------
def _pad_ref(pad) -> dict:
    ref = {"x": pad.get("x"), "y": pad.get("y")}
    if "num" in pad:
        ref["num"] = pad["num"]
    if "layer" in pad:
        ref["layer"] = pad["layer"]
    return ref


def _net_orders(nets, pads_by_net, max_orders: int) -> list:
    """枚举/构造网络布线顺序；网络数少时全排列，多时取启发式子集。"""
    nets = sorted(nets)
    n = len(nets)
    if n == 0:
        return [()]
    total = math.factorial(n)
    if total <= max_orders:
        return list(itertools.permutations(nets))

    def centroid(net, axis):
        pads = pads_by_net.get(net) or []
        if not pads:
            return 0.0
        return sum(p[axis] for p in pads) / len(pads)

    seen = set()
    orders = []

    def add(seq):
        key = tuple(seq)
        if key not in seen:
            seen.add(key)
            orders.append(key)

    add(sorted(nets, key=lambda x: (-len(pads_by_net.get(x) or []), x)))
    add(sorted(nets, key=lambda x: (len(pads_by_net.get(x) or []), x)))
    add(nets)
    add(list(reversed(nets)))
    add(sorted(nets, key=lambda x: (centroid(x, "x"), centroid(x, "y"), x)))
    add(sorted(nets, key=lambda x: (centroid(x, "y"), centroid(x, "x"), x)))
    k = 1
    while len(orders) < max_orders and k < n:
        add(nets[k:] + nets[:k])
        k += 1
    return orders[:max_orders]


def _route_order(pads_by_net, order, spec, bounds, base_extra, layer, max_expand) -> dict:
    """按给定网络顺序做一次完整的硬障碍顺序布线，返回该顺序的结果与评分。"""
    dynamic_extra = list(base_extra)
    routes = {}
    failed = []
    total_turns = 0
    total_length = 0.0
    via_count = 0

    for net in order:
        pads = pads_by_net.get(net) or []
        routes[net] = {"segments": [], "vias": []}
        if len(pads) < 2:
            continue

        # 当前网络可用的障碍图：静态障碍 + 其它网络焊盘/走线（排除自身网络）。
        blocked = build_blocked(pads_by_net, dynamic_extra, bounds, spec).for_net(net)
        for pad_a, pad_b in split_net_pairs(pads):
            start = _to_grid(pad_a["x"], pad_a["y"], spec)
            goal = _to_grid(pad_b["x"], pad_b["y"], spec)
            start_layer = pad_a.get("layer") if pad_a.get("layer") in LAYERS else layer
            goal_layer = pad_b.get("layer") if pad_b.get("layer") in LAYERS else None
            grid_path = astar(
                start,
                goal,
                blocked,
                spec,
                start_layer,
                goal_layer=goal_layer,
                max_expand=max_expand,
            )
            if grid_path is None:
                failed.append(
                    {"net": net, "pair": (_pad_ref(pad_a), _pad_ref(pad_b)), "reason": "no_path"}
                )
                continue

            world_path = [(_to_world(i, j, spec)[0], _to_world(i, j, spec)[1], lyr) for i, j, lyr in grid_path]
            geometry = path_to_geometry(world_path)
            routes[net]["segments"].extend(geometry["segments"])
            routes[net]["vias"].extend(geometry["vias"])
            total_turns += _count_turns(world_path)
            via_count += len(geometry["vias"])
            total_length += sum(
                math.hypot(seg["x2"] - seg["x1"], seg["y2"] - seg["y1"])
                for seg in geometry["segments"]
            )

            # 本对布线成为后续网络的硬障碍；标注 net 便于同网络复用（不互相阻挡）。
            for seg in geometry["segments"]:
                dynamic_extra.append(
                    {
                        "net": net,
                        "layer": seg["layer"],
                        "x1": seg["x1"],
                        "y1": seg["y1"],
                        "x2": seg["x2"],
                        "y2": seg["y2"],
                        "w": spec.width,
                    }
                )
            for via in geometry["vias"]:
                dynamic_extra.append(
                    {
                        "net": net,
                        "x": via["x"],
                        "y": via["y"],
                        "radius": 12.0,
                        "hole_r": spec.via_hole / 2.0,
                    }
                )

    score = (
        total_length
        + via_count * VIA_PENALTY_MIL
        + total_turns * TURN_PENALTY_MIL
        + via_count * LAYER_CHANGE_PENALTY_MIL
        + len(failed) * FAIL_PENALTY_MIL
    )
    return {
        "routes": routes,
        "failed": failed,
        "score": score,
        "order": list(order),
        "total_length": total_length,
        "via_count": via_count,
        "turn_count": total_turns,
        "layer_changes": via_count,
        "fail_count": len(failed),
    }


def route_all(
    pads_by_net,
    spec: GridSpec,
    *,
    bounds=None,
    extra_tracks=None,
    layer=TOP,
    max_orders: int = 24,
    max_expand: int = 2_000_000,
) -> dict:
    """枚举网络顺序、逐对硬障碍布线，返回评分最低的方案。

    参数
    ----
    pads_by_net : {net: [pads]}
    spec : GridSpec
    bounds : 板框；None 时按焊盘包围盒自动外扩。
    extra_tracks : 预先存在的障碍（其它网络走线/过孔），格式见 :func:`build_blocked`。
    layer : 起始层。
    max_orders : 最多尝试的网络顺序数（4 网络时为 24 个全排列）。

    返回
    ----
    dict
        ``{"routes": {net: {"segments", "vias"}}, "failed": [...], "score": float, ...}``
        ``score`` 越低越好；另有 ``order`` / ``total_length`` / ``via_count`` 等辅助字段。
    """
    nets = [net for net, pads in pads_by_net.items() if pads]
    if bounds is None:
        all_pads = [p for pads in pads_by_net.values() for p in pads]
        if all_pads:
            margin = spec.pad_radius + 20.0 * spec.pitch
            bounds = (
                min(p["x"] for p in all_pads) - margin,
                min(p["y"] for p in all_pads) - margin,
                max(p["x"] for p in all_pads) + margin,
                max(p["y"] for p in all_pads) + margin,
            )
        else:
            bounds = (0.0, 0.0, 10.0 * spec.pitch, 10.0 * spec.pitch)

    base_extra = list(extra_tracks or [])

    if not nets:
        return {"routes": {}, "failed": [], "score": 0.0, "order": []}

    best = None
    for order in _net_orders(nets, pads_by_net, max_orders):
        result = _route_order(pads_by_net, order, spec, bounds, base_extra, layer, max_expand)
        if best is None or result["score"] < best["score"] - 1e-9:
            best = result

    # 保证结果覆盖所有输入网络（含少于 2 个焊盘、无需布线的网络）。
    for net in pads_by_net:
        best["routes"].setdefault(net, {"segments": [], "vias": []})
    return best


__all__ = [
    "TOP",
    "BOTTOM",
    "LAYERS",
    "GridSpec",
    "BlockedCells",
    "BlockedMap",
    "build_blocked",
    "split_net_pairs",
    "astar",
    "astar_world",
    "path_to_geometry",
    "route_all",
]
