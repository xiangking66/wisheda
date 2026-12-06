"""引脚引线方向（纯函数）单元测试。"""
import unittest

from wisheda.eda.schematic import pin_offset


class PinOffsetTest(unittest.TestCase):
    def test_all_sides(self):
        self.assertEqual(pin_offset("right", 25), (25, 0))
        self.assertEqual(pin_offset("left", 25), (-25, 0))
        self.assertEqual(pin_offset("top", 25), (0, -25))
        self.assertEqual(pin_offset("bottom", 25), (0, 25))

    def test_default(self):
        self.assertEqual(pin_offset(None, 10), (10, 0))
        self.assertEqual(pin_offset("weird", 10), (10, 0))


if __name__ == "__main__":
    unittest.main()
