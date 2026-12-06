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


class DecodeTest(unittest.TestCase):
    def test_decode_utf8_chinese(self):
        self.assertEqual(client._decode("打开工程".encode("utf-8")), "打开工程")

    def test_decode_gbk_chinese(self):
        self.assertEqual(client._decode("打开工程".encode("gbk")), "打开工程")

    def test_decode_empty(self):
        self.assertEqual(client._decode(b""), "")


if __name__ == "__main__":
    unittest.main()
