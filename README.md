# bimmer-tune

Notes and read-only tools for a 2018 BMW 328d xDrive Sports Wagon (F31, US, N47T diesel), worked on from a Mac over an ENET cable.

Two goals, in order:

1. **Fix the EGR fault and pass California smog.** The drivetrain light has been on since the car was bought. → [docs/01-egr-diagnosis.md](docs/01-egr-diagnosis.md), [docs/02-smog-check.md](docs/02-smog-check.md)
2. **Full-screen Apple CarPlay** on the NBT Evo head unit. → [docs/03-carplay-fullscreen.md](docs/03-carplay-fullscreen.md)

Start with **[docs/00-first-session.md](docs/00-first-session.md)** when the ENET cable arrives.

## The three things worth knowing first

- **BMW may pay for the EGR repair.** Service bulletin SIB B01 01 25 (Aug 2025) extends the N47T EGR cooler warranty to **25 years, no mileage limit**, on 2014–2018 328d xDrive Sports Wagons built up to Dec 10, 2018. The covered repair replaces the EGR cooler *with the EGR valve*, the intake manifold and the boost sensor, and it overrides service-contract exclusions. It applies when the DDE shows 24CE00, 27F000, 290900 or 290A00 and the dealer's warranty system shows the bulletin's comment for the VIN. Read the codes before buying a valve. Details in [docs/01-egr-diagnosis.md](docs/01-egr-diagnosis.md#1-check-coverage-before-you-spend-anything).
- **Clearing codes doesn't pass smog.** Clearing resets the readiness monitors, permanent codes stay until the fault is fixed and the monitor re-runs, and California only allows the DPF and NMHC monitors to be incomplete on a 2007+ diesel. The order is: fix → clear → drive → pre-check → test. [docs/02-smog-check.md](docs/02-smog-check.md)
- **Full-screen CarPlay depends on one letter.** On the iDrive version screen, `NBTevo_X` or `NBTevo_Y` means it's a single coding change (BimmerCode can do it from an iPhone). Older letters need a head-unit software update or a paid patch first. [docs/03-carplay-fullscreen.md](docs/03-carplay-fullscreen.md)

## Tools (read-only, Python standard library only)

| Script | What it reads |
| --- | --- |
| `tools/run_session.py` | Waits for the car, then runs all the tools below by itself, retrying steps if the car drops out |
| `tools/drive_log.py` | Records a whole drive hands-free: EGR, boost, load, temperatures and any change in the engine's fault codes; survives dropouts |
| `tools/read_faults.py` | Fault memory of every module (UDS 0x19), with names for known EGR codes; `--scan` finds every module; `--details` adds extended/snapshot data |
| `tools/read_versions.py` | Head unit, gateway and DDE identification, BMW SVK software list, gateway I-step |
| `tools/smog_precheck.py` | What the smog check reads: MIL, readiness monitors, stored/pending/permanent codes, warm-ups and distance since clear, Cal ID and CVN, with a pass/fail verdict against current BAR rules |
| `tools/live_egr.py` | Commanded and actual EGR, EGR error, air mass, manifold pressure, rpm and coolant to CSV (whichever the DDE supports), with a min/avg/max summary. `--diesel` adds soot filter, exhaust temperature, NOx and urea values |

```bash
python3 tools/read_versions.py      # head unit software (CarPlay question)
python3 tools/read_faults.py        # all fault memory, saved to runs/
python3 tools/smog_precheck.py      # would it pass smog right now?
python3 -m unittest discover -s tests   # offline tests, no car needed
```

Output goes to `runs/` (git-ignored, since it contains the VIN). None of the scripts has been run against a real car yet; expect to adjust addresses or identifiers after the first session.

### Safety rules for everything in `tools/`

The client in `tools/bimmer/hsfz.py` refuses any request that isn't on a read-only allowlist **before it is sent**: UDS 0x19 / 0x22 / 0x3E 00, and OBD-II modes 01, 02, 03, 07, 09, 0A. Clearing (UDS 0x14, OBD mode 04), session changes (0x10), resets (0x11), security access (0x27), writes (0x2E), IO control (0x2F), routines (0x31) and flashing (0x34–0x37) are all blocked, and a test checks it. Coding, flashing and clearing codes are steps to do deliberately with the tools named in the guides, never from these scripts.

Ignition-on sessions drain the battery. Keep them short or put a charger on the car; for anything that codes or flashes, see the power-supply notes in the guides.

## Layout

```
docs/
  00-first-session.md      checklist for the day the cable arrives
  01-egr-diagnosis.md      codes, coverage, test steps, repair
  02-smog-check.md         what California checks, monitors, drive cycles
  03-carplay-fullscreen.md head unit, software letters, paths, risks, rollback
  04-enet-setup-macos.md   cable, network, which tools run on a Mac
  05-what-else-enet.md     other things the ENET connection can do
  sources.md               every source, grouped by topic
data/dde_codes.json        EGR-related DDE fault codes with sources
tools/                     read-only scripts
tests/                     offline tests; fake_car.py imitates a gateway, faults included
```

Nothing here is BMW-official. Verify part numbers and procedures against BMW ETK/ISTA for this VIN before acting on them.
