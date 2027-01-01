---
name: pcb-design-audit
description: >-
  Comprehensive post-layout PCB design verification, DFM, SI/EMI simulation,
  sourcing/cost-down, PCBA export, live manufacturer 3D placement inspection,
  physical bench sign-off, and documentation consistency audit for KiCad
  projects. Use after schematic/PCB layout or before ordering PCBs/PCBA when
  the user asks to audit, verify, simulate, run FieldForge/Antmicro/KiCost,
  check DFM/vias/silkscreen, prepare JLCPCB/PCBWay/NextPCB/DigiKey packages,
  or sign off a board for fabrication.
---

# Post-Layout PCB Design Audit & Sign-Off

End-to-end 9-gate verification workflow for KiCad PCB projects prior to fabrication and assembly. Every gate is designed to catch real, board-bricking defects (via-in-pad solder wicking, split return planes, wrong stackup impedance, 180°-rotated bottom B2B connectors, stray silkscreen, unstocked ICs, and stale docs) **before** money is spent.

## Gate 0 — Preflight Tool Check & Install Prompt (Always Run First!)

1. Locate the project's root `.kicad_sch`, `.kicad_pcb`, and `.kicad_pro`.
2. Run [check_prerequisites.py](./scripts/check_prerequisites.py) to probe all required (`kicad-cli`, Python `pcbnew`) and optional (`FieldForge`, `Antmicro si-wrapper/gerber2ems`, `KiCost`, `NextPCB HQDFM`, `Pillow`) tools on the host OS.
3. **Interactive Install Policy (NEVER install silently):**
   - If **any required tool** is missing (`exit 1`), stop and ask the user for approval before installing it (providing the exact install command printed by `check_prerequisites.py`).
   - If **any optional tool** is missing (`exit 2`), present a concise table of missing tools, their install commands, and their fallback options (for example, on Linux/macOS where **NextPCB HQDFM** desktop is Windows-only, offer the cross-platform **NextPCB KiCad Plugin** or **HQDFM Online** via browser automation), and ask the user which ones they want installed vs. skipped/fallback before proceeding!

---

## The 9 Verification Gates

Run gates in order. Do not advance to fabrication export until Gates 1–5 are green, and do not sign off an order until Gates 7–9 pass.

### Gate 1 — Schematic ERC & PCB DRC Zero-Tolerance
- Run [audit_pcb_dfm.py](./scripts/audit_pcb_dfm.py) with `--sch <root.kicad_sch> --pcb <board.kicad_pcb>`.
- **Pass criteria:** `0` ERC errors, `0` ERC warnings, `0` DRC errors, `0` DRC warnings, `0` unconnected items, `0` dangling tracks or vias (`--severity-all`).

### Gate 2 — Reference Plane, Strict Via-DFM, Silkscreen & Value Consistency
Handled automatically by [audit_pcb_dfm.py](./scripts/audit_pcb_dfm.py):
- **Unbroken Reference Plane:** `--gnd-plane In1.Cu` must contain **`0` signal tracks**.
- **Strict Via-to-SMD-Pad Dam:** Every via must have **`0` true VIPPO** (drill inside SMD pad), **`0` annular-ring overlaps (`< 0 mm`)**, and **`0` thin solder-mask dams (`< 0.12 mm` copper-to-copper)** unless the user explicitly pays for VIPPO (resin-plugged & capped).
- **Sensitive Component Keepouts:** Pass `--no-via-refs U10,L1,...` for MEMS IMUs, QFNs/LGAs, power inductors, and RF shields — verify `0` vias under their body bounding boxes and permanent KiCad native `No Vias` Rule Areas.
- **Silkscreen Layer Audit (`F.SilkS` & `B.SilkS`):** Inspect every `gr_text` and visible footprint reference printed by the script. Verify **zero stray top-side labels** (`IMU`, `CAM`, `SYNC`, etc.) landed on `B.SilkS` (especially on single-sided-bottom designs).
- **PCB ↔ Schematic Value Consistency:** Verify every `.kicad_pcb` footprint `Value` matches the schematic BOM (catches stale PCB strings after late part swaps).

