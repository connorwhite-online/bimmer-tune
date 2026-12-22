"""Minimal, read-only HSFZ (BMW diagnostics over Ethernet) client.

Standard library only, so it runs on a stock macOS Python 3.9+.

HSFZ frame:  [4-byte big-endian length][2-byte control word][payload]
  control 0x0001  diagnostic message, payload = [source][target][UDS bytes]
  control 0x0002  acknowledge (the gateway echoes the first bytes back)
  control 0x0011  vehicle identification (UDP 6811 broadcast)
  length counts the payload only (not the 6-byte header).

Tester address is 0xF4. The car's gateway (ZGW) answers on TCP 6801.

SAFETY: every request goes through `assert_read_only()`. Only services that
read are allowed. Anything that writes, clears, codes, flashes, resets or
changes session is refused before a byte leaves the Mac. Do not loosen this.
"""
from __future__ import annotations

import socket
import struct
import time
from dataclasses import dataclass

HSFZ_TCP_PORT = 6801
HSFZ_UDP_PORT = 6811
CTRL_DIAG = 0x0001
CTRL_ACK = 0x0002
CTRL_IDENT = 0x0011
TESTER = 0xF4

# Services this tool may ever send. Everything else is refused.
#   UDS 0x19 ReadDTCInformation, 0x22 ReadDataByIdentifier,
#   0x3E TesterPresent (sub-function 0x00 or 0x80 only).
#   OBD-II (SAE J1979) 0x01 current data, 0x02 freeze frame, 0x03 stored DTCs,
#   0x07 pending DTCs, 0x09 vehicle info, 0x0A permanent DTCs.
# Never: 0x04 (OBD clear), 0x10 (session), 0x11 (reset), 0x14 (UDS clear),
#   0x27 (security), 0x28, 0x2E (write), 0x2F (IO control), 0x31 (routines),
#   0x34-0x37 (download/flash), 0x3B, 0x3D, 0x85 (DTC setting).
READ_ONLY_UDS = {0x19, 0x22, 0x3E}
READ_ONLY_OBD = {0x01, 0x02, 0x03, 0x07, 0x09, 0x0A}
ALLOWED_19_SUBFUNCTIONS = {0x01, 0x02, 0x03, 0x04, 0x06, 0x0A}


class RefusedRequest(Exception):
    """Raised when a request is not on the read-only allowlist."""


class NoResponse(Exception):
    pass


def assert_read_only(req: bytes) -> None:
    if not req:
        raise RefusedRequest("empty request")
    sid = req[0]
    if sid not in READ_ONLY_UDS | READ_ONLY_OBD:
        raise RefusedRequest(f"service 0x{sid:02X} is not read-only; refused")
    if sid == 0x19 and (len(req) < 2 or req[1] & 0x7F not in ALLOWED_19_SUBFUNCTIONS):
        raise RefusedRequest("0x19 sub-function not on the read-only list")
    if sid == 0x3E and (len(req) != 2 or req[1] not in (0x00, 0x80)):
        raise RefusedRequest("TesterPresent must be exactly 3E 00 or 3E 80")


def frame(control: int, payload: bytes) -> bytes:
    return struct.pack(">IH", len(payload), control) + payload


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("gateway closed the connection")
        buf += chunk
    return buf


def read_frame(sock: socket.socket) -> tuple[int, bytes]:
    length, control = struct.unpack(">IH", _recv_exact(sock, 6))
    return control, _recv_exact(sock, length)


@dataclass
class Vehicle:
    ip: str
    ident: str  # e.g. "DIAGADR10BMWMAC....BMWVIN<17 chars>"

    @property
    def vin(self) -> str | None:
        i = self.ident.find("BMWVIN")
        return self.ident[i + 6:i + 23] if i >= 0 else None


def discover(timeout: float = 3.0, bind_ip: str = "") -> list[Vehicle]:
    """Broadcast an HSFZ vehicle-identification request on UDP 6811."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    if bind_ip:
        s.bind((bind_ip, 0))
    s.settimeout(timeout)
    for dst in ("255.255.255.255", "169.254.255.255"):
        try:
            s.sendto(frame(CTRL_IDENT, b""), (dst, HSFZ_UDP_PORT))
        except OSError:
            pass
    found: dict[str, Vehicle] = {}
    end = time.time() + timeout
    while time.time() < end:
        try:
            data, (ip, _) = s.recvfrom(4096)
        except socket.timeout:
            break
        if len(data) >= 6:
            found[ip] = Vehicle(ip, data[6:].decode("ascii", "replace"))
    s.close()
    return list(found.values())


class HSFZ:
    """One TCP connection to the gateway. Talks to any ECU address through it."""

    def __init__(self, ip: str, port: int = HSFZ_TCP_PORT, timeout: float = 3.0,
                 tester: int = TESTER):
        self.tester = tester
        self.timeout = timeout
        self.sock = socket.create_connection((ip, port), timeout=timeout)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def request(self, ecu: int, req: bytes, pending_limit: float = 10.0) -> bytes:
        """Send one read-only request to `ecu` and return the UDS/OBD response.

        Handles the gateway ACK and 0x7F xx 0x78 (response pending).
        Returns the raw response including a negative response (0x7F ...).
        """
        assert_read_only(req)
        self.sock.sendall(frame(CTRL_DIAG, bytes([self.tester, ecu]) + req))
        deadline = time.time() + self.timeout
        while True:
            self.sock.settimeout(max(0.1, deadline - time.time()))
            try:
                control, payload = read_frame(self.sock)
            except socket.timeout:
                raise NoResponse(f"no answer from 0x{ecu:02X} to {req.hex()}")
            if control == CTRL_ACK:
                continue
            if control != CTRL_DIAG or len(payload) < 3:
                continue
            src, dst, data = payload[0], payload[1], payload[2:]
            if src != ecu or dst != self.tester:
                continue  # someone else's message
            if len(data) >= 3 and data[0] == 0x7F and data[2] == 0x78:
                deadline = time.time() + pending_limit
                continue
            return data


NRC = {
    0x10: "generalReject", 0x11: "serviceNotSupported",
    0x12: "subFunctionNotSupported", 0x13: "incorrectMessageLength",
    0x22: "conditionsNotCorrect", 0x31: "requestOutOfRange",
    0x33: "securityAccessDenied", 0x7E: "subFunctionNotSupportedInActiveSession",
    0x7F: "serviceNotSupportedInActiveSession",
}


def describe_negative(resp: bytes) -> str | None:
    if len(resp) >= 3 and resp[0] == 0x7F:
        return f"negative response 0x{resp[2]:02X} ({NRC.get(resp[2], 'unknown')})"
    return None
