"""设计规格数据模型与加载的单元测试。"""
import json
import os
import tempfile
import unittest

from wisheda.agent import spec


class SpecTest(unittest.TestCase):
    def test_to_dict(self):
        s = spec.DesignSpec(name="a", goal="g", functional=["x"])
        d = s.to_dict()
        self.assertEqual(d["name"], "a")
        self.assertEqual(d["functional"], ["x"])

    def test_load_json(self):
        payload = {"name": "n", "goal": "g", "functional": ["f1"], "power": {"in": "5V"}}
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            s = spec.load_spec(path)
            self.assertEqual(s.name, "n")
            self.assertEqual(s.functional, ["f1"])
            self.assertEqual(s.power, {"in": "5V"})
        finally:
            os.unlink(path)

    def test_parse_text_placeholder(self):
        s = spec.parse_text("做一个呼吸灯")
        self.assertEqual(s.goal, "做一个呼吸灯")


if __name__ == "__main__":
    unittest.main()
