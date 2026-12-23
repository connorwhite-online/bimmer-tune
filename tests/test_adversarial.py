"""Hostile and broken cars. Whatever the network does, the tools must stop by
themselves, never crash, never send anything but reads, and keep good data."""
import contextlib
import io
import random
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bimmer import hsfz  # noqa: E402
from bimmer.decode import (ALL_PIDS, live_values, parse_live, parse_uds_dtcs,  # noqa: E402
                           read_supported_pids)
from bimmer.hsfz import HSFZ, ConnectionLost, NoResponse, RefusedRequest, assert_read_only  # noqa: E402
from fake_car import OK_DDE, FakeCar, frame  # noqa: E402
import read_faults  # noqa: E402
import read_versions  # noqa: E402
import smog_precheck  # noqa: E402

SEEDS = 150


class HostileCar(FakeCar):
    """Mangles answers at random."""

    def __init__(self, seed):
        self.rng = random.Random(seed)
        super().__init__()

    def serve(self, c):
        real, rng = c, self.rng

        class Mangler:
            def makefile(self, mode):
                return real.makefile(mode)

            def sendall(self, data):
                roll = rng.random()
                if roll < 0.04:
                    return                                       # lost
                if roll < 0.08:
                    data = data[:6] + rng.randbytes(len(data) - 6) if hasattr(rng, "randbytes") \
                        else data[:6] + bytes(rng.randrange(256) for _ in data[6:])
                elif roll < 0.12:
                    n = rng.randrange(0, 5)                       # shortened, valid frame
                    data = frame(1, data[6:6 + n])
                elif roll < 0.16:
                    data = data + data                            # sent twice
                elif roll < 0.18:
                    data = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 40)))
                elif roll < 0.20:
                    raise OSError("hang up")
                elif roll < 0.24:
                    data = frame(rng.choice([0x10, 0x12, 0x40, 0x45, 0xFF, 0x7777]), b"\xf4\x12") + data
                real.sendall(data)
        super().serve(Mangler())


class Fuzz(unittest.TestCase):
    def setUp(self):
        self.waits, hsfz.RECONNECT_WAITS = hsfz.RECONNECT_WAITS, (0.0, 0.01)

    def tearDown(self):
        hsfz.RECONNECT_WAITS = self.waits

    def test_tools_survive_hostile_cars(self):
        lost = finished = 0
        for seed in range(SEEDS):
            car = HostileCar(seed)
            start = time.monotonic()
            try:
                with contextlib.redirect_stderr(io.StringIO()), \
                        HSFZ("127.0.0.1", car.port, timeout=0.02) as conn:
                    report = {}
                    read_faults.read_ecu(conn, 0x12, True, report)
                    read_versions.read_module(conn, 0x10)
                    rep = {}
                    smog_precheck.read_all(conn, 0x12, rep)
                    smog_precheck.judge(rep)
                finished += 1
            except ConnectionLost:
                lost += 1
            except SystemExit:
                finished += 1    # "no OBD-II answer"
            except Exception as e:
                self.fail(f"seed {seed}: {type(e).__name__}: {e}")
            self.assertLess(time.monotonic() - start, 15, f"seed {seed} was slow")
            for req in car.seen:
                assert_read_only(req)
            car.srv.close()
        self.assertGreater(finished, SEEDS // 2, f"{lost} runs lost the connection")

    def test_decoders_survive_random_bytes(self):
        rng = random.Random(1)
        for _ in range(20000):
            data = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 14)))
            parse_uds_dtcs(data)
            read_versions.parse_svk(data)
            read_versions.text_or_hex(data)
            parse_live(rng.randrange(256), data)
            live_values(rng.choice(list(ALL_PIDS)), data)
            read_supported_pids(lambda pid: data)


class Guard(unittest.TestCase):
    def test_every_service_and_subfunction(self):
        allowed = set()
        for sid in range(256):
            for tail in [b"", *(bytes([s]) for s in range(256)), b"\xff\xff\xff"]:
                try:
                    assert_read_only(bytes([sid]) + tail)
                    allowed.add(sid)
                except RefusedRequest:
                    pass
        self.assertEqual(allowed, {0x01, 0x02, 0x03, 0x07, 0x09, 0x0A, 0x19, 0x22, 0x3E})

    def test_only_the_client_sends(self):
        """No other file may open its own socket and get around the guard."""
        tools = Path(hsfz.__file__).resolve().parent.parent
        for f in tools.rglob("*.py"):
            if f.name != "hsfz.py":
                self.assertNotRegex(f.read_text(), r"\bimport socket|sendall|sendto|\.sock\b", f.name)


class Stale(unittest.TestCase):
    def test_details_of_another_fault_are_refused(self):
        ask = bytes.fromhex("1906255C00FF")
        self.assertFalse(hsfz.is_answer_to(ask, bytes.fromhex("590629090009AA")))
        self.assertTrue(hsfz.is_answer_to(ask, bytes.fromhex("5906255C0009AA")))

    def test_answer_in_the_buffer_before_asking_is_dropped(self):
        car = FakeCar()
        with HSFZ("127.0.0.1", car.port, timeout=0.5) as conn:
            conn._buf = frame(1, b"\x12\xf4\x41\x05\x00")     # old: -40 C
            self.assertEqual(conn.request(0x12, b"\x01\x05").hex(), "41055a")

    def test_endless_pending_and_busy_give_up(self):
        limit, hsfz.PENDING_TOTAL = hsfz.PENDING_TOTAL, 0.3
        self.addCleanup(setattr, hsfz, "PENDING_TOTAL", limit)
        car = FakeCar({**OK_DDE, "0105": "7F0178", "010B": "7F0121"})
        with HSFZ("127.0.0.1", car.port, timeout=0.3) as conn:
            with self.assertRaises(NoResponse):
                conn.request(0x12, b"\x01\x05")
            self.assertEqual(conn.request(0x12, b"\x01\x0b").hex(), "7f0121")


if __name__ == "__main__":
    unittest.main()