### Gate 3 — Electrical Pinout, Level-Shifting & Sync Review
Manually verify critical schematic nets against datasheets (see [bench_and_schematic_signoff.md](./references/bench_and_schematic_signoff.md)):
- Worst-case power rail budget & load-switch / LDO voltage-drop margin at the load connector.
- Every level shifter's supply rail, direction pin, 5 V / 3.3 V input tolerance, and tri-state (`~OE`) gating so shared buses (e.g., SPI `MISO`) never contend.
- Pull-down / pull-up resistors on active-high/low interrupts, chip-selects, enables, and reset lines.
- Hardware trigger / `FSYNC` / `CLKIN` isolation (confirm external triggers reach all sensors identically without back-driving or clobbering clock inputs).
- ESD diode capacitance vs. interface Nyquist frequency (e.g., `< 0.5 pF` for multi-Gbps MIPI/USB/PCIe).

### Gate 4 — High-Speed Geometry, Delay Skew & Parallel Crosstalk Extraction
Run [audit_si_geometry.py](./scripts/audit_si_geometry.py):
- Auto-detects `_P`/`_N` differential pairs (or `--diff-prefix` / `--bus-regex`), computes exact layer-weighted propagation delay (`ps`), via counts, intra-pair skew (`mm`, `ps`, `% UI` at `--data-rate-gbps`), and inter-pair lane spread.
- Scans every same-layer net pair for parallel crosstalk runs (`edge_gap <= 0.5 mm`, `run >= 2.0 mm`) and writes `sim/routed_si_geometry.json`.

### Gate 5 — Full-Wave EM / SI & EMI Simulation (FieldForge & Antmicro)
Run [run_fieldforge_si.py](./scripts/run_fieldforge_si.py) using the exact fab stackup (see [stackup_presets.md](./references/stackup_presets.md)):
- Computes full-wave planar Method-of-Moments `Zdiff`/`Z0`, `Sdd11`, `Sdd21`, `Scd21`, and worst-case `NEXT`/`FEXT` crosstalk from Gate 4's extracted geometry.
- Exports IEEE Touchstone `.s4p`/`.s2p` models, `sim/fieldforge_em_results.json`, and `sim/fieldforge_sparam_plot.png`.
- **Mandatory check:** Verify inner-layer differential pairs have an outer-layer GND pour (e.g., flooded `B.Cu` GND under `In2.Cu`) so impedance does not jump from `~95 Ω` to `130+ Ω` and crosstalk stays `< -30 dB` at Nyquist.
- If Antmicro `si-wrapper` / `gerber2ems` is installed, run cross-validation slices on critical transitions and verify embedded stackup dielectric thicknesses/εr in `.kicad_pcb` match the fab preset.

### Gate 6 — Sourcing, KiCost Live BOM & Cost-Down Analysis
1. Confirm every populated schematic symbol embeds `manf`, `manf#`, and vendor/LCSC part numbers (`--require-lcsc`).
2. Run `kicost` (if installed) to generate live Digi-Key / Mouser / LCSC pricing (`docs/<proj>-kicost.xlsx`) and flag any `NonStk` or allocation-constrained parts immediately.
3. Produce a Pareto cost-down summary (`docs/COST_DOWN_ANALYSIS.md`):
   - Top 4–5 BOM cost drivers and drop-in pin-compatible alternatives.
   - JLCPCB Basic vs. Extended feeder consolidation (eliminating `$3/line` feeder fees).
   - Zero-PCB-change DNP build variants (e.g., 2-channel vs. 4-channel, top-only vs. two-sided).

