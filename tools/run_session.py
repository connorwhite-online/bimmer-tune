#!/usr/bin/env python3
"""Wait for the car, then run every read-only tool by itself.

    python3 tools/run_session.py

Plug in the ENET cable and switch the ignition on; after the "waiting for a
running engine" line, start the engine outdoors and let it idle. Results go
to runs/session-<time>/. If the car drops out, a step waits and runs again.
"""
from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from bimmer import HSFZ, ConnectionLost, NoResponse, discover  # noqa: E402

DDE = 0x12


def say(*a) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}]", *a, flush=True)


class Session:
    def __init__(self, args):
        self.args = args
        self.out = Path(args.out or TOOLS.parent / "runs" / f"session-{dt.datetime.now():%Y%m%d-%H%M%S}")

    def ask_dde(self, req: str) -> bytes | None:
        """One question to the engine module; None if car or module is silent."""
        if self.args.ip:
            ip, _, port = self.args.ip.partition(":")
            targets = [(ip, int(port or 6801), None)]
        else:
            targets = [(c.ip, 6801, c.iface) for c in discover(3.0)]
        for ip, port, iface in targets:
            try:
                with HSFZ(ip, port, timeout=2.0, iface=iface) as conn:
                    return conn.request(DDE, bytes.fromhex(req))
            except (OSError, NoResponse, ConnectionLost):
                continue
        return None

    def wait_awake(self, limit: float) -> bool:
        """The gateway answers before the modules do, so wait for the engine's."""
        end = time.time() + limit
        while self.ask_dde("22F190") is None:
            if time.time() > end:
                return False
            time.sleep(self.args.poll)
        return True

    def run(self, tool: str, name: str, *extra: str, limit: float = 600) -> bool:
        self.out.mkdir(parents=True, exist_ok=True)
        for attempt in range(1, 4):
            # each try has its own file, so a failed retry never replaces data
            target = self.out / (name if attempt == 1 else f"try{attempt}-{name}")
            cmd = [sys.executable, str(TOOLS / tool), "--out", str(target), *extra]
            if self.args.ip:
                cmd += ["--ip", self.args.ip]
            log = target.with_name(target.name + ".log")
            with log.open("w") as f:
                try:
                    code = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=limit).returncode
                except subprocess.TimeoutExpired:
                    code = "timeout"
            say(f"{tool} {' '.join(extra)}: {'ok' if code == 0 else f'failed ({code})'}, try {attempt}")
            print(log.read_text()[-6000:], flush=True)
            if code == 0:
                return True
            if attempt < 3 and not self.wait_awake(self.args.wait_engine):
                break
        return False

    def wait_engine(self) -> bool:
        end, refused = time.time() + self.args.wait_engine, 0
        while time.time() < end:
            r = self.ask_dde("010C")
            if r and r[0] == 0x41 and len(r) >= 4:
                if (256 * r[2] + r[3]) / 4 > 300:
                    return True
            elif r and r[0] == 0x7F:
                refused += 1
                if refused >= 3:
                    say("the engine module does not report rpm this way")
                    return False
            time.sleep(self.args.poll)
        return False

    def main(self) -> int:
        say("waiting for the car")
        if not self.wait_awake(self.args.wait_car):
            say("the car never showed up")
            return 2
        say("car found, engine module awake")
        live = self.args.live
        results = [  # most valuable first, in case the session is cut short
            self.run("read_faults.py", "faults.json"),
            self.run("read_versions.py", "versions.json"),
            self.run("read_faults.py", "faults-details.json", "--scan", "--details", limit=1200)]
        say("waiting for a running engine")
        say("engine running" if self.wait_engine() else "ENGINE NOT RUNNING: reading what is available")
        results += [
            self.run("smog_precheck.py", "smog.json"),
            self.run("live_egr.py", "live.csv", "--diesel", "--seconds", str(live), limit=live + 180)]
        say(f"{sum(results)} of {len(results)} steps complete: {self.out}")
        return 0 if all(results) else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip")
    ap.add_argument("--out")
    ap.add_argument("--wait-car", type=float, default=24 * 3600, help="seconds")
    ap.add_argument("--wait-engine", type=float, default=25 * 60, help="seconds")
    ap.add_argument("--live", type=float, default=120, help="seconds of live data")
    ap.add_argument("--poll", type=float, default=5)
    sys.exit(Session(ap.parse_args()).main())
