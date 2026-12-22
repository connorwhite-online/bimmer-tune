"""bimmer: read-only BMW F-series diagnostics over ENET (HSFZ), stdlib only."""
from __future__ import annotations

import sys

from .hsfz import (HSFZ, HSFZ_TCP_PORT, ConnectionLost, NoResponse,  # noqa: F401
                   RefusedRequest, describe_negative, discover)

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


def connect(ip: str | None, timeout: float = 3.0) -> tuple[HSFZ, str]:
    """Open the car and return (connection, ident string).

    Discovers the car when ip is None. `ip` may be "address" or "address:port".
    """
    port, iface, ident = HSFZ_TCP_PORT, None, ""
    if ip:
        ip, _, p = ip.partition(":")
        port = int(p) if p else port
        if ip.startswith("169.254."):  # find which adapter the car is on
            for car in discover(1.0):
                if car.ip == ip:
                    iface, ident = car.iface, car.ident
    else:
        cars = discover()
        if not cars:
            sys.exit("No car answered on UDP 6811.\n"
                     "  - Ignition on (Start button, foot off the brake)?\n"
                     "  - ENET cable seated in the OBD port?\n"
                     "  - Mac's Ethernet adapter showing a 169.254.x.x address?\n"
                     "  - macOS: is your terminal app allowed under System Settings >\n"
                     "    Privacy & Security > Local Network?\n"
                     "  - Try again with --ip if you know the car's address.")
        car = cars[0]
        ip, iface, ident = car.ip, car.iface, car.ident
        print(f"Car at {car.ip}  VIN {car.vin or '?'}", file=sys.stderr)
    try:
        return HSFZ(ip, port, timeout=timeout, iface=iface), ident
    except OSError as e:
        sys.exit(f"Found no diagnostic connection at {ip}:{port} ({e}).\n"
                 "  - Is another tool (BimmerLink, ISTA, E-Sys) already connected?\n"
                 "  - Switch the ignition off and on, wait 30 s and try again.")
