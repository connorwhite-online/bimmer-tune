#!/usr/bin/env python3
"""Read the fault memory of every module (read-only) and save it as JSON.

Sends only UDS 0x22 (read data) and 0x19 (read DTC info). It cannot clear,
code or flash anything: the client refuses those services.

    python3 tools/read_faults.py                     # default module list
    python3 tools/read_faults.py --ecu 0x12          # DDE only
    python3 tools/read_faults.py --ecu 0x12 --details   # + extended data per code
    python3 tools/read_faults.py --scan              # find every module that answers
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bimmer import KNOWN_ECUS, HSFZ, ConnectionLost, NoResponse, connect, describe_negative  # noqa: E402
from bimmer.decode import parse_uds_dtcs  # noqa: E402


def read_ecu(conn: HSFZ, addr: int, details: bool, out: dict) -> None:
    """Fills `out` as it goes, so a lost connection keeps what was read."""
    out.update({"addr": f"0x{addr:02X}", "name": KNOWN_ECUS.get(addr, "")})
    try:
        vin = conn.request(addr, bytes.fromhex("22F190"))
        out["vin"] = vin[3:].decode("ascii", "replace") if vin[:1] == b"\x62" else describe_negative(vin)
    except NoResponse:
        out["error"] = "no answer"
        return
    try:
        resp = conn.request(addr, bytes.fromhex("1902FF"))
    except NoResponse:
        out["error"] = "answers, but gave no fault memory"
        return
    dtcs = parse_uds_dtcs(resp)
    out["dtcs"] = dtcs if dtcs is not None else describe_negative(resp) or resp.hex()
    if details and isinstance(dtcs, list):
        for d in (d for d in dtcs if d["is_fault"]):
            code = bytes.fromhex(d["dtc"])
            # 19 06: extended data (BMW keeps mileage, count, etc. here)
            # 19 04: snapshot (conditions when it set). Raw hex: decoding the
            # fields needs BMW's SGBD files, but mileage is often readable.
            for name, sub in (("extended", 0x06), ("snapshot", 0x04)):
                try:
                    r = conn.request(addr, bytes([0x19, sub]) + code + b"\xFF")
                    d[name + "_raw"] = r.hex()
                except NoResponse:
                    d[name + "_raw"] = None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip")
    ap.add_argument("--ecu", type=lambda v: int(v, 0), action="append")
    ap.add_argument("--scan", action="store_true", help="probe 0x00-0x7F for modules")
    ap.add_argument("--details", action="store_true", help="also read extended/snapshot data")
    ap.add_argument("--out", default=None, help="JSON file (default: runs/faults-<time>.json)")
    args = ap.parse_args()

    conn, ident = connect(args.ip)
    lost = None
    with conn:
        if args.scan:
            addrs = []
            conn.timeout = 1.0
            for a in range(0x00, 0x80):
                try:
                    conn.request(a, bytes.fromhex("22F190"))
                    addrs.append(a)
                    print(f"  0x{a:02X} answers", file=sys.stderr)
                except NoResponse:
                    pass
                except ConnectionLost as e:
                    lost = str(e)
                    break
            conn.timeout = 3.0
        else:
            addrs = args.ecu or list(KNOWN_ECUS)
        results = []
        for a in addrs:
            results.append({})
            try:
                read_ecu(conn, a, args.details, results[-1])
            except ConnectionLost as e:  # keep what was already read
                lost = str(e)
                if "dtcs" not in results[-1]:
                    results[-1]["error"] = "connection lost before its faults were read"
                break
            time.sleep(0.05)

    report = {"read_at": dt.datetime.now().isoformat(timespec="seconds"),
              "gateway_ident": ident, "incomplete": lost, "modules": results}
    out = Path(args.out) if args.out else Path("runs") / f"faults-{dt.datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))

    for m in results:
        dtcs = m.get("dtcs")
        faults = [d for d in dtcs if d["is_fault"]] if isinstance(dtcs, list) else []
        if m.get("error"):
            text = m["error"]
        elif not isinstance(dtcs, list):
            text = f"fault memory not readable: {dtcs}"
        else:
            text = f"{len(faults)} fault(s)"
            if len(dtcs) > len(faults):
                text += f"  (+{len(dtcs) - len(faults)} codes only marked 'not tested yet')"
        print(f"{m['addr']} {m['name']:<28} {text}")
        for d in faults:
            flag = "ACTIVE " if d["test_failed_now"] else "stored "
            print(f"    {d['dtc']} {flag}{d['status']}  {d['known_as'] or ''}")
    print(f"\nSaved {out}", file=sys.stderr)
    if lost:
        sys.exit(f"INCOMPLETE: {lost}. Modules after the last one listed were not read.")
    if all("vin" not in m for m in results):
        sys.exit("No module answered. Is the ignition on?")


if __name__ == "__main__":
    main()