### Gate 7 — Turnkey PCBA Package Export & Parity Assertions
Run [export_pcba_package.py](./scripts/export_pcba_package.py) with a project JSON config (variants + per-ref CCW CPL rotation offsets):
- Exports Gerbers (`F.Cu`..`B.Cu`, Paste, Silk, Mask, `Edge.Cuts`) + Excellon PTH/NPTH drills + `<proj>-gerbers.zip`.
- Exports master BOM CSV + schematics PDF into `docs/`.
- Exports paired BOM/CPL CSVs per assembly variant with **hard assertions**:
  - **100% expanded comma-separated designators** (NEVER hyphenated ranges like `C1-C5` → eliminates JLCPCB Code 605 warnings).
  - **100% 1-to-1 BOM ↔ CPL designator parity** (zero missing/extra placements).
  - **Zero empty LCSC / MPN fields**.

### Gate 8 — Manufacturer DFM & Live 3D Placement Verification
Follow [pcba_manufacturer_audit.md](./references/pcba_manufacturer_audit.md) using **NextPCB HQDFM** (independent second-opinion DFM/DFA) and/or live browser upload to the target fab (JLCPCB, PCBWay, NextPCB, DigiKey):
- **NextPCB HQDFM (Independent DFM/DFA — 1,200+ checks):**
  - On **Windows**: run the free downloadable **HQDFM desktop client** directly on the Gerber zip, ODB++, or `.kicad_pcb` + BOM/CPL (GUI-only, no headless CLI).
  - On **Linux / macOS**: use the cross-platform **NextPCB KiCad Plugin** (*Tools → Plugin and Content Manager*) or **HQDFM Online** via browser automation (e.g., Chrome DevTools MCP — accepts Gerbers or `.kicad_pcb` directly without Windows).
  - Catches acid traps, copper/mask slivers, tombstoning pad asymmetries, silkscreen-on-pad, and BOM-to-footprint mismatches independently of KiCad DRC.
- **Target Fab Portal (JLCPCB / PCBWay / DigiKey):**
  - Upload the exact generated Gerber zip, BOM, and CPL; confirm exact stackup, surface finish (ENIG for `≤ 0.5 mm` pitch / LGA / QFN), and `100%` part match with `0` warnings/shortfalls.
  - Capture **high-resolution Top 3D and Bottom 3D screenshots**, generate **zoomed crops**, and visually inspect EVERY polarized IC, diode, LED, and fine-pitch connector (especially **bottom-side B2B connectors** — check 45° chamfers and NPTH alignment pegs, not just pad outlines!).
  - Verify `F.SilkS` and `B.SilkS` visually in the 3D render.
  - **Hard Safety Rule:** Park on Quote & Order — **NEVER click Save to Cart, Checkout, Order, or Pay.**

### Gate 9 — Physical Bench Pre-Order Sign-Off & Documentation Consistency
Follow [bench_and_schematic_signoff.md](./references/bench_and_schematic_signoff.md):
- Walk the user through quick caliper & multimeter bench checks on any mating carrier, standoffs, cables, or connectors before ordering (catches reversed FPC cables, wrong standoff heights, and mirrored B2B Pin-1 polarity).
- Run a repo-wide grep across all docs (`README.md`, `BOM.md`, `DESIGN.md`, `MECHANICAL.md`, `NOTES.md`, `fab/README.md`, `docs/COST_DOWN_ANALYSIS.md`) to eliminate stale MPNs, outdated part counts, old connector types, and stale unchecked checklists.
- Re-render the 4-layer PCB preview PNG, commit & tag release, and sync deliverables (e.g., GitHub / Drive).

---

## Final Audit Deliverable Format

Present a concise sign-off scorecard covering all 9 gates:
1. ERC / DRC / `In1.Cu` / Via-DFM / Silkscreen numbers
2. SI/EMI simulation summary (`Zdiff`, `Sdd11`, `Sdd21`, worst `NEXT`/`FEXT`, max intra-pair skew in `ps` & `% UI`)
3. Sourcing / Cost-Down & PCBA variant parity summary
4. Live manufacturer 3D verification results & live quote (with optional cost toggles clearly separated)
5. Bench verification checklist & every documentation discrepancy found and resolved
