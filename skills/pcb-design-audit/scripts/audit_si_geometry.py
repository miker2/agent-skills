#!/usr/bin/env python3
"""Gate 4: Generic High-Speed PCB Geometry, Differential Skew & Parallel Crosstalk Extractor.

Auto-detects differential pairs (*_P/*_N or *+/*-) and optional single-ended buses,
computes exact layer-weighted propagation delay (ps), intra-pair skew (mm, ps, % UI),
and scans all same-layer net pairs for parallel crosstalk runs.

Example:
  python3 audit_si_geometry.py \
    --pcb board.kicad_pcb \
    --data-rate-gbps 1.2 \
    --bus-regex "SPI|CLK|FSYNC|USB|ETH" \
    --json-out sim/routed_si_geometry.json
"""

import argparse
import json
import math
import os
import re
from collections import defaultdict

import pcbnew

DEFAULT_PS_PER_MM = {"F.Cu": 5.85, "B.Cu": 5.85, "In1.Cu": 6.71, "In2.Cu": 6.71, "In3.Cu": 6.71, "In4.Cu": 6.71}


def seg_seg_parallel_overlap(s1, s2):
    x1, y1, x2, y2 = s1
    x3, y3, x4, y4 = s2
    dx1, dy1 = x2 - x1, y2 - y1
    L1 = math.hypot(dx1, dy1)
    dx2, dy2 = x4 - x3, y4 - y3
    L2 = math.hypot(dx2, dy2)
    if L1 < 0.2 or L2 < 0.2:
        return None
    ux, uy = dx1 / L1, dy1 / L1
    vx, vy = dx2 / L2, dy2 / L2
    if abs(ux * vx + uy * vy) < 0.96:
        return None
    t3 = (x3 - x1) * ux + (y3 - y1) * uy
    t4 = (x4 - x1) * ux + (y4 - y1) * uy
    lo, hi = max(0.0, min(t3, t4)), min(L1, max(t3, t4))
    ov = hi - lo
    if ov < 0.15:
        return None
    tm = 0.5 * (lo + hi)
    mx, my = x1 + tm * ux, y1 + tm * uy
    dist = abs((mx - x3) * (-vy) + (my - y3) * vx)
    return dist, ov


def find_diff_pairs(net_names):
    """Auto-detect (*_P, *_N) or (*+, *-) differential pairs from routed net names."""
    net_set = set(net_names)
    pairs = {}
    for nn in sorted(net_set):
        if nn.endswith("_P") and (nn[:-2] + "_N") in net_set:
            pairs[nn[:-2]] = (nn, nn[:-2] + "_N")
        elif nn.endswith("+") and (nn[:-1] + "-") in net_set:
            pairs[nn[:-1]] = (nn, nn[:-1] + "-")
    return pairs


