#!/usr/bin/env python3
"""Gate 8: compare the fab's own footprints, turned by the CPL rotation, with the board's pads, by pad number.

Looking at the 3D view misses errors on small parts. This one catches every wrong rotation of a numbered part.

Input is a JSON list of [url, body] pairs for the two responses that JLCPCB's Component Placements page loads itself:
components/searchByNumbers and components/searchByUuids. Save them from the browser's network log while that page loads.

  /usr/bin/python3 audit_cpl_rotation.py --pcb board.kicad_pcb --cpl cpl.csv --bom bom.csv --footprints cap.json

Exits 1 if any part would fit its pads better at another rotation. Needs pcbnew (system Python).
"""
import argparse
import csv
import json
import math
import sys

import pcbnew

MM, UNIT = 1e6, 0.254  # EasyEDA units are 0.254 mm


def load_footprints(path):
    by_kind = {url.rsplit("/", 1)[-1]: json.loads(body)["result"] for url, body in json.load(open(path))}
    shapes = {r["uuid"]: r for r in by_kind["searchByUuids"]}
    out = {}
    for n in by_kind["searchByNumbers"]:
        rec = shapes.get(n["puuid"]) or shapes.get(n["uuid"])
        if rec is None:
            continue
        data = json.loads(rec["dataStr"]) if isinstance(rec["dataStr"], str) else rec["dataStr"]
        pads = {}
        for s in data["shape"]:
            if s.startswith("PAD~"):
                q = s.split("~")
                pads.setdefault(q[8], []).append((float(q[2]) * UNIT, float(q[3]) * UNIT))
        out[n["number"]] = pads, (float(data["head"]["x"]) * UNIT, float(data["head"]["y"]) * UNIT)
    return out


def errors(board_pads, pads, origin, centre, rot, bottom):
    """Largest pad distance at the CPL rotation and at each quarter turn from it."""
    res = {}
    for turn in (0, 90, 180, 270):
        a = math.radians(rot + turn)
        gaps = []
        for name, at in board_pads.items():
            if len(at) == 1 and len(pads.get(name, [])) == 1:
                dx, dy = pads[name][0][0] - origin[0], pads[name][0][1] - origin[1]
                x, y = dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a)
                gaps.append(math.dist(at[0], (centre[0] - x if bottom else centre[0] + x, centre[1] + y)))
        if gaps:
            res[turn] = max(gaps)
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("pcb", "cpl", "bom", "footprints"):
        ap.add_argument(f"--{name}", required=True)
    a = ap.parse_args()
    board = pcbnew.LoadBoard(a.pcb)
    shapes = load_footprints(a.footprints)
    code = {d: r["LCSC Part #"] for r in csv.DictReader(open(a.bom)) for d in r["Designator"].split(",")}
    bad, unknown, total = [], [], 0
    for row in csv.reader(list(open(a.cpl))[1:]):
        ref, x, y, side, rot = row[:5]
        total += 1
        fp = board.FindFootprintByReference(ref)
        if code[ref] not in shapes or fp is None:
            unknown.append(ref)
            continue
        pads, head = shapes[code[ref]]
        every = [q for v in pads.values() for q in v]
        middle = tuple((min(q[i] for q in every) + max(q[i] for q in every)) / 2 for i in (0, 1))
        mine = {}
        for p in fp.Pads():
            mine.setdefault(p.GetNumber(), []).append((p.GetPosition().x / MM, p.GetPosition().y / MM))
        centre = float(x.removesuffix("mm")), -float(y.removesuffix("mm"))
        tries = [errors(mine, pads, o, centre, float(rot), side == "Bottom") for o in (head, middle)]
        if not tries[0]:
            unknown.append(ref)
            continue
        e = min(tries, key=lambda t: min(t.values()))
        best = min(e, key=e.get)
        if best and e[best] + 0.01 < e[0]:
            bad.append(ref)
            print(f"{ref:<6} {code[ref]:<10} CPL {float(rot):g}: pads off by {e[0]:.2f} mm; {e[best]:.2f} mm if turned {best} more")
    print(f"{total} parts, {len(bad)} wrong, {len(unknown)} not comparable {unknown}")
    sys.exit(1 if bad or unknown else 0)


if __name__ == "__main__":
    main()
