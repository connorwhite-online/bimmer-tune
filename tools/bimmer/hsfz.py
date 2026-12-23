"""Minimal, read-only HSFZ (BMW diagnostics over Ethernet) client.

Standard library only, so it runs on a stock macOS Python 3.9+.

HSFZ frame:  [4-byte big-endian length][2-byte control word][payload]
  control 0x0001  diagnostic message, payload = [source][target][UDS bytes]
  control 0x0002  acknowledge (the gateway echoes the first bytes back)
  control 0x0011  vehicle identification (UDP 6811 broadcast)
  control 0x0012  alive check from the gateway; answered with 0x0013
  control 0x0040-0x004F, 0x00FF  the gateway rejected our message
  length counts the payload only (not the 6-byte header).

Tester address is 0xF4. The car's gateway (ZGW) answers on TCP 6801.

SAFETY: every request goes through `assert_read_only()`. Only services that
read are allowed. Anything that writes, clears, codes, flashes, resets or
changes session is refused before a byte leaves the Mac. Do not loosen this.
"""
from __future__ import annotations

import select
import socket
import struct
import sys
import time
from dataclasses import dataclass

HSFZ_TCP_PORT = 6801
HSFZ_UDP_PORT = 6811
CTRL_DIAG = 0x0001
CTRL_ACK = 0x0002
CTRL_IDENT = 0x0011
CTRL_ALIVE = 0x0012
CTRL_ALIVE_REPLY = 0x0013
MAX_FRAME = 1 << 20      # anything longer means we lost frame sync
BUSY_RETRIES = 3         # NRC 0x21 busyRepeatRequest
RECONNECT_WAITS = (0.0, 0.5, 1.0, 2.0, 4.0)  # seconds before each attempt
PENDING_TOTAL = 60.0     # give up on an ECU that says "pending" forever
IP_BOUND_IF = 25         # macOS <netinet/in.h>: tie a socket to one interface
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
    """The ECU (or the gateway on its behalf) did not give an answer."""


class GatewayError(NoResponse):
    """The gateway rejected the message, e.g. no module at that address."""


class ConnectionLost(Exception):
    """The TCP connection dropped and could not be re-opened."""


GATEWAY_ERRORS = {
    0x40: "incorrect tester address", 0x41: "incorrect control word",
    0x42: "incorrect format", 0x43: "no module at this address",
    0x44: "message too large", 0x45: "diagnostic application not ready",
    0xFF: "message rejected",
}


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


def is_answer_to(req: bytes, data: bytes) -> bool:
    """True if `data` answers `req`, not an earlier request that timed out.

    Without this check a late answer to one PID would be decoded as the next.
    """
    if data[0] == 0x7F:
        return len(data) >= 3 and data[1] == req[0]
    if data[0] != req[0] + 0x40:
        return False
    if req[0] == 0x22:
        return data[1:3] == req[1:3]
    if req[0] == 0x19:
        if data[1:2] != bytes([req[1] & 0x7F]):
            return False
        # 04 and 06 are about one fault code, and the answer repeats it
        return req[1] & 0x7F not in (0x04, 0x06) or data[2:5] == req[2:5]
    if req[0] in (0x01, 0x02, 0x09):
        return data[1:2] == req[1:2]
    return True


def _bind_to_interface(sock: socket.socket, iface: str | None) -> None:
    """macOS: send through `iface` even when Wi-Fi owns the default route."""
    if iface and sys.platform == "darwin":
        sock.setsockopt(socket.IPPROTO_IP, IP_BOUND_IF, socket.if_nametoindex(iface))


@dataclass
class Vehicle:
    ip: str
    ident: str  # e.g. "DIAGADR10BMWMAC....BMWVIN<17 chars>"
    iface: str | None = None

    @property
    def vin(self) -> str | None:
        i = self.ident.find("BMWVIN")
        return self.ident[i + 6:i + 23] if i >= 0 else None


def discover(timeout: float = 3.0, port: int = HSFZ_UDP_PORT,
             dests: tuple[str, ...] = ("255.255.255.255", "169.254.255.255"),
             ifaces: list[str] | None = None) -> list[Vehicle]:
    """Broadcast an HSFZ vehicle-identification request on UDP 6811.

    A broadcast leaves through one interface only (usually Wi-Fi), so on macOS
    one is sent per interface. Returns shortly after the first car answers.
    """
    if ifaces is None:
        ifaces = [n for _, n in socket.if_nameindex()
                  if n.startswith("en")] if sys.platform == "darwin" else []
    socks: dict[socket.socket, str | None] = {}
    for iface in [*ifaces, None]:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            _bind_to_interface(s, iface)
        except OSError:
            s.close()
            continue
        socks[s] = iface
        for dst in dests:
            try:
                s.sendto(frame(CTRL_IDENT, b""), (dst, port))
            except OSError:
                pass  # interface is down or has no route
    found: dict[str, Vehicle] = {}
    end = time.monotonic() + timeout
    try:
        while (left := end - time.monotonic()) > 0:
            for s in select.select(list(socks), [], [], left)[0]:
                try:
                    data, (ip, _) = s.recvfrom(4096)
                except OSError:
                    continue
                if len(data) < 6 or struct.unpack(">IH", data[:6])[1] != CTRL_IDENT:
                    continue
                if ip not in found:
                    end = min(end, time.monotonic() + 0.5)
                if ip not in found or found[ip].iface is None:
                    found[ip] = Vehicle(ip, data[6:].decode("ascii", "replace"), socks[s])
    finally:
        for s in socks:
            s.close()
    return list(found.values())


