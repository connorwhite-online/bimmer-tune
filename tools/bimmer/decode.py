"""Decoders for UDS fault memory and OBD-II (SAE J1979) responses."""
from __future__ import annotations

import json
from pathlib import Path

CODES_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "dde_codes.json"


def load_known_codes() -> dict:
    try:
        return json.loads(CODES_FILE.read_text())["codes"]
    except (OSError, ValueError, KeyError):
        return {}


# ---------- UDS 0x19 (BMW 6-hex fault codes) ----------

def parse_uds_dtcs(resp: bytes | None) -> list[dict] | None:
    """59 02 <availability mask> then 4-byte records: 3-byte DTC + status."""
    if not resp or resp[0] != 0x59 or len(resp) < 3:
        return None
    known = load_known_codes()
    out = []
    body = resp[3:]
    for i in range(0, len(body) - 3, 4):
        code = body[i:i + 3].hex().upper()
        st = body[i + 3]
        out.append({
            "dtc": code,
            "status": f"0x{st:02X}",
            "test_failed_now": bool(st & 0x01),
            "pending": bool(st & 0x04),
            "confirmed": bool(st & 0x08),
            "mil_requested": bool(st & 0x80),
            # 0x10/0x40 only mean "not tested yet"; mask FF returns those too.
            "is_fault": bool(st & 0xAF),
            "known_as": known.get(code, {}).get("text"),
            "note": known.get(code, {}).get("note"),
        })
    return out


# ---------- OBD-II mode 01 ----------

CI_MONITORS = [  # compression ignition (diesel) byte C/D bit order
    "NMHC catalyst", "NOx/SCR aftertreatment", None, "Boost pressure",
    None, "Exhaust gas sensor", "PM filter (DPF)", "EGR and/or VVT",
]
SI_MONITORS = [  # spark ignition, for completeness
    "Catalyst", "Heated catalyst", "Evaporative system", "Secondary air",
    None, "Oxygen sensor", "Oxygen sensor heater", "EGR and/or VVT",
]


def parse_readiness(resp: bytes) -> dict:
    """Mode 01 PID 01 -> 41 01 A B C D."""
    if len(resp) < 6 or resp[0] != 0x41 or resp[1] != 0x01:
        raise ValueError(f"not a mode 01 PID 01 answer: {resp.hex()}")
    a, b, c, d = resp[2:6]
    diesel = bool(b & 0x08)
    names = CI_MONITORS if diesel else SI_MONITORS
    monitors = {}
    for bit, (avail, incomplete) in enumerate(
            [(b & 0x01, b & 0x10), (b & 0x02, b & 0x20), (b & 0x04, b & 0x40)]):
        name = ["Misfire", "Fuel system", "Comprehensive components"][bit]
        if avail:
            monitors[name] = "not ready" if incomplete else "ready"
    for bit, name in enumerate(names):
        if name and c & (1 << bit):
            monitors[name] = "not ready" if d & (1 << bit) else "ready"
    return {"mil_on": bool(a & 0x80), "dtc_count": a & 0x7F,
            "engine": "diesel" if diesel else "spark", "monitors": monitors}


def decode_obd_dtc(two: bytes) -> str:
    letter = "PCBU"[two[0] >> 6]
    return f"{letter}{(two[0] >> 4) & 0x3}{two[0] & 0xF:X}{two[1] >> 4:X}{two[1] & 0xF:X}"


def parse_obd_dtcs(resp: bytes, mode: int) -> list[str]:
    """Modes 03/07/0A -> (mode+0x40) [count] then 2-byte DTCs.
    On CAN (ISO 15765-4) a count byte follows the mode byte."""
    if not resp or resp[0] != mode + 0x40:
        raise ValueError(f"unexpected answer to mode {mode:02X}: {resp.hex()}")
    body = resp[1:]
    if len(body) % 2 == 1:  # count byte present
        body = body[1:]
    codes = []
    for i in range(0, len(body) - 1, 2):
        if body[i:i + 2] != b"\x00\x00":
            codes.append(decode_obd_dtc(body[i:i + 2]))
    return codes


