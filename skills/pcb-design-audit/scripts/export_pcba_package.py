#!/usr/bin/env python3
"""Gate 7: Generic KiCad -> JLCPCB / PCBA Fab Package Exporter with Strict Parity Assertions.

Generates:
  - Complete Gerbers + Excellon drills + <fab-dir>/<project>-gerbers.zip
  - Master BOM CSV + schematics PDF in <docs-dir>
  - Paired BOM/CPL CSVs for every configured variant with:
      * 100% expanded comma-separated designators (ZERO hyphenated ranges -> zero JLCPCB Code 605!)
      * Hard 1-to-1 BOM <-> CPL designator parity assertion
      * Hard non-empty LCSC/vendor part number assertion (when --require-lcsc)
      * JSON-configurable per-ref CCW CPL rotation & XY offsets

Config JSON format (optional --config):
  {
    "cpl_rot_offset": {"U1": -90.0, "J1": 180.0},
    "cpl_pos_offset": {"U1": [0.0, 0.0]},
    "ignore_ref_prefixes": ["TP", "H", "MH", "FID"],
    "ignore_refs": ["J9"],
    "variants": [
      {"name": "board-jlcpcb", "omit": ["J6"], "desc": "Default two-sided SMD"},
      {"name": "board-jlcpcb-top-only", "omit": ["J6", "J1"], "desc": "Top-only economic"}
    ]
  }
"""

import argparse
import csv
import json
import os
import re
import subprocess
import zipfile


def expand_refs(ref_str):
    out = []
    for tok in ref_str.split(","):
        tok = tok.strip()
        if not tok:
            continue
        m = re.match(r"^([A-Za-z]+)(\d+)-([A-Za-z]*)(\d+)$", tok)
        if m:
            pfx, a, b = m.group(1), int(m.group(2)), int(m.group(4))
            out.extend(f"{pfx}{i}" for i in range(a, b + 1))
        else:
            out.append(tok)
    return out


