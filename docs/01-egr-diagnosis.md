# EGR fault and the drivetrain warning

Car: 2018 328d xDrive Sports Wagon, US. Engine **N47T** (also written N47TU), 2.0 L four-cylinder diesel with DPF and SCR (urea). Every BMW recall and bulletin for the US F30/F31 328d calls it N47T; the US never got the B47 [S-N47-wiki, S-21V907]. DDE hardware is Bosch EDC17 family (EDC17C50 is confirmed for the N47T X3 28d; the exact type on a 2018 car isn't confirmed — `tools/read_versions.py --ecu 0x12` will show its part numbers) [S-EDC17C50].

History (owner's notes): drivetrain light on since purchase in 2023; a dealer said the EGR valve needs replacing; the 2021 EGR cooler recall (21V-907) was done in 2022; the dealer service contract excludes the EGR valve.

---

## 1. Check coverage before you spend anything

### SIB B01 01 25: 25-year EGR cooler extended warranty

BMW of North America, Revision 01, Aug 11, 2025 [S-B010125]:

- **Covers** the EGR cooler and intake manifold for **25 years (300 months), no mileage limit**, from the original in-service date. Transfers to later owners. US-spec cars only.
- **This car's range:** F31 328d xDrive Sports Wagon, 2014–2018, production **Jun 21, 2013 – Dec 10, 2018**. Eligibility is confirmed by a VIN-specific comment in BMW's warranty system (WVI), not by the table alone.
- **The repair replaces the EGR cooler *with the EGR valve*,** plus the intake pipe with air flap, boost pressure sensor, EGR small parts, and the bypass flap changeover valve and harness if needed.
- It **"supersedes CPO and service contract coverage for this component"**, so a service-contract exclusion doesn't block it.
- **Qualifying DDE codes:** `24CE00`, `27F000`, `290900`, `290A00`. Symptoms listed: power loss with MIL, whistling from the intake manifold, smell of exhaust or melted plastic, low coolant message.
- If recall 21V-907 still shows open, the recall remedy is done instead.
- **Already paid for a qualifying repair?** Reimbursement through BMW-RP.com, reference "BMW ELW EGR Coolers 25Y/ULM" (repair order, proof of payment, checklist page; 4–6 weeks).
- Exclusions: non-genuine or used parts, unrelated faults, compression loss from age or mileage.

**What this means here:** if the DDE has any of the four qualifying codes, ask a BMW dealer to check the VIN for SIB B01 01 25 before paying for a valve. If the car only has EGR-valve position codes (255xxx/272xxx, below) and the cooler is fine, the bulletin may not apply — it's written around cooler failure — but the dealer is the one who can say, since the covered repair includes the valve. The vehicle comment BMW shows dealers describes the issue as cooler *leakage* and covers "defects in materials and / or workmanship", so a valve that is only stuck is not a sure thing. Ask in writing and keep the repair order.

### Other coverage to rule in or out

| Coverage | Applies? | Source |
| --- | --- | --- |
| Recall 21V-907 (EGR cooler, done 2022) | Done. Parts replaced under it had a 2-year unlimited-mile parts warranty from the repair date, so that has run out; B01 01 25 takes over. | [S-21V907-SIB] |
| Recall **25V-700** (Oct 2025) | 112 cars wrongly left out of 21V-907, including 23 MY2018 328d / xDrive wagons built **Sep 7 – Dec 10, 2018**. Check the VIN at nhtsa.gov/recalls. | [S-25V700] |
| California emissions warranty | 3 yr / 50k for emissions parts, 7 yr / 70k for "high-priced" parts. A 2018 car in service in 2018 is past 7 years by now. | [S-CA-warranty] |
| N57T EGR valve 10 yr / 120k extension | N57T (six-cylinder) only, not the 328d. | [S-B011418] |
| Injector adaptation codes 24BB00/24BF00/24BD00/24C000, DPF sensor, high-pressure pump | Separate 10 yr / 120k extensions on the 328d. Worth knowing if those codes show up; likely past the limits. | [S-injector-SIB, S-HPP-SIB, S-PM-SIB] |

---

## 2. What "drivetrain malfunction" means

A generic warning that the engine control unit (DDE, address 0x12) or the transmission (EGS, 0x18) has a fault and may be limiting power. The stored code says which. BMW bulletins show both DME/DDE and EGS faults raising it [S-drivetrain-SIB1, S-drivetrain-SIB2]. On this diesel, SCR, DPF sensor, injector and fuel-pump faults can raise it too, so read every module, not only the DDE (`tools/read_faults.py`, then `--scan`).

## 3. Fault codes that matter

BMW's own codes are 6 hex digits (ISTA shows the same numbers that UDS 0x19 returns). The 4-digit codes seen in older guides (4B90, 4BA0…) are E-series DDE7 style and don't apply here [S-E70-SIB, S-klartext].

### From BMW bulletins for this engine

| Code | Meaning | Notes |
| --- | --- | --- |
| 24CE00 | HFM air mass meter: measured vs calculated air mass too high | Qualifies for B01 01 25 |
| 27F000 | Charge air hose monitoring at idle: hose off / big leak | Qualifies |
| 290900 | Air mass to EGR plausibility: measured air mass too high | Qualifies |
| 290A00 | As 290900, plus boost pressure control deviation | Qualifies |

Cause per BMW: a failing EGR cooler overheats intake parts, which melt or crack and let in unmetered air (manifold, venturi pipe, charge hoses, gaskets) [S-B010125, S-110716].

### EGR valve codes

From N57T bulletin B01 14 18, which covers the same valve part (11 71 7 810 871). Likely the same on the N47T; N47T owners report 255C00, 255B00, 272F00, 272E00 [S-B011418, S-bp-egr-thread].

| Code | Meaning |
| --- | --- |
| 255B00 | EGR position control: valve too far closed |
| 255C00 | EGR position control: valve too far open |
| 255D00 | EGR valve actuation: open circuit |
| 257E00 | EGR position sensor: open circuit or short to ground |
| 272E00 / 272F00 | Valve mechanically faulty, near closed / near open |
| 273600 | Long-term position drift too high |
| 240400 / 240500 | EGR control deviation, air mass too low / too high |
| 290B00 | Measured air mass too low vs calculated |

### Generic OBD-II codes (what a smog station or a cheap reader shows)

P0400 EGR flow; P0401 flow insufficient; P0402 flow excessive; P0403 circuit; P0404 range/performance; P0405/P0406 position sensor low/high; P0489/P0490 control circuit low/high; P049D control position exceeded learning limit (reported on a 328d with a bad valve); P0101 MAF range/performance [S-DE-DMV, S-fuelparts, S-p049d, S-bp-egr-thread]. P042E (stuck open), P046C (sensor range) and P2413 (system performance) are standard SAE codes not seen in a 328d-specific source.

`data/dde_codes.json` holds the BMW codes; `read_faults.py` labels them automatically.

## 4. Test steps you can do

### BMW's sequence (SIB 01 05 20, Attachment 1) [S-010520]

1. Remove the engine cover. Inspect the intake manifold and the venturi pipe to the throttle for heat damage, cracks or holes.
2. Air-mass system test ("charge group functional check" in ISTA): it closes the throttle at the end and shuts the engine off. A stumble before shutdown means a leak after the throttle. Listen for whistling.
3. Check the EGR system for external leaks.
4. Check the manifold and venturi pipe for leaks.
5. If damaged, remove the manifold and inspect the swirl flaps.
6. If swirl flaps are damaged: warm compression test, each cylinder above 16 bar (232 psi) and within 2 bar of each other.
7. Remove the EGR valve: is it jammed, stuck open, or held open by debris?
8. Check the cooler bypass flap for binding (it's vacuum-operated through a changeover valve; the vacuum hose to it is a known wear point [S-N47-wiki]).
9. Re-test.

Steps 2 and the adaptation reset after repair need ISTA (or a dealer). Everything else is hands and eyes.

### Without ISTA

- **Smoke test** the charge-air side after the turbo: crankcase vent pipe, charge pipe O-rings, EGR cooler, intercooler [S-E70-SIB].
- **Live data** with `tools/live_egr.py` (OBD-II mode 01): warm idle, then a steady cruise with a passenger at the laptop.
  - Air mass (PID 0x10) should drop noticeably when commanded EGR (0x2C) rises. One article cites roughly 405 → 225 kg/h on the N47 [S-goparts]; treat the numbers as a rough guide.
  - A large, persistent EGR error (PID 0x2D) with commanded EGR changing = valve not following.
  - If the DDE supports PID 0x69, the log also has `egr_a_commanded_pct` next to `egr_a_actual_pct`, the most direct view of whether the valve moves. The script logs whichever of 0x10/0x66, 0x0B/0x87 and 0x2C/0x2D/0x69 the car offers. Which ones a 328d has isn't known yet.
  - BMW's own live-data identifiers aren't public (they live in the SGBD files), so this uses generic OBD-II PIDs, which every US car must support on the CAN pins [S-obd-pids, S-klartext].
- **Electrical** (not BMW-published, use as rough guides): 5-pin connector, about 12 V supply and 5 V reference at key on / engine off; position sensor around 0.5–1.1 V closed and 3.9–4.6 V open; motor winding about 2–8 Ω [S-goparts, S-fuelparts]. No BMW pinout for 11717810871 was found.
- **Physical:** carbon or debris holding the valve open; soot in the intake (borescope through the throttle body opening); signs of coolant loss (low coolant warning, sweet smell). BMW tells owners with cooler-leak symptoms to park outside [S-25V700].

## 5. Repair

- **Valve:** BMW 11 71 7 810 871, fits 2014–2018 328d. Genuine about $339–384; BorgWarner ~$243; Wahler ~$225; Vemo ~$131 [S-newparts, S-ecs-egr, S-turner-egr]. One owner reports an aftermarket valve brought the light back and a genuine one fixed it [S-bp-egr-thread]. B01 01 25 coverage excludes non-genuine parts.
- **Tools and care:** T30 Torx; clamp the coolant hoses; BMW: "NEVER release any of the screws in the EGR system with an impact wrench or electric screwdriver" [S-B010125, S-goparts]. Vacuum-bleed the cooling system afterwards if the cooler side was opened; BMW says improper bleeding can damage a new cooler.
- **After replacement:** BMW has the technician run ISTA "Set the EGR adaption" and, for a new cooler, register it and run the intake manifold check [S-B010125]. No public way to do the adaptation with raw UDS was found; it's a service routine (UDS 0x31), which these tools deliberately won't send. Options: dealer, an independent shop with ISTA, or a licensed ISTA setup (see [04-enet-setup-macos.md](04-enet-setup-macos.md)).
- **Then:** clear codes once (with ISTA, BimmerLink or similar — not with these scripts), and follow the drive-cycle plan in [02-smog-check.md](02-smog-check.md).

## 6. Not covered here

EGR, DPF or SCR deletes, blanking plates, or software that disables monitoring. They're illegal on a road car in California and federally, BAR's smog check detects modified software and fails it as tampered, and they'd void the warranty extension above.
