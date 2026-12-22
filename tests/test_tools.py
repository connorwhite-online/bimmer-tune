"""Offline tests: a fake gateway on localhost, no car needed.

    python3 -m unittest discover -s tests
"""
import socket
import struct
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from bimmer.hsfz import HSFZ, RefusedRequest, assert_read_only, frame  # noqa: E402
from bimmer.decode import (parse_obd_dtcs, parse_readiness, parse_uds_dtcs,  # noqa: E402
                           supported_pids)
import read_versions  # noqa: E402


class FakeGateway(threading.Thread):
    """Answers 22F190 with a VIN after an ACK and one 'response pending'."""

    def __init__(self):
        super().__init__(daemon=True)
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.seen = []

    def run(self):
        c, _ = self.srv.accept()
        while True:
            hdr = c.recv(6)
            if len(hdr) < 6:
                return
            n, ctrl = struct.unpack(">IH", hdr)
            p = c.recv(n)
            src, dst, req = p[0], p[1], p[2:]
            self.seen.append(req)
            c.sendall(frame(0x0002, p[:6]))  # ACK echo
            if req == bytes.fromhex("22F190"):
                c.sendall(frame(0x0001, bytes([dst, src]) + bytes.fromhex("7F2278")))
                c.sendall(frame(0x0001, bytes([dst, src]) + b"\x62\xF1\x90WBA8K3C50JA000000"))
            else:
                c.sendall(frame(0x0001, bytes([dst, src]) + bytes([0x7F, req[0], 0x11])))


class ReadOnlyGuard(unittest.TestCase):
    def test_refuses_writes(self):
        for bad in ("14FFFFFF", "04", "2E1234AA", "3101FF00", "1002", "1101",
                    "3401", "2701", "3E01", "1905", "8502"):
            with self.assertRaises(RefusedRequest, msg=bad):
                assert_read_only(bytes.fromhex(bad))

    def test_allows_reads(self):
        for ok in ("22F190", "1902FF", "190600123FFF", "3E00", "0101", "03", "0A", "0904"):
            assert_read_only(bytes.fromhex(ok))

    def test_refused_before_sending(self):
        gw = FakeGateway()
        gw.start()
        with HSFZ("127.0.0.1", gw.port) as conn:
            with self.assertRaises(RefusedRequest):
                conn.request(0x12, bytes.fromhex("14FFFFFF"))
            self.assertEqual(conn.request(0x12, bytes.fromhex("22F190"))[3:], b"WBA8K3C50JA000000")
        self.assertNotIn(bytes.fromhex("14FFFFFF"), gw.seen)


class Decoders(unittest.TestCase):
    def test_uds_dtcs(self):
        d = parse_uds_dtcs(bytes.fromhex("5902FF 290900 09 255C00 08".replace(" ", "")))
        self.assertEqual([x["dtc"] for x in d], ["290900", "255C00"])
        self.assertTrue(d[0]["test_failed_now"])
        self.assertIn("EGR", d[0]["known_as"])

    def test_readiness_diesel(self):
        # MIL on, 2 codes; diesel; misfire/fuel/components ready;
        # NMHC, NOx, boost, exh sensor, PM, EGR supported; PM + EGR not ready
        r = parse_readiness(bytes([0x41, 0x01, 0x82, 0x07 | 0x08, 0xEB, 0xC0]))
        self.assertTrue(r["mil_on"])
        self.assertEqual(r["engine"], "diesel")
        self.assertEqual(r["monitors"]["PM filter (DPF)"], "not ready")
        self.assertEqual(r["monitors"]["EGR and/or VVT"], "not ready")
        self.assertEqual(r["monitors"]["NOx/SCR aftertreatment"], "ready")

    def test_obd_dtcs(self):
        self.assertEqual(parse_obd_dtcs(bytes.fromhex("430204010400"), 0x03),
                         ["P0401", "P0400"])
        self.assertEqual(parse_obd_dtcs(bytes.fromhex("4A00"), 0x0A), [])

    def test_supported(self):
        self.assertIn(0x01, supported_pids(bytes.fromhex("4100BE1FA813"), 0))

    def test_svk(self):
        data = bytes.fromhex("0301000400") + bytes.fromhex(
            "0100001234010203" "0600001A2B000102" "0800003C4D050201" "0500005E6F010000")
        out = read_versions.parse_svk(data)
        self.assertEqual(out[0], "HWEL_00001234_001_002_003")
        self.assertEqual(len(out), 4)


if __name__ == "__main__":
    unittest.main()
