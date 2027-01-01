#!/usr/bin/env python3
"""Gate 5: Generic FieldForge Full-Wave Planar Method-of-Moments (MoM) SI & Crosstalk Runner.

Solves exact frequency-dependent Zdiff/Z0, Sdd11 (return loss), Sdd21 (insertion loss),
Scd21 (mode conversion), NEXT, and FEXT on standard 4-layer controlled-impedance stackups
(JLC04161H-3313, JLC04161H-7628) or a custom JSON stackup, and optionally reads Gate 4's
`routed_si_geometry.json` to simulate the actual top worst-case crosstalk couples!

Run with the Python environment where FieldForge (`mom`) is installed (e.g., `~/miniconda3/bin/python`).

Example:
  ~/miniconda3/bin/python run_fieldforge_si.py \
    --stackup JLC04161H-3313 \
    --diff-w 0.15 --diff-gap 0.15 --diff-len 40.0 \
    --se-w 0.105 \
    --geometry-json sim/routed_si_geometry.json \
    --out-dir sim
"""

import argparse
import json
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from mom.mixedmode import mm_blocks, mm_from_se
from mom.ports import gamma_from_l2l, nport_y, s_from_y, two_port_y
from mom.rooftop import RooftopZ
from mom.shielded import Stack
from mom.touchstone import write_touchstone

PRESETS = {
    "JLC04161H-3313": {
        "prepreg_er": 4.05, "prepreg_tan": 0.020, "prepreg_mm": 0.0994,
        "core_er": 4.40,    "core_tan": 0.020,    "core_mm": 1.265,
        "mask_er": 3.80,    "mask_tan": 0.025,    "mask_mm": 0.015,
    },
    "JLC04161H-7628": {
        "prepreg_er": 4.60, "prepreg_tan": 0.020, "prepreg_mm": 0.2104,
        "core_er": 4.40,    "core_tan": 0.020,    "core_mm": 1.065,
        "mask_er": 3.80,    "mask_tan": 0.025,    "mask_mm": 0.015,
    },
}


def db(x):
    return float(20.0 * np.log10(max(abs(x), 1e-12)))


def build_stacks(cfg):
    er_p = cfg["prepreg_er"] * (1.0 - 1j * cfg["prepreg_tan"])
    er_c = cfg["core_er"] * (1.0 - 1j * cfg["core_tan"])
    er_m = cfg["mask_er"] * (1.0 - 1j * cfg["mask_tan"])
    h_p = cfg["prepreg_mm"] * 1e-3
    h_c = cfg["core_mm"] * 1e-3
    h_m = cfg["mask_mm"] * 1e-3
    return {
        "outer_microstrip": Stack(((er_p, h_p), (er_m, h_m), (1.0, 3.0e-3)), iface=1),
        "inner_stripline_shielded": Stack(((er_p, h_p), (er_c, h_c)), iface=1),
        "inner_stripline_unshielded": Stack(((er_c, h_c), (er_p, h_p), (er_m, h_m), (1.0, 3.0e-3)), iface=1),
    }


