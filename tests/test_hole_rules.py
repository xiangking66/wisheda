"""孔到孔（Hole-Hole）规则与网格 A* 禁布区测试（纯逻辑，不接触 EasyEDA）。"""
import math
import unittest

from wisheda.agent import hole_rules as hr
from wisheda.agent.grid_router import GridSpec, build_blocked


class UnitTest(unittest.TestCase):
    def test_mil_mm_round_trip(self):
        self.assertAlmostEqual(hr.to_mil(0.127, "mm"), 5.0, places=6)
        self.assertAlmostEqual(hr.to_mm(5.0), 0.127, places=6)
        self.assertAlmostEqual(hr.to_mil(1.0, "in"), 1000.0)
        self.assertAlmostEqual(hr.to_mil(1000.0, "um"), 39.3700787, places=6)

    def test_parse_length(self):
        self.assertAlmostEqual(hr.parse_length(5), 5.0)
        self.assertAlmostEqual(hr.parse_length("5mil"), 5.0)
        self.assertAlmostEqual(hr.parse_length("0.2 mm"), 7.8740157, places=6)
        self.assertAlmostEqual(hr.parse_length("127um"), 5.0, places=6)
        self.assertAlmostEqual(hr.parse_length(0.25, "mm"), 9.8425197, places=6)
        with self.assertRaises(ValueError):
            hr.parse_length("abc")

    def test_clearance_classes(self):
        self.assertAlmostEqual(hr.CLEARANCE_CLASSES["fine"], 7.8740157, places=6)
        self.assertAlmostEqual(hr.CLEARANCE_CLASSES["standard"], 15.7480315, places=6)


class HoleRadiusTest(unittest.TestCase):
    def test_aspects(self):
        self.assertEqual(hr.hole_radius(["ROUND", 12]), 6.0)
        self.assertEqual(hr.hole_radius(["SLOT", 10, 20]), 10.0)
        self.assertEqual(hr.hole_radius(12), 6.0)
        self.assertEqual(hr.hole_radius(None, 20), 10.0)

    def test_pad_hole_radius(self):
        self.assertEqual(hr.pad_hole_radius({"layer": 1, "half": 20}), 0.0)
        self.assertEqual(hr.pad_hole_radius({"layer": 12}), 6.0)
        self.assertEqual(hr.pad_hole_radius({"hole_r": 9}), 9.0)
        self.assertEqual(hr.pad_hole_radius({"hole": ["ROUND", 24]}), 12.0)


class KeepoutTest(unittest.TestCase):
    def test_keepout_radius_tracks_clearance(self):
        pads = [{"x": 0, "y": 0, "hole_r": 10}]
        tight = hr.build_via_keepouts(pads, hole_clearance=5, via_hole=12)
        loose = hr.build_via_keepouts(pads, hole_clearance=12, via_hole=12)
        self.assertAlmostEqual(tight[0][2], 10 + 5 + 6)
        self.assertAlmostEqual(loose[0][2], 10 + 12 + 6)

    def test_smd_pads_do_not_create_keepouts(self):
        self.assertEqual(hr.build_via_keepouts([{"x": 0, "y": 0, "layer": 1}]), [])

    def test_grid_blocked_uses_spec_hole_policy(self):
        pads = {"A": [{"x": 0, "y": 0, "half": 12, "hole_r": 10}]}
        spec5 = GridSpec(pitch=1, width=10, clearance=8, pad_radius=12, hole_clearance=5, via_hole=12)
        spec12 = GridSpec(pitch=1, width=10, clearance=8, pad_radius=12, hole_clearance=12, via_hole=12)
        b5 = build_blocked(pads, [], (-100, -100, 100, 100), spec5)
        b12 = build_blocked(pads, [], (-100, -100, 100, 100), spec12)
        # 距孔心 25mil：5mil 规则允许过孔，12mil 规则仍在禁布区内。
        self.assertNotIn((25, 0), b5.via_blocked)
        self.assertIn((25, 0), b12.via_blocked)
        # 20mil 两种规则都禁（5mil 阈值 21mil）。
        self.assertIn((20, 0), b5.via_blocked)

    def test_keepout_can_be_disabled(self):
        pads = {"A": [{"x": 0, "y": 0, "half": 12, "hole_r": 10}]}
        spec = GridSpec(pitch=1, hole_clearance=5, via_hole=12, hole_keepout=False)
        blocked = build_blocked(pads, [], (-50, -50, 50, 50), spec)
        self.assertEqual(len(blocked.via_blocked), 0)


