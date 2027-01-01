#!/usr/bin/env python3
"""Gate 4A: does each differential pair actually exist as a pair, over a solid reference?

Length reports cannot see this. A router that treats P and N as two unrelated nets can still give
similar lengths, pass DRC, and leave the lines millimetres apart over split planes. This measures the
routed copper:

  coupled      share of each line with its partner on the same layer within --max-pitch
  reference    length with no GND copper on the adjacent reference layer(s) (filled zones)
  transitions  signal vias per line, and distance from each to the nearest GND via
  skew         P to N, and data lane to the clock of its group
  spacing      closest edge-to-edge distance to any other net on the same layer

Exit status is 1 when any limit is exceeded, so it can gate a fab export.

  /usr/bin/python3 audit_diff_pairs.py --pcb board.kicad_pcb --reference F.Cu=In1.Cu --reference B.Cu=In2.Cu \\
      --clock-group 'CSI[01]_=CSI0_CLK' --clock-group 'CSI[23]_=CSI2_CLK' --json-out sim/diff_pairs.json
"""

import argparse
import json
import math
import re
import sys
from collections import defaultdict

import pcbnew

MM = 1e6


def point_segment(px, py, s):
    x1, y1, x2, y2 = s[:4]
    dx, dy = x2 - x1, y2 - y1
    q = dx * dx + dy * dy
    u = 0 if q == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / q))
    return math.hypot(px - x1 - u * dx, py - y1 - u * dy)


def samples(seg, step):
    x1, y1, x2, y2 = seg[:4]
    length = math.hypot(x2 - x1, y2 - y1)
    n = max(1, int(length / step))
    for i in range(n):
        f = (i + 0.5) / n
        yield x1 + (x2 - x1) * f, y1 + (y2 - y1) * f, length / n


def load(board):
    segs, vias = defaultdict(list), defaultdict(list)
    for t in board.GetTracks():
        net = t.GetNetname()
        if isinstance(t, pcbnew.PCB_VIA):
            p = t.GetPosition()
            vias[net].append((p.x / MM, p.y / MM))
            continue
        s, e = t.GetStart(), t.GetEnd()
        segs[net].append((s.x / MM, s.y / MM, e.x / MM, e.y / MM, t.GetWidth() / MM, board.GetLayerName(t.GetLayer())))
    return segs, vias


def pairs_of(nets):
    out = {}
    for n in sorted(nets):
        for p, m in (("_P", "_N"), ("+", "-")):
            if n.endswith(p) and n[: -len(p)] + m in nets:
                out[n[: -len(p)].split("/")[-1]] = (n, n[: -len(p)] + m)
    return out


