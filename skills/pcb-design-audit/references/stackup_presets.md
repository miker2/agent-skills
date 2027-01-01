# Standard Fab Stackups & Controlled-Impedance Presets

Use these verified physical parameters when embedding stackup metadata into `.kicad_pcb` and running Gate 5 (`run_fieldforge_si.py`).

## 1. JLCPCB 4-Layer Presets (`1.6 mm` Nominal, `1 oz` Outer / `0.5 oz` Inner)

### `JLC04161H-3313` *(Recommended — FREE Standard Stackup for 90–100 Ω MIPI / USB / PCIe)*
- **Top Solder Mask:** `0.015 mm` (`15 µm`), `εr = 3.80`, `tan δ = 0.025`
- **L1 (`F.Cu`):** `0.035 mm` (`1 oz`)
- **Prepreg (`3313`):** **`0.0994 mm`**, `εr = 4.05`, `tan δ = 0.020`
- **L2 (`In1.Cu` — Solid GND Plane):** `0.0175 mm` (`0.5 oz`)
- **Core (`FR-4`):** **`1.265 mm`**, `εr = 4.40`, `tan δ = 0.020`
- **L3 (`In2.Cu` — Inner Signals + GND Pour):** `0.0175 mm` (`0.5 oz`)
- **Prepreg (`3313`):** **`0.0994 mm`**, `εr = 4.05`, `tan δ = 0.020`
- **L4 (`B.Cu` — Bottom Signals + Flooded GND Pour):** `0.035 mm` (`1 oz`)
- **Typical 100 Ω Differential Geometry:**
  - Outer microstrip (`F.Cu`/`B.Cu`): `0.15 mm` width / `0.15 mm` gap → `~105–108 Ω` (`Sdd11 < -23 dB` @ 600 MHz).
  - Inner asymmetric stripline (`In2.Cu`, **REQUIRES flooded `B.Cu` GND pour!**): `0.15 mm` width / `0.15 mm` gap → `~93 Ω` (`Sdd11 < -23 dB`, `FEXT < -50 dB` @ 600 MHz).
  - **CRITICAL TRAP:** Without a `B.Cu` GND pour under `In2.Cu`, `In2.Cu` sees the `1.265 mm` core to `In1.Cu` as its only return plane, shooting `Zdiff` up to `~135–155 Ω` and degrading crosstalk by `> 20 dB`!

### `JLC04161H-7628` *(Default if unspecified — avoid for fine-pitch 100 Ω differential pairs!)*
- **Prepreg (`7628`):** **`0.2104 mm`**, `εr = 4.60`, `tan δ = 0.020`
- **Core (`FR-4`):** `1.065 mm`, `εr = 4.40`, `tan δ = 0.020`
- Requires much wider traces (`~0.28–0.32 mm`) for `50 Ω` / `100 Ω`, which rarely fit cleanly into `0.5 mm` pitch B2B/FPC fanouts.

## 2. Standard 4-Layer JLCPCB DFM Floors (Zero Surcharge)
| Rule | Zero-Surcharge Capability | Recommended Design Target |
|---|---|---|
| Min trace width / spacing | `0.09 mm / 0.09 mm` (`3.5 mil`) | `≥ 0.10 mm / 0.105 mm` |
| Min via drill / diameter | `0.20 mm / 0.35 mm` (`0.30 mm` drill free on 2-layer; `0.20 mm` free on 4-layer!) | `0.20 mm` drill / `0.36–0.38 mm` pad |
| Min via-copper to SMD-pad dam | `≥ 0.10 mm` | **`≥ 0.12 mm`** (target `+0.14 mm` in DSN keepouts; `0` VIPPO!) |
| Min copper-to-edge clearance | `0.30 mm` | `≥ 0.40 mm` (`≥ 0.55 mm` for vias) |
| Surface finish for `≤ 0.5 mm` pitch | HASL (avoid!) vs **ENIG** | **ENIG** (flat pads for LGA/QFN/`0.5 mm` B2B & FPC) |

## 3. Effective Propagation Delay Reference (`JLC04161H-3313`)
- Outer microstrip (`F.Cu` / `B.Cu`, `εr_eff ≈ 3.05`): **`~5.85 ps/mm`**
- Inner stripline (`In2.Cu` / `In1.Cu`, `εr_eff ≈ 4.05`): **`~6.71 ps/mm`**
- Through-hole via transition (`1.6 mm` board): **`~1.5–2.0 ps/via`**
