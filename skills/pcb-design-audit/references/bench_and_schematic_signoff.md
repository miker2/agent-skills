# Physical Bench Pre-Order Sign-Off & Schematic/Doc Audit

Complete these checks during Gate 3 (electrical review) and Gate 9 (final sign-off) before placing a fabrication order.

---

## 1. Electrical Schematic & Pinout Audit Checklist (Gate 3)
Verify directly against component datasheets and mating carrier manuals:
- **Power Budget & Voltage Drop:** Sum worst-case active currents across all loads (cameras, sensors, LEDs, aux ports). Verify regulator headroom (`≥ 25%`) and load-switch `R_DS(on)` drop keeps load input voltage inside spec (e.g., `3.3 V ± 5%` → `≥ 3.135 V` at far end of FPC cable).
- **Voltage Domain & Level Shifting:**
  - Verify every cross-domain IC (`1.8 V ↔ 3.3 V`, `3.3 V ↔ 5 V`) has the right `VCCA`/`VCCB` rails, `DIR` polarity, and 5 V / 3.6 V tolerant inputs when down-translating.
  - On shared buses (e.g., dual SPI slaves across voltage domains), confirm the translator's MISO `~OE` is gated by that slave's `CS#` so it auto-tri-states when deselected (zero bus contention!).
- **Deterministic Boot/Idle States:**
  - Every active-high interrupt (`INT`), enable (`EN`), or trigger line has a local `10 kΩ` pull-down (do not rely solely on SoC pinmux defaults).
  - Every active-low reset (`~RST`), chip-select (`CS#`), or open-drain I²C line has an appropriate pull-up to its domain rail.
- **Sync / Clock / Trigger Architecture:**
  - Confirm external trigger inputs (`EXT_SYNC`) and host sync outputs (`FSYNC`) combine contention-free (OR gate / buffer) and reach **both** cameras and IMUs identically.
  - If an IMU pin supports dual-purpose `FSYNC` / `CLKIN` (e.g., 32.768 kHz), isolate it with `0 Ω` selection resistors (`R_pop` / `R_dnp`) so future `CLKIN` use cannot accidentally trigger cameras.
- **ESD Capacitance & Flow-Through Routing:** Confirm ESD array line capacitance (`C_IO`) is safe for the interface bit rate (e.g., `≤ 0.5 pF` for ≥ 1 Gbps MIPI/USB3).

---

## 2. Physical Hardware Bench Verification (Gate 9)
Ask the user to verify these physical details with calipers and a multimeter on the actual carrier/cables before ordering:
1. **Standoff Height & Hole Spacing:** Measure mounting standoff height (e.g., `5.0 mm` vs `8.0 mm` B2B mated height) and hole-to-hole distances (`±1 mm`) against `MECHANICAL.md`.
2. **Mating B2B Connector Pin-1 Orientation:** Visually check polarization chamfers/keys on the carrier socket AND continuity-beep a known power rail (e.g., `+3.3 V` or `GND`) to confirm which corner is Pin 1 vs. Pin N. Compare directly against the bottom-side 3D preview (`B.Cu` view)!
3. **FPC / Ribbon Cable Continuity & Polarity:**
   - Check whether contacts are **same-side (Type A)** or **opposite-side (Type D)** and whether traces are **straight-through (`1→1`)** or **crossed (`1→N`)**.
   - Plug one end into the mating peripheral (camera/display) and beep `GND` and `VCC` on the free end to confirm end-to-end pin-1 alignment with the chosen top-contact vs. bottom-contact ZIF socket!
4. **Auxiliary Cables & Mechanical Keepouts:** Verify voltage labels on fans/peripherals (`5 V` vs `12 V`), connector housing pitch/keying, and Z-height clearances over heatsinks, SD slots, and adjacent USB/Ethernet ports.

---

## 3. Documentation & Repo Consistency Sweep (Gate 9)
Run a grep across all markdown and fab docs (`README.md`, `BOM.md`, `DESIGN.md`, `MECHANICAL.md`, `NOTES.md`, `fab/README.md`, `docs/COST_DOWN_ANALYSIS.md`) checking for:
- **Stale MPNs / LCSC codes** from replaced parts (e.g., old out-of-stock IMU or superseded connector).
- **Stale component/placement/via counts** after ECOs or re-routing.
- **Stale connector orientations or board outlines** (e.g., Rev A vs. Rev B deltas clearly separated).
- **Unchecked pre-layout checklists** for items already completed and bench-verified.
- **`.gitignore` tracking:** Ensure `fab/*.csv` and `docs/*.csv` are not accidentally ignored (`!fab/*.csv`, `!docs/*.csv`).
- **Flag every discrepancy found and resolved** in the final audit summary!
