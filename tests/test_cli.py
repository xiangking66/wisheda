"""CLI 入口的冒烟测试。"""
import io
import unittest
from contextlib import redirect_stdout

from wisheda import cli


class CliTest(unittest.TestCase):
    def test_version_exits_zero(self):
        with self.assertRaises(SystemExit) as cm:
            cli.main(["--version"])
        self.assertEqual(cm.exception.code, 0)

    def test_cases_lists_case01(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["cases"])
        self.assertEqual(rc, 0)
        self.assertIn("case01_555_breath", buf.getvalue())

    def test_no_command_prints_help(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main([])
        self.assertEqual(rc, 0)
        self.assertIn("usage", buf.getvalue().lower())


if __name__ == "__main__":
    unittest.main()
