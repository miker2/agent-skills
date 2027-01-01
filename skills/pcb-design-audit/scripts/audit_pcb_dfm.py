#!/usr/bin/env python3
"""Gate 1 & Gate 2: Comprehensive KiCad ERC, DRC, Reference-Plane, Strict Via-DFM,
Silkscreen Layer Audit, and PCB-vs-Schematic Value Consistency Checker.

Works on ANY KiCad 8/9/10 project via `kicad-cli` and `pcbnew`.

Example:
  python3 audit_pcb_dfm.py \
    --sch board.kicad_sch \
    --pcb board.kicad_pcb \
    --gnd-plane In1.Cu \
    --min-via-dam 0.12 \
    --no-via-refs U10,L1 \
    --json-out sim/dfm_audit.json
"""

import argparse
import csv
import json
import math
import os
import subprocess
import sys
import tempfile
from collections import Counter

import pcbnew


def collect_smd_pads(board):
    pads = []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        val = fp.GetValue()
        for p in fp.Pads():
            if p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            px, py = pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)
            sx, sy = pcbnew.ToMM(p.GetSize().x), pcbnew.ToMM(p.GetSize().y)
            hw, hh = sx / 2.0, sy / 2.0
            rot_rad = math.radians(p.GetOrientationDegrees())
            shape = p.GetShape()
            if shape == pcbnew.PAD_SHAPE_CIRCLE:
                r = min(hw, hh)
            elif shape == pcbnew.PAD_SHAPE_OVAL:
                r = min(hw, hh)
            elif shape == pcbnew.PAD_SHAPE_ROUNDRECT:
                r = pcbnew.ToMM(p.GetRoundRectCornerRadius())
            else:
                r = 0.0
            pads.append((ref, val, p.GetNumber(), p.GetNetname(), px, py, hw, hh, r, rot_rad))
    return pads


def min_via_to_smd_pad(vx, vy, vd, vdr, smd_pads):
    min_cu = 999.0
    min_dr = 999.0
    best = None
    for ref, val, pnum, pn, px, py, hw, hh, r, rot_rad in smd_pads:
        # Rotate via center into pad's local coordinate frame (handles arbitrary pad rotation)
        rx0, ry0 = vx - px, vy - py
        c, s = math.cos(rot_rad), math.sin(rot_rad)
        lx = abs(rx0 * c - ry0 * s)
        ly = abs(rx0 * s + ry0 * c)
        # Exact signed distance to a rounded rectangle of half-size (hw, hh) and corner radius r
        # (reduces to exact circle when r == hw == hh, exact stadium for oval, exact rect when r == 0)
        qx = max(0.0, lx - (hw - r))
        qy = max(0.0, ly - (hh - r))
        dist = max(0.0, math.hypot(qx, qy) - r)
        cu = dist - vd / 2.0
        dr = dist - vdr / 2.0
        if cu < min_cu:
            min_cu = cu
            min_dr = dr
            best = (ref, val, pnum, pn)
    return min_cu, min_dr, best


