"""A pretend 328d gateway on localhost, including the awkward behaviour of real
ones: ACKs, alive checks, split frames, pending/busy answers, late answers,
unknown addresses and dropped connections. No real car data in here."""
import socket
import struct
import threading
import time

VIN = b"WBA8K3C50JA000000"
OK_DDE = {
    "22F190": "62F190" + VIN.hex(),
    "22F101": "62F101" + "0301000400" + "0100001234010203" + "0600001A2B000102"
              + "0800003C4D050201" + "0500005E6F010000",
    "1902FF": "5902FF" + "29090009" + "255C0008" + "12345650",  # last: not tested yet
    "0101": "41010007 6B00".replace(" ", ""),
    "0105": "41055A", "010B": "410B64", "010C": "410C0C80", "010D": "410D00",
    "0110": "41100400",
    "0121": "41210000", "0130": "413020", "0131": "41310400",
    "0169": "4169" + "07" + "80" + "40" + "40" + "000000",
    "03": "4300", "07": "4700", "0A": "4A00",
    "0902": "490201" + VIN.hex(), "0904": "490401" + b"CALID123".hex(), "0906": "490601DEADBEEF",
}


def bitmap(base, pids):
    return f"41{base:02X}" + f"{sum(1 << (31 - (p - base - 1)) for p in pids):08X}"


OK_DDE["0100"] = bitmap(0x00, [0x01, 0x05, 0x0B, 0x0C, 0x0D, 0x10, 0x20])
OK_DDE["0120"] = bitmap(0x20, [0x21, 0x30, 0x31, 0x40])
OK_DDE["0140"] = bitmap(0x40, [0x60])
OK_DDE["0160"] = bitmap(0x60, [0x69, 0x7A, 0x80])
OK_DDE["0180"] = bitmap(0x80, [0x8B])
OK_DDE["017A"] = "417A" + "01" + "FF9C" + "00000000"          # -1.00 kPa
OK_DDE["018B"] = "418B" + "11" + "01" + "80" + "00000000"      # regenerating, 50 %


def frame(control, payload):
    return struct.pack(">IH", len(payload), control) + payload


class FakeCar(threading.Thread):
    """quirks: alive, split, busy, pending, late (first answer to a request
    arrives only after the next request), drop (hang up once), die (hang up for
    good after N requests)."""

    def __init__(self, dde=None, quirks=(), die_after=None, port=0):
        super().__init__(daemon=True)
        self.ecus = {0x12: dict(OK_DDE if dde is None else dde),
                     0x10: {"22F190": "62F190" + VIN.hex(), "1902FF": "5902FF",
                            "22100B": "62100B" + b"F020-17-07-505".hex()}}
        self.quirks, self.die_after = set(quirks), die_after
        self.seen, self.alive_replies, self.connections = [], 0, 0
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", port))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        self.addr = f"127.0.0.1:{self.port}"
        self.start()

    def run(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            self.connections += 1
            try:
                self.serve(c)
            except OSError:
                pass
            c.close()
            if self.die_after is not None and len(self.seen) >= self.die_after:
                self.srv.close()
                return

    def serve(self, c):
        held = b""
        f = c.makefile("rb")
        while True:
            hdr = f.read(6)
            if len(hdr) < 6:
                return
            n, ctrl = struct.unpack(">IH", hdr)
            p = f.read(n)
            if ctrl == 0x13:
                self.alive_replies += 1
                continue
            src, dst, req = p[0], p[1], p[2:]
            self.seen.append(req)
            if self.die_after is not None and len(self.seen) >= self.die_after:
                return
            if "drop" in self.quirks:
                self.quirks.discard("drop")
                return
            if "alive" in self.quirks:
                c.sendall(frame(0x12, b"\x00" + bytes([src])))
            if dst not in self.ecus:
                c.sendall(frame(0x43, p[:2]))
                continue
            c.sendall(frame(0x02, p[:6]))

            def reply(data):
                return frame(0x01, bytes([dst, src]) + data)
            for quirk, nrc in (("busy", 0x21), ("pending", 0x78)):
                if quirk in self.quirks:
                    self.quirks.discard(quirk)
                    c.sendall(reply(bytes([0x7F, req[0], nrc])))
                    if quirk == "busy":
                        break
            else:
                ans = self.ecus[dst].get(req.hex().upper())
                if ans == "SILENT":
                    continue
                out = reply(bytes.fromhex(ans) if ans else bytes([0x7F, req[0], 0x31]))
                if "late" in self.quirks:
                    self.quirks.discard("late")
                    held = out
                    continue
                out, held = held + out, b""
                if "split" in self.quirks:
                    for i in range(0, len(out), 5):
                        c.sendall(out[i:i + 5])
                        time.sleep(0.002)
                else:
                    c.sendall(out)