def main():
    ap = argparse.ArgumentParser(description="Export Gerbers, Drills, Schematics PDF, and Parity-Verified PCBA BOM/CPL")
    ap.add_argument("--sch", required=True, help="Root .kicad_sch file")
    ap.add_argument("--pcb", required=True, help="Routed .kicad_pcb file")
    ap.add_argument("--fab-dir", default="fab", help="Output fab directory (default: fab)")
    ap.add_argument("--docs-dir", default="docs", help="Output docs directory (default: docs)")
    ap.add_argument("--layers", default="F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts",
                    help="Gerber layer list")
    ap.add_argument("--config", help="Optional JSON config for variants & CPL rotation offsets")
    ap.add_argument("--require-lcsc", action="store_true", default=True, help="Fail if any populated BOM line lacks LCSC field")
    args = ap.parse_args()

    proj = os.path.splitext(os.path.basename(args.pcb))[0]
    gerb_dir = os.path.join(args.fab_dir, "gerbers")
    os.makedirs(gerb_dir, exist_ok=True)
    os.makedirs(args.docs_dir, exist_ok=True)

    cfg = json.load(open(args.config, encoding="utf-8")) if args.config else {}
    rot_off = cfg.get("cpl_rot_offset", {})
    pos_off = cfg.get("cpl_pos_offset", {})
    ignore_prefixes = tuple(cfg.get("ignore_ref_prefixes", ["TP", "H", "MH", "FID"]))
    ignore_refs = set(cfg.get("ignore_refs", []))
    variants = cfg.get("variants", [{"name": f"{proj}-jlcpcb", "omit": [], "desc": "Default SMD PCBA"}])

    # 1. Gerbers + Drills + Zip
    for fn in os.listdir(gerb_dir):
        os.remove(os.path.join(gerb_dir, fn))
    subprocess.run([
        "kicad-cli", "pcb", "export", "gerbers",
        "--layers", args.layers, "--use-drill-file-origin", "--subtract-soldermask",
        "--output", gerb_dir + "/", args.pcb,
    ], check=True)
    subprocess.run([
        "kicad-cli", "pcb", "export", "drill",
        "--format", "excellon", "--drill-origin", "plot", "--excellon-units", "mm",
        "--generate-map", "--map-format", "gerberx2",
        "--output", gerb_dir + "/", args.pcb,
    ], check=True)
    zip_path = os.path.join(args.fab_dir, f"{proj}-gerbers.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for fn in sorted(os.listdir(gerb_dir)):
            zf.write(os.path.join(gerb_dir, fn), fn)
    print(f"Wrote Gerber zip -> {zip_path} ({os.path.getsize(zip_path)} bytes)")

    # 2. Export raw POS & BOM
    raw_pos = os.path.join(args.fab_dir, f"{proj}-pos-raw.csv")
    subprocess.run([
        "kicad-cli", "pcb", "export", "pos",
        "--format", "csv", "--units", "mm", "--side", "both",
        "--exclude-dnp", "--smd-only", "--output", raw_pos, args.pcb,
    ], check=True)
    pos_rows = list(csv.DictReader(open(raw_pos, newline="", encoding="utf-8")))
    os.remove(raw_pos)

    raw_bom = os.path.join(args.fab_dir, f"{proj}-bom-raw.csv")
    subprocess.run([
        "kicad-cli", "sch", "export", "bom",
        "--fields", "Value,Reference,Footprint,LCSC,manf#,manf",
        "--group-by", "manf#", "--exclude-dnp", "--output", raw_bom, args.sch,
    ], check=True)
    bom_rows = list(csv.DictReader(open(raw_bom, newline="", encoding="utf-8")))
    os.remove(raw_bom)

    # 3. Export each paired BOM/CPL variant with hard assertions
    for v in variants:
        prefix = v["name"]
        omit = set(v.get("omit", []))
        desc = v.get("desc", "")

        cpl_path = os.path.join(args.fab_dir, f"{prefix}-cpl.csv")
        cpl_refs = set()
        with open(cpl_path, "w", newline="", encoding="utf-8") as fout:
            w = csv.writer(fout)
            w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
            for row in pos_rows:
                ref = row["Ref"]
                if ref.startswith(ignore_prefixes) or ref in ignore_refs or ref in omit:
                    continue
                side = "Top" if row["Side"].lower() == "top" else "Bottom"
                dx, dy = pos_off.get(ref, (0.0, 0.0))
                px = float(row["PosX"]) + dx
                py = float(row["PosY"]) + dy
                rot = (float(row["Rot"]) + rot_off.get(ref, 0.0)) % 360.0
                w.writerow([ref, f"{px:.4f}mm", f"{py:.4f}mm", side, f"{rot:.1f}"])
                cpl_refs.add(ref)

        bom_path = os.path.join(args.fab_dir, f"{prefix}-bom.csv")
        bom_refs = set()
        b_cnt = 0
        with open(bom_path, "w", newline="", encoding="utf-8") as fout:
            w = csv.writer(fout)
            w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #", "MPN", "Manufacturer"])
            for row in bom_rows:
                if not row.get("manf#", "").strip():
                    continue
                refs = [r for r in expand_refs(row["Reference"]) if r not in ignore_refs and r not in omit]
                if not refs:
                    continue
                lcsc = row.get("LCSC", "").strip()
                if args.require_lcsc:
                    assert lcsc, f"Missing LCSC code for {refs} ({row['manf#']})!"
                w.writerow([row["Value"], ",".join(refs), row["Footprint"].split(":")[-1],
                            lcsc, row["manf#"].strip(), row.get("manf", "").strip()])
                bom_refs.update(refs)
                b_cnt += 1

        assert bom_refs == cpl_refs, (
            f"[{prefix}] BOM/CPL parity mismatch! "
            f"only_in_bom={sorted(bom_refs - cpl_refs)}, only_in_cpl={sorted(cpl_refs - bom_refs)}"
        )
        print(f"VERIFIED [{prefix}]: {b_cnt} BOM lines, {len(bom_refs)} SMD placements — {desc}")

    # 4. Master BOM CSV & Schematics PDF
    subprocess.run([
        "kicad-cli", "sch", "export", "bom",
        "--fields", "Reference,Value,Footprint,manf,manf#,LCSC,Datasheet",
        "--group-by", "manf#", "--exclude-dnp",
        "--output", os.path.join(args.docs_dir, f"{proj}-bom.csv"), args.sch,
    ], check=True)
    subprocess.run([
        "kicad-cli", "sch", "export", "pdf",
        "--output", os.path.join(args.docs_dir, f"{proj}-schematics.pdf"), args.sch,
    ], check=True)
    print(f"Updated {args.docs_dir}/{proj}-bom.csv and {args.docs_dir}/{proj}-schematics.pdf")


if __name__ == "__main__":
    main()
