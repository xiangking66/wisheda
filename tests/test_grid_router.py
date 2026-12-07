"""纯 Python 网格 A* 布线核心测试（不接触 EasyEDA / 无第三方依赖）。"""
import math
import unittest

from wisheda.agent.grid_router import (
    BOTTOM,
    TOP,
    GridSpec,
    astar,
    astar_world,
    build_blocked,
    path_to_geometry,
    route_all,
    split_net_pairs,
)


def _dist_point_segment(px, py, x1, y1, x2, y2):
    dx = x2 - x1
    dy = y2 - y1
    seg2 = dx * dx + dy * dy
    if seg2 == 0:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / seg2
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


class GridSpecTest(unittest.TestCase):
    def test_required_fields_and_defaults(self):
        spec = GridSpec()
        self.assertEqual(spec.origin_x, 0.0)
        self.assertEqual(spec.origin_y, 0.0)
        self.assertGreater(spec.pitch, 0)
        self.assertEqual(spec.layer_pref[TOP], "h")
        self.assertEqual(spec.layer_pref[BOTTOM], "v")
        self.assertEqual(spec.pad_radius, 25.0)
        # 可通过关键字覆盖
        custom = GridSpec(pitch=10, width=20, clearance=8, via_cost=60, turn_cost=3)
        self.assertEqual(custom.pitch, 10)
        self.assertEqual(custom.via_cost, 60)


class SplitNetPairsTest(unittest.TestCase):
    def test_empty_and_single(self):
        self.assertEqual(split_net_pairs([]), [])
        self.assertEqual(split_net_pairs([{"x": 0, "y": 0}]), [])

    def test_collinear_pairs_span_total_length(self):
        pads = [{"x": 0, "y": 0}, {"x": 10, "y": 0}, {"x": 30, "y": 0}]
        pairs = split_net_pairs(pads)
        self.assertEqual(len(pairs), 2)
        total = sum(math.hypot(a["x"] - b["x"], a["y"] - b["y"]) for a, b in pairs)
        self.assertAlmostEqual(total, 30.0)
        # 输入未被修改
        self.assertEqual(len(pads), 3)

    def test_square_mst_is_minimal_and_connected(self):
        pads = [{"x": 0, "y": 0}, {"x": 10, "y": 0}, {"x": 0, "y": 10}, {"x": 10, "y": 10}]
        pairs = split_net_pairs(pads)
        self.assertEqual(len(pairs), 3)
        total = sum(math.hypot(a["x"] - b["x"], a["y"] - b["y"]) for a, b in pairs)
        self.assertAlmostEqual(total, 30.0)

        # 并查集校验：n-1 条边连通所有焊盘（无环）
        index = {id(p): k for k, p in enumerate(pads)}
        parent = list(range(len(pads)))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for a, b in pairs:
            ra, rb = find(index[id(a)]), find(index[id(b)])
            self.assertNotEqual(ra, rb)
            parent[ra] = rb
        self.assertEqual(len({find(k) for k in range(len(pads))}), 1)


