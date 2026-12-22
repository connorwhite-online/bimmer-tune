#!/usr/bin/env python3
"""California smog pre-check for a 2007+ light-duty diesel (read-only).

Reads what the BAR smog check reads over OBD-II and compares it with the
current pass/fail rules (see docs/02-smog-check.md):
  - MIL (check engine light) commanded on        -> fail
  - any permanent DTC (mode 0A)                  -> fail (2010+ cars)
  - readiness: only "PM filter (DPF)" and "NMHC catalyst" may be not ready
  - Cal ID / CVN are printed so you can see the software is stock
  - warm-ups and distance since codes were cleared (PDTCs are judged only
    after 15 warm-ups and 200 miles)

It sends OBD-II modes 01, 03, 07, 09 and 0A only. It never sends mode 04
(clear codes): clearing codes is how a car ends up "not ready".

    python3 tools/smog_precheck.py            # asks the DDE (0x12)

Over ENET this talks to the DDE through the gateway. Whether the 328d's DDE
answers OBD-II services that way is not confirmed yet; if every request
gets no answer, use a plain OBD-II reader on the normal CAN pins instead
(see docs/02-smog-check.md, "Fallback").
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bimmer import HSFZ, NoResponse, connect, describe_negative  # noqa: E402
from bimmer.decode import parse_live, parse_obd_dtcs, parse_readiness, supported_pids  # noqa: E402

MAY_BE_UNSET = {"PM filter (DPF)", "NMHC catalyst"}
PDTC_WARMUPS, PDTC_KM = 15, 322  # 200 miles


def ask(conn, ecu, hexreq):
    try:
        r = conn.request(ecu, bytes.fromhex(hexreq))
    except NoResponse:
        return None
    return None if describe_negative(r) else r


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip")
    ap.add_argument("--ecu", type=lambda v: int(v, 0), default=0x12)
    ap.add_argument("--out")
    args = ap.parse_args()

    ip, _ = connect(args.ip)
    rep: dict = {"read_at": dt.datetime.now().isoformat(timespec="seconds"), "ecu": f"0x{args.ecu:02X}"}
    verdict: list[str] = []
    with HSFZ(ip) as conn:
        sup = ask(conn, args.ecu, "0100")
        if sup is None:
            sys.exit("The DDE gave no OBD-II answer over ENET. Use a plain OBD-II reader "
                     "on the CAN pins (docs/02-smog-check.md, Fallback).")
        pids = supported_pids(sup, 0x00)
        for base in (0x20, 0x40, 0x60, 0x80):
            if base in pids:
                r = ask(conn, args.ecu, f"01{base:02X}")
                if r:
                    pids += supported_pids(r, base)
        rep["supported_pids"] = [f"0x{p:02X}" for p in pids]

        r = ask(conn, args.ecu, "0101")
        if r:
            rd = parse_readiness(r)
            rep["readiness"] = rd
            if rd["mil_on"]:
                verdict.append("FAIL: check engine light (MIL) is commanded on")
            bad = [m for m, s in rd["monitors"].items() if s == "not ready" and m not in MAY_BE_UNSET]
            if bad:
                verdict.append("FAIL: monitors not ready: " + ", ".join(bad))
            ok_unset = [m for m, s in rd["monitors"].items() if s == "not ready" and m in MAY_BE_UNSET]
            if ok_unset:
                verdict.append("ok: allowed to be not ready: " + ", ".join(ok_unset))

        for mode, label in ((0x03, "stored"), (0x07, "pending"), (0x0A, "permanent")):
            r = ask(conn, args.ecu, f"{mode:02X}")
            rep[f"{label}_dtcs"] = parse_obd_dtcs(r, mode) if r else "no answer"
        if isinstance(rep["permanent_dtcs"], list) and rep["permanent_dtcs"]:
            verdict.append("FAIL: permanent codes stored: " + ", ".join(rep["permanent_dtcs"]))

        for pid in (0x21, 0x30, 0x31, 0x4D, 0x4E):
            if pid in pids:
                r = ask(conn, args.ecu, f"01{pid:02X}")
                if r:
                    rep.setdefault("since_clear", {})[f"0x{pid:02X}"] = parse_live(pid, r[2:])
        if 0x30 in pids and 0x31 in pids:
            w = ask(conn, args.ecu, "0130")
            d = ask(conn, args.ecu, "0131")
            if w and d:
                warm, km = w[2], 256 * d[2] + d[3]
                if warm < PDTC_WARMUPS or km < PDTC_KM:
                    verdict.append(f"WAIT: only {warm} warm-ups / {km} km since codes were cleared "
                                   f"(need {PDTC_WARMUPS} and {PDTC_KM} km before a test)")

        for pid, label in ((0x02, "vin"), (0x04, "cal_id"), (0x06, "cvn")):
            r = ask(conn, args.ecu, f"09{pid:02X}")
            if r:
                body = r[3:] if len(r) > 3 else b""
                rep[label] = body.hex() if pid == 0x06 else body.rstrip(b"\x00").decode("ascii", "replace")

    if not any(v.startswith(("FAIL", "WAIT")) for v in verdict):
        verdict.insert(0, "Looks ready for a smog check on the OBD items this tool can see.")
    rep["verdict"] = verdict
    out = Path(args.out) if args.out else Path("runs") / f"smog-{dt.datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=2))

    rd = rep.get("readiness", {})
    print(f"MIL on: {rd.get('mil_on')}   codes counted by the DDE: {rd.get('dtc_count')}")
    for m, s in rd.get("monitors", {}).items():
        print(f"  {m:<28} {s}")
    for k in ("stored_dtcs", "pending_dtcs", "permanent_dtcs"):
        print(f"{k.replace('_', ' ')}: {rep.get(k)}")
    for k, v in rep.get("since_clear", {}).items():
        print(f"  {v}")
    print(f"Cal ID: {rep.get('cal_id')}   CVN: {rep.get('cvn')}")
    print("\n" + "\n".join(verdict))
    print(f"\nSaved {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
