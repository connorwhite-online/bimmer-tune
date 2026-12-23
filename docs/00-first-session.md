# First session: the day the ENET cable arrives

About 30 minutes, all read-only. Nothing in this session changes the car.

## Before you go to the car

- [ ] Python 3 on the Mac (`python3 --version`, 3.9 or newer). No packages needed.
- [ ] Clone this repo and run `python3 -m unittest discover -s tests` (should say OK).
- [ ] A battery charger or maintainer if you have one (ignition-on drains the battery; the car may drop the bus after ~15–20 min).
- [ ] Read [04-enet-setup-macos.md](04-enet-setup-macos.md) once.

## At the car

1. **Read three things off the screen first** (no cable needed):
   - iDrive start menu: three large tiles = ID6, a full list = ID5.
   - Navigation > Options/Settings > Position and version > **Version information**: write down the full `NBTevo_…` string (for example `NBTevo_V20153I`). **The letter after `NBTevo_` decides the CarPlay path.**
   - Is CarPlay offered at all? (Media/Communication > Apple CarPlay, or Settings > Mobile devices > Connect new device > Apple CarPlay.)
   **Shortcut for steps 3 to 6:** start `python3 tools/run_session.py` first. It waits for the car, runs everything, and needs only the ignition on and later the engine started (outdoors).
2. **Connect:** ENET cable into the OBD port (driver's footwell), Ethernet adapter into the Mac, ignition on without starting (Start button, foot off the brake). Wait for System Settings > Network to show the adapter with a `169.254.x.x` address (30–60 s).
3. **Head unit and I-step:**
   ```bash
   python3 tools/read_versions.py
   ```
   Note the gateway I-step (looks like `F020-17-07-505`) and the head unit's SVK lines.
4. **All fault memory:**
   ```bash
   python3 tools/read_faults.py --details
   ```
   Then once with `--scan` if you have a few minutes, to catch modules not on the default list (the SCR/urea control unit, for example).
5. **Smog view** (start the engine for this one, let it idle):
   ```bash
   python3 tools/smog_precheck.py
   ```
   If it says the DDE gave no OBD-II answer over ENET, that's a gap in this tool, not a fault: use the fallback reader in [02-smog-check.md](02-smog-check.md#fallback-a-plain-obd-ii-reader).
6. **Optional, engine warm, idling:**
   ```bash
   python3 tools/live_egr.py --diesel --seconds 120
   ```

**Do not clear any codes.** The stored codes are the evidence the dealer needs for the warranty extension, and clearing resets smog readiness.

## What the results mean

| You see | Next step |
| --- | --- |
| DDE has **24CE00, 27F000, 290900 or 290A00** | Take the car to a BMW dealer and ask them to check SIB B01 01 25 for the VIN. See [01-egr-diagnosis.md §1](01-egr-diagnosis.md#1-check-coverage-before-you-spend-anything). |
| DDE has **255B00 / 255C00 / 272E00 / 272F00 / 255D00 / 257E00** (EGR valve position or circuit) and none of the four above | Valve or wiring. Ask the dealer anyway (the extension's repair includes the valve), then follow [01-egr-diagnosis.md §4](01-egr-diagnosis.md#4-test-steps-you-can-do). |
| Codes from EGS (0x18) or others | The drivetrain warning can come from the transmission too. Look the code up before assuming EGR. |
| `NBTevo_X` or `NBTevo_Y` | Full-screen CarPlay is one coding change: [03 Path A](03-carplay-fullscreen.md#path-a-coding-only-nbtevo_x-or-y). |
| `NBTevo_N` … `W` | Software update or a vendor patch first: [03 Path B](03-carplay-fullscreen.md#path-b-older-software-nbtevo_n-to-w). |
| No CarPlay at all | Activation first: [03 §2](03-carplay-fullscreen.md#2-is-carplay-activated-at-all). |

Also check, from a browser:
- **NHTSA recall lookup** (nhtsa.gov/recalls) with the VIN: recall 25V-700 (Oct 2025) added some late-2018 328d wagons that were missed by the 2021 EGR cooler recall.
- **BMW USA ConnectedDrive store** with the VIN: whether Apple CarPlay can be bought for this car and at what price.

Save the `runs/` JSON files somewhere safe; they're the "before" picture.
