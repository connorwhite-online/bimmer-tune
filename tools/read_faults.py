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
from bimmer import KNOWN_ECUS, HSFZ, NoResponse, connect, describe_negative  # noqa: E402
from bimmer.decode import parse_uds_dtcs  # noqa: E402


def read_ecu(conn: HSFZ, addr: int, details: bool) -> dict:
    out = {"addr": f"0x{addr:02X}", "name": KNOWN_ECUS.get(addr, "")}
    try:
        vin = conn.request(addr, bytes.fromhex("22F190"))
        out["vin"] = vin[3:].decode("ascii", "replace") if vin[:1] == b"\x62" else describe_negative(vin)
    except NoResponse:
        out["error"] = "no answer"
        return out
    resp = conn.request(addr, bytes.fromhex("1902FF"))
    dtcs = parse_uds_dtcs(resp)
    out["dtcs"] = dtcs if dtcs is not None else describe_negative(resp) or resp.hex()
    if details and isinstance(dtcs, list):
        for d in dtcs:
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
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip")
    ap.add_argument("--ecu", type=lambda v: int(v, 0), action="append")
    ap.add_argument("--scan", action="store_true", help="probe 0x00-0x7F for modules")
    ap.add_argument("--details", action="store_true", help="also read extended/snapshot data")
    ap.add_argument("--out", default=None, help="JSON file (default: runs/faults-<time>.json)")
    args = ap.parse_args()

    ip, ident = connect(args.ip)
    with HSFZ(ip, timeout=1.5 if args.scan else 3.0) as conn:
        if args.scan:
            addrs = []
            for a in range(0x00, 0x80):
                try:
                    conn.request(a, bytes.fromhex("22F190"))
                    addrs.append(a)
                    print(f"  0x{a:02X} answers", file=sys.stderr)
                except NoResponse:
                    pass
        else:
            addrs = args.ecu or list(KNOWN_ECUS)
        results = []
        for a in addrs:
            results.append(read_ecu(conn, a, args.details))
            time.sleep(0.05)

    report = {"read_at": dt.datetime.now().isoformat(timespec="seconds"),
              "gateway_ident": ident, "modules": results}
    out = Path(args.out) if args.out else Path("runs") / f"faults-{dt.datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))

    for m in results:
        dtcs = m.get("dtcs")
        n = len(dtcs) if isinstance(dtcs, list) else 0
        print(f"{m['addr']} {m['name']:<28} {m.get('error') or f'{n} fault(s)'}")
        for d in dtcs if isinstance(dtcs, list) else []:
            flag = "ACTIVE " if d["test_failed_now"] else "stored "
            print(f"    {d['dtc']} {flag}{d['status']}  {d['known_as'] or ''}")
    print(f"\nSaved {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
