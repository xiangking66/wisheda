"""2 层通道布线纯函数测试：同-x 冲突侧移让位。"""
import unittest

from wisheda.eda.route2 import build_channel_plan


def _vertical_xs(plan, net, layer=1):
    """返回指定网络在指定层的竖向线段 x 坐标。"""
    return [
        s["x1"]
        for s in plan["segments"]
        if s["net"] == net
        and s["layer"] == layer
        and s["x1"] == s["x2"]
    ]


class ChannelPlanConflictTest(unittest.TestCase):
    def setUp(self):
        self.nets = {
            "A": [{"x": 100, "y": 0}, {"x": 200, "y": 0}],
            "B": [{"x": 100, "y": 50}],
        }

    def test_same_x_vertical_entries_do_not_overlap(self):
        plan = build_channel_plan(self.nets, width=10, clearance=8)
        ax = set(_vertical_xs(plan, "A"))
        bx = set(_vertical_xs(plan, "B"))
        self.assertTrue(ax)
        self.assertTrue(bx)
        self.assertTrue(ax.isdisjoint(bx))
        self.assertNotIn(100, ax | bx)
        self.assertTrue(all(abs(x - 100) > 10 + 8 for x in ax | bx if x != 200))

    def test_conflict_pad_has_short_horizontal_jog(self):
        plan = build_channel_plan(self.nets, width=10, clearance=8)
        jogs = [
            s
            for s in plan["segments"]
            if s["layer"] == 1 and s["y1"] == s["y2"] and s["x1"] != s["x2"]
        ]
        self.assertEqual(len(jogs), 2)
        self.assertEqual({j["y1"] for j in jogs}, {0, 50})
        self.assertTrue(all(j["x1"] == 100 for j in jogs))

    def test_bottom_trunk_connects_all_routed_xs(self):
        plan = build_channel_plan(self.nets, width=10, clearance=8)
        for net in self.nets:
            routed = _vertical_xs(plan, net)
            trunks = [
                s
                for s in plan["segments"]
                if s["net"] == net and s["layer"] == 2
            ]
            self.assertEqual(len(trunks), 1)
            self.assertEqual(trunks[0]["x1"], min(routed))
            self.assertEqual(trunks[0]["x2"], max(routed))
            for x in routed:
                self.assertGreaterEqual(x, trunks[0]["x1"])
                self.assertLessEqual(x, trunks[0]["x2"])

    def test_conflicts_are_reported_and_input_is_not_mutated(self):
        original = {
            "A": [{"x": 100, "y": 0}],
            "B": [{"x": 100, "y": 50}],
        }
        plan = build_channel_plan(original, width=10, clearance=8)
        self.assertEqual(len(plan["conflicts"]), 1)
        self.assertEqual(plan["conflicts"][0]["nets"], ["A", "B"])
        self.assertEqual(original, {
            "A": [{"x": 100, "y": 0}],
            "B": [{"x": 100, "y": 50}],
        })


if __name__ == "__main__":
    unittest.main()
