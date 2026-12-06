"""EDA CLI 信封解析与可执行文件查找的单元测试。"""
import unittest

from wisheda.eda import client


class EnvelopeTest(unittest.TestCase):
    def test_parse_ok(self):
        env = client.Envelope.from_stdout('{"ok": true, "value": {"a": 1}}')
        self.assertTrue(env.ok)
        self.assertEqual(env.value, {"a": 1})

    def test_parse_error(self):
        env = client.Envelope.from_stdout(
            '{"ok": false, "error": {"code": "X", "message": "boom"}}'
        )
        self.assertFalse(env.ok)
        self.assertEqual(env.error["code"], "X")

    def test_empty_raises(self):
        with self.assertRaises(client.EdaError):
            client.Envelope.from_stdout("")

    def test_invalid_json_raises(self):
        with self.assertRaises(client.EdaError):
            client.Envelope.from_stdout("not json")


class FindExecutableTest(unittest.TestCase):
    def test_returns_str_or_none(self):
        exe = client.find_executable()
        self.assertTrue(exe is None or isinstance(exe, str))


if __name__ == "__main__":
    unittest.main()
