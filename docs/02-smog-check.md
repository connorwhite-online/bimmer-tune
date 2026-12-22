# Passing California smog (2018 light-duty diesel)

## What the check is

- **Every two years and on sale.** Diesels from model year 1998 on, up to 14,000 lb GVWR, need a smog check; "there are no model year exceptions for diesel vehicles" (the 8-year exemption is gasoline/hybrid only) [S-bar-smog].
- **It's an OBD inspection plus a visual check**, run on BAR's inspection system (BAR-OIS). No tailpipe test for this car.

## What fails a 2018 diesel

From the smog check regulation (16 CCR §3340.42.2(c)) and BAR's later rule changes [S-ccr-3340, S-bar-2023, S-bar-2025, S-bar-pdtc, S-bar-cvn, S-bar-ois-sw]:

| Item | Fails if |
| --- | --- |
| MIL bulb check | The check engine light doesn't light with ignition on, engine off |
| MIL while running | It stays on or flashes with the engine running |
| MIL commanded status | The OBD system reports the MIL commanded on |
| Communication | The car's OBD system won't talk to the station |
| Trouble codes | An emissions DTC is reported |
| **Permanent DTCs** (2010+, since Jul 2019) | Any permanent code is stored. A scan tool or battery disconnect **can't** clear it; only fixing the fault and letting the monitor re-run and pass clears it |
| **Readiness** (2007+ diesel, since Jul 5, 2023) | Any monitor incomplete **except the DPF and NMHC catalyst monitors**. BAR's Oct 1, 2025 rule (all monitors must be set) keeps these diesel criteria in place for now |
| **Software** (since Jul 2021) | Cal ID / CVN don't match an OEM or CARB-approved configuration. Shows as "Modified Software" and counts as tampering |
| Visual | Missing or modified emissions parts |

So the drivetrain light with an active EGR code fails three ways at once (MIL, DTC, likely a permanent code).

## Why clearing codes doesn't work

- Clearing (OBD mode 04 or any scan tool's "clear") sets **every readiness monitor back to "not ready"**. With only DPF and NMHC allowed incomplete, the car fails until the others re-run.
- **Permanent codes survive clearing.** They clear only after the repair, once the monitor that set them runs and passes.
- BAR judges a permanent code only after **15 warm-up cycles and 200 miles** since the last clear; before that the station can't tell, and the regulation fails a car whose data "shows it hasn't run enough to determine whether a DTC is present" [S-bar-pdtc, S-ccr-3340]. A warm-up cycle is coolant rising at least 40 °F from start and reaching at least 160 °F.
- If the fault is still there, it comes back, usually within a drive or two.

**The order that works:** repair → clear codes once → drive (below) → `tools/smog_precheck.py` until it says ready → smog test.

## Drive cycles after a repair or clear

BMW publishes car-specific "individual driving cycles" for readiness. The one found is for the **M57Y** (335d / X5 35d, SIB B12 14 18), not the N47T, but it's the same BMW diesel monitoring logic and the best public guide [S-B121418]. An N47T version wasn't found.

Before starting: repair every emissions fault first. Clearing codes or reprogramming the DDE resets everything.

| Monitor | M57Y procedure (use as a guide) |
| --- | --- |
| Misfire | Idle ~1 minute |
| Fuel system | 10–30 coasting phases of 5–18 s, engine warm (~80 °C) |
| Comprehensive components | Sets immediately |
| NMHC catalyst *(may be unset for smog)* | Cold start after an overnight sit; drive steadily ~23 mph without stopping |
| NOx aftertreatment (SCR) | Engine warm; steady 50 mph for 30–45 min with 5–15 s coasting phases; idle ~30 s at the end |
| Boost pressure | Brisk driving 10 min, then steady 50 mph 10 min |
| Exhaust gas sensors | Engine warm; ≥5 coasting phases of 10–15 s, 3 steady 50 mph stretches, 15 s idle, one hard acceleration 0→55 mph |
| PM filter (DPF) *(may be unset for smog)* | Up to 7.5 hours engine run time and two successful regenerations; warm 50 mph runs of 30+ min |
| EGR | Engine warm (~80 °C; if it never gets there, suspect the thermostat); brisk driving 10 min with at least 3 idles longer than 40 s |

**A reasonable plan (an estimate, not from BMW):** a week of mixed driving with two or three 30–45 minute freeway runs at a steady speed, a few cold starts, and several 40-second idles usually covers it, and the 15 warm-ups / 200 miles for permanent codes comes along with it. Check progress with `tools/smog_precheck.py` (it prints warm-ups and km since the last clear) rather than guessing.

## Pre-check with the tool

```bash
python3 tools/smog_precheck.py
```

It reads the same OBD items the station reads (MIL, readiness, stored/pending/permanent codes, Cal ID, CVN, warm-ups and distance since clear) and prints FAIL / WAIT / WARN / ok lines against the rules above. Anything the car doesn't answer is reported as UNKNOWN and the headline becomes "CAN'T TELL"; it never says ready on missing data. It can't do the visual or MIL-bulb checks, and the station's software database is BAR's, so "Cal ID present" isn't proof of a match — but a stock, dealer-maintained car matches by definition.

### Fallback: a plain OBD-II reader

It isn't confirmed that the 328d's DDE answers generic OBD-II requests over ENET (through the gateway). US rules require it on the normal CAN pins (6 and 14), which is what a smog station uses [S-obd-pids]. If `smog_precheck.py` gets no answer:

- Any OBD-II reader that shows **readiness (I/M) status, mode 0A permanent codes and mode 09 Cal ID/CVN** works. A Bluetooth adapter like OBDLink MX+ or CX with its iPhone app shows readiness and permanent codes; check the app's feature list for "permanent DTCs" before buying.
- BimmerLink (iPhone, with the ENET cable) reads BMW fault memory with text descriptions and can clear codes after a repair.

## If it still won't pass

- The **Smog Check Referee** handles cars that can't meet the readiness rules for design reasons, and disputes [S-bar-2025].
- BAR keeps a list of vehicles with known readiness design issues that are exempt until the maker fixes them (On-Board Diagnostic Test Reference) [S-bar-2023].
- A repair that BMW covers (see [01-egr-diagnosis.md](01-egr-diagnosis.md#1-check-coverage-before-you-spend-anything)) leaves the software stock, which is what the software check wants.
