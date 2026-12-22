import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from alexawol.wol import build_magic_packet, format_mac, parse_mac


class TestWol(unittest.TestCase):
    def test_packet_shape(self):
        pkt = build_magic_packet("AA:BB:CC:DD:EE:FF")
        self.assertEqual(len(pkt), 102)
        self.assertEqual(pkt[:6], b"\xff" * 6)
        mac = bytes.fromhex("AABBCCDDEEFF")
        self.assertEqual(pkt[6:], mac * 16)

    def test_dash_and_lowercase(self):
        self.assertEqual(parse_mac("aa-bb-cc-dd-ee-ff"),
                         bytes.fromhex("AABBCCDDEEFF"))

    def test_bad_mac(self):
        for bad in ["", "AA:BB:CC", "ZZ:BB:CC:DD:EE:FF", "AABBCCDDEEFF"]:
            with self.assertRaises(ValueError):
                parse_mac(bad)

    def test_format(self):
        self.assertEqual(format_mac(bytes.fromhex("001122334455")),
                         "00:11:22:33:44:55")


if __name__ == "__main__":
    unittest.main()