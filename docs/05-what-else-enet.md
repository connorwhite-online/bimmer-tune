# What else the ENET connection can do

ENET reaches every module through the gateway, so the limit is the software used, not the cable. Sorted by risk.

## 1. Reading only (safe any time)

| Idea | How | Status |
| --- | --- | --- |
| Fault memory of the whole car | `tools/read_faults.py --scan` | Built |
| Software inventory, before and after a dealer visit | `tools/read_versions.py`, compare the two JSON files | Built |
| Smog readiness | `tools/smog_precheck.py` | Built |
| EGR and air-mass logging | `tools/live_egr.py` | Built |
| DPF pressure and temperature, exhaust temperature, NOx sensors, urea system | `tools/live_egr.py --diesel`: standard OBD-II PIDs 7A, 7C, 78, 83, 85, 8B [S-obdb] | Built. It prints which of them this car doesn't offer |
| BMW-only values (soot mass, injector corrections, exact valve position) | Need BMW's own data files; BimmerLink shows some | Not planned here |

The DPF and urea values are worth logging next to the EGR ones: a stuck EGR valve makes more soot, and either system can raise the same drivetrain warning.

- `dpf_regen_trigger_pct`: how close the filter is to its next regeneration (100 % = due). `dpf_regen_active` is 1 while one runs.
- `dpf_delta_kpa`: pressure drop across the filter. Compare it at the same rpm over time; no BMW limit was found.
- `egt1_c` to `egt4_c`, `nox1_ppm`, `nox2_ppm`: the car's own sensor numbering. Which sensor sits where isn't documented here.
- `urea_tank_pct`, and average urea use against demand.

## 2. Service functions (change something small)

BimmerLink lists these; what appears depends on model, equipment and control unit [S-bimmerlink]:

- **DPF regeneration.** Only after the EGR fault is fixed. It makes the exhaust very hot: park outside, away from anything that burns. Skip it entirely if there are signs of a leaking EGR cooler.
- **Register a new battery**, reset service reminders, **parking brake service mode** for rear brakes.
- **Clear fault codes** after a repair. Not before: the codes are the warranty evidence, and clearing resets smog readiness ([02](02-smog-check.md)).

ISTA adds the one this car will need after an EGR repair: "Set the EGR adaption" [S-B010125].

## 3. Coding (reversible; back up first)

BimmerCode's F30/F31 page lists these for the NBT Evo, besides CarPlay full screen [S-bimmercode-f30]: start-up animation, sport displays, tire pressure display, rear camera zoom, full text messages, maximum start-up volume, warning chimes, locking after pulling away, service history.

Change one thing at a time and export the backup. Leave seat belt, airbag and driver-assistance warnings alone, and don't enable video for the driver while moving.

## 4. Flashing (can brick a module)

- **Head-unit update** to reach NBTevo_X/Y: [03, Path B](03-carplay-fullscreen.md#path-b-older-software-nbtevo_n-to-w).
- **Engine tune:** not on this car while it has to pass California smog. A changed calibration can fail the Cal ID / CVN check as modified software ([02](02-smog-check.md)), and could complicate the 25-year EGR coverage.
