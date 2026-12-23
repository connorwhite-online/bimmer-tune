#!/usr/bin/env python3
"""Record a drive hands-free (read-only): live engine data plus fault changes.

    python3 tools/drive_log.py

Start it while parked, then leave the laptop alone. It waits for the engine,
records until the engine has been off for 10 minutes, and reconnects by itself
if the cable or car drops out. Every row is written at once, so nothing is
lost if the Mac dies. Never operate the laptop while driving, and keep the
cable clear of the pedals.

runs/drive-<time>/
    drive.csv      decoded values (slow ones are asked in turn, so have gaps)
    raw.jsonl      the car's own bytes for every row
    faults.jsonl   the engine's fault codes, at the start and at every change
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bimmer import HSFZ, ConnectionLost, NoResponse, discover  # noqa: E402
from bimmer.decode import (ALL_PIDS, live_columns, live_values, parse_uds_dtcs,  # noqa: E402
                           read_supported_pids)
from live_egr import summarize  # noqa: E402

DDE = 0x12
RPM = 0x0C
# Asked on every row; everything else takes turns, one per row.
FAST = [RPM, 0x0D, 0x10, 0x66, 0x69, 0x2C, 0x2D, 0x70, 0x0B, 0x87, 0x49, 0x61, 0x62]
SILENT_LIMIT = 3  # unanswered rpm requests before looking for the car again


def say(*a) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}]", *a, flush=True)


class Stop(Exception):
    pass


class Recorder:
    def __init__(self, args):
        self.args = args
        self.out = Path(args.out or Path(__file__).resolve().parent.parent / "runs"
                        / f"drive-{dt.datetime.now():%Y%m%d-%H%M%S}")
        self.conn: HSFZ | None = None
        self.pids: list[int] = []
        self.rows: list[dict] = []
        self.codes: dict[str, str] | None = None
        self.csv = self.writer = self.raw = None
        self.awake = False

    # ---- the car ----

    def ask(self, req: bytes) -> bytes | None:
        """None if the module stays silent; ConnectionLost if the link is gone."""
        try:
            return self.conn.request(DDE, req, pending_limit=3.0)
        except NoResponse:
            return None

    def ask_pid(self, pid: int) -> bytes | None:
        r = self.ask(bytes([0x01, pid]))
        return r if r and r[0] == 0x41 else None

    def rpm(self) -> float | None:
        r = self.ask_pid(RPM)
        return live_values(RPM, r[2:])["rpm"] if r else None

    def hang_up(self) -> None:
        if self.conn:
            self.conn.close()
        self.conn = None

    def find_car(self) -> bool:
        """One attempt. The address can change, so look it up every time."""
        self.hang_up()
        if self.args.ip:
            ip, _, port = self.args.ip.partition(":")
            targets = [(ip, int(port or 6801), None)]
        else:
            targets = [(c.ip, 6801, c.iface) for c in discover(2.0)]
        for ip, port, iface in targets:
            try:
                self.conn = HSFZ(ip, port, timeout=1.0, iface=iface)
                if self.rpm() is not None:
                    self.keep_awake()
                    return True
            except (OSError, ConnectionLost):
                pass
            self.hang_up()
        return False

    def keep_awake(self) -> None:
        """macOS: no idle sleep from the first contact until this program ends."""
        if sys.platform == "darwin" and not self.awake:
            self.awake = True
            say("car found")
            try:
                subprocess.Popen(["caffeinate", "-di", "-w", str(os.getpid())])
            except OSError:
                say("could not keep the Mac awake; run caffeinate -di yourself")

    # ---- files ----

    def open_files(self) -> None:
        supported = read_supported_pids(self.ask_pid) or []
        self.pids = [p for p in ALL_PIDS if p in supported]
        if RPM not in self.pids:
            self.pids.insert(0, RPM)
        self.fast = [p for p in FAST if p in self.pids]
        self.slow = [p for p in self.pids if p not in self.fast]
        self.out.mkdir(parents=True, exist_ok=True)
        self.csv = (self.out / "drive.csv").open("w", newline="")
        self.raw = (self.out / "raw.jsonl").open("w")
        cols = [c for p in self.pids for c in live_columns(p)]
        self.writer = csv.DictWriter(self.csv, ["time", "t"] + cols, restval="")
        self.writer.writeheader()
        say(f"recording {len(cols)} values to {self.out}")

    def record_row(self, rpm_answer: bytes, turn: int) -> None:
        now = time.time()
        row = {"time": f"{dt.datetime.fromtimestamp(now):%H:%M:%S.%f}"[:-5],
               "t": round(now - self.started, 1)}
        raw = {"t": row["t"]}
        wanted = self.fast + ([self.slow[turn % len(self.slow)]] if self.slow else [])
        try:
            for p in wanted:
                r = rpm_answer if p == RPM else self.ask_pid(p)
                if r:
                    raw[f"{p:02X}"] = r[2:].hex()
                    row.update(live_values(p, r[2:]))
        finally:  # a link lost half-way still keeps the first half
            self.writer.writerow(row)
            self.csv.flush()
            self.raw.write(json.dumps(raw) + "\n")
            self.raw.flush()
            self.rows.append(row)

    def check_faults(self) -> None:
        """Write the engine's codes down when any of them changes."""
        found = parse_uds_dtcs(self.ask(bytes.fromhex("1902FF")))
        if found is None:
            return
        faults = {d["dtc"]: d for d in found if d["is_fault"]}
        codes = {c: d["status"] for c, d in faults.items()}
        if codes == self.codes:
            return
        for c, d in faults.items():
            if (self.codes or {}).get(c) != d["status"]:
                r = self.ask(bytes.fromhex("1904" + c + "FF"))  # conditions when it set
                d["snapshot_raw"] = r.hex() if r else None
        with (self.out / "faults.jsonl").open("a") as f:
            f.write(json.dumps({"time": dt.datetime.now().isoformat(timespec="seconds"),
                                "t": round(time.time() - self.started, 1),
                                "faults": list(faults.values())}) + "\n")
        what = "engine codes at the start" if self.codes is None else "ENGINE CODES CHANGED"
        say(f"{what}: " + (", ".join(
            f"{c} {s}{' ACTIVE' if faults[c]['test_failed_now'] else ''}"
            for c, s in codes.items()) or "none"))
        self.codes = codes

    # ---- the drive ----

    def drive(self) -> str:
        a = self.args
        say("waiting for a running engine")
        limit = time.time() + a.wait
        last_engine = next_faults = 0.0
        silent, turn, engine_on, linked = 0, 0, False, False
        while True:
            now = time.time()
            if self.writer is None:
                if now > limit:
                    return "the engine was never started"
            elif now - self.started > a.max:
                return "time limit reached"
            elif now - last_engine > a.end_after:
                return "engine off"
            try:
                if self.conn is None:
                    if not self.find_car():
                        time.sleep(a.poll)
                        continue
                    silent = 0
                    if self.writer is not None and not linked:
                        say("car is back, still recording")
                    linked = True
                answer = self.ask_pid(RPM)
                if answer is None:
                    silent += 1
                    if silent >= SILENT_LIMIT:
                        raise ConnectionLost("the engine module went silent")
                    continue
                silent = 0
                running = (live_values(RPM, answer[2:])["rpm"] or 0) > 300
                if running:
                    last_engine = now
                elif self.writer is None:
                    time.sleep(a.poll)
                    continue
                if self.writer is None:
                    self.started = now
                    say("engine running")
                    self.open_files()
                if running != engine_on:
                    if engine_on:
                        next_faults = 0  # it may switch off for good: read codes now
                    engine_on = running
                if now >= next_faults:
                    self.check_faults()
                    next_faults = time.time() + a.fault_every
                self.record_row(answer, turn)
                turn += 1
                time.sleep(max(0.0, a.interval - (time.time() - now)))
            except (ConnectionLost, OSError) as e:
                if self.writer is not None and linked:
                    say(f"lost the car ({e}), looking for it")
                linked = False
                self.hang_up()

    def main(self) -> int:
        def stop(*_):
            raise Stop
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        try:
            why = self.drive()
        except Stop:
            why = "stopped by hand"
        self.hang_up()
        if self.writer is None:
            say(f"nothing recorded: {why}")
            return 2
        self.csv.close()
        self.raw.close()
        text = "\n".join(summarize([{c: r.get(c) for c in self.writer.fieldnames if c != "time"}
                                    for r in self.rows]))
        (self.out / "summary.txt").write_text(text + "\n")
        print(text)
        say(f"finished ({why}): {len(self.rows)} rows, "
            f"{self.rows[-1]['t'] / 60 if self.rows else 0:.0f} min, {self.out}")
        return 0 if self.rows else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip")
    ap.add_argument("--out")
    ap.add_argument("--wait", type=float, default=24 * 3600, help="seconds to wait for the engine")
    ap.add_argument("--end-after", type=float, default=600, help="seconds of engine off that end the drive")
    ap.add_argument("--max", type=float, default=4 * 3600, help="longest recording, seconds")
    ap.add_argument("--interval", type=float, default=0.5, help="seconds per row, at best")
    ap.add_argument("--fault-every", type=float, default=60, help="seconds between fault checks")
    ap.add_argument("--poll", type=float, default=2)
    sys.exit(Recorder(ap.parse_args()).main())
