"""Unit tests for DRC-driven connectivity repair (pure parts only)."""
import math
import unittest

from wisheda.agent import grid_router as gr
from wisheda.eda import conn_repair as cr


def _dist_point_segment(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    seg2 = dx * dx + dy * dy
    if seg2 == 0:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / seg2
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


class NormalizeDrcTest(unittest.TestCase):
    def test_total_errors_preferred_and_by_type(self):
        raw = {
            "ok": True,
            "state": "failed",
            "totalErrors": 7,
            "totalCount": 99,
            "violations": [
                {"errorType": "No Connection", "obj1": {"id": 11}, "obj2": 22, "net": "GND"},
                {"errorType": "Safe Spacing", "obj1": 33, "obj2": 44, "net": "VCC"},
                {"type": "No Connection", "obj1": 55, "obj2": 66},
            ],
        }
        drc = cr.normalize_drc(raw)
        self.assertEqual(drc["total"], 7)
        self.assertEqual(drc["byType"]["No Connection"], 2)
        self.assertEqual(drc["byType"]["Safe Spacing"], 1)
        self.assertEqual(len(cr.no_connection(drc["errors"])), 2)
        self.assertEqual(drc["errors"][0]["obj1"], 11)
        self.assertEqual(drc["errors"][0]["net"], "GND")

    def test_total_count_fallback(self):
        drc = cr.normalize_drc({"state": "failed", "totalCount": 3, "violations": [{}, {}, {}]})
        self.assertEqual(drc["total"], 3)

    def test_is_no_connection_variants(self):
        self.assertTrue(cr.is_no_connection({"errorType": "No Connection"}))
        self.assertTrue(cr.is_no_connection({"errorType": "NoConnection"}))
        self.assertTrue(cr.is_no_connection({"errorType": "no-connection"}))
        self.assertTrue(cr.is_no_connection({"errorType": "Unconnected Pin"}))
        self.assertFalse(cr.is_no_connection({"errorType": "Safe Spacing"}))

    def test_evaluate_gate(self):
        clean = cr.normalize_drc({"totalErrors": 0, "violations": []})
        self.assertTrue(cr.evaluate_gate(clean)["passed"])
        dirty = cr.normalize_drc({"totalErrors": 1, "violations": [{"errorType": "No Connection"}]})
        gate = cr.evaluate_gate(dirty)
        self.assertFalse(gate["passed"])
        self.assertEqual(gate["noConnection"], 1)


class PrimitiveFeatureTest(unittest.TestCase):
    def test_pad_center_and_half_from_shape(self):
        feat = cr.primitive_feature(
            {"id": 1, "type": "Pad", "layer": 1, "cx": 100, "cy": 50, "shape": ["ELLIPSE", 40, 40]}
        )
        self.assertEqual(feat["points"], [(100.0, 50.0)])
        self.assertAlmostEqual(feat["half"], 20.0)
        self.assertEqual(feat["layers"], {gr.TOP})

    def test_through_hole_pad_spans_both_layers(self):
        feat = cr.primitive_feature({"id": 2, "type": "Pad", "layer": 12, "cx": 0, "cy": 0, "radius": 10})
        self.assertEqual(feat["layers"], {gr.TOP, gr.BOTTOM})

    def test_track_endpoints_and_via(self):
        track = cr.primitive_feature({"id": 3, "type": "Track", "layer": 2, "sx": 0, "sy": 0, "ex": 10, "ey": 0, "w": 10})
        self.assertEqual(track["points"][0], (0.0, 0.0))
        self.assertEqual(track["points"][1], (10.0, 0.0))
        self.assertAlmostEqual(track["half"], 5.0)
        via = cr.primitive_feature({"id": 4, "type": "Via", "layer": 1, "cx": 5, "cy": 5, "radius": 12})
        self.assertEqual(via["layers"], {gr.TOP, gr.BOTTOM})

    def test_index_primitives_keys(self):
        prims = {"N": [{"id": 7, "type": "Pad", "layer": 1, "cx": 0, "cy": 0, "radius": 10}]}
        index = cr.index_primitives(prims)
        self.assertIn(7, index)
        self.assertIn("7", index)
        self.assertEqual(index[7]["net"], "N")


class NetComponentsTest(unittest.TestCase):
    def _pad(self, pid, x, layer=gr.TOP):
        return cr.primitive_feature({"id": pid, "type": "Pad", "layer": layer, "cx": x, "cy": 0, "radius": 20})

    def test_pad_touching_track_is_one_component(self):
        pad = self._pad(1, 0)
        track = cr.primitive_feature({"id": 2, "type": "Track", "layer": gr.TOP, "sx": 15, "sy": 0, "ex": 100, "ey": 0, "w": 10})
        self.assertEqual(len(cr.net_components([pad, track])), 1)

    def test_distant_pads_are_separate(self):
        self.assertEqual(len(cr.net_components([self._pad(1, 0), self._pad(2, 300)])), 2)

    def test_different_layers_same_point_not_connected(self):
        top = self._pad(1, 0, gr.TOP)
        bottom = self._pad(2, 0, gr.BOTTOM)
        self.assertEqual(len(cr.net_components([top, bottom])), 2)


class PlanBridgesTest(unittest.TestCase):
    def setUp(self):
        self.spec = gr.GridSpec(origin_x=0, origin_y=0, pitch=10, width=10, clearance=6, pad_radius=20)

    def test_two_pads_get_bridged_with_exact_anchors(self):
        pads = {"A": [{"x": 0, "y": 0, "half": 20}, {"x": 300, "y": 0, "half": 20}]}
        plan = cr.plan_bridges(pads, [], [], self.spec, bounds=(-100, -100, 400, 100))
        self.assertEqual(plan["bridges"], 1)
        self.assertTrue(plan["segments"])
        self.assertAlmostEqual(plan["segments"][0]["x1"], 0.0)
        self.assertAlmostEqual(plan["segments"][0]["y1"], 0.0)
        self.assertAlmostEqual(plan["segments"][-1]["x2"], 300.0)
        self.assertAlmostEqual(plan["segments"][-1]["y2"], 0.0)

    def test_foreign_pad_forces_detour(self):
        pads = {
            "A": [{"x": 0, "y": 0, "half": 20}, {"x": 300, "y": 0, "half": 20}],
            "X": [{"x": 150, "y": 0, "half": 20}],
        }
        plan = cr.plan_bridges(pads, [], [], self.spec, bounds=(-100, -100, 400, 100))
        self.assertTrue(plan["segments"])
        min_dist = min(
            _dist_point_segment(150, 0, s["x1"], s["y1"], s["x2"], s["y2"]) for s in plan["segments"]
        )
        self.assertGreater(min_dist, 20.0)

    def test_layer_change_uses_via(self):
        pads = {"A": [{"x": 0, "y": 0, "half": 20, "layer": gr.TOP},
                      {"x": 200, "y": 0, "half": 20, "layer": gr.BOTTOM}]}
        plan = cr.plan_bridges(pads, [], [], self.spec, bounds=(-100, -100, 300, 100))
        self.assertTrue(plan["segments"])
        self.assertGreaterEqual(len(plan["vias"]), 1)

    def test_single_pad_no_bridge(self):
        plan = cr.plan_bridges({"A": [{"x": 0, "y": 0}]}, [], [], self.spec)
        self.assertEqual(plan["bridges"], 0)
        self.assertEqual(plan["segments"], [])


class PlanViolationBridgesTest(unittest.TestCase):
    def setUp(self):
        self.spec = gr.GridSpec(origin_x=0, origin_y=0, pitch=10, width=10, clearance=6, pad_radius=20)

    def test_bridge_resolves_two_primitive_ids(self):
        prims = {
            "N": [
                {"id": 1, "type": "Pad", "layer": 1, "cx": 0, "cy": 0, "shape": ["ELLIPSE", 40, 40]},
                {"id": 2, "type": "Pad", "layer": 1, "cx": 200, "cy": 0, "shape": ["ELLIPSE", 40, 40]},
            ]
        }
        violation = {"errorType": "No Connection", "net": "N", "obj1": 1, "obj2": 2}
        plan = cr.plan_violation_bridges([violation], prims, self.spec)
        self.assertTrue(plan["details"][0]["ok"])
        self.assertTrue(plan["segments"])
        self.assertAlmostEqual(plan["segments"][0]["x1"], 0.0)
        self.assertAlmostEqual(plan["segments"][-1]["x2"], 200.0)

    def test_foreign_net_pad_blocks_straight_bridge(self):
        prims = {
            "N": [
                {"id": 1, "type": "Pad", "layer": 1, "cx": 0, "cy": 0, "shape": ["ELLIPSE", 40, 40]},
                {"id": 2, "type": "Pad", "layer": 1, "cx": 200, "cy": 0, "shape": ["ELLIPSE", 40, 40]},
            ],
            "X": [
                {"id": 9, "type": "Pad", "layer": 1, "cx": 100, "cy": 0, "shape": ["ELLIPSE", 40, 40]},
            ],
        }
        violation = {"errorType": "No Connection", "net": "N", "obj1": 1, "obj2": 2}
        plan = cr.plan_violation_bridges([violation], prims, self.spec)
        self.assertTrue(plan["details"][0]["ok"])
        min_dist = min(
            _dist_point_segment(100, 0, s["x1"], s["y1"], s["x2"], s["y2"]) for s in plan["segments"]
        )
        self.assertGreater(min_dist, 20.0)

    def test_unresolved_ids_reported(self):
        plan = cr.plan_violation_bridges(
            [{"errorType": "No Connection", "obj1": 111, "obj2": 222}], {"N": []}, self.spec
        )
        self.assertFalse(plan["details"][0]["ok"])
        self.assertEqual(plan["details"][0]["reason"], "unresolved")


class AStarWorldTest(unittest.TestCase):
    def setUp(self):
        self.spec = gr.GridSpec(pitch=10, width=10, clearance=4, via_cost=50, turn_cost=2)
        self.empty = {gr.TOP: set(), gr.BOTTOM: set()}

    def test_exact_off_grid_endpoints(self):
        world = gr.astar_world((3, 2, gr.TOP), (97, 2, gr.TOP), self.empty, self.spec, gr.TOP)
        self.assertIsNotNone(world)
        self.assertEqual(world[0], (3.0, 2.0, gr.TOP))
        self.assertEqual(world[-1], (97.0, 2.0, gr.TOP))

    def test_goal_layer_appended(self):
        world = gr.astar_world((0, 0, gr.TOP), (0, 0, gr.BOTTOM), self.empty, self.spec, gr.TOP)
        self.assertIsNotNone(world)
        self.assertEqual(world[0], (0.0, 0.0, gr.TOP))
        self.assertEqual(world[-1], (0.0, 0.0, gr.BOTTOM))


class RepairLoopTest(unittest.TestCase):
    """Exercise repair_until_clean with a fake editor (no GUI needed)."""

    def setUp(self):
        self.spec = gr.GridSpec(origin_x=0, origin_y=0, pitch=10, width=10, clearance=6, pad_radius=20)
        self.tracks = []
        self.connected = False
        self._orig_drc = cr.fetch_drc
        self._orig_prims = cr.fetch_primitives
        self._orig_apply = cr.route2.apply_channel_plan

        def fake_drc(*, session_id, exe=None):
            if self.connected:
                return {"ok": True, "state": "passed", "totalErrors": 0, "violations": []}
            return {
                "ok": True,
                "state": "failed",
                "totalErrors": 1,
                "violations": [{"errorType": "No Connection", "net": "N", "obj1": 1, "obj2": 2}],
            }

        def fake_prims(*, session_id, exe=None):
            pads = [
                {"id": 1, "type": "Pad", "layer": 1, "cx": 0, "cy": 0, "shape": ["ELLIPSE", 40, 40]},
                {"id": 2, "type": "Pad", "layer": 1, "cx": 200, "cy": 0, "shape": ["ELLIPSE", 40, 40]},
            ]
            return {"N": pads + list(self.tracks)}

        def fake_apply(plan, *, session_id, via_hole=12, via_dia=24, exe=None):
            for seg in plan.get("segments", []):
                self.tracks.append({
                    "id": 1000 + len(self.tracks), "type": "Track", "layer": seg.get("layer", 1),
                    "sx": seg["x1"], "sy": seg["y1"], "ex": seg["x2"], "ey": seg["y2"],
                    "w": seg.get("w", 10),
                })
            if self.tracks:
                self.connected = True
            return {"okSeg": len(plan.get("segments", [])), "okVia": len(plan.get("vias", []))}

        cr.fetch_drc = fake_drc
        cr.fetch_primitives = fake_prims
        cr.route2.apply_channel_plan = fake_apply

    def tearDown(self):
        cr.fetch_drc = self._orig_drc
        cr.fetch_primitives = self._orig_prims
        cr.route2.apply_channel_plan = self._orig_apply

    def test_drives_no_connection_to_zero(self):
        result = cr.repair_until_clean(session_id="fake", spec=self.spec, rounds=4)
        self.assertTrue(result["passed"])
        self.assertEqual(result["final"]["noConnection"], 0)
        self.assertGreaterEqual(result["added"]["segments"], 1)
        self.assertGreaterEqual(result["rounds"], 2)
        self.assertTrue(self.tracks)


class NudgeBridgeViasTest(unittest.TestCase):
    """过孔贴孔时按 hole_clearance 沿走线挪位（含焊盘 escape stub 反向延长）。"""

    def _geometry(self):
        return {
            "segments": [{"layer": 1, "x1": 8.0, "y1": 0.0, "x2": 18.0, "y2": 0.0}],
            "vias": [{"x": 18.0, "y": 0.0}],
        }

    def test_relaxed_rule_keeps_via(self):
        holes = [(0.0, 0.0, 6.0)]
        geo = cr._nudge_bridge_vias(self._geometry(), holes, via_hole_r=6.0, clearance=5.0)
        self.assertAlmostEqual(geo["vias"][0]["x"], 18.0)

    def test_strict_rule_moves_via_away_from_pad(self):
        holes = [(0.0, 0.0, 6.0)]
        geo = cr._nudge_bridge_vias(self._geometry(), holes, via_hole_r=6.0, clearance=12.0)
        # 孔边净空 6 → 12mil：过孔必须外移，且挪位后所有相接端点一起移动。
        vx = geo["vias"][0]["x"]
        self.assertGreater(vx, 18.0)
        self.assertGreaterEqual(abs(vx) - 6.0 - 6.0, 12.0)
        self.assertAlmostEqual(geo["segments"][0]["x2"], vx)

    def test_nudge_preserves_net_and_both_layer_stubs(self):
        geometry = {
            "segments": [
                {"net": "N", "layer": 1, "x1": 0.0, "y1": 0.0, "x2": 18.0, "y2": 0.0},
                {"net": "N", "layer": 2, "x1": 18.0, "y1": 0.0, "x2": 100.0, "y2": 0.0},
            ],
            "vias": [{"net": "N", "x": 18.0, "y": 0.0, "radius": 12.0}],
        }
        holes = [(0.0, 0.0, 19.685)]  # 39.37mil THT drill
        geo = cr._nudge_bridge_vias(
            geometry,
            holes,
            via_hole_r=6.0,
            clearance=cr.HOLE_TO_HOLE_CLEARANCE,
        )
        via = geo["vias"][0]
        self.assertEqual(via["net"], "N")
        self.assertEqual(via["radius"], 12.0)
        self.assertGreaterEqual(
            math.hypot(via["x"], via["y"]),
            19.685 + 6.0 + cr.HOLE_TO_HOLE_CLEARANCE + 2.0,
        )
        self.assertEqual(geo["segments"][0]["x2"], via["x"])
        self.assertEqual(geo["segments"][1]["x1"], via["x"])
        self.assertEqual(geo["segments"][0]["x1"], 0.0)
        self.assertEqual(geo["segments"][1]["x2"], 100.0)

    def test_nudge_separates_two_vias_hole_to_hole(self):
        geometry = {
            "segments": [
                {"net": "A", "layer": 1, "x1": 0.0, "y1": 0.0, "x2": 18.0, "y2": 0.0},
                {"net": "B", "layer": 1, "x1": 0.0, "y1": 20.0, "x2": 26.0, "y2": 20.0},
            ],
            "vias": [
                {"net": "A", "x": 18.0, "y": 0.0},
                {"net": "B", "x": 26.0, "y": 20.0},
            ],
        }
        geo = cr._nudge_bridge_vias(
            geometry,
            [],
            via_hole_r=6.0,
            clearance=cr.HOLE_TO_HOLE_CLEARANCE,
        )
        a, b = geo["vias"]
        self.assertGreaterEqual(
            math.hypot(a["x"] - b["x"], a["y"] - b["y"]),
            12.0 + cr.HOLE_TO_HOLE_CLEARANCE,
        )


class HoleSourceTest(unittest.TestCase):
    def test_tht_hole_radius_comes_from_hole_aspect(self):
        prims = {
            "N": [
                {
                    "id": 1,
                    "type": "Pad",
                    "layer": 12,
                    "cx": 90.9,
                    "cy": -454.9,
                    "hole": ["ROUND", 39.37],
                }
            ]
        }
        self.assertEqual(cr._holes_from_prims(prims), [(90.9, -454.9, 19.685)])

    def test_tht_without_hole_aspect_uses_task_fallback(self):
        prims = {"N": [{"id": 1, "type": "Pad", "layer": 12, "cx": 0, "cy": 0}]}
        self.assertEqual(cr._holes_from_prims(prims), [(0.0, 0.0, cr.DEFAULT_THT_HOLE_RADIUS)])

    def test_holes_from_pads_skips_smd_and_keeps_explicit_hole_radius(self):
        pads = {
            "N": [
                {"x": 0, "y": 0, "half": 20, "hole_r": 19.685},
                {"x": 100, "y": 0, "half": 10, "layer": 1},
            ]
        }
        self.assertEqual(cr.holes_from_pads(pads), [(0.0, 0.0, 19.685)])

    def test_keepout_includes_both_hole_radii_and_clearance(self):
        keepouts = cr.via_keepouts_from_holes(
            [(90.9, -454.9, 19.685)],
            via_hole=12.0,
            clearance=11.8,
            safety=0.0,
        )
        self.assertEqual(keepouts, ((90.9, -454.9, 37.485),))


if __name__ == "__main__":
    unittest.main()