class BuildBlockedTest(unittest.TestCase):
    def setUp(self):
        self.spec = GridSpec(origin_x=0, origin_y=0, pitch=10, width=10, clearance=6, pad_radius=20)

    def test_foreign_pad_blocked_own_pad_free_for_net(self):
        pads_by_net = {"A": [{"x": 0, "y": 0}], "B": [{"x": 100, "y": 0}]}
        bm = build_blocked(pads_by_net, [], (-200, -200, 300, 300), self.spec)

        blocked_a = bm.for_net("A")
        # B 的焊盘（含膨胀）对 A 构成障碍
        self.assertIn((10, 0), blocked_a[TOP])
        # A 自己的焊盘对 A 不构成障碍
        self.assertNotIn((0, 0), blocked_a[TOP])
        # 但全量障碍图里包含 A 的焊盘
        self.assertIn((0, 0), bm.all_cells()[TOP])

    def test_extra_segment_blocks_only_its_layer(self):
        tracks = [{"x1": 0, "y1": 0, "x2": 100, "y2": 0, "w": 10, "layer": TOP}]
        bm = build_blocked({}, tracks, (-200, -200, 300, 300), self.spec)
        self.assertIn((5, 0), bm.static[TOP])
        self.assertNotIn((5, 0), bm.static.get(BOTTOM, set()))

    def test_boundary_band_blocks_edge_keeps_center(self):
        bm = build_blocked({}, [], (-100, -100, 100, 100), self.spec)
        cells = bm.all_cells()[TOP]
        # 靠近板边（距边 < pad_radius=20）的栅格被封锁
        self.assertIn((8, 0), cells)
        self.assertIn((-8, 0), cells)
        # 板中心自由
        self.assertNotIn((0, 0), cells)

    def test_dict_like_access_matches_all_cells(self):
        pads_by_net = {"A": [{"x": 0, "y": 0}]}
        bm = build_blocked(pads_by_net, [], (-200, -200, 300, 300), self.spec)
        self.assertEqual(bm[TOP], bm.all_cells()[TOP])
        self.assertIn(TOP, bm.keys())

    def test_net_owned_track_excluded_from_own_net(self):
        tracks = [{"x1": 0, "y1": 0, "x2": 100, "y2": 0, "w": 10, "layer": TOP, "net": "A"}]
        bm = build_blocked({}, tracks, (-200, -200, 300, 300), self.spec)
        # A 自己的走线不阻挡 A，但会阻挡 B
        self.assertNotIn((5, 0), bm.for_net("A").get(TOP, set()))
        self.assertIn((5, 0), bm.for_net("B").get(TOP, set()))


class AStarTest(unittest.TestCase):
    def setUp(self):
        self.spec = GridSpec(pitch=10, width=10, clearance=4, via_cost=50, turn_cost=2)
        self.empty = {TOP: set(), BOTTOM: set()}

    def test_straight_path(self):
        path = astar((0, 0), (10, 0), self.empty, self.spec, TOP)
        self.assertIsNotNone(path)
        self.assertEqual(path[0], (0, 0, TOP))
        self.assertEqual(path[-1], (10, 0, TOP))
        self.assertTrue(all(layer == TOP for _, _, layer in path))
        # 直走代价最低，路径应逐格向东
        xs = [i for i, _, _ in path]
        self.assertEqual(xs, sorted(xs))

    def test_avoids_obstacle_wall(self):
        wall = {(5, j) for j in range(-6, 6)}
        blocked = {TOP: wall, BOTTOM: set()}
        path = astar((0, 0), (10, 0), blocked, self.spec, TOP)
        self.assertIsNotNone(path)
        for node in path:
            self.assertNotIn((node[0], node[1]), wall)
        # 必须绕过墙（到 |y|>=6）
        self.assertTrue(any(abs(j) >= 6 for _, j, _ in path))

    def test_layer_change_uses_via(self):
        wall = {(5, j) for j in range(-1000, 1001)}
        blocked = {TOP: wall, BOTTOM: set()}
        path = astar((0, 0), (10, 0), blocked, self.spec, TOP)
        self.assertIsNotNone(path)
        layers = {layer for _, _, layer in path}
        self.assertEqual(layers, {TOP, BOTTOM})
        # 顶层无法穿过，必须过孔下到底层
        self.assertIn(BOTTOM, layers)

    def test_no_path_when_enclosed(self):
        ring = {(1, 1), (1, 2), (1, 3), (2, 1), (2, 3), (3, 1), (3, 2), (3, 3)}
        blocked = {TOP: set(ring), BOTTOM: set(ring)}
        path = astar((0, 0), (2, 2), blocked, self.spec, TOP)
        self.assertIsNone(path)

    def test_diagonal_does_not_cut_corner(self):
        blocked = {TOP: {(1, 0), (0, 1)}, BOTTOM: set()}
        path = astar((0, 0), (1, 1), blocked, self.spec, TOP)
        self.assertIsNotNone(path)
        # 第一跳不能直接斜穿到目标（两侧都被堵）
        self.assertNotEqual(path[1], (1, 1, TOP))


