#!/usr/bin/env python3
"""Log EGR-related live data to CSV over OBD-II mode 01 (read-only).

Commanded EGR vs EGR error, air mass (MAF), manifold pressure, rpm, coolant.
Useful for the "does air mass drop when EGR opens?" check in
docs/01-egr-diagnosis.md. Only mode 01 requests are sent.

    python3 tools/live_egr.py --seconds 120 --out runs/egr-idle.csv

Run it with the engine idling warm, then again on a steady drive with a
passenger holding the laptop. Never operate the laptop while driving.
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bimmer import HSFZ, NoResponse, connect, describe_negative  # noqa: E402
from bimmer.decode import parse_live, supported_pids  # noqa: E402

WANTED = [0x0C, 0x05, 0x10, 0x0B, 0x2C, 0x2D, 0x0D]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip")
    ap.add_argument("--ecu", type=lambda v: int(v, 0), default=0x12)
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--interval", type=float, default=0.5)
    ap.add_argument("--out", default="runs/egr-live.csv")
    args = ap.parse_args()

    ip, _ = connect(args.ip)
    with HSFZ(ip) as conn:
        try:
            sup = conn.request(args.ecu, bytes.fromhex("0100"))
        except NoResponse:
            sys.exit("No OBD-II answer over ENET; see docs/02-smog-check.md, Fallback.")
        if describe_negative(sup):
            sys.exit(f"DDE refused OBD mode 01: {describe_negative(sup)}")
        pids = supported_pids(sup, 0)
        if 0x20 in pids:
            pids += supported_pids(conn.request(args.ecu, bytes.fromhex("0120")), 0x20)
        cols = [p for p in WANTED if p in pids]
        missing = [f"0x{p:02X}" for p in WANTED if p not in pids]
        if missing:
            print(f"Not supported by this DDE: {', '.join(missing)}", file=sys.stderr)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["t"] + [f"pid_{p:02X}" for p in cols])
            t0 = time.time()
            while time.time() - t0 < args.seconds:
                row = [f"{time.time() - t0:.1f}"]
                for p in cols:
                    try:
                        r = conn.request(args.ecu, bytes([0x01, p]))
                        row.append(parse_live(p, r[2:]) if r[:1] == b"\x41" else "")
                    except NoResponse:
                        row.append("")
                w.writerow(row)
                print("  ".join(row), flush=True)
                time.sleep(args.interval)
    print(f"Saved {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