def read_supported_pids(ask) -> list[int] | None:
    """Walk the PID bitmaps. `ask(pid)` returns the raw answer or None."""
    pids: list[int] = []
    for base in range(0x00, 0xC0, 0x20):
        if base and base not in pids:
            break
        resp = ask(base)
        if not resp or resp[0] != 0x41 or len(resp) < 6:
            if base == 0:
                return None
            break
        pids += supported_pids(resp, base)
    return pids


def supported_pids(resp: bytes, base: int) -> list[int]:
    """41 <base> + 4 bitmap bytes -> list of supported PIDs."""
    bits = int.from_bytes(resp[2:6], "big")
    return [base + i + 1 for i in range(32) if bits & (1 << (31 - i))]


def _pair(data: bytes, i: int) -> int:
    return 256 * data[i] + data[i + 1]


# pid: (data length, {column: (support bit in byte A or None, function)})
# 0x66/0x69/0x87 are the newer PIDs that many diesels answer instead of
# 0x10/0x2C/0x2D/0x0B. 0x69 also has the *actual* EGR position.
LIVE_PIDS = {
    0x0C: (2, {"rpm": (None, lambda d: _pair(d, 0) / 4)}),
    0x0D: (1, {"speed_kmh": (None, lambda d: d[0])}),
    0x05: (1, {"coolant_c": (None, lambda d: d[0] - 40)}),
    0x10: (2, {"maf_g_s": (None, lambda d: _pair(d, 0) / 100)}),
    0x66: (5, {"maf_a_g_s": (0, lambda d: _pair(d, 1) / 32)}),
    0x0B: (1, {"map_kpa": (None, lambda d: d[0])}),
    0x87: (5, {"map_a_kpa": (0, lambda d: _pair(d, 1) / 32)}),
    0x2C: (1, {"egr_commanded_pct": (None, lambda d: d[0] * 100 / 255)}),
    0x2D: (1, {"egr_error_pct": (None, lambda d: d[0] * 100 / 128 - 100)}),
    0x69: (7, {"egr_a_commanded_pct": (0, lambda d: d[1] * 100 / 255),
               "egr_a_actual_pct": (1, lambda d: d[2] * 100 / 255),
               "egr_a_error_pct": (2, lambda d: d[3] * 100 / 128 - 100)}),
}


def _signed(data: bytes, i: int) -> int:
    v = _pair(data, i)
    return v - 65536 if v & 0x8000 else v


def _temp(i: int):
    return lambda d: _pair(d, i) / 10 - 40


def _nox(i: int, no_result_bit: int):
    return lambda d: (None if d[0] & (1 << no_result_bit) or _pair(d, i) == 0xFFFF
                      else _pair(d, i))