class HSFZ:
    """One TCP connection to the gateway. Talks to any ECU address through it."""

    def __init__(self, ip: str, port: int = HSFZ_TCP_PORT, timeout: float = 3.0,
                 tester: int = TESTER, iface: str | None = None):
        self.ip, self.port, self.iface = ip, port, iface
        self.tester = tester
        self.timeout = timeout
        self._open()

    def _open(self) -> None:
        self._buf = b""
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.sock.settimeout(max(self.timeout, 3.0))
            _bind_to_interface(self.sock, self.iface)
            self.sock.connect((self.ip, self.port))
        except OSError:
            self.sock.close()
            raise

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _read_frame(self, deadline: float) -> tuple[int, bytes]:
        """Next frame. A timeout part-way keeps the bytes already received, so
        the following read stays in step with the stream."""
        while True:
            if len(self._buf) >= 6:
                length, control = struct.unpack(">IH", self._buf[:6])
                if length > MAX_FRAME:
                    raise ConnectionError("lost frame sync with the gateway")
                if len(self._buf) >= 6 + length:
                    payload = self._buf[6:6 + length]
                    self._buf = self._buf[6 + length:]
                    return control, payload
            left = deadline - time.monotonic()
            if left <= 0:
                raise socket.timeout()
            self.sock.settimeout(left)
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("gateway closed the connection")
            self._buf += chunk

    def request(self, ecu: int, req: bytes, pending_limit: float = 10.0) -> bytes:
        """Send one read-only request to `ecu` and return the UDS/OBD response.

        Handles the gateway ACK, alive checks, "response pending" and "busy".
        If the connection drops it reconnects and asks once more, which is safe
        because every allowed request only reads. Returns the raw response,
        including a negative one (0x7F ...).
        """
        assert_read_only(req)
        for busy in range(BUSY_RETRIES + 1):
            try:
                data = self._exchange(ecu, req, pending_limit)
            except OSError as e:
                data = self._retry_on_new_connection(ecu, req, pending_limit, e)
            if data[0] == 0x7F and data[2] == 0x21 and busy < BUSY_RETRIES:
                time.sleep(0.2)
                continue
            return data
        raise AssertionError("unreachable")

    def _retry_on_new_connection(self, ecu: int, req: bytes, pending_limit: float,
                                 error: OSError) -> bytes:
        for wait in RECONNECT_WAITS:
            self.close()
            time.sleep(wait)
            try:
                self._open()
            except OSError as e:
                error = e
                continue
            try:
                return self._exchange(ecu, req, pending_limit)
            except OSError as e:  # it drops every time we ask this
                error = e
                break
        self.close()
        raise ConnectionLost(f"lost the connection to the car: {error}") from error

    def _drop_stale(self) -> None:
        """Before a new request, throw away late answers to earlier ones."""
        end = time.monotonic() + 0.5
        while time.monotonic() < end:
            try:
                control, _ = self._read_frame(time.monotonic() + 0.0005)
            except socket.timeout:
                return
            if control == CTRL_ALIVE:
                self.sock.sendall(frame(CTRL_ALIVE_REPLY, bytes([0x00, self.tester])))

    def _exchange(self, ecu: int, req: bytes, pending_limit: float) -> bytes:
        self._drop_stale()
        self.sock.settimeout(self.timeout)
        self.sock.sendall(frame(CTRL_DIAG, bytes([self.tester, ecu]) + req))
        start = time.monotonic()
        deadline = start + self.timeout
        while True:
            if time.monotonic() > deadline:  # also when unrelated traffic never stops
                raise NoResponse(f"no answer from 0x{ecu:02X} to {req.hex()}")
            try:
                control, payload = self._read_frame(deadline)
            except socket.timeout:
                raise NoResponse(f"no answer from 0x{ecu:02X} to {req.hex()}") from None
            if control == CTRL_ALIVE:
                self.sock.sendall(frame(CTRL_ALIVE_REPLY, bytes([0x00, self.tester])))
                continue
            if control == 0xFF or 0x40 <= control <= 0x4F:
                raise GatewayError(f"gateway rejected the request to 0x{ecu:02X}: "
                                   f"{GATEWAY_ERRORS.get(control, f'error 0x{control:02X}')}")
            if control != CTRL_DIAG or len(payload) < 3:
                continue
            src, dst, data = payload[0], payload[1], payload[2:]
            if src != ecu or dst != self.tester or not is_answer_to(req, data):
                continue  # someone else's message, or a late answer
            if data[0] == 0x7F and data[2] == 0x78:
                deadline = min(time.monotonic() + pending_limit, start + PENDING_TOTAL)
                continue
            return data


NRC = {
    0x10: "generalReject", 0x11: "serviceNotSupported",
    0x12: "subFunctionNotSupported", 0x13: "incorrectMessageLength",
    0x21: "busyRepeatRequest",
    0x22: "conditionsNotCorrect", 0x31: "requestOutOfRange",
    0x33: "securityAccessDenied", 0x7E: "subFunctionNotSupportedInActiveSession",
    0x7F: "serviceNotSupportedInActiveSession",
}


def describe_negative(resp: bytes) -> str | None:
    if len(resp) >= 3 and resp[0] == 0x7F:
        return f"negative response 0x{resp[2]:02X} ({NRC.get(resp[2], 'unknown')})"
    return None