def reference_zones(board, gnd):
    fills = defaultdict(list)
    for z in board.Zones():
        if not z.GetIsRuleArea() and z.GetNetname() == gnd:
            for lid in z.GetLayerSet().Seq():
                fills[board.GetLayerName(lid)].append(z.GetFilledPolysList(lid))
    return fills


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pcb", required=True)
    ap.add_argument("--net-regex", default=".", help="only audit pairs whose name matches")
    ap.add_argument("--gnd", default="GND")
    ap.add_argument("--reference", action="append", default=[], metavar="LAYER=REF[,REF2]",
                    help="reference layer(s) per signal layer; with two, either one may provide copper")
    ap.add_argument("--clock-group", action="append", default=[], metavar="REGEX=CLOCKPAIR")
    ap.add_argument("--max-pitch", type=float, default=0.55, help="centre distance that still counts as coupled (mm)")
    ap.add_argument("--min-coupled", type=float, default=80, help="minimum coupled share per pair (%%)")
    ap.add_argument("--max-unreferenced", type=float, default=0.5, help="mm per line without reference copper")
    ap.add_argument("--antipad", type=float, default=0.55, help="ignore missing reference this close to the pair's own vias (mm)")
    ap.add_argument("--max-gnd-via", type=float, default=3.8, help="mm from each signal via to a GND via")
    ap.add_argument("--max-pn-ps", type=float, default=1.0)
    ap.add_argument("--max-clock-ps", type=float, default=26.7)
    ap.add_argument("--min-spacing", type=float, default=0.2, help="edge to edge, to any other net, same layer (mm)")
    ap.add_argument("--ps-per-mm", type=float, default=5.65, help="outer-layer differential delay")
    ap.add_argument("--inner-ps-per-mm", type=float, default=6.8)
    ap.add_argument("--via-mm", type=float, default=1.4, help="barrel length counted per signal via")
    ap.add_argument("--json-out")
    a = ap.parse_args()

    board = pcbnew.LoadBoard(a.pcb)
    segs, vias = load(board)
    fills = reference_zones(board, a.gnd)
    refs = {k: v.split(",") for k, v in (r.split("=") for r in a.reference)}
    outer = {"F.Cu", "B.Cu"}
    gnd_vias = vias[a.gnd]
    by_layer = defaultdict(list)
    for net, ss in segs.items():
        for s in ss:
            by_layer[s[5]].append((net, s))

    def delay(net):
        d = sum(math.dist(s[:2], s[2:4]) * (a.ps_per_mm if s[5] in outer else a.inner_ps_per_mm) for s in segs[net])
        return d + len(vias[net]) * a.via_mm * a.ps_per_mm

    rows, fails = [], []
    for name, (p, n) in pairs_of(set(segs)).items():
        if not re.search(a.net_regex, name):
            continue
        row = dict(pair=name)
        near = total = bare = 0.0
        unmapped = set()
        gap = 99.0
        own_vias = vias[p] + vias[n]
        for net, mate in ((p, n), (n, p)):
            for s in segs[net]:
                partner = [m for m in segs[mate] if m[5] == s[5]]
                others = [(o, q) for o, q in by_layer[s[5]] if o not in (p, n)
                          and min(q[0], q[2]) < max(s[0], s[2]) + 1 and max(q[0], q[2]) > min(s[0], s[2]) - 1
                          and min(q[1], q[3]) < max(s[1], s[3]) + 1 and max(q[1], q[3]) > min(s[1], s[3]) - 1]
                for x, y, dl in samples(s, 0.1):
                    total += dl
                    if any(point_segment(x, y, m) <= a.max_pitch for m in partner):
                        near += dl
                    if s[5] in refs:
                        pt = pcbnew.VECTOR2I(int(x * MM), int(y * MM))
                        own = any(math.hypot(x - v[0], y - v[1]) < a.antipad for v in own_vias)
                        if not own and not any(f.Contains(pt) for r in refs[s[5]] for f in fills[r]):
                            bare += dl
                    else:
                        unmapped.add(s[5])
                    for _, q in others:
                        gap = min(gap, point_segment(x, y, q) - (s[4] + q[4]) / 2)
        sv = vias[p] + vias[n]
        row.update(
            coupled_pct=round(100 * near / total, 1), unreferenced_mm=round(bare / 2, 2),
            no_reference_declared=sorted(unmapped), vias_p=len(vias[p]), vias_n=len(vias[n]),
            gnd_via_mm=round(max((min((math.dist(v, g) for g in gnd_vias), default=99) for v in sv), default=0), 2),
            delay_ps=round((delay(p) + delay(n)) / 2, 1), pn_skew_ps=round(abs(delay(p) - delay(n)), 2), spacing_mm=round(gap, 3))
        rows.append(row)
    ref_delay = {r["pair"]: r["delay_ps"] for r in rows}
    for row in rows:
        for g in a.clock_group:
            rx, clk = g.rsplit("=", 1)
            if re.search(rx, row["pair"]):
                if clk not in ref_delay:
                    sys.exit(f"clock pair {clk} not found")
                row["clock_skew_ps"] = round(row["delay_ps"] - ref_delay[clk], 1)
        checks = [
            (row["coupled_pct"] < a.min_coupled, f"only {row['coupled_pct']}% coupled"),
            (row["unreferenced_mm"] > a.max_unreferenced, f"{row['unreferenced_mm']} mm without reference copper"),
            (bool(row["no_reference_declared"]), f"no --reference given for {row['no_reference_declared']}"),
            (row["vias_p"] != row["vias_n"], f"via count differs ({row['vias_p']}/{row['vias_n']})"),
            (row["gnd_via_mm"] > a.max_gnd_via, f"GND via {row['gnd_via_mm']} mm from a transition"),
            (row["pn_skew_ps"] > a.max_pn_ps, f"P/N skew {row['pn_skew_ps']} ps"),
            (abs(row.get("clock_skew_ps", 0)) > a.max_clock_ps, f"clock skew {row.get('clock_skew_ps')} ps"),
            (row["spacing_mm"] < a.min_spacing - 0.002, f"{row['spacing_mm']} mm to another net"),
        ]
        row["fail"] = [m for bad, m in checks if bad]
        fails += [(row["pair"], m) for m in row["fail"]]

    print(f"{'pair':12} coupled  bare mm  vias  GNDvia  P/N ps  clk ps  spacing  result")
    for r in rows:
        print(f"{r['pair']:12} {r['coupled_pct']:6.1f}% {r['unreferenced_mm']:7.2f}  {r['vias_p']}/{r['vias_n']}  {r['gnd_via_mm']:6.2f} "
              f"{r['pn_skew_ps']:7.2f} {r.get('clock_skew_ps', float('nan')):7.1f} {r['spacing_mm']:8.3f}  {'; '.join(r['fail']) or 'ok'}")
    print(f"{len(rows)} pairs, {len({f[0] for f in fails})} failing, {len(fails)} findings")
    if not rows:
        sys.exit("no differential pairs matched: check net naming and --net-regex")
    if a.json_out:
        with open(a.json_out, "w") as f:
            json.dump(dict(limits={k: v for k, v in vars(a).items() if k.startswith(("min", "max"))}, pairs=rows), f, indent=1)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
