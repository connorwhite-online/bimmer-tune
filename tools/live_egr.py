#!/usr/bin/env python3
"""Log EGR-related live data to CSV over OBD-II mode 01 (read-only).

Commanded vs actual EGR, EGR error, air mass (MAF), manifold pressure, rpm,
coolant: whichever of the old and new PIDs this DDE supports.
Useful for the "does air mass drop when EGR opens?" check in
docs/01-egr-diagnosis.md. Only mode 01 requests are sent.

    python3 tools/live_egr.py --seconds 120 --out runs/egr-idle.csv
    python3 tools/live_egr.py --diesel     # + soot filter, exhaust, NOx, urea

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
from bimmer import ConnectionLost, NoResponse, connect  # noqa: E402
from bimmer.decode import DIESEL_PIDS, LIVE_PIDS, live_columns, live_values, read_supported_pids  # noqa: E402


def summarize(rows: list[dict]) -> list[str]:
    """min / average / max per column, for a quick look without a spreadsheet."""
    out = []
    for name in [k for k in rows[0] if k != "t"] if rows else []:
        vals = [r[name] for r in rows if r[name] is not None]
        out.append(f"{name:<22} " + (f"min {min(vals):8.1f}  avg {sum(vals) / len(vals):8.1f}  "
                                     f"max {max(vals):8.1f}" if vals else "no data"))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip")
    ap.add_argument("--ecu", type=lambda v: int(v, 0), default=0x12)
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--interval", type=float, default=0.5)
    ap.add_argument("--diesel", action="store_true",
                    help="also log soot filter, exhaust temperature, NOx and urea values")
    ap.add_argument("--out", default="runs/egr-live.csv")
    args = ap.parse_args()

    conn, _ = connect(args.ip)
    rows: list[dict] = []
    stopped = None

    def ask(pid: int) -> bytes | None:
        try:
            r = conn.request(args.ecu, bytes([0x01, pid]))
        except NoResponse:
            return None
        return r if r[0] == 0x41 else None

    with conn:
        try:
            supported = read_supported_pids(ask)
        except ConnectionLost as e:
            sys.exit(str(e))
        if supported is None:
            sys.exit("No OBD-II answer over ENET; see docs/02-smog-check.md, Fallback.")
        conn.timeout = 1.0  # one silent value must not stall the whole log
        pids = [p for p in LIVE_PIDS if p in supported]
        if args.diesel:
            extra = [p for p in DIESEL_PIDS if p in supported]
            pids += extra
            missing = [f"{p:02X}" for p in DIESEL_PIDS if p not in extra]
            if missing:
                print(f"Diesel PIDs this DDE doesn't offer: {', '.join(missing)}", file=sys.stderr)
        if not {0x2C, 0x69} & set(pids):
            print("This DDE offers no EGR data over OBD-II (PIDs 2C, 69).", file=sys.stderr)
        if not pids:
            sys.exit("None of the wanted live values are supported.")
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", newline="") as f:
            w = csv.DictWriter(f, ["t"] + [c for p in pids for c in live_columns(p)])
            w.writeheader()
            t0 = time.monotonic()
            try:
                while (t := time.monotonic() - t0) < args.seconds:
                    row: dict = {"t": round(t, 1)}
                    for p in pids:
                        r = ask(p)
                        row.update(live_values(p, r[2:] if r else b""))
                    w.writerow(row)
                    f.flush()
                    rows.append(row)
                    print("  ".join(f"{k}={'-' if v is None else v}" for k, v in row.items()),
                          flush=True)
                    time.sleep(max(0.0, args.interval - (time.monotonic() - t0 - t)))
            except KeyboardInterrupt:
                print("Stopped.", file=sys.stderr)
            except ConnectionLost as e:
                stopped = str(e)
    print("\n" + "\n".join(summarize(rows)))
    print(f"\nSaved {out}", file=sys.stderr)
    if stopped:
        sys.exit(f"INCOMPLETE: {stopped}")


if __name__ == "__main__":
    main()
