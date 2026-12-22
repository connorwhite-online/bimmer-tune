"""bimmer: read-only BMW F-series diagnostics over ENET (HSFZ), stdlib only."""
from __future__ import annotations

import sys

from .hsfz import HSFZ, NoResponse, RefusedRequest, discover, describe_negative

# Diagnostic addresses on an F30/F31. 0x10 and 0x12 are well documented;
# the rest follow the usual F-series layout and can be confirmed with --scan.
KNOWN_ECUS = {
    0x10: "ZGW gateway",
    0x12: "DDE engine (diesel)",
    0x18: "EGS transmission",
    0x29: "DSC stability control",
    0x40: "FEM front electronics",
    0x60: "KOMBI instrument cluster",
    0x63: "HU_NBT2 head unit (NBT Evo)",
}


def connect(ip: str | None) -> tuple[str, str]:
    """Return (ip, ident string). Discovers the car when ip is None."""
    if ip:
        return ip, ""
    cars = discover()
    if not cars:
        sys.exit("No car answered on UDP 6811.\n"
                 "  - Ignition on (Start button, foot off the brake)?\n"
                 "  - ENET cable seated in the OBD port?\n"
                 "  - Mac's Ethernet adapter showing a 169.254.x.x address?\n"
                 "  - Try again with --ip if you know the car's address.")
    car = cars[0]
    print(f"Car at {car.ip}  VIN {car.vin or '?'}", file=sys.stderr)
    return car.ip, car.ident
