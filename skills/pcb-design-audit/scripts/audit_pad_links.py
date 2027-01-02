#!/usr/bin/env python3
"""Gate 3B: how much copper joins each high-current pad to its net on the pad's own layer.

DRC accepts a pad with one thermal spoke. That is fine for a signal ground and poor for a regulator's ground pin.
This walks a line 0.1 mm outside each pad and adds up the width of pour and track it crosses.

  /usr/bin/python3 audit_pad_links.py --pcb board.kicad_pcb --refs U3,C1,C5 --net GND --min-mm 0.5

Exits 1 if a pad is below --min-mm. Needs pcbnew (system Python). Vias inside the pour are listed, not counted.
"""
import argparse
import math
import sys

import pcbnew

MM = 1e6


def links(board, pad, net, layer):
    ring = pcbnew.SHAPE_POLY_SET(pad.GetEffectivePolygon(layer, pcbnew.ERROR_INSIDE))
    ring.Inflate(int(0.1 * MM), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, 5000)
    line = ring.Outline(0)
    fills = [z.GetFilledPolysList(layer) for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetname() == net and z.IsOnLayer(layer)]
    tracks = [t for t in board.GetTracks() if t.GetNetname() == net and t.IsOnLayer(layer)]
    length, n = line.Length(), 1200
    hits = []
    for i in range(n):
        q = line.PointAlong(int(length * i / n))
        hits.append(any(f.Contains(q) for f in fills) or any(
            t.GetBoundingBox().Contains(q) and t.GetEffectiveShape(layer).Collide(q, 0) for t in tracks))
    count = sum(a and not b for a, b in zip(hits, hits[-1:] + hits[:-1])) or int(all(hits))
    return count, sum(hits) / n * length / MM


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pcb", required=True)
    ap.add_argument("--refs", required=True, help="comma-separated references")
    ap.add_argument("--net", default="GND")
    ap.add_argument("--min-mm", type=float, default=0.5)
    a = ap.parse_args()
    board = pcbnew.LoadBoard(a.pcb)
    vias = [t.GetPosition() for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA) and t.GetNetname() == a.net]
    bad = 0
    for ref in a.refs.split(","):
        fp = board.FindFootprintByReference(ref)
        if fp is None:
            sys.exit(f"{ref} is not on the board")
        for pad in fp.Pads():
            if pad.GetNetname() != a.net:
                continue
            layer = pcbnew.F_Cu if pad.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
            count, width = links(board, pad, a.net, layer)
            p = pad.GetPosition()
            near = sum(math.dist((v.x, v.y), (p.x, p.y)) < 2 * MM for v in vias)
            low = width < a.min_mm
            bad += low
            print(f"{ref}.{pad.GetNumber():<4} links {count}  width {width:5.2f} mm  vias within 2 mm {near}  {'LOW' if low else 'ok'}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
