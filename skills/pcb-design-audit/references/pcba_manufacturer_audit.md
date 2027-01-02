# Live Manufacturer PCBA Upload & 3D Placement Audit

Use this checklist for Gate 8 when verifying a fabrication & assembly package on live PCBA portals (JLCPCB, PCBWay, NextPCB, DigiKey PCBA).

> [!CAUTION]
> **Hard Safety Rule:** NEVER click **Save to Cart**, **Checkout**, **Submit Order**, or **Pay** on any manufacturer portal. Always park on the **Quote & Order** review screen and capture screenshots for the user.

---

## 1. Pre-Upload Package Checklist
Before opening the browser, verify locally:
- Gerber zip contains all copper layers, `F/B.Paste`, `F/B.Silkscreen`, `F/B.Mask`, `Edge.Cuts`, and Excellon `.drl` (both PTH and NPTH).
- BOM uses **expanded comma-separated designators** (`R1,R2,R3`, NEVER `R1-R3`) to avoid JLCPCB **Code 605** placement-mismatch warnings.
- BOM and CPL have **exact 1-to-1 designator parity** (any THT or DIY-soldered parts intentionally excluded from BOTH SMD BOM and CPL).
- Every BOM line has a verified, in-stock LCSC/vendor part number with enough stock for `Qty + attrition`.

---

## 2. Bare-PCB & Assembly Configuration Checklist
Verify every dial explicitly — never leave defaults unchecked:
- **Layer count & dimensions:** Confirm auto-detected board outline matches KiCad `Edge.Cuts` within `±0.2 mm`.
- **Thickness & Stackup:** For 4-layer controlled-impedance designs, explicitly select the exact stackup (e.g., JLCPCB **`JLC04161H-3313`** — FREE standard stackup; see `stackup_presets.md`).
  - Note: On JLCPCB, **Specify Stackup (`JLC04161H-3313`)** is FREE, whereas checking **Impedance Control (`±10%` TDR test coupon)** adds `~$33–$35`. Report BOTH totals clearly so the user can decide.
- **Surface Finish:** Use **ENIG** whenever the board has `≤ 0.5 mm` pitch B2B/FPC connectors, LGA/QFN/BGA packages, or gold fingers.
- **Via Covering:** Use **Tented** (free) when Gate 2 confirms `0` VIPPO and `>= 0.12 mm` solder-mask dams; never pay for Epoxy Filled & Capped (VIPPO) unless actually needed.
- **PCBA Mode & Sides:**
  - **Economic Single-Sided (Top Only)** is cheapest when bottom components (e.g., single B2B header) can be hand-reflowed, or **Standard Both-Sides** when turnkey bottom assembly is preferred.
  - Always enable **Confirm Parts Placement** (`~$0.45`) and review the live 3D preview!

---

## 3. Mandatory Zoomed-Crop Visual 3D Audit
Do **NOT** trust thumbnail-sized full-board screenshots. Always crop 2×–3× around dense IC/connector regions and visually verify every single part:

