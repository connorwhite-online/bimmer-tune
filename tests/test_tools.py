"""Offline tests: a fake gateway on localhost, no car needed.

    python3 -m unittest discover -s tests
"""
import csv
import json
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bimmer.hsfz import (HSFZ, ConnectionLost, GatewayError, NoResponse,  # noqa: E402
                         RefusedRequest, assert_read_only, discover, frame)
from bimmer.decode import (live_values, parse_obd_dtcs, parse_readiness,  # noqa: E402
                           parse_uds_dtcs, supported_pids)
from bimmer import hsfz  # noqa: E402
from fake_car import OK_DDE, VIN, FakeCar  # noqa: E402
import read_versions  # noqa: E402
import smog_precheck  # noqa: E402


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
        gw = FakeCar()
        with HSFZ("127.0.0.1", gw.port) as conn:
            with self.assertRaises(RefusedRequest):
                conn.request(0x12, bytes.fromhex("14FFFFFF"))
            self.assertEqual(conn.request(0x12, bytes.fromhex("22F190"))[3:], VIN)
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


    def test_not_tested_yet_is_not_a_fault(self):
        d = parse_uds_dtcs(bytes.fromhex("5902FF2909000912345650"))
        self.assertEqual([x["is_fault"] for x in d], [True, False])

    def test_live_values(self):
        v = live_values(0x69, bytes.fromhex("0380408000 0000".replace(" ", "")))
        self.assertAlmostEqual(v["egr_a_commanded_pct"], 50.2, places=1)
        self.assertAlmostEqual(v["egr_a_actual_pct"], 25.1, places=1)
        self.assertIsNone(v["egr_a_error_pct"])          # support bit not set
        self.assertIsNone(live_values(0x05, b"")["coolant_c"])  # not -40


    def test_diesel_values(self):
        v = live_values(0x78, bytes.fromhex("03" "0FA0" "1770" "00000000"))
        self.assertEqual(v, {"egt1_c": 360.0, "egt2_c": 560.0, "egt3_c": None, "egt4_c": None})
        v = live_values(0x83, bytes.fromhex("23" "0064" "0032"))   # sensor 2: no result
        self.assertEqual(v, {"nox1_ppm": 100, "nox2_ppm": None})
        v = live_values(0x85, bytes.fromhex("0F" "0064" "00C8" "80" "00000E10"))
        self.assertEqual(v, {"urea_avg_l_h": 0.5, "urea_demand_l_h": 1.0,
                             "urea_tank_pct": 50.2, "nox_warning_s": 3600})
        self.assertEqual(live_values(0x8B, bytes.fromhex("71" "00" "FF" "012C" "01F4")),
                         {"dpf_regen_active": 0, "dpf_regen_trigger_pct": 100.0,
                          "dpf_regen_avg_min": 300, "dpf_regen_avg_km": 500})


