"""生成器布局的单元测试（纯函数）。"""
import unittest

from wisheda.agent.generator import layout_positions


class LayoutTest(unittest.TestCase):
    def test_count(self):
        self.assertEqual(len(layout_positions(5)), 5)
        self.assertEqual(len(layout_positions(0)), 0)

    def test_grid_coordinates(self):
        pos = layout_positions(7, start_x=100, start_y=100, dx=80, per_row=6)
        self.assertEqual(pos[0], (100, 100))
        self.assertEqual(pos[5], (100 + 5 * 80, 100))  # 第一行最后一个
        self.assertEqual(pos[6], (100, 180))            # 第二行第一个


if __name__ == "__main__":
    unittest.main()