class AuditTest(unittest.TestCase):
    def test_two_vias_at_11_8(self):
        vias = [{"x": 0, "y": 0}, {"x": 23.8, "y": 0}]
        strict = hr.audit_holes(vias=vias, clearance=12, via_hole=12)
        self.assertEqual(strict["count"], 1)
        self.assertFalse(strict["passed"])
        self.assertAlmostEqual(strict["min_gap"], 11.8, places=6)
        self.assertAlmostEqual(strict["violations"][0]["shortfall"], 0.2, places=6)

        relaxed = hr.audit_holes(vias=vias, clearance=5, via_hole=12)
        self.assertTrue(relaxed["passed"])
        self.assertEqual(relaxed["count"], 0)

    def test_pad_via_pair(self):
        pads = [{"x": 0, "y": 0, "hole_r": 6}]
        vias = [{"x": 18, "y": 0}]
        # 孔边净空 = 18 - 6 - 6 = 6mil
        report = hr.audit_holes(pads, vias, clearance=5, via_hole=12)
        self.assertTrue(report["passed"])
        self.assertAlmostEqual(report["min_gap"], 6.0, places=6)

    def test_coincident_duplicate_is_ignored(self):
        pads = [{"x": 5, "y": 5, "hole_r": 6}, {"x": 5, "y": 5, "hole_r": 6}]
        report = hr.audit_holes(pads, clearance=5)
        self.assertEqual(report["checked"], 0)
        self.assertTrue(report["passed"])


class ReliefTest(unittest.TestCase):
    def test_clamp_when_board_is_tighter(self):
        policy = hr.relief_clearance(12, 11.8)
        self.assertTrue(policy["clamped"])
        self.assertTrue(policy["feasible"])
        self.assertAlmostEqual(policy["effective"], 11.8)

    def test_floor_is_infeasible(self):
        policy = hr.relief_clearance(12, 4.0)
        self.assertFalse(policy["feasible"])
        self.assertAlmostEqual(policy["effective"], hr.FLOOR_HOLE_CLEARANCE)

    def test_no_board_data(self):
        policy = hr.relief_clearance(5)
        self.assertAlmostEqual(policy["effective"], 5.0)


class PadReliefTest(unittest.TestCase):
    def test_shrink_to_min_annular(self):
        pads = [{"x": 0, "y": 0, "half": 35, "hole_r": 10}]
        plan = hr.pad_relief_plan(pads, min_annular=6)
        self.assertEqual(plan["count"], 1)
        self.assertAlmostEqual(plan["pads"][0]["half"], 16.0)
        self.assertAlmostEqual(plan["shrunk"][0]["freed_per_side"], 19.0)
        self.assertAlmostEqual(pads[0]["half"], 35.0)  # 输入未被修改

    def test_below_min_annular_is_flagged(self):
        plan = hr.pad_relief_plan([{"x": 0, "y": 0, "half": 13, "hole_r": 10}], min_annular=6)
        self.assertEqual(plan["count"], 0)
        self.assertTrue(plan["shrunk"][0]["below_min_annular"])


class RuleParseTest(unittest.TestCase):
    def test_nested_config(self):
        config = {
            "Spacing": {
                "Safe Spacing": {
                    "default": {
                        "unit": "mm",
                        "tables": {"1": {"content": {"hole2hole": 0.3}}},
                    }
                }
            }
        }
        rule = hr.parse_hole_rule(config)
        self.assertTrue(rule["found"])
        self.assertAlmostEqual(rule["mm"], 0.3)
        self.assertAlmostEqual(rule["mil"], 11.8110236, places=6)

    def test_string_value_and_min(self):
        config = {"a": {"Hole-to-Hole": "0.127mm"}, "b": {"hole2hole": 0.3}}
        rule = hr.parse_hole_rule(config)
        self.assertTrue(rule["found"])
        self.assertAlmostEqual(rule["mil"], 5.0, places=6)

    def test_default_when_absent(self):
        rule = hr.parse_hole_rule({"Spacing": {}})
        self.assertFalse(rule["found"])
        self.assertAlmostEqual(rule["mil"], 5.0, places=6)


if __name__ == "__main__":
    unittest.main()
