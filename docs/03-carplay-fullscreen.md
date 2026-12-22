# Full-screen Apple CarPlay on the NBT Evo

Stock NBT Evo CarPlay uses about 60% of the screen with a BMW strip beside it. Full screen uses the whole display [S-bimmernav].

## 1. Which head unit this car has

- **NBT Evo ID6, almost certainly.** BMW's head unit overview (North America) lists NBT Evo on F30/F31/F34 as ID4 7/15–7/16, ID5 7/16–3/17, **ID6 from 3/17** [S-bmw-hu-overview]. A 2018 build is ID6.
- Caveat: the same document lists **Entry Evo** (non-navigation unit) on F3x from 7/2017. A car with Navigation Professional (option 609) has NBT Evo.
- **From the screen:** ID6 start menu = three large tiles; ID5 = all items in one list. Coding can change the look, so don't rely on this alone [S-bimmertech-id].
- **From diagnostics:** the head unit is `HU_NBT2` in E-Sys (BimmerCode calls it `HU_NBT_EVO`) at address **0x63** [S-bp-retrofit, S-bimmercode-f40]. `tools/read_versions.py` reads it.
- **Option codes** (in the VIN's vehicle order): 609 Navigation Professional; 6CP Apple CarPlay preparation; 6NH/6NS USB/smartphone integration. 6FL is a USB/audio interface, not CarPlay [S-bmw-hu-overview, S-6cp].

## 2. Is CarPlay activated at all?

- US cars 2016–2017 offered "Apple CarPlay Compatibility" as a one-time **$300** option on navigation cars. MY2019 briefly moved to a subscription, then BMW USA dropped the fee in Dec 2019 for 2019–2020 cars [S-9to5mac, S-cars-com].
- Whether a 2018 car that never had it can get it free now isn't documented. BMW USA's ConnectedDrive store still lists "Apple CarPlay Compatibility" and prices it per VIN [S-bmw-store]. **Check the store with the VIN first; that's the clean OEM route.**
- Technically, CarPlay is a BMW enable code (**FSC, application ID 0x143 / 323**) plus coding `CARPLAY_SWT = aktiv` and option 6CP in the vehicle order [S-oemnav-blog, S-bp-fsc]. The head unit must be at least **NBTevo_H** to run CarPlay at all [S-bp-revert].
- **NBT Evo CarPlay is wireless only**, so it needs the head unit's Wi-Fi antenna. If pairing fails or lags, check the antenna is fitted: it's behind the climate panel (two T20 screws) on a burgundy FAKRA plug marked "Wi-Fi" on the back of the head unit; ~15 minutes [S-bp-antenna, S-bp-wifi-pn].

## 3. The software letter decides the path

Read it on the car: Navigation > Options/Settings > Position and version > **Version information** → `NBTevo_<letter><digits>` (e.g. `NBTevo_V20153I`) [S-bp-f87-fs, S-bimmercode-f40].

| Letter | Full screen by coding? | Path |
| --- | --- | --- |
| **X or Y** | Yes. `CARPLAY_FULLSCREEN = aktiv` | [A](#path-a-coding-only-nbtevo_x-or-y) |
| N … W | No: the parameter is missing or doesn't work (white box, no stretch) | [B](#path-b-older-software-nbtevo_n-to-w) |
| H … M | No; CarPlay runs split-screen only | B (update first) |
| before H | No CarPlay | Update first |

BimmerCode's own vehicle page says full-screen mode works only on NBTevo_X and Y and recommends a dealer i-level update for older software [S-bimmercode-f40]. Forum posts agree: on P/R the parameter wasn't there in E-Sys [S-bp-f87-patch]; on O, coding alone gave a white box [S-bp-fs-thread]. Cars built from about 03/2021 had full screen from the factory, so a current dealer I-level should land on X or Y — but no source names the exact I-step, so confirm after any update [S-bp-f87-fs].

One poster had NBTevo_Y with BimmerCode not offering the option [S-bp-fs-thread]; BimmerCode also refuses to code the head unit if it detects third-party unlocks (BCE-009), a "critical i-level" (BCE-010) or under 4 GB RAM (BCE-011) [S-bimmercode-faq].

---

## Path A: coding only (NBTevo_X or Y)

### A1. BimmerCode on iPhone (no Windows needed)

1. Install BimmerCode, buy the full version (one-time, per platform). The ENET cable plus a USB-C Ethernet adapter works on iOS [S-bimmercode-manual].
2. Ignition on, battery charger on the car if you have one. Stay in the car; don't let it sleep.
3. Connect, open **Head unit (HU_NBT_EVO)**. BimmerCode backs up the module automatically when it reads it.
4. Turn on **CarPlay fullscreen mode** (expert mode shows it as `Carplay_Fullscreen`) and code.
5. Restart the head unit if CarPlay doesn't resize (hold the volume/power button about 30 s until the screen restarts).
6. **Export the BimmerCode backups** (Settings > Backups) to Files. They're deleted if the app is uninstalled [S-bimmercode-manual].

### A2. E-Sys (Windows, in a VM on the Mac)

1. E-Sys plus a launcher/token (E-Sys Launcher Pro was the common one) and PSdZData matching the car [S-bp-launcher]. Windows only.
2. Connect via ENET (gateway, `HSFZ`), read the **FA** (vehicle order) and **SVT**; save both, then read coding for `HU_NBT2` and save the **NCD** files (your rollback).
3. In the FDL editor, under `HU_NBT2` → `3000 HMI` (exact group varies by version), set `CARPLAY_FULLSCREEN = aktiv`. Code the module (FDL code, not VO code, so nothing else changes).
4. Restart the head unit and test.

Parameter name and value from several threads: `CARPLAY_FULLSCREEN = aktiv` [S-bp-fs-thread, S-bp-fs-2022, S-bp-f15-fs].

**Rollback:** BimmerCode: restore the backup or switch the option off. E-Sys: code the saved NCD back. Coding changes are reversible and a dealer update resets them anyway.

## Path B: older software (NBTevo_N to W)

Three ways, safest first.

### B1. Dealer I-level update (recommended)

Ask a BMW dealer for a software update ("programming / I-level update") on the head unit or whole car. It's the route BimmerCode recommends. Notes:
- A dealer may hesitate without a fault, and it costs labor; ask for a quote [S-bp-fs-thread].
- It **erases custom coding**, so do it **before** coding full screen.
- A whole-car update reprograms the DDE too, and **reprogramming the DDE resets smog readiness** [S-B121418]. Ask for the head unit only, or do it well before a smog test.
- It's a good moment to have them do the EGR diagnosis too.

Then follow Path A.

### B2. DIY software update with ISTA or E-Sys (advanced, real bricking risk)

Only if comfortable recovering a failed flash.
- **ISTA (BMW's own tool):** Windows 10 Pro/Enterprise 64-bit, ICOM Next or a wired J2534 pass-thru (no wireless), a BMW-approved external power supply ("a battery charger does not substitute"), and paid BMW AOS access for programming [S-bmw-ista-req]. An ENET cable alone isn't BMW's supported setup for ISTA programming.
- **E-Sys flash** with current PSdZData: forum reports say plan **at least ~50 A** of clean supply and **about an hour** for the head unit [S-bp-fs-thread, S-bp-f87-patch]. A bench flash in a dev thread took ~4 hours of retries [S-bp-bench].
- Real failures happen: an ISTA head-unit update on a 2018 F30 failed repeatedly at ~47% during the HMI install, ~45 min per attempt, with no posted fix [S-diagnet-fail].
- Before any flash: save FA, SVT, NCDs and **back up all FSCs** (navigation map FSC included). After flashing, check CarPlay and navigation still activate [S-bp-revert, S-bp-mapfsc].

### B3. Paid vendor patch

- **BimmerTech full-screen USB file:** $225 (often on sale). Needs CarPlay already active; ~15 minutes; said to be reversible; a dealer update likely erases it and they don't guarantee it survives one [S-bimmertech-usb].
- **BimmerTech remote session:** $299; a technician does it over the internet from a Windows or macOS laptop with their cable; can add CarPlay activation and full screen together [S-bimmertech-remote].
- bimmernavigation.com lists full screen by USB for N/O and by ENET for P–Y [S-bimmernav]; smaller sellers do patch-based unlocks.
- **Risks of patches:** patched FSCs/certificates left in place before a dealer update can cause Component Protection errors; one dealer flash failed with a "tampering" error and the USB CarPlay didn't survive the revert [S-bp-fsc, S-bp-revert]. A user who removed a full-screen patch lost the navigation map FSC ("Connect USB drive with correct activation code") [S-bp-mapfsc]. BimmerCode won't code a head unit it sees as patched (BCE-009).

**Recommendation:** if the letter is below X, the dealer update (B1) then BimmerCode (A1) keeps everything OEM and reversible, and keeps the head unit codable later. B3 is the fastest if a dealer visit isn't worth it, at the cost of a patched unit.

## Power and safety

| Job | Power |
| --- | --- |
| Reading (these tools) | Battery is fine for 15–20 min; charger if longer |
| Coding one module | Battery charger/maintainer strongly advised; engine off, ignition on |
| Flashing | Dedicated power supply; forum floor ~50 A, BMW requires an approved unit |

Never let the car sleep, open doors or lock it mid-flash. Keep the laptop on mains power.
