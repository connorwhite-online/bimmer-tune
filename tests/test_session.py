"""The unattended session: sleeping modules, engine off, car lost mid-way."""
import json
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
from bimmer.hsfz import assert_read_only  # noqa: E402
from fake_car import OK_DDE, FakeCar  # noqa: E402


class Session(unittest.TestCase):
    def run_session(self, car, *extra):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = subprocess.run([sys.executable, str(TOOLS / "run_session.py"), "--ip", car.addr,
                            "--out", tmp.name, "--poll", "0.1", "--live", "0.5",
                            "--wait-car", "20", "--wait-engine", "3", *extra],
                           capture_output=True, text=True, timeout=100)
        self.assertNotIn("Traceback", p.stdout + p.stderr)
        for req in car.seen:
            assert_read_only(req)
        return p, Path(tmp.name)

    def codes(self, path):
        mods = json.loads(path.read_text())["modules"]
        return [d["dtc"] for m in mods if m["addr"] == "0x12" for d in m["dtcs"]]

    def test_everything_works(self):
        p, out = self.run_session(FakeCar())
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("5 of 5 steps complete", p.stdout)
        self.assertIn("290900", self.codes(out / "faults.json"))

    def test_modules_wake_after_the_gateway(self):
        car = FakeCar()
        ecus, car.ecus = car.ecus, {}
        threading.Timer(1.5, lambda: setattr(car, "ecus", ecus)).start()
        p, out = self.run_session(car)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("290900", self.codes(out / "faults.json"))

    def test_engine_started_late(self):
        car = FakeCar({**OK_DDE, "010C": "410C0000"})
        threading.Timer(2.0, lambda: car.ecus[0x12].update({"010C": "410C0C80"})).start()
        p, _ = self.run_session(car, "--wait-engine", "15")
        self.assertIn("] engine running", p.stdout)

    def test_engine_never_started(self):
        p, _ = self.run_session(FakeCar({**OK_DDE, "010C": "410C0000"}))
        self.assertIn("ENGINE NOT RUNNING", p.stdout)

    def test_no_obd_over_enet_still_saves_faults(self):
        dde = {k: v for k, v in OK_DDE.items() if k[:2] in ("22", "19")}
        p, out = self.run_session(FakeCar(dde))
        self.assertEqual(p.returncode, 1)
        self.assertIn("does not report rpm", p.stdout)
        self.assertIn("290900", self.codes(out / "faults.json"))

    def test_car_unplugged_and_back(self):
        """Gone for 10 s in the middle of a step: the step must run again."""
        car = FakeCar(die_after=20)

        def replug():
            while car.is_alive():
                time.sleep(0.05)
            time.sleep(10)
            self.second = FakeCar(port=car.port)
        threading.Thread(target=replug, daemon=True).start()
        p, out = self.run_session(car, "--wait-engine", "20")
        self.assertEqual(p.returncode, 0, p.stdout[-3000:])
        self.assertIn("try 2", p.stdout)
        self.assertIn("290900", self.codes(out / "faults.json"))

    def test_no_car(self):
        car = FakeCar()
        car.srv.close()
        p, _ = self.run_session(car, "--wait-car", "1")
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
