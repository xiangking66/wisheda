"""网表解析与网络锁定的单元测试（纯函数）。"""
import unittest

from wisheda.eda import netlist

SAMPLE = """
PROTEL NETLIST 2.0
[
DESIGNATOR
U1
]
(
VCC
U1-8 NE555-VCC Passive
R1-1 0603WAF1002T5E-1 Input
)
(
GND
U1-1 NE555-GND Passive
)
"""


class ParseNetsTest(unittest.TestCase):
    def test_parse(self):
        nets = netlist.parse_nets(SAMPLE)
        self.assertEqual(nets["VCC"], ["R1-1", "U1-8"])
        self.assertEqual(nets["GND"], ["U1-1"])
        self.assertNotIn("DESIGNATOR", nets)

    def test_check_locked_same(self):
        a = netlist.parse_nets(SAMPLE)
        b = netlist.parse_nets(SAMPLE)
        r = netlist.check_locked(a, b, ["VCC", "GND"])
        self.assertTrue(r["ok"])

    def test_check_locked_changed(self):
        a = netlist.parse_nets(SAMPLE)
        b = netlist.parse_nets(SAMPLE.replace("R1-1 0603WAF1002T5E-1 Input", ""))
        r = netlist.check_locked(a, b, ["VCC"])
        self.assertFalse(r["ok"])
        self.assertTrue(r["detail"]["VCC"]["ok"] is False)

    def test_diff(self):
        a = netlist.parse_nets(SAMPLE)
        b = netlist.parse_nets(SAMPLE.replace("R1-1 0603WAF1002T5E-1 Input", ""))
        d = netlist.diff_nets(a, b)
        self.assertIn("VCC", d["changed"])


if __name__ == "__main__":
    unittest.main()