class PathToGeometryTest(unittest.TestCase):
    def test_merges_collinear_segments(self):
        geo = path_to_geometry([(0, 0, TOP), (10, 0, TOP), (20, 0, TOP), (20, 10, TOP)])
        self.assertEqual(len(geo["segments"]), 2)
        first, second = geo["segments"]
        self.assertEqual((first["x1"], first["y1"], first["x2"], first["y2"]), (0, 0, 20, 0))
        self.assertEqual((second["x1"], second["y1"], second["x2"], second["y2"]), (20, 0, 20, 10))
        self.assertEqual(geo["vias"], [])

    def test_extracts_via_on_layer_change(self):
        geo = path_to_geometry([(0, 0, TOP), (10, 0, TOP), (10, 0, BOTTOM), (10, 20, BOTTOM)])
        self.assertEqual(len(geo["segments"]), 2)
        self.assertEqual(len(geo["vias"]), 1)
        self.assertEqual(geo["vias"][0], {"x": 10, "y": 0})

    def test_single_point_and_dict_input(self):
        self.assertEqual(path_to_geometry([(0, 0, TOP)]), {"segments": [], "vias": []})
        geo = path_to_geometry([{"x": 0, "y": 0, "layer": TOP}, {"x": 10, "y": 10, "layer": TOP}])
        self.assertEqual(len(geo["segments"]), 1)
        seg = geo["segments"][0]
        self.assertEqual((seg["x1"], seg["y1"], seg["x2"], seg["y2"]), (0, 0, 10, 10))


class RouteAllTest(unittest.TestCase):
    def setUp(self):
        self.spec = GridSpec(
            origin_x=0, origin_y=0, pitch=10, width=10, clearance=6,
            via_cost=50, turn_cost=2, pad_radius=20,
        )

    def test_clear_board_two_nets(self):
        pads = {
            "A": [{"x": 0, "y": 0}, {"x": 100, "y": 0}],
            "B": [{"x": 0, "y": 100}, {"x": 100, "y": 100}],
        }
        result = route_all(pads, self.spec)
        self.assertEqual(set(result["routes"]), {"A", "B"})
        self.assertEqual(result["failed"], [])
        self.assertGreater(result["score"], 0)
        for net in ("A", "B"):
            self.assertTrue(result["routes"][net]["segments"])
        # A 的端点应触及两个焊盘
        endpoints = set()
        for seg in result["routes"]["A"]["segments"]:
            endpoints.add((seg["x1"], seg["y1"]))
            endpoints.add((seg["x2"], seg["y2"]))
        self.assertIn((0, 0), endpoints)
        self.assertIn((100, 0), endpoints)

    def test_route_is_deterministic(self):
        pads = {
            "A": [{"x": 0, "y": 0}, {"x": 100, "y": 0}],
            "B": [{"x": 0, "y": 100}, {"x": 100, "y": 100}],
        }
        self.assertEqual(route_all(pads, self.spec), route_all(pads, self.spec))

    def test_foreign_pad_forces_detour(self):
        pads = {
            "A": [{"x": 0, "y": 0}, {"x": 200, "y": 0}],
            "X": [{"x": 100, "y": 0}],
        }
        result = route_all(pads, self.spec)
        self.assertEqual(result["failed"], [])
        segments = result["routes"]["A"]["segments"]
        self.assertTrue(segments)
        min_dist = min(
            _dist_point_segment(100, 0, s["x1"], s["y1"], s["x2"], s["y2"]) for s in segments
        )
        # 直连会穿过 X 焊盘中心；绕行后应保持安全距离
        self.assertGreater(min_dist, self.spec.pad_radius * 0.8)
        self.assertGreater(result["total_length"], 200.0)

    def test_multi_pad_net_uses_mst(self):
        pads = {"C": [{"x": 0, "y": 0}, {"x": 50, "y": 0}, {"x": 100, "y": 0}]}
        result = route_all(pads, self.spec)
        self.assertEqual(result["failed"], [])
        # 3 个焊盘 -> 2 条 MST 边
        self.assertGreaterEqual(len(result["routes"]["C"]["segments"]), 2)

    def test_single_pad_net_present_in_routes(self):
        pads = {
            "A": [{"x": 0, "y": 0}, {"x": 100, "y": 0}],
            "TP": [{"x": 50, "y": 50}],
        }
        result = route_all(pads, self.spec)
        self.assertIn("TP", result["routes"])
        self.assertEqual(result["routes"]["TP"], {"segments": [], "vias": []})

    def test_empty_input(self):
        result = route_all({}, self.spec)
        self.assertEqual(result["routes"], {})
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["score"], 0.0)

    def test_input_not_mutated(self):
        pads = {"A": [{"x": 0, "y": 0}, {"x": 100, "y": 0}]}
        snapshot = {"A": [dict(p) for p in pads["A"]]}
        route_all(pads, self.spec)
        self.assertEqual(pads, snapshot)


