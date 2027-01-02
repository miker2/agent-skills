# Lessons learned: issues that passed an earlier audit

Each row is a real defect on a board that had already been signed off with 0 ERC, 0 DRC and a green SI report.
Use the last column as the check to run next time. Add a row whenever a review or bring-up finds something the gates missed.

## Why the original gates missed them

1. **A simulation of an assumed geometry was accepted as evidence about the routed geometry.** FieldForge was given
   `--diff-w 0.15 --diff-gap 0.15`, so it reported a good pair. On the board, P and N ran more than 1.5 mm apart on 15 of 20 pairs.
   Extract geometry from the layout, prove the pair exists (Gate 4A), and only then simulate it.
2. **"0 signal tracks on the GND plane" was read as "every trace has a reference".** It says nothing about traces on the
   other layers. Check the adjacent plane under each trace.
3. **DRC only knows the rules it is given.** With no uncoupled-length or skew rule, unrelated P and N lines are legal.
4. **Reports outlived the board.** The SI report and its headline numbers described an earlier revision.
5. **Nominal values hid the margin.** Supply voltage was checked at nominal reference, not at minimum reference plus copper drop.

## Issue table

| Issue | How it was found | Fix | Check next time |
|---|---|---|---|
| Diff pairs autorouted as single nets: about 15 % coupled, unequal via counts (5/3, 2/6) | Sampled each P trace every 0.1 mm and measured distance to N on the same layer | Ripped up; routed all pairs first as coupled pairs, locked them, then autorouted slow nets | `audit_diff_pairs.py`: coupled ≥ 80 %, equal via counts |
| Pairs over missing reference copper (up to 54 % of length on one layer) | Tested sample points against the filled GND zone on the adjacent layer | Pairs only on outer layers; full-height In2 GND corridor under every B.Cu pair, kept by a rule area | `--reference LAYER=REF`, ≤ 0.5 mm per line |
| P/N skew up to 14 mm; data to clock up to 90 ps | Summed routed lengths per net instead of trusting the report | Length matched to under 0.1 ps P/N, 15 ps to clock | `--max-pn-ps`, `--clock-group`, limits from the SoC design guide |
| Layer changes with no GND via nearby (28 of 136) | Nearest GND via distance per signal via | One GND via beside each via where it fits | `--max-gnd-via` |
| P/N order reversed between connector and ESD part, forcing twists | Listed pad order along each connector and ESD row before routing | Rotated and aligned ESD parts pin-for-pin; remaining swaps done inside one via cell | Compare pad order **at placement**, before routing |
| Camera rail 3.09 V at worst case against a 3.135 V limit | DC mesh solve plus regulator Vref minimum and switch Rds(on) | Load switches moved beside their connectors; tracks replaced by pours | `audit_power_drop.py` for every supply; budget from **minimum** Vref |
| Buck switch node on three layers, input capacitor 8 mm away | Layer list per net and capacitor to VIN pin distance | Re-placed as VIN cap, IC, inductor, output cap in a line; SW on one layer | Gate 3 buck checklist |
| BOM codes pointing at a different or discontinued part | Looked up every supplier code and compared its description | Codes corrected in BOM.md | Gate 6: resolve every code, do not only check that one is present |
| Connector MPN differed between schematic and footprint field | `kicad-cli pcb drc --schematic-parity` | Footprint field updated | Run parity; explain every entry |
| A 0 Ω option resistor let two outputs fight | Read both datasheets' pin defaults for each option resistor | 1k fitted instead | For every 0 Ω/DNP option list each driver and its power-up state |
| Board support code toggled lines wired to another function | Traced each GPIO from code to module pin to net | Still open: recorded in the project's issue log | Trace firmware pin numbers to nets before ordering |
| Regulator ground pin on one 0.2 mm spoke after the spoke rule was relaxed | Width of copper crossing a line just outside each pad | Solid pad connection and three more vias | `audit_pad_links.py` |
| A cleanup step deleted a good 0.25 mm ground link: it assumed the wrong via diameter | DRC "unconnected" between two zones; then grouped all GND copper to find the isolated pad | True via size per source; test added | When DRC names only two zones, look for the small island, not the zones |
| Connector labels hidden under fitted connectors | 3D render with parts fitted | Labels moved beside the parts | Look for every label in the render, not in the layer plot |
| A second reviewer reported 64 thin via dams | Measured each with the true pad outline and with its bounding box; the report matched the boxes | One real case moved, 63 dismissed | Reproduce a reported number before acting on it |
| 20 ESD parts turned 90° and 6 LEDs reversed in a placement file recorded as "live verified" | Zoomed 3D view, then the fab's footprint pads compared with the board's | Rotation offsets corrected, re-uploaded, rechecked | `audit_cpl_rotation.py` on every variant |

## Solver cross-check

Two tools disagreed on 0.15/0.15 mm over 0.0994 mm εr 4.05: FieldForge gave 108 Ω, a 2D finite-difference solve gave 89 Ω.
The 2D solver also gave 49.5 Ω for a 0.155 mm single line, the usual figure for that stackup.
**Calibrate any solver on a known 50 Ω line for the stackup first**, and treat a disagreement above 5 % as unresolved:
ask the fab for its controlled-impedance width.

## Routing order that worked

1. Get the SoC design guide table (impedance, reference, spacing, skew, via limits) and write the limits down as script arguments.
2. Place ESD parts in connector pin order. Keep one outer layer free of parts for the pairs if possible.
3. Sketch the pairs for planarity. Solve crossings by choosing where each pair changes layer. Aim for one change per pair.
4. Route the pairs, match lengths, add GND vias beside transitions, lock them, run Gate 4A.
5. Pour supplies and give each GND pad its via. Reserve the reference copper with a rule area.
6. Autoroute only the slow nets. Run Gate 4A again: later steps can cut reference copper.
   - Do not count a pour as a connection. A later track can cut it. Give each supply a continuous track inside its pour,
     and give every GND pad its own path to a via.
   - If an autorouter stalls, map where the contention is before changing the placement. Here it was router speed, not a full board.
7. Commit the fab settings (CPL rotations, variants) with the project, and check that they reproduce the previous files before using them.