### A. Top-Side 3D Checks
- **IC Pin-1 Dots (magenta/pink dot in JLCPCB 3D):** Must sit **dead-on** the white silkscreen Pin-1 triangle/dot on every SOT-23, SSOP, TSSOP, QFN, LGA, and USON package.
- **Zoom until single pads are visible, on every package type.** At full-board zoom a USON-10 turned 90° looks fine. The body must cover its pad rows, and the LED `-` must sit on the cathode pad.
- **Then check by numbers:** [audit_cpl_rotation.py](../scripts/audit_cpl_rotation.py) compares the fab's footprint pads with the board's for every part. Do not carry over rotation offsets marked "verified" without it.
- **Common JLCPCB CCW CPL Rotation Offsets (from KiCad standard footprints):**
  - `TSSOP-16 / TSSOP-24` (TI `TCA9548A`, `SN74AVC4T245`): often **`-90°`**
  - `SOT-23-5 / SOT-23-6` (`SN74LV1T34`, `TPS563201`, `SN74LVC1T45`): often **`+180°`**; `AP2171WG-7`: often **`+270°`**
  - `SSOP-8` (`SN74LVC2G32`): often **`+270°`**
  - `0603 LEDs` (`LTST-C190GKT`): **`0°`** (the viewer's `-` must be on the cathode, KiCad pad 1; an earlier `+180°` here was wrong)
  - `USON-10 2.5x1.0` (`TPD4E05U06DQAR`): **`+270°`**
  - `JST SH Vertical` (`BM08B-SRSS-TB`): often **`+180°`** (verify leads vs. mounting tabs!)
  - *Always verify empirically in the live 3D preview — vendor CAD origins change per LCSC part number!*
- **DNP Components:** Confirm every intended DNP footprint (`J9`, optional jumpers) is visibly **empty** (bare gold pads).
- **Top Silkscreen:** Confirm port labels (`CAM0`, `SYNC`, `EXT IMU`) are legible, unclipped by pads, and not covered by tall connector housings.

### B. Bottom-Side 3D Checks (CRITICAL!)
- **Asymmetric Mezzanine / B2B Connectors (`Samtec QTH/QSH`, Hirose DF40, etc.):**
  - A 180°-rotated bottom connector looks *symmetric* on its pads if you don't zoom in!
  - Explicitly check **45° polarization chamfers** (must sit flush with silkscreen chamfers matching the mating carrier photo) AND **NPTH alignment pegs** (must sit squarely inside the drilled NPTH holes!).
- **Bottom Silkscreen Cleanliness:** Confirm **zero stray top-side labels** (`IMU1`, `CAM1`, etc.) accidentally leaked onto `B.SilkS`.

---

## 4. Quote & Cost Optimization Verification
Capture a screenshot of the final Quote & Order breakdown and verify:
- **0 Code 605 warnings**, **100% parts matched**, **0 shortfalls**.
- **Feeders Loading Fee:** Confirm adding minor fixes reused existing Basic/Extended lines (`$0` extra feeder fee).
- **Coupons & Shipping Dials:** Note eligible account coupons (`PCBA $20`, `$5 PCB`), lowest-cost build/shipping tier, and optional paid toggles (Impedance Control TDR coupon, Top-Only Economic vs. Two-Sided Standard).

---

## 5. NextPCB HQDFM (Downloadable Desktop Suite, KiCad Plugin & Online DFM/DFA)

**NextPCB HQDFM** is an excellent **independent second-opinion DFM & DFA analyzer** (over 1,200+ checks covering acid traps, copper/solder-mask slivers, annular rings, BOM/footprint mismatches, and centroid alignment) that can be used even when ordering fabrication from another vendor like JLCPCB or PCBWay.

### Platform Availability & How to Run
| Environment | Supported HQDFM Option | Notes |
|---|---|---|
| **Windows 10/11 (64-bit)** | **Free Downloadable HQDFM Desktop App** (`nextpcb.com`) | Full local suite (no web upload needed); accepts Gerbers (`RS-274X`/`X2`), Excellon drills, ODB++, and native `.kicad_pcb` + BOM/CPL; includes impedance calculator & panelization. **GUI-only (no public CLI).** |
| **Linux / macOS (Native)** | **NextPCB KiCad Plugin** *(Tools → Plugin and Content Manager → search `NextPCB`)* | Cross-platform plugin inside KiCad that extracts board specs, runs quotes, and pushes Gerber/BOM/CPL for DFM/DFA analysis. |
| **Linux / macOS (Browser)** | **HQDFM Online Gerber/KiCad Viewer** (`nextpcb.com/free-online-gerber-viewer.html`) | Zero-install web-based DFM/DFA analysis accepting Gerber zips or `.kicad_pcb` directly (automatable via browser / Chrome DevTools MCP). |

### What to Check in HQDFM Output
1. **Bare-PCB DFM:** Acid traps, acute copper angles, narrow solder-mask dams (`< 0.10 mm`), hole-to-copper clearances, NPTH slot/drill alignment, and board-edge copper pullback.
2. **Assembly DFA (when BOM + CPL loaded):** Pad-to-lead footprint mismatch (e.g., 0402 vs 0603 BOM typo), pin-1 polarity / rotation anomalies, component courtyard collisions, and solder-paste aperture ratios on fine-pitch QFNs/LGAs.
3. **Never Order Rule:** Treat HQDFM as an inspection/quoting tool only — never submit an order or checkout automatically.
