# ENET from a Mac: hardware, network, tools

## Hardware

- **ENET cable:** OBD-II to RJ45 with the pin-8 activation bridge built in. Any F-series ENET cable works.
- **USB-C to Gigabit Ethernet adapter** (e.g. Belkin F2CU040). Also works with an iPhone for BimmerCode/BimmerLink [S-bimmercode-manual].
- **Battery charger/maintainer** for sessions over ~15 minutes with ignition on; a proper power supply for any flashing (see [03](03-carplay-fullscreen.md#power-and-safety)).

## How it talks

- OBD pins 3/11/12/13 carry 100 Mbit Ethernet to the ZGW gateway; pin 8 wakes it.
- No DHCP: the car and the Mac both self-assign `169.254.x.x` (link-local). Give it 30–60 s after ignition on.
- **HSFZ** protocol: discovery on UDP 6811, diagnostics on TCP 6801. Frame = 4-byte length, 2-byte control word (0x0001 diagnostic, 0x0002 ack, 0x0011 identification), then source, target and the UDS payload [S-scapy-hsfz].
- Tester 0xF4, gateway 0x10, DDE 0x12, head unit 0x63 [S-nbtevo-diag, S-bp-retrofit].
- Fault reads (UDS 19 02 FF) work in the default session with no security access [S-nbtevo-diag].
- Turning BMW's raw values and fault numbers into text officially needs BMW's SGBD / ISTA data, which isn't freely distributable [S-klartext]. That's why `data/dde_codes.json` carries the EGR codes from public bulletins.

### macOS tips

- System Settings > Network: the adapter should show "Self-assigned IP". Wi-Fi can stay on: macOS sends a broadcast out of one interface only, so the tools send one per adapter and tie the connection to the adapter the car answered on. If discovery still fails, pass `--ip` with the car's address (`arp -a` after a discovery attempt may show it).
- macOS may ask whether your terminal app may find devices on the **local network**, or whether Python may accept incoming connections. Discovery needs both. The first is under System Settings > Privacy & Security > Local Network.
- Close BimmerLink, BimmerCode, ISTA or E-Sys first if the tools can't connect; another tester may be holding the gateway.

## Which tool for what, and does it run on a Mac?

| Tool | Does | Mac? | Cost |
| --- | --- | --- | --- |
| `tools/` in this repo | Read faults, versions, OBD readiness, live data | Yes (Python) | Free |
| **BimmerCode** | Coding, incl. CarPlay full screen on X/Y | iPhone/iPad (and Android) with ENET + adapter | One-time per platform |
| **BimmerLink** | Fault memory with text, clear codes, live data | iPhone with ENET + adapter | One-time |
| **E-Sys** + launcher | Full coding, FA/SVT/NCD backups, flashing with PSdZData | Windows only → VM | Launcher was donationware |
| **ISTA+ / ISTA/P** | BMW dealer diagnosis, test plans, EGR adaptation, programming | Windows 10 Pro/Enterprise 64-bit; ICOM Next or J2534; programming needs BMW AOS access | Paid BMW access |

### Windows in a VM

E-Sys and ISTA are Windows-only [S-bp-launcher, S-bmw-ista-req]. On an Apple Silicon Mac that means Windows 11 on ARM in Parallels or VMware Fusion; set the USB Ethernet adapter to pass through to the VM (or use bridged networking) so Windows gets the 169.254 address. One user had trouble getting a USB Ethernet adapter recognized in a VM [S-bp-f87-patch]. For **reading and coding** a VM is common; for **flashing**, a native Windows laptop is the lower-risk choice, since a VM hiccup mid-flash is a failed flash.
