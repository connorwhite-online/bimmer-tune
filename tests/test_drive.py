"""The drive recorder: engine on and off, dropouts, new faults, being killed."""
import csv
import json
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bimmer.decode import live_values  # noqa: E402
from bimmer.hsfz import assert_read_only  # noqa: E402
from fake_car import OK_DDE, FakeCar, bitmap  # noqa: E402

DDE = {**OK_DDE, "0100": bitmap(0x00, [1, 4, 5, 0x0C, 0x0D, 0x0F, 0x10, 0x20]),
       "0104": "410480", "0140": bitmap(0x40, [0x49, 0x60]), "0149": "414980", "010F": "410F3C",
       "0160": bitmap(0x60, [0x62, 0x69, 0x70, 0x7A, 0x80]), "0162": "4162A0",
       "0170": "4170" + "03" + "1000" + "0F00" + "0000000000"}


class Drive(unittest.TestCase):
    def start(self, car, *extra):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        return subprocess.Popen(
            [sys.executable, str(TOOLS / "drive_log.py"), "--ip", car.addr, "--out", tmp.name,
             "--poll", "0.1", "--interval", "0.05", "--fault-every", "0.3", "--end-after", "2",
             "--wait", "10", *extra], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def finish(self, p, car):
        out = p.communicate(timeout=60)[0]
        self.assertNotIn("Traceback", out)
        for req in car.seen:
            assert_read_only(req)
        return out

    def rows(self):
        with (self.dir / "drive.csv").open() as f:
            return list(csv.DictReader(f))

    def faults(self):
        return [json.loads(x) for x in (self.dir / "faults.jsonl").read_text().splitlines()]

    @staticmethod
    def after(secs, fn):
        threading.Timer(secs, fn).start()

    def test_whole_drive(self):
        car = FakeCar({**DDE, "010C": "410C0000"})
        dde = car.ecus[0x12]
        self.after(1, lambda: dde.update({"010C": "410C0C80"}))
        self.after(2.5, lambda: dde.update({"1902FF": "5902FF290900092736002F"}))
        self.after(4, lambda: dde.update({"010C": "410C0000"}))
        p = self.start(car)
        out = self.finish(p, car)
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("finished (engine off)", out)
        self.assertIn("ENGINE CODES CHANGED", out)
        self.assertIn("273600 0x2F ACTIVE", out)
        rows = self.rows()
        self.assertGreater(len(rows), 20)
        self.assertEqual(float(rows[0]["boost_wanted_kpa"]), 128)
        self.assertEqual(float(rows[0]["boost_actual_kpa"]), 120)
        self.assertTrue(all(r["pedal_pct"] for r in rows[:10]))
        for col in ("load_pct", "coolant_c", "dpf_delta_kpa", "intake_air_c"):  # took turns
            self.assertTrue(any(r[col] for r in rows), col)
        self.assertEqual(len((self.dir / "raw.jsonl").read_text().splitlines()), len(rows))
        self.assertEqual([len(f["faults"]) for f in self.faults()], [2, 2])

    def test_stop_at_a_light_does_not_end_it(self):
        car = FakeCar(DDE)
        dde = car.ecus[0x12]
        self.after(1.5, lambda: dde.update({"010C": "410C0000"}))
        self.after(2.7, lambda: dde.update({"010C": "410C0C80"}))
        self.after(4, lambda: dde.update({"010C": "410C0000"}))
        out = self.finish(self.start(car), car)
        self.assertEqual(out.count("finished"), 1)
        self.assertGreater(float(self.rows()[-1]["t"]), 4)

    def test_cable_out_and_back(self):
        car = FakeCar(DDE, die_after=150)

        def replug():
            while car.is_alive():
                time.sleep(0.05)
            time.sleep(10)  # longer than one request keeps trying
            self.second = FakeCar(DDE, port=car.port)
            time.sleep(8)
            self.second.ecus[0x12]["010C"] = "410C0000"
        threading.Thread(target=replug, daemon=True).start()
        out = self.finish(self.start(car, "--end-after", "30", "--max", "24"), car)
        self.assertIn("lost the car", out)
        self.assertIn("car is back", out)
        t = [float(r["t"]) for r in self.rows()]
        self.assertTrue(any(b - a > 8 for a, b in zip(t, t[1:])))
        self.assertGreater(sum(x > 14 for x in t), 10)

    def test_module_silent_then_back(self):
        car = FakeCar(DDE)
        ecus = car.ecus
        self.after(1.5, lambda: setattr(car, "ecus", {}))
        self.after(4, lambda: setattr(car, "ecus", ecus))
        self.after(6, lambda: ecus[0x12].update({"010C": "410C0000"}))
        out = self.finish(self.start(car, "--end-after", "5"), car)
        self.assertIn("car is back", out)
        self.assertGreater(float(self.rows()[-1]["t"]), 5)

    def test_killed_keeps_everything(self):
        car = FakeCar(DDE)
        for sig in (signal.SIGTERM, signal.SIGKILL):
            p = self.start(car)
            time.sleep(2)
            p.send_signal(sig)
            self.finish(p, car)
            self.assertGreater(len(self.rows()), 5)
            self.assertEqual(len(self.faults()), 1)

    def test_engine_never_started(self):
        car = FakeCar({**DDE, "010C": "410C0000"})
        p = self.start(car, "--wait", "1")
        self.finish(p, car)
        self.assertEqual(p.returncode, 2)

    def test_short_answers_give_no_value(self):
        for pid in (0x6B, 0x6D, 0x70, 0x71, 0x73, 0x77, 0x42, 0x5E):
            self.assertTrue(all(v is None for v in live_values(pid, b"\xff").values()))


if __name__ == "__main__":
    unittest.main()