class HoleKeepoutRoutingTest(unittest.TestCase):
    """W013: THT holes must stay outside via keepouts without losing routing."""

    def setUp(self):
        self.hole_r = 19.685  # 39.37mil THT drill
        self.via_hole = 12.0
        self.hole_clearance = 11.8
        self.need_center = self.hole_r + self.via_hole / 2.0 + self.hole_clearance
        self.spec = GridSpec(
            origin_x=-100.0,
            origin_y=-100.0,
            pitch=5.0,
            width=10.0,
            clearance=8.0,
            pad_radius=25.0,
            hole_clearance=self.hole_clearance,
            via_hole=self.via_hole,
        )
        self.bounds = (-80.0, -100.0, 300.0, 100.0)

    def test_cross_layer_route_uses_real_legal_via(self):
        pads = {
            "N": [{"x": 0.0, "y": 0.0, "half": 20.0},
                  {"x": 200.0, "y": 0.0, "half": 20.0, "layer": BOTTOM}],
            "H": [{"x": 100.0, "y": 0.0, "half": 20.0, "hole_r": self.hole_r}],
        }
        blocked = build_blocked(pads, [], self.bounds, self.spec).for_net("N")
        world = astar_world((0.0, 0.0, TOP), (200.0, 0.0, BOTTOM), blocked, self.spec, TOP)
        self.assertIsNotNone(world)
        self.assertEqual(world[0], (0.0, 0.0, TOP))
        self.assertEqual(world[-1], (200.0, 0.0, BOTTOM))
        geo = path_to_geometry(world)
        self.assertTrue(geo["vias"])
        for via in geo["vias"]:
            self.assertGreaterEqual(
                math.hypot(via["x"] - 100.0, via["y"]),
                self.need_center,
            )

    def test_via_keepout_at_start_forces_away_before_layer_change(self):
        pads = {"N": [{"x": 0.0, "y": 0.0, "half": 20.0, "hole_r": self.hole_r}]}
        blocked = build_blocked(pads, [], self.bounds, self.spec).for_net("N")
        world = astar_world((0.0, 0.0, TOP), (100.0, 0.0, BOTTOM), blocked, self.spec, TOP)
        self.assertIsNotNone(world)
        geo = path_to_geometry(world)
        self.assertTrue(geo["vias"])
        for via in geo["vias"]:
            self.assertGreater(
                math.hypot(via["x"], via["y"]),
                self.need_center,
            )

    def test_keepouts_do_not_block_same_layer_detour(self):
        pads = {"H": [{"x": 100.0, "y": 0.0, "half": 20.0, "hole_r": self.hole_r}]}
        blocked = build_blocked(pads, [], self.bounds, self.spec).for_net("N")
        world = astar_world((0.0, 0.0, TOP), (200.0, 0.0, TOP), blocked, self.spec, TOP)
        self.assertIsNotNone(world)
        self.assertTrue(all(layer == TOP for _x, _y, layer in world))
        self.assertEqual(path_to_geometry(world)["vias"], [])

    def test_route_all_keeps_connectivity_with_hole_keepouts(self):
        pads = {
            "N": [{"x": 0.0, "y": 0.0, "half": 20.0, "hole_r": self.hole_r},
                  {"x": 200.0, "y": 0.0, "half": 20.0, "layer": BOTTOM}],
        }
        result = route_all(pads, self.spec, bounds=self.bounds, max_orders=1)
        self.assertEqual(result["failed"], [])
        self.assertTrue(result["routes"]["N"]["segments"])
        for via in result["routes"]["N"]["vias"]:
            self.assertGreaterEqual(
                math.hypot(via["x"], via["y"]),
                self.need_center,
            )

    def test_existing_via_hole_also_creates_keepout(self):
        tracks = [{"net": "X", "x": 100.0, "y": 0.0, "radius": 8.0, "hole_r": 6.0}]
        blocked = build_blocked({}, tracks, self.bounds, self.spec)
        # origin=( -100,-100), pitch=5 -> (100,0) is grid (40,20).
        self.assertIn((40, 20), blocked.via_blocked)
        self.assertNotIn((20, 20), blocked.via_blocked)


if __name__ == "__main__":
    unittest.main()