def run_erc(sch_path, tmpdir):
    out = os.path.join(tmpdir, "erc.json")
    subprocess.run(
        ["kicad-cli", "sch", "erc", "--severity-all", "--format", "json", "--output", out, sch_path],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    data = json.load(open(out, encoding="utf-8"))
    viols = [v for s in data.get("sheets", []) for v in s.get("violations", [])]
    errs = [v for v in viols if v.get("severity") == "error"]
    warns = [v for v in viols if v.get("severity") == "warning"]
    return errs, warns


def run_drc(pcb_path, tmpdir):
    out = os.path.join(tmpdir, "drc.json")
    subprocess.run(
        ["kicad-cli", "pcb", "drc", "--severity-all", "--format", "json", "--output", out, pcb_path],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    data = json.load(open(out, encoding="utf-8"))
    viols = data.get("violations", [])
    errs = [v for v in viols if v.get("severity") == "error"]
    warns = [v for v in viols if v.get("severity") == "warning"]
    unconn = data.get("unconnected_items", [])
    return errs, warns, unconn


def check_pcb_vs_sch_values(board, sch_path, tmpdir):
    bom_csv = os.path.join(tmpdir, "sch_bom.csv")
    subprocess.run(
        [
            "kicad-cli", "sch", "export", "bom",
            "--fields", "Reference,Value,manf#,LCSC",
            "--group-by", "",
            "--output", bom_csv,
            sch_path,
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    sch_vals = {}
    with open(bom_csv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ref = row.get("Reference", "").strip()
            if ref:
                sch_vals[ref] = row.get("Value", "").strip()

    mismatches = []
    for fp in board.GetFootprints():
        ref = fp.GetReference().strip()
        if ref in sch_vals:
            pcb_val = fp.GetValue().strip()
            if pcb_val != sch_vals[ref]:
                mismatches.append({"ref": ref, "pcb_value": pcb_val, "sch_value": sch_vals[ref]})
    return mismatches


def main():
    ap = argparse.ArgumentParser(description="KiCad ERC/DRC + Reference Plane + Strict Via-DFM + Silkscreen Audit")
    ap.add_argument("--sch", help="Root .kicad_sch file (runs ERC & PCB-vs-Schematic value check)")
    ap.add_argument("--pcb", required=True, help="Routed .kicad_pcb file")
    ap.add_argument("--gnd-plane", default="In1.Cu", help="Primary solid reference plane layer (default: In1.Cu)")
    ap.add_argument("--min-via-dam", type=float, default=0.12, help="Min via-copper to SMD-pad dam in mm (default: 0.12)")
    ap.add_argument("--no-via-refs", default="", help="Comma-separated refs forbidden from under-body vias (e.g. U10,L1)")
    ap.add_argument("--json-out", help="Optional path to write full JSON audit report")
    ap.add_argument("--strict", action="store_true", help="Exit non-zero if any gate fails (default: True)", default=True)
    args = ap.parse_args()

    board = pcbnew.LoadBoard(args.pcb)
    smd_pads = collect_smd_pads(board)
    no_via_refs = [r.strip() for r in args.no_via_refs.split(",") if r.strip()]

    # 1. ERC & DRC
    with tempfile.TemporaryDirectory() as tmpdir:
        erc_errs, erc_warns = ([], [])
        val_mismatches = []
        if args.sch:
            erc_errs, erc_warns = run_erc(args.sch, tmpdir)
            val_mismatches = check_pcb_vs_sch_values(board, args.sch, tmpdir)
        drc_errs, drc_warns, drc_unconn = run_drc(args.pcb, tmpdir)

    # 2. Reference plane check (signal tracks on primary GND plane)
    plane_tracks = []
    for t in board.GetTracks():
        if not isinstance(t, pcbnew.PCB_VIA):
            if board.GetLayerName(t.GetLayer()) == args.gnd_plane:
                plane_tracks.append(t.GetNetname())

    # 3. Strict Via-to-SMD-Pad DFM Audit + Under-Body No-Via Check
    body_boxes = {}
    for ref in no_via_refs:
        fp = board.FindFootprintByReference(ref)
        if fp is None:
            print(f"[WARN] --no-via-refs footprint {ref!r} not found on PCB", file=sys.stderr)
            continue
        bb = fp.GetBoundingBox(False, False)
        body_boxes[ref] = (
            pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop()),
            pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()),
        )

    drill_in_pad, overlap_cu, thin_dam = [], [], []
    clean_vias = 0
    min_overall = 999.0
    total_vias = 0
    body_via_hits = {ref: [] for ref in body_boxes}

    for t in board.GetTracks():
        if not isinstance(t, pcbnew.PCB_VIA):
            continue
        total_vias += 1
        vx, vy = pcbnew.ToMM(t.GetPosition().x), pcbnew.ToMM(t.GetPosition().y)
        vd = pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu))
        vdr = pcbnew.ToMM(t.GetDrillValue())
        vn = t.GetNetname()
        cu, dr, best = min_via_to_smd_pad(vx, vy, vd, vdr, smd_pads)
        min_overall = min(min_overall, cu)
        if dr < 0:
            drill_in_pad.append({"pos": [round(vx, 3), round(vy, 3)], "net": vn, "drill_clr_mm": round(dr, 3), "nearest_pad": best})
        if cu < 0:
            overlap_cu.append({"pos": [round(vx, 3), round(vy, 3)], "net": vn, "cu_clr_mm": round(cu, 3), "nearest_pad": best})
        elif cu < args.min_via_dam:
            thin_dam.append({"pos": [round(vx, 3), round(vy, 3)], "net": vn, "cu_clr_mm": round(cu, 3), "nearest_pad": best})
        else:
            clean_vias += 1
        for ref, (x0, y0, x1, y1) in body_boxes.items():
            if x0 <= vx <= x1 and y0 <= vy <= y1:
                body_via_hits[ref].append({"pos": [round(vx, 3), round(vy, 3)], "net": vn})

    # 4. Silkscreen Layer Audit (F.SilkS & B.SilkS)
    fsilk_text, bsilk_text = [], []
    for d in board.GetDrawings():
        if isinstance(d, pcbnew.PCB_TEXT):
            lay = d.GetLayerName()
            rec = {"text": d.GetText(), "pos": [round(pcbnew.ToMM(d.GetPosition().x), 2), round(pcbnew.ToMM(d.GetPosition().y), 2)]}
            if lay == "F.Silkscreen":
                fsilk_text.append(rec)
            elif lay == "B.Silkscreen":
                bsilk_text.append(rec)

    bsilk_fp_refs = []
    for fp in board.GetFootprints():
        if fp.Reference().IsVisible() and fp.Reference().GetLayerName() == "B.Silkscreen":
            bsilk_fp_refs.append(fp.GetReference())

    report = {
        "pcb": os.path.abspath(args.pcb),
        "sch": os.path.abspath(args.sch) if args.sch else None,
        "erc": {"errors": len(erc_errs), "warnings": len(erc_warns)},
        "drc": {
            "errors": len(drc_errs),
            "warnings": len(drc_warns),
            "unconnected": len(drc_unconn),
            "breakdown": {f"{k[0]}:{k[1]}": v for k, v in Counter((v["type"], v["severity"]) for v in drc_errs + drc_warns).items()},
        },
        "gnd_plane": {"layer": args.gnd_plane, "signal_track_count": len(plane_tracks)},
        "via_dfm": {
            "total_vias": total_vias,
            "min_cu_to_smd_mm": round(min_overall, 4) if total_vias else None,
            "min_dam_rule_mm": args.min_via_dam,
            "true_vippo": len(drill_in_pad),
            "annular_overlap": len(overlap_cu),
            "thin_dam": len(thin_dam),
            "clean_vias": clean_vias,
            "under_body_vias": {k: len(v) for k, v in body_via_hits.items()},
            "flags_sample": (drill_in_pad + overlap_cu + thin_dam)[:20],
        },
        "silkscreen": {
            "F_SilkS_gr_text": fsilk_text,
            "B_SilkS_gr_text": bsilk_text,
            "B_SilkS_visible_refs": sorted(bsilk_fp_refs),
        },
        "pcb_vs_sch_value_mismatches": val_mismatches,
    }

    print("==================== PCB DFM & SILKSCREEN AUDIT ====================")
    if args.sch:
        print(f"ERC:                  {len(erc_errs)} errors | {len(erc_warns)} warnings")
    print(f"DRC (--severity-all): {len(drc_errs)} errors | {len(drc_warns)} warnings | {len(drc_unconn)} unconnected")
    print(f"Ref Plane ({args.gnd_plane}):    {len(plane_tracks)} signal tracks")
    print(f"Via DFM Audit:        {total_vias} vias | min SMD dam = {min_overall:+.3f} mm")
    print(f"  True VIPPO (drill in pad):        {len(drill_in_pad)}")
    print(f"  Annular overlap (<0 mm):          {len(overlap_cu)}")
    print(f"  Thin solder-mask dam (<{args.min_via_dam:.2f} mm): {len(thin_dam)}")
    print(f"  Clean vias (>= {args.min_via_dam:.2f} mm):          {clean_vias}")
    for ref, hits in body_via_hits.items():
        print(f"  Vias under {ref}: {len(hits)}")
    print(f"F.SilkS gr_text ({len(fsilk_text)}): {[x['text'] for x in fsilk_text]}")
    print(f"B.SilkS gr_text ({len(bsilk_text)}): {[x['text'] for x in bsilk_text]}")
    print(f"B.SilkS visible refs: {sorted(bsilk_fp_refs)}")
    if args.sch:
        print(f"PCB vs Sch Value mismatches: {len(val_mismatches)}")
        for m in val_mismatches[:15]:
            print(f"  MISMATCH {m['ref']}: PCB={m['pcb_value']!r} vs SCH={m['sch_value']!r}")
    print("====================================================================")

    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        print(f"Wrote JSON report -> {args.json_out}")

    failed = (
        len(erc_errs) > 0
        or len(erc_warns) > 0
        or len(drc_errs) > 0
        or len(drc_warns) > 0
        or len(drc_unconn) > 0
        or len(plane_tracks) > 0
        or len(drill_in_pad) > 0
        or len(overlap_cu) > 0
        or len(thin_dam) > 0
        or any(len(v) > 0 for v in body_via_hits.values())
    )
    sys.exit(1 if (failed and args.strict) else 0)


if __name__ == "__main__":
    main()