# Soot filter (DPF), exhaust temperature, NOx and urea. Same layout as above.
# Which sensor sits where on the N47T is not documented; the car's own
# numbering is kept.
DIESEL_PIDS = {
    0x7A: (7, {"dpf_delta_kpa": (0, lambda d: _signed(d, 1) / 100),
               "dpf_inlet_kpa": (1, lambda d: _pair(d, 3) / 100),
               "dpf_outlet_kpa": (2, lambda d: _pair(d, 5) / 100)}),
    0x7C: (9, {"dpf_inlet_c": (0, _temp(1)), "dpf_outlet_c": (1, _temp(3))}),
    0x78: (9, {"egt1_c": (0, _temp(1)), "egt2_c": (1, _temp(3)),
               "egt3_c": (2, _temp(5)), "egt4_c": (3, _temp(7))}),
    0x8B: (7, {"dpf_regen_active": (0, lambda d: d[1] & 1),
               "dpf_regen_trigger_pct": (4, lambda d: d[2] * 100 / 255),
               "dpf_regen_avg_min": (5, lambda d: _pair(d, 3)),
               "dpf_regen_avg_km": (6, lambda d: _pair(d, 5))}),
    0x83: (5, {"nox1_ppm": (0, _nox(1, 4)), "nox2_ppm": (1, _nox(3, 5))}),
    0x85: (10, {"urea_avg_l_h": (0, lambda d: _pair(d, 1) / 200),
                "urea_demand_l_h": (1, lambda d: _pair(d, 3) / 200),
                "urea_tank_pct": (2, lambda d: d[5] * 100 / 255),
                "nox_warning_s": (3, lambda d: int.from_bytes(d[6:10], "big"))}),
}
# Load, boost and temperatures for a drive. Layouts from SAE J1979; the drive
# recorder also keeps the raw bytes, so a wrong layout never loses data.
DRIVE_PIDS = {
    0x04: (1, {"load_pct": (None, lambda d: d[0] * 100 / 255)}),
    0x0F: (1, {"intake_air_c": (None, lambda d: d[0] - 40)}),
    0x42: (2, {"volts": (None, lambda d: _pair(d, 0) / 1000)}),
    0x49: (1, {"pedal_pct": (None, lambda d: d[0] * 100 / 255)}),
    0x5E: (2, {"fuel_l_h": (None, lambda d: _pair(d, 0) / 20)}),
    0x61: (1, {"torque_wanted_pct": (None, lambda d: d[0] - 125)}),
    0x62: (1, {"torque_actual_pct": (None, lambda d: d[0] - 125)}),
    0x6B: (2, {"egr_temp_c": (0, lambda d: d[1] - 40)}),
    0x6D: (5, {"rail_wanted_kpa": (0, lambda d: _pair(d, 1) * 10),
               "rail_actual_kpa": (1, lambda d: _pair(d, 3) * 10)}),
    0x70: (5, {"boost_wanted_kpa": (0, lambda d: _pair(d, 1) / 32),
               "boost_actual_kpa": (1, lambda d: _pair(d, 3) / 32)}),
    0x71: (3, {"turbo_vane_wanted_pct": (0, lambda d: d[1] * 100 / 255),
               "turbo_vane_actual_pct": (1, lambda d: d[2] * 100 / 255)}),
    0x73: (3, {"exhaust_kpa": (0, lambda d: _pair(d, 1) / 100)}),
    0x77: (2, {"charge_air_c": (0, lambda d: d[1] - 40)}),
}
ALL_PIDS = {**LIVE_PIDS, **DIESEL_PIDS, **DRIVE_PIDS}


def live_columns(pid: int) -> list[str]:
    return list(ALL_PIDS[pid][1])


def live_values(pid: int, data: bytes) -> dict[str, float | None]:
    """Numbers for one mode 01 answer; None where the car gave no usable value."""
    length, cols = ALL_PIDS[pid]
    out = {}
    for name, (bit, fn) in cols.items():
        ok = len(data) >= length and (bit is None or data[0] & (1 << bit))
        value = fn(data) if ok else None
        out[name] = None if value is None else round(value, 2)
    return out


def parse_live(pid: int, data: bytes) -> str:
    """A handful of mode 01 PIDs useful for EGR and boost checks."""
    A = data[0] if data else 0
    B = data[1] if len(data) > 1 else 0
    if pid == 0x05:
        return f"coolant {A - 40} C"
    if pid == 0x0B:
        return f"intake manifold pressure {A} kPa abs"
    if pid == 0x0C:
        return f"rpm {(256 * A + B) / 4:.0f}"
    if pid == 0x0D:
        return f"speed {A} km/h"
    if pid == 0x0F:
        return f"intake air temp {A - 40} C"
    if pid == 0x10:
        return f"MAF {(256 * A + B) / 100:.2f} g/s"
    if pid == 0x2C:
        return f"commanded EGR {A * 100 / 255:.1f} %"
    if pid == 0x2D:
        return f"EGR error {A * 100 / 128 - 100:.1f} %"
    if pid == 0x31:
        return f"distance since codes cleared {256 * A + B} km"
    if pid == 0x30:
        return f"warm-ups since codes cleared {A}"
    if pid == 0x21:
        return f"distance with MIL on {256 * A + B} km"
    if pid == 0x4D:
        return f"time with MIL on {256 * A + B} min"
    if pid == 0x4E:
        return f"time since codes cleared {256 * A + B} min"
    return data.hex()
