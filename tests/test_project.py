"""工程结构解析的单元测试（纯函数，不依赖 EDA 客户端）。"""
import unittest

from wisheda.eda.project import extract_default_page


class ExtractDefaultPageTest(unittest.TestCase):
    def test_finds_first_board_schematic_page(self):
        info = {
            "uuid": "proj1",
            "data": [
                {
                    "itemType": "Board",
                    "name": "Board1",
                    "schematic": {
                        "uuid": "sch1",
                        "name": "Schematic1",
                        "page": [{"uuid": "p1", "name": "P1"}],
                    },
                }
            ],
        }
        page = extract_default_page(info)
        self.assertEqual(
            page,
            {
                "board": "Board1",
                "schematic_uuid": "sch1",
                "schematic_name": "Schematic1",
                "page_uuid": "p1",
                "page_name": "P1",
            },
        )

    def test_none_and_empty(self):
        self.assertIsNone(extract_default_page(None))
        self.assertIsNone(extract_default_page({}))
        self.assertIsNone(extract_default_page({"data": []}))

    def test_board_without_page_skipped(self):
        info = {"data": [{"name": "Board1", "schematic": {"uuid": "s", "page": []}}]}
        self.assertIsNone(extract_default_page(info))


if __name__ == "__main__":
    unittest.main()