def solve_diff(name, w_mm, gap_mm, L_mm, stack, out_dir, snp_name, freqs_mhz):
    t0 = time.time()
    dy_mm = 0.05
    nw = max(3, int(round(w_mm / dy_mm)))
    ng = max(2, int(round(gap_mm / dy_mm)))
    actual_w, actual_gap = nw * dy_mm, ng * dy_mm
    pad = 16
    ny = 2 * pad + 2 * nw + ng
    dx_mm = 0.50
    nx = max(20, min(80, int(round(L_mm / dx_mm))))
    actual_L = nx * dx_mm
    ja0, ja1 = pad, pad + nw
    jb0, jb1 = pad + nw + ng, pad + 2 * nw + ng
    mask = np.zeros((nx, ny), bool)
    mask[:, ja0:ja1] = True
    mask[:, jb0:jb1] = True

    rz = RooftopZ(actual_L * 1e-3, ny * dy_mm * 1e-3, nx, ny, mask, stack, km=8)
    ports = [("x0", 0, (ja0, ja1)), ("xa", 0, (ja0, ja1)),
             ("x0", 0, (jb0, jb1)), ("xa", 0, (jb0, jb1))]
    freqs = np.array(freqs_mhz) * 1e6
    s_list, rows = [], []
    for f in freqs:
        y = nport_y(rz, f, ports)
        s = s_from_y(y, z0=50.0)
        s_list.append(s)
        smm, _ = mm_from_se(s, [(0, 2), (1, 3)])
        blks = mm_blocks(smm)
        dd = blks["dd"]
        y_odd = np.array([[y[0, 0] - y[0, 2], y[0, 1] - y[0, 3]],
                          [y[1, 0] - y[1, 2], y[1, 1] - y[1, 3]]])
        z_odd = complex(np.sqrt(1.0 / (y_odd[0, 0]**2 - y_odd[0, 1]**2)))
        rows.append({
            "freq_mhz": round(f / 1e6, 1),
            "zdiff_ohm": round(float(2.0 * z_odd.real), 2),
            "sdd11_db": round(db(dd[0, 0]), 2),
            "sdd21_db": round(db(dd[1, 0]), 3),
            "scd21_db": round(db(blks["cd"][1, 0]), 2),
            "next_s31_db": round(db(s[2, 0]), 2),
            "fext_s41_db": round(db(s[3, 0]), 2),
        })
    if snp_name:
        write_touchstone(out_dir / snp_name, freqs, np.array(s_list),
                         comments=[name, f"w={actual_w:.3f}mm, gap={actual_gap:.3f}mm, L={actual_L:.1f}mm"])
    mid = rows[len(rows) // 2]
    print(f"[{name}] ({time.time()-t0:.1f}s) @{mid['freq_mhz']}MHz: Zdiff={mid['zdiff_ohm']} Ohm, "
          f"Sdd11={mid['sdd11_db']} dB, Sdd21={mid['sdd21_db']} dB, NEXT={mid['next_s31_db']} dB, FEXT={mid['fext_s41_db']} dB")
    return {"name": name, "actual_w_mm": round(actual_w, 3), "actual_gap_mm": round(actual_gap, 3),
            "actual_L_mm": round(actual_L, 1), "rows": rows}


def solve_se(name, w_mm, stack, out_dir, snp_name, freqs_mhz):
    dy_mm = 0.035
    nw = max(3, int(round(w_mm / dy_mm)))
    actual_w = nw * dy_mm
    pad = 18
    ny = 2 * pad + nw
    dx_mm = 0.50
    nx1, nx2 = 24, 48
    m1 = np.zeros((nx1, ny), bool); m1[:, pad:pad + nw] = True
    m2 = np.zeros((nx2, ny), bool); m2[:, pad:pad + nw] = True
    rz1 = RooftopZ(nx1 * dx_mm * 1e-3, ny * dy_mm * 1e-3, nx1, ny, m1, stack, km=8)
    rz2 = RooftopZ(nx2 * dx_mm * 1e-3, ny * dy_mm * 1e-3, nx2, ny, m2, stack, km=8)
    freqs = np.array(freqs_mhz) * 1e6
    s_list, rows = [], []
    for f in freqs:
        y1, y2 = two_port_y(rz1, f), two_port_y(rz2, f)
        s1, s2 = s_from_y(y1, z0=50.0), s_from_y(y2, z0=50.0)
        s_list.append(s2)
        gam = gamma_from_l2l(s1, s2, (nx2 - nx1) * dx_mm * 1e-3)
        k0 = 2 * np.pi * f / 2.99792458e8
        eeff = float((gam.imag / k0) ** 2)
        atten = float(gam.real * 8.6858896 * 0.01)
        z0 = complex(np.sqrt(1.0 / (y2[0, 0]**2 - y2[0, 1]**2)))
        rows.append({
            "freq_mhz": round(f / 1e6, 1),
            "z0_ohm": round(float(z0.real), 2),
            "eeff": round(eeff, 3),
            "atten_db_cm": round(atten, 4),
            "s11_db": round(db(s2[0, 0]), 2),
            "s21_db": round(db(s2[1, 0]), 3),
        })
    if snp_name:
        write_touchstone(out_dir / snp_name, freqs, np.array(s_list), comments=[name])
    print(f"[{name}] @{rows[0]['freq_mhz']}MHz: Z0={rows[0]['z0_ohm']} Ohm, S11={rows[0]['s11_db']} dB, eeff={rows[0]['eeff']}")
    return {"name": name, "actual_w_mm": round(actual_w, 3), "rows": rows}


def main():
    ap = argparse.ArgumentParser(description="Generic FieldForge Full-Wave MoM SI & Crosstalk Verification")
    ap.add_argument("--stackup", default="JLC04161H-3313", help="Preset name (JLC04161H-3313, JLC04161H-7628) or path to stackup JSON")
    ap.add_argument("--diff-w", type=float, default=0.15, help="Differential trace width in mm (default: 0.15)")
    ap.add_argument("--diff-gap", type=float, default=0.15, help="Differential intra-pair gap in mm (default: 0.15)")
    ap.add_argument("--diff-len", type=float, default=40.0, help="Nominal diff-pair length in mm (default: 40.0)")
    ap.add_argument("--se-w", type=float, default=0.105, help="Single-ended signal width in mm (default: 0.105)")
    ap.add_argument("--freqs-mhz", default="100,300,600,900,1200,1800,2400", help="Comma-separated frequencies in MHz")
    ap.add_argument("--geometry-json", help="Optional routed_si_geometry.json from audit_si_geometry.py")
    ap.add_argument("--top-xtalk", type=int, default=2, help="Number of worst crosstalk couples from geometry JSON to solve (default: 2)")
    ap.add_argument("--out-dir", default="sim", help="Output directory for JSON, .s4p/.s2p, and PNG plot")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = PRESETS[args.stackup] if args.stackup in PRESETS else json.loads(Path(args.stackup).read_text())
    stacks = build_stacks(cfg)
    freqs_mhz = [float(x) for x in args.freqs_mhz.split(",")]

    res = {"stackup": args.stackup, "stackup_params": cfg, "cases": {}}
    res["cases"]["outer_microstrip"] = solve_diff(
        f"Outer Microstrip ({args.stackup})", args.diff_w, args.diff_gap, args.diff_len,
        stacks["outer_microstrip"], out_dir, "diff_outer_microstrip.s4p", freqs_mhz)
    res["cases"]["inner_stripline_shielded"] = solve_diff(
        f"Inner Stripline w/ Outer GND Pour ({args.stackup})", args.diff_w, args.diff_gap, args.diff_len,
        stacks["inner_stripline_shielded"], out_dir, "diff_inner_stripline.s4p", freqs_mhz)
    res["cases"]["inner_stripline_unshielded"] = solve_diff(
        f"Inner Stripline WITHOUT Outer GND Pour ({args.stackup})", args.diff_w, args.diff_gap, args.diff_len,
        stacks["inner_stripline_unshielded"], out_dir, None, freqs_mhz)
    res["cases"]["se_microstrip"] = solve_se(
        f"Single-Ended Microstrip ({args.se_w}mm, {args.stackup})", args.se_w,
        stacks["outer_microstrip"], out_dir, "se_microstrip.s2p", (25, 50, 100, 300, 600, 1200))

    if args.geometry_json and Path(args.geometry_json).exists():
        geo = json.loads(Path(args.geometry_json).read_text())
        for idx, c in enumerate(geo.get("top_crosstalk_couples", [])[:args.top_xtalk], 1):
            is_inner = any(l.startswith("In") for l in c["layers"])
            st = stacks["inner_stripline_shielded"] if is_inner else stacks["outer_microstrip"]
            label = f"Crosstalk #{idx}: {c['net_a']} <-> {c['net_b']} ({'/'.join(c['layers'])}, L={c['parallel_run_mm']}mm, gap={c['min_gap_mm']}mm)"
            res["cases"][f"xtalk_{idx}"] = solve_diff(
                label, max(c["avg_w_mm"], 0.10), max(c["min_gap_mm"], 0.10), min(c["parallel_run_mm"], 40.0),
                st, out_dir, f"xtalk_{idx}.s4p", freqs_mhz)

    out_json = out_dir / "fieldforge_em_results.json"
    out_json.write_text(json.dumps(res, indent=2))

    # Plot 2x2 verification summary
    fig, axes = plt.subplots(2, 2, figsize=(12.5, 8.0), dpi=160)
    fig.suptitle(f"FieldForge Full-Wave Planar MoM SI Verification ({args.stackup})", fontsize=12, fontweight="bold")
    c_out = res["cases"]["outer_microstrip"]["rows"]
    c_in = res["cases"]["inner_stripline_shielded"]["rows"]
    c_un = res["cases"]["inner_stripline_unshielded"]["rows"]
    f_x = [r["freq_mhz"] for r in c_out]

    axes[0, 0].plot(f_x, [r["zdiff_ohm"] for r in c_out], "o-", label="Outer Microstrip")
    axes[0, 0].plot(f_x, [r["zdiff_ohm"] for r in c_in], "s-", label="Inner Stripline (w/ GND pour)")
    axes[0, 0].plot(f_x, [r["zdiff_ohm"] for r in c_un], "x--", label="Inner Stripline (NO GND pour)")
    axes[0, 0].axhspan(90, 110, color="green", alpha=0.12, label="100Ω ±10%")
    axes[0, 0].set_title("Differential Impedance Zdiff (Ω)"); axes[0, 0].set_xlabel("MHz"); axes[0, 0].grid(True, alpha=0.3); axes[0, 0].legend(fontsize=8)

    axes[0, 1].plot(f_x, [r["sdd11_db"] for r in c_out], "o-", label="Outer Microstrip")
    axes[0, 1].plot(f_x, [r["sdd11_db"] for r in c_in], "s-", label="Inner Stripline (w/ GND pour)")
    axes[0, 1].plot(f_x, [r["sdd11_db"] for r in c_un], "x--", label="Inner Stripline (NO GND pour)")
    axes[0, 1].axhline(-15, color="red", linestyle=":", label="-15 dB spec")
    axes[0, 1].set_title("Differential Return Loss Sdd11 (dB)"); axes[0, 1].set_xlabel("MHz"); axes[0, 1].grid(True, alpha=0.3); axes[0, 1].legend(fontsize=8)

    axes[1, 0].plot(f_x, [r["sdd21_db"] for r in c_out], "o-", label="Outer Microstrip")
    axes[1, 0].plot(f_x, [r["sdd21_db"] for r in c_in], "s-", label="Inner Stripline (w/ GND pour)")
    axes[1, 0].set_title("Differential Insertion Loss Sdd21 (dB)"); axes[1, 0].set_xlabel("MHz"); axes[1, 0].grid(True, alpha=0.3); axes[1, 0].legend(fontsize=8)

    for k, v in res["cases"].items():
        if k.startswith("xtalk_"):
            axes[1, 1].plot(f_x, [r["next_s31_db"] for r in v["rows"]], "o-", label=f"{k} NEXT")
            axes[1, 1].plot(f_x, [r["fext_s41_db"] for r in v["rows"]], "s--", label=f"{k} FEXT")
    axes[1, 1].axhline(-25, color="red", linestyle=":", label="-25 dB limit")
    axes[1, 1].set_title("Worst-Case Parallel Crosstalk (dB)"); axes[1, 1].set_xlabel("MHz"); axes[1, 1].grid(True, alpha=0.3); axes[1, 1].legend(fontsize=7)

    plt.tight_layout()
    out_png = out_dir / "fieldforge_sparam_plot.png"
    fig.savefig(out_png)
    print(f"Wrote {out_json} and {out_png}")


if __name__ == "__main__":
    main()