class Connection(unittest.TestCase):
    VIN_REQ = bytes.fromhex("22F190")

    def ask(self, car, req=VIN_REQ, ecu=0x12, timeout=0.5):
        with HSFZ("127.0.0.1", car.port, timeout=timeout) as conn:
            return conn.request(ecu, req)

    def test_quirks(self):
        for quirk in ("split", "busy", "pending", "drop", "alive"):
            with self.subTest(quirk):
                self.assertEqual(self.ask(FakeCar(quirks=[quirk]))[3:], VIN)

    def test_alive_check_is_answered(self):
        car = FakeCar(quirks=["alive"])
        with HSFZ("127.0.0.1", car.port) as conn:
            conn.request(0x12, self.VIN_REQ)
            conn.request(0x12, self.VIN_REQ)
        self.assertGreaterEqual(car.alive_replies, 1)

    def test_late_answer_is_not_taken_for_the_next_one(self):
        with HSFZ("127.0.0.1", FakeCar(quirks=["late"]).port, timeout=0.3) as conn:
            with self.assertRaises(NoResponse):
                conn.request(0x12, bytes.fromhex("0105"))
            self.assertEqual(conn.request(0x12, bytes.fromhex("010B")).hex(), "410b64")

    def test_missing_module_fails_at_once(self):
        with self.assertRaises(GatewayError):
            self.ask(FakeCar(), ecu=0x55, timeout=30)

    def test_frame_split_across_a_timeout_stays_in_step(self):
        a, b = socket.socketpair()
        conn = HSFZ.__new__(HSFZ)
        conn.sock, conn._buf, conn.tester, conn.timeout = a, b"", 0xF4, 0.1
        whole = frame(1, b"\x12\xf4\x41\x05\x5a")
        b.sendall(whole[:8])
        with self.assertRaises(NoResponse):
            conn.request(0x12, b"\x01\x05")
        b.sendall(whole[8:])
        threading.Timer(0.03, b.sendall, [frame(1, b"\x12\xf4\x41\x0b\x64")]).start()
        self.assertEqual(conn.request(0x12, b"\x01\x0b"), b"\x41\x0b\x64")
        a.close()
        b.close()

    def test_connection_lost_for_good(self):
        self.addCleanup(setattr, hsfz, "RECONNECT_WAITS", hsfz.RECONNECT_WAITS)
        hsfz.RECONNECT_WAITS = (0.0, 0.05)
        with self.assertRaises(ConnectionLost):
            self.ask(FakeCar(die_after=1))

    def test_discovery(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        srv.bind(("127.0.0.1", 0))

        def answer():
            data, who = srv.recvfrom(100)
            srv.sendto(frame(0x99, b"noise"), who)
            srv.sendto(frame(0x11, b"DIAGADR10BMWMAC001122334455BMWVIN" + VIN), who)
        threading.Thread(target=answer, daemon=True).start()
        cars = discover(2.0, port=srv.getsockname()[1], dests=("127.0.0.1",), ifaces=[])
        srv.close()
        self.assertEqual([c.vin for c in cars], [VIN.decode()])


class SmogVerdict(unittest.TestCase):
    GOOD = {"readiness": {"mil_on": False, "monitors": {"EGR and/or VVT": "ready"}},
            "stored_dtcs": [], "pending_dtcs": [], "permanent_dtcs": [],
            "warmups_since_clear": 40, "km_since_clear": 1000}

    def head(self, **changes):
        return smog_precheck.judge({**self.GOOD, **changes})[0]

    def test_verdicts(self):
        self.assertIn("Looks ready", self.head())
        self.assertIn("NOT READY", self.head(permanent_dtcs=["P0401"]))
        self.assertIn("NOT READY", self.head(stored_dtcs=["P0401"]))
        self.assertIn("NOT YET", self.head(warmups_since_clear=2))

    def test_never_ready_on_missing_data(self):
        for key in self.GOOD:
            with self.subTest(key):
                self.assertIn("CAN'T TELL", self.head(**{key: None}))


class CommandLine(unittest.TestCase):
    """Run the real scripts against the fake car."""

    def run_tool(self, name, car, *args):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name) / "out"
        p = subprocess.run([sys.executable, str(TOOLS / f"{name}.py"), "--ip", car.addr,
                            "--out", str(out), *args], capture_output=True, text=True, timeout=30)
        self.assertNotIn("Traceback", p.stderr)
        return p, out

    def test_read_faults(self):
        car = FakeCar()
        p, out = self.run_tool("read_faults", car, "--scan", "--details")
        self.assertEqual(p.returncode, 0, p.stderr)
        mods = {m["addr"]: m for m in json.loads(out.read_text())["modules"]}
        self.assertEqual(set(mods), {"0x10", "0x12"})
        self.assertIn("2 fault(s)  (+1 codes", p.stdout)
        self.assertNotIn("123456", p.stdout)
        for req in car.seen:
            assert_read_only(req)

    def test_read_faults_keeps_partial_results(self):
        p, out = self.run_tool("read_faults", FakeCar(die_after=4))
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("INCOMPLETE", p.stderr)
        mods = json.loads(out.read_text())["modules"]
        self.assertEqual(mods[0]["dtcs"], [])
        self.assertIn("connection lost", mods[1]["error"])

    def test_codes_survive_a_drop_while_reading_details(self):
        p, out = self.run_tool("read_faults", FakeCar(die_after=3), "--ecu", "0x12", "--details")
        self.assertIn("290900", p.stdout)
        self.assertIn("INCOMPLETE", p.stderr)
        self.assertIn("290900", out.read_text())

    def test_all_modules_silent_is_a_failure(self):
        car = FakeCar()
        car.ecus = {}
        p, _ = self.run_tool("read_faults", car)
        self.assertNotEqual(p.returncode, 0)

    def test_read_versions(self):
        p, _ = self.run_tool("read_versions", FakeCar())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("F020-17-07-505", p.stdout)
        self.assertIn("SWFL_00003C4D_005_002_001", p.stdout)

    def test_smog(self):
        p, _ = self.run_tool("smog_precheck", FakeCar())
        self.assertIn("Looks ready", p.stdout)
        p, _ = self.run_tool("smog_precheck", FakeCar({**OK_DDE, "0101": None}))
        self.assertIn("CAN'T TELL", p.stdout)
        p, _ = self.run_tool("smog_precheck", FakeCar({}))
        self.assertIn("no OBD-II answer", p.stderr)

    def test_live_egr(self):
        p, out = self.run_tool("live_egr", FakeCar(), "--seconds", "0.5", "--interval", "0.1")
        self.assertEqual(p.returncode, 0, p.stderr)
        with out.open() as f:
            row = next(csv.DictReader(f))
        self.assertEqual(float(row["rpm"]), 800.0)
        self.assertAlmostEqual(float(row["egr_a_actual_pct"]), 25.1, places=1)
        self.assertIn("egr_a_error_pct", p.stdout)
        self.assertNotIn("dpf", p.stdout)

    def test_live_diesel(self):
        p, out = self.run_tool("live_egr", FakeCar(), "--diesel", "--seconds", "0.3")
        self.assertEqual(p.returncode, 0, p.stderr)
        with out.open() as f:
            row = next(csv.DictReader(f))
        self.assertEqual((row["dpf_delta_kpa"], row["dpf_regen_active"]), ("-1.0", "1"))
        self.assertIn("doesn't offer: 7C, 78, 83, 85", p.stderr)


if __name__ == "__main__":
    unittest.main()
