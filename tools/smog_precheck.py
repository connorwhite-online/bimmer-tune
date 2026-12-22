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
from bimmer import ConnectionLost, NoResponse, connect, describe_negative  # noqa: E402
from bimmer.decode import parse_live, parse_obd_dtcs, parse_readiness, read_supported_pids  # noqa: E402

MAY_BE_UNSET = {"PM filter (DPF)", "NMHC catalyst"}
PDTC_WARMUPS, PDTC_KM = 15, 322  # 200 miles


def ask(conn, ecu, hexreq):
    try:
        r = conn.request(ecu, bytes.fromhex(hexreq))
    except NoResponse:
        return None
    return None if describe_negative(r) else r


def read_all(conn, ecu: int, rep: dict) -> None:
    pids = read_supported_pids(lambda pid: ask(conn, ecu, f"01{pid:02X}"))
    if pids is None:
        sys.exit("The DDE gave no OBD-II answer over ENET. Use a plain OBD-II reader "
                 "on the CAN pins (docs/02-smog-check.md, Fallback).")
    rep["supported_pids"] = [f"0x{p:02X}" for p in pids]

    r = ask(conn, ecu, "0101")
    if r and len(r) >= 6:
        rep["readiness"] = parse_readiness(r)

    for mode, label in ((0x03, "stored"), (0x07, "pending"), (0x0A, "permanent")):
        r = ask(conn, ecu, f"{mode:02X}")
        rep[f"{label}_dtcs"] = parse_obd_dtcs(r, mode) if r else "no answer"

    for pid in (0x21, 0x30, 0x31, 0x4D, 0x4E):
        r = ask(conn, ecu, f"01{pid:02X}") if pid in pids else None
        if not r or len(r) < (3 if pid == 0x30 else 4):
            continue
        rep.setdefault("since_clear", {})[f"0x{pid:02X}"] = parse_live(pid, r[2:])
        if pid == 0x30:
            rep["warmups_since_clear"] = r[2]
        elif pid == 0x31:
            rep["km_since_clear"] = 256 * r[2] + r[3]

    for pid, label in ((0x02, "vin"), (0x04, "cal_id"), (0x06, "cvn")):
        r = ask(conn, ecu, f"09{pid:02X}")
        if r:
            body = r[3:]
            rep[label] = body.hex() if pid == 0x06 else body.rstrip(b"\x00").decode("ascii", "replace")


def judge(rep: dict) -> list[str]:
    """Verdict lines, headline first. Anything the car did not answer counts
    as UNKNOWN: this must never say "ready" on missing data."""
    v: list[str] = []
    rd = rep.get("readiness")
    if rd is None:
        v.append("UNKNOWN: MIL status and readiness monitors could not be read")
    else:
        if rd["mil_on"]:
            v.append("FAIL: check engine light (MIL) is commanded on")
        unset = [m for m, s in rd["monitors"].items() if s == "not ready"]
        bad = [m for m in unset if m not in MAY_BE_UNSET]
        if bad:
            v.append("FAIL: monitors not ready: " + ", ".join(bad))
        if len(unset) > len(bad):
            v.append("ok: allowed to be not ready: "
                     + ", ".join(m for m in unset if m in MAY_BE_UNSET))
    for key, level in (("permanent", "FAIL"), ("stored", "FAIL"), ("pending", "WARN")):
        codes = rep.get(f"{key}_dtcs")
        if not isinstance(codes, list):
            v.append(f"UNKNOWN: {key} codes could not be read")
        elif codes:
            v.append(f"{level}: {key} codes: " + ", ".join(codes))
    warm, km = rep.get("warmups_since_clear"), rep.get("km_since_clear")
    if warm is None or km is None:
        v.append("UNKNOWN: warm-ups / distance since codes were cleared could not be read")
    elif warm < PDTC_WARMUPS or km < PDTC_KM:
        v.append(f"WAIT: only {warm} warm-ups / {km} km since codes were cleared "
                 f"(need {PDTC_WARMUPS} and {PDTC_KM} km before a test)")
    levels = {line.split(":")[0] for line in v}
    if "FAIL" in levels:
        head = "NOT READY for a smog check."
    elif "UNKNOWN" in levels:
        head = "CAN'T TELL: some items could not be read. Use an OBD-II reader for those."
    elif "WAIT" in levels:
        head = "NOT YET: keep driving, then check again."
    else:
        head = "Looks ready for a smog check on the OBD items this tool can see."
    return [head] + v


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip")
    ap.add_argument("--ecu", type=lambda v: int(v, 0), default=0x12)
    ap.add_argument("--out")
    args = ap.parse_args()

    conn, _ = connect(args.ip)
    rep: dict = {"read_at": dt.datetime.now().isoformat(timespec="seconds"), "ecu": f"0x{args.ecu:02X}"}
    with conn:
        try:
            read_all(conn, args.ecu, rep)
        except ConnectionLost as e:
            rep["incomplete"] = str(e)
            print(f"INCOMPLETE: {e}", file=sys.stderr)

    rep["verdict"] = verdict = judge(rep)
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