def main():
    ap = argparse.ArgumentParser(description="Extract differential pair skew & parallel crosstalk geometry from KiCad PCB")
    ap.add_argument("--pcb", required=True, help="Path to .kicad_pcb")
    ap.add_argument("--data-rate-gbps", type=float, default=1.2, help="Target diff-pair bit rate in Gbps (default: 1.2)")
    ap.add_argument("--bus-regex", default="SPI|CLK|MCLK|FSYNC|MDIO|SDIO", help="Regex for single-ended buses to audit")
    ap.add_argument("--xtalk-max-gap", type=float, default=0.50, help="Max edge-to-edge gap (mm) to flag crosstalk (default: 0.50)")
    ap.add_argument("--xtalk-min-run", type=float, default=2.0, help="Min parallel run (mm) to report (default: 2.0)")
    ap.add_argument("--via-ps", type=float, default=2.0, help="Estimated delay per via in ps (default: 2.0)")
    ap.add_argument("--json-out", help="Output JSON path (e.g. sim/routed_si_geometry.json)")
    args = ap.parse_args()

    board = pcbnew.LoadBoard(args.pcb)
    net_segs = defaultdict(list)
    net_vias = defaultdict(int)
    layer_segs = defaultdict(list)

    for t in board.GetTracks():
        nn = t.GetNetname()
        if isinstance(t, pcbnew.PCB_VIA):
            net_vias[nn] += 1
        else:
            s, e = t.GetStart(), t.GetEnd()
            x1, y1, x2, y2 = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
            w = pcbnew.ToMM(t.GetWidth())
            ln = board.GetLayerName(t.GetLayer())
            net_segs[nn].append((x1, y1, x2, y2, w, ln))
            if nn and nn != "GND":
                layer_segs[ln].append((nn, x1, y1, x2, y2, w))

    ui_ps = 1000.0 / max(args.data_rate_gbps, 1e-6)
    pairs = find_diff_pairs(net_segs.keys())
    pair_root_map = {}
    for root, (pn, nn) in pairs.items():
        pair_root_map[pn] = root
        pair_root_map[nn] = root

    diff_rows = []
    for root, (p_net, n_net) in sorted(pairs.items()):
        row = {"pair": root}
        for pol, netname in (("P", p_net), ("N", n_net)):
            tot_mm, tot_ps = 0.0, 0.0
            by_lay = defaultdict(float)
            widths = []
            for x1, y1, x2, y2, w, ln in net_segs[netname]:
                L = math.hypot(x2 - x1, y2 - y1)
                tot_mm += L
                tot_ps += L * DEFAULT_PS_PER_MM.get(ln, 6.2)
                by_lay[ln] += L
                widths.append(w)
            tot_ps += net_vias[netname] * args.via_ps
            row[pol] = {
                "net": netname,
                "len_mm": round(tot_mm, 2),
                "delay_ps": round(tot_ps, 1),
                "vias": net_vias[netname],
                "median_w_mm": round(sorted(widths)[len(widths) // 2], 4) if widths else 0.0,
                "layers_mm": {k: round(v, 2) for k, v in sorted(by_lay.items())},
            }
        row["intra_skew_mm"] = round(abs(row["P"]["len_mm"] - row["N"]["len_mm"]), 2)
        row["intra_skew_ps"] = round(abs(row["P"]["delay_ps"] - row["N"]["delay_ps"]), 1)
        row["intra_skew_ui"] = round(row["intra_skew_ps"] / ui_ps, 4)
        diff_rows.append(row)

    # Single-ended buses matching regex (excluding diff-pair members & power rails)
    bus_re = re.compile(args.bus_regex, re.IGNORECASE)
    se_rows = []
    for nn in sorted(net_segs.keys()):
        if nn in pair_root_map or not nn or nn == "GND" or nn.startswith("+"):
            continue
        if bus_re.search(nn):
            tot_mm = sum(math.hypot(x2 - x1, y2 - y1) for x1, y1, x2, y2, _, _ in net_segs[nn])
            widths = [w for _, _, _, _, w, _ in net_segs[nn]]
            se_rows.append({
                "net": nn,
                "len_mm": round(tot_mm, 2),
                "vias": net_vias[nn],
                "median_w_mm": round(sorted(widths)[len(widths) // 2], 4) if widths else 0.0,
            })

    # Same-layer parallel crosstalk scan across all high-speed / bus nets (excluding same diff pair P/N)
    hs_nets = set(pair_root_map.keys()) | {r["net"] for r in se_rows}
    xtalk_agg = defaultdict(lambda: {"run_mm": 0.0, "min_gap_mm": 99.0, "layers": set(), "avg_w_mm": []})
    for ln, segs in layer_segs.items():
        n = len(segs)
        for i in range(n):
            n1, x1, y1, x2, y2, w1 = segs[i]
            if n1 not in hs_nets:
                continue
            r1 = pair_root_map.get(n1, n1)
            for j in range(i + 1, n):
                n2, x3, y3, x4, y4, w2 = segs[j]
                if n2 == n1 or pair_root_map.get(n2, n2) == r1:
                    continue
                if n2 not in hs_nets:
                    continue
                res = seg_seg_parallel_overlap((x1, y1, x2, y2), (x3, y3, x4, y4))
                if not res:
                    continue
                cdist, ov = res
                gap = cdist - 0.5 * (w1 + w2)
                if gap > args.xtalk_max_gap or gap < 0.05:
                    continue
                key = tuple(sorted([n1, n2]))
                rec = xtalk_agg[key]
                rec["run_mm"] += ov
                rec["min_gap_mm"] = min(rec["min_gap_mm"], gap)
                rec["layers"].add(ln)
                rec["avg_w_mm"].append(0.5 * (w1 + w2))

    xtalk_rows = []
    for (a, b), rec in xtalk_agg.items():
        if rec["run_mm"] >= args.xtalk_min_run:
            xtalk_rows.append({
                "net_a": a,
                "net_b": b,
                "parallel_run_mm": round(rec["run_mm"], 2),
                "min_gap_mm": round(rec["min_gap_mm"], 3),
                "avg_w_mm": round(sum(rec["avg_w_mm"]) / len(rec["avg_w_mm"]), 3),
                "layers": sorted(rec["layers"]),
            })
    xtalk_rows.sort(key=lambda r: (-r["parallel_run_mm"] / max(r["min_gap_mm"], 0.05)))

    out = {
        "pcb": os.path.abspath(args.pcb),
        "data_rate_gbps": args.data_rate_gbps,
        "ui_ps": round(ui_ps, 2),
        "diff_pair_count": len(diff_rows),
        "max_intra_skew_mm": max((r["intra_skew_mm"] for r in diff_rows), default=0.0),
        "max_intra_skew_ps": max((r["intra_skew_ps"] for r in diff_rows), default=0.0),
        "max_intra_skew_ui": max((r["intra_skew_ui"] for r in diff_rows), default=0.0),
        "diff_pairs": diff_rows,
        "single_ended_buses": se_rows,
        "top_crosstalk_couples": xtalk_rows[:25],
    }

    print(f"==================== SI GEOMETRY AUDIT ({len(diff_rows)} diff pairs, {args.data_rate_gbps} Gbps) ====================")
    for r in diff_rows:
        print(f"  {r['pair']:14s} | P={r['P']['len_mm']:5.2f}mm ({r['P']['vias']}v) | N={r['N']['len_mm']:5.2f}mm ({r['N']['vias']}v) "
              f"| skew={r['intra_skew_mm']:5.2f}mm ({r['intra_skew_ps']:5.1f}ps = {r['intra_skew_ui']*100:4.1f}% UI)")
    print(f"Max intra-pair skew: {out['max_intra_skew_mm']:.2f} mm / {out['max_intra_skew_ps']:.1f} ps ({out['max_intra_skew_ui']*100:.1f}% UI)")
    print(f"Top parallel crosstalk couples (gap <= {args.xtalk_max_gap}mm, run >= {args.xtalk_min_run}mm): {len(xtalk_rows)}")
    for c in xtalk_rows[:10]:
        print(f"  {c['net_a']} <-> {c['net_b']} | run={c['parallel_run_mm']:.1f}mm | min_gap={c['min_gap_mm']:.3f}mm | {c['layers']}")
    print("========================================================================================")

    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
        print(f"Wrote SI geometry JSON -> {args.json_out}")


if __name__ == "__main__":
    main()
