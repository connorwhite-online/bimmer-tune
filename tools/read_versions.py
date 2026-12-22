#!/usr/bin/env python3
"""Read software versions (read-only): head unit, gateway I-step, DDE.

Answers the first CarPlay question: what software is the head unit on?
It reads standard UDS identification DIDs and BMW's SVK (software list).
Read-only: only UDS 0x22 is sent.

    python3 tools/read_versions.py             # HU 0x63, ZGW 0x10, DDE 0x12
    python3 tools/read_versions.py --ecu 0x63

The NBTevo_<letter> software letter is easiest to read on the screen:
Navigation > Options/Settings > Position and version > Version information.
This script gives the matching part numbers and versions so you can compare
with E-Sys/PSdZData later. Parsing of the SVK and I-step is best effort.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bimmer import KNOWN_ECUS, HSFZ, ConnectionLost, NoResponse, connect, describe_negative  # noqa: E402

# ISO 14229 standard identification DIDs (many BMW modules answer some).
STD_DIDS = {
    0xF186: "active diagnostic session",
    0xF187: "spare part number",
    0xF18A: "system supplier",
    0xF18B: "manufacture date",
    0xF18C: "serial number",
    0xF190: "VIN",
    0xF191: "hardware number",
    0xF195: "software version",
    0xF197: "system name",
}
SVK_DID = 0xF101          # BMW: SVK_IST, the installed software list
ISTEP_DID = 0x100B        # BMW ZGW: I-step (best known; unverified on this car)

PROCESS_CLASS = {
    0x01: "HWEL", 0x02: "HWAP", 0x03: "HWFR", 0x04: "GWTB", 0x05: "CAFD",
    0x06: "BTLD", 0x07: "FLSL", 0x08: "SWFL", 0x09: "SWFF", 0x0A: "SWPF",
    0x0B: "ONPS", 0x0F: "FAFP", 0x1A: "TLRT", 0x1B: "TPRG", 0x1C: "BLUP",
    0x1D: "FLUP", 0xA0: "ENTD", 0xA1: "NAVD", 0xA2: "FCFN",
}


def text_or_hex(b: bytes) -> str:
    if b and all(32 <= c < 127 or c == 0 for c in b):
        return b.rstrip(b"\x00").decode("ascii")
    return b.hex()


def parse_svk(data: bytes) -> list[str]:
    """Best effort: find a run of 8-byte records [class][id x4][main][sub][patch].
    Returns E-Sys style names like SWFL_00001234_005_002_001."""
    best: list[str] = []
    best_score = (False, 0)
    for off in range(0, min(40, len(data))):
        recs = []
        i = off
        while i + 8 <= len(data) and data[i] in PROCESS_CLASS:
            r = data[i:i + 8]
            recs.append(f"{PROCESS_CLASS[r[0]]}_{r[1:5].hex().upper()}_"
                        f"{r[5]:03d}_{r[6]:03d}_{r[7]:03d}")
            i += 8
        # Prefer a run that ends exactly at the end of the data, then the longest.
        score = (i == len(data), len(recs))
        if score > best_score:
            best, best_score = recs, score
    return best if len(best) >= 2 else []


def parse_istep(data: bytes) -> str:
    """I-steps look like F020-17-07-505. Stored as text in most gateways."""
    t = text_or_hex(data)
    return t


def read_module(conn: HSFZ, addr: int) -> dict:
    out = {"addr": f"0x{addr:02X}", "name": KNOWN_ECUS.get(addr, ""), "dids": {}}
    try:
        conn.request(addr, bytes.fromhex("22F190"))
    except NoResponse as e:
        out["error"] = f"no answer ({e})"
        return out
    for did, label in STD_DIDS.items():
        try:
            r = conn.request(addr, bytes([0x22, did >> 8, did & 0xFF]))
        except NoResponse:
            out["dids"][label] = "no answer"
            continue
        if r[:1] == b"\x62":
            out["dids"][label] = text_or_hex(r[3:])
        else:
            out["dids"][label] = describe_negative(r) or r.hex()
    try:
        r = conn.request(addr, bytes([0x22, SVK_DID >> 8, SVK_DID & 0xFF]))
        if r[:1] == b"\x62":
            out["svk_raw"] = r[3:].hex()
            out["svk"] = parse_svk(r[3:])
        else:
            out["svk"] = describe_negative(r)
    except NoResponse:
        out["svk"] = "no answer"
    if addr == 0x10:
        try:
            r = conn.request(addr, bytes([0x22, ISTEP_DID >> 8, ISTEP_DID & 0xFF]))
            out["i_step"] = parse_istep(r[3:]) if r[:1] == b"\x62" else describe_negative(r)
            if r[:1] == b"\x62":
                out["i_step_raw"] = r[3:].hex()
        except NoResponse:
            out["i_step"] = "no answer"
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip")
    ap.add_argument("--ecu", type=lambda v: int(v, 0), action="append")
    ap.add_argument("--out")
    args = ap.parse_args()

    conn, ident = connect(args.ip)
    mods, lost = [], None
    with conn:
        for a in args.ecu or [0x63, 0x10, 0x12]:
            try:
                mods.append(read_module(conn, a))
            except ConnectionLost as e:  # keep what was already read
                lost = str(e)
                break
    report = {"read_at": dt.datetime.now().isoformat(timespec="seconds"),
              "gateway_ident": ident, "incomplete": lost, "modules": mods}
    out = Path(args.out) if args.out else Path("runs") / f"versions-{dt.datetime.now():%Y%m%d-%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    for m in mods:
        print(f"\n{m['addr']} {m['name']}")
        if "error" in m:
            print(f"  {m['error']}")
            continue
        if "i_step" in m:
            print(f"  I-step: {m['i_step']}")
        for k, v in m["dids"].items():
            if "negative" not in str(v) and v != "no answer":
                print(f"  {k}: {v}")
        if isinstance(m.get("svk"), list):
            for s in m["svk"]:
                print(f"  {s}")
        else:
            print(f"  SVK: {m.get('svk')}")
    print(f"\nSaved {out}", file=sys.stderr)
    if lost:
        sys.exit(f"INCOMPLETE: {lost}")


if __name__ == "__main__":
    main()
