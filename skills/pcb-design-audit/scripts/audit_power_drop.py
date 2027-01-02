#!/usr/bin/env python3
"""Gate 3A: DC drop from source pads to load pads through real copper (pours, tracks, vias, pads).

ERC and DRC are satisfied by one thin track, so a starved supply passes both. This rasterises every layer
of a net, solves the resistor mesh and reports the drop at each load and the busiest via.

  python audit_power_drop.py --pcb board.kicad_pcb --net +3V3 --source R5.2 --load U5.5=0.18 --load U9.5=0.3 --max-mv 30

Needs pcbnew plus numpy/scipy in one interpreter:
  uv venv --python /usr/bin/python3 --system-site-packages .venv-pcb && uv pip install -p .venv-pcb numpy scipy
Excludes contact resistance and the return path; double the figure when the ground return is not a solid plane.
"""

import argparse
import math
import sys

import numpy as np
import pcbnew
import scipy.sparse as sp
import scipy.sparse.linalg as sl
from scipy.sparse.csgraph import connected_components

MM = 1e6
RHO = 1.9e-8  # copper at about 50 C


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pcb", required=True)
    ap.add_argument("--net", required=True, help="full net name, or its last path component")
    ap.add_argument("--source", action="append", required=True, metavar="REF.PAD")
    ap.add_argument("--load", action="append", required=True, metavar="REF.PAD=AMPS")
    ap.add_argument("--grid", type=float, default=0.1, help="mesh size in mm; halve it to check convergence")
    ap.add_argument("--outer-um", type=float, default=35.0)
    ap.add_argument("--inner-um", type=float, default=15.2)
    ap.add_argument("--max-mv", type=float, default=50.0)
    a = ap.parse_args()

    board = pcbnew.LoadBoard(a.pcb)
    match = lambda n: n == a.net or n.split("/")[-1] == a.net
    layers = [lid for lid in board.GetEnabledLayers().CuStack()]
    shapes = {lid: pcbnew.SHAPE_POLY_SET() for lid in layers}
    err = pcbnew.FromMM(0.005)
    vias, pads = [], {}
    for z in board.Zones():
        if not z.GetIsRuleArea() and match(z.GetNetname()):
            for lid in z.GetLayerSet().Seq():
                shapes[lid].Append(z.GetFilledPolysList(lid))
    for t in board.GetTracks():
        if not match(t.GetNetname()):
            continue
        if isinstance(t, pcbnew.PCB_VIA):
            vias.append(t)
            for lid in layers:
                t.TransformShapeToPolygon(shapes[lid], lid, 0, err, pcbnew.ERROR_INSIDE)
        else:
            t.TransformShapeToPolygon(shapes[t.GetLayer()], t.GetLayer(), 0, err, pcbnew.ERROR_INSIDE)
    for fp in board.GetFootprints():
        for p in fp.Pads():
            if match(p.GetNetname()):
                pads.setdefault(f"{fp.GetReference()}.{p.GetNumber()}", []).append(p)
                for lid in layers:
                    if p.IsOnLayer(lid):
                        p.TransformShapeToPolygon(shapes[lid], lid, 0, err, pcbnew.ERROR_INSIDE)

    index, g = {}, a.grid
    for k, lid in enumerate(layers):
        s = shapes[lid]
        s.Simplify()
        for o in range(s.OutlineCount()):
            one = pcbnew.SHAPE_POLY_SET(s.UnitSet(o)) if hasattr(s, "UnitSet") else None
            bb = s.Outline(o).BBox()
            x0, x1 = math.floor(bb.GetLeft() / MM / g), math.ceil(bb.GetRight() / MM / g)
            y0, y1 = math.floor(bb.GetTop() / MM / g), math.ceil(bb.GetBottom() / MM / g)
            shape = one or s
            for i in range(x0, x1 + 1):
                for j in range(y0, y1 + 1):
                    if (k, i, j) not in index and shape.Contains(pcbnew.VECTOR2I(int(i * g * MM), int(j * g * MM)), -1 if one else o):
                        index[(k, i, j)] = len(index)
    if not index:
        sys.exit(f"no copper found on net {a.net}")
    rows, cols, cond, tags = [], [], [], []

    def link(p, q, c, tag=None):
        rows.append(p); cols.append(q); cond.append(c); tags.append(tag)

    for (k, i, j), n in index.items():
        um = a.outer_um if k in (0, len(layers) - 1) else a.inner_um
        sheet = um * 1e-6 / RHO
        for other in ((k, i + 1, j), (k, i, j + 1)):
            if other in index:
                link(n, index[other], sheet)
    gap = 1.6e-3 / max(1, len(layers) - 1)
    for v in vias:
        x, y = v.GetPosition().x / MM / g, v.GetPosition().y / MM / g
        r = max(1, int(v.GetWidth(pcbnew.F_Cu) / MM / 2 / g))
        area = math.pi * v.GetDrill() / MM * 1e-3 * 20e-6
        rings = []
        for k in range(len(layers)):
            near = [index[(k, i, j)] for i in range(round(x) - r, round(x) + r + 1) for j in range(round(y) - r, round(y) + r + 1)
                    if (k, i, j) in index]
            if near:
                rings.append((k, near))
        for (k1, n1), (k2, n2) in zip(rings, rings[1:]):
            c = area / (RHO * gap * (k2 - k1))
            m = min(len(n1), len(n2))
            for p, q in zip(n1[:m], n2[:m]):
                link(p, q, c / m, (round(x * g, 2), round(y * g, 2), k1))

    def nodes(name):
        if name not in pads:
            sys.exit(f"{name} is not on net {a.net}; pads: {' '.join(sorted(pads))}")
        out = []
        for p in pads[name]:
            bb = p.GetBoundingBox()
            for k, lid in enumerate(layers):
                if p.IsOnLayer(lid):
                    out += [index[(k, i, j)] for i in range(int(bb.GetLeft() / MM / g), int(bb.GetRight() / MM / g) + 2)
                            for j in range(int(bb.GetTop() / MM / g), int(bb.GetBottom() / MM / g) + 2)
                            if (k, i, j) in index and p.HitTest(pcbnew.VECTOR2I(int(i * g * MM), int(j * g * MM)))]
        return out

    n = len(index)
    rows, cols, cond = np.array(rows), np.array(cols), np.array(cond)
    off = sp.coo_matrix((np.r_[cond, cond], (np.r_[rows, cols], np.r_[cols, rows])), shape=(n, n)).tocsr()
    G = sp.diags(np.asarray(off.sum(axis=1)).ravel()) - off
    current, tie = np.zeros(n), np.zeros(n)
    for s in a.source:
        tie[nodes(s)] = 1e6
    loads = {k: float(v) for k, v in (x.split("=") for x in a.load)}
    _, comp = connected_components(off, directed=False)
    fed = {comp[i] for i in np.flatnonzero(tie)}
    for name, amps in loads.items():
        at = nodes(name)
        if not any(comp[i] in fed for i in at):
            sys.exit(f"{name} is not connected to the source (if DRC says it is, use a smaller --grid)")
        at = [i for i in at if comp[i] in fed]
        current[at] += amps / len(at)
    live = np.flatnonzero([c in fed for c in comp])
    v = np.zeros(n)
    v[live] = sl.spsolve((G + sp.diags(tie)).tocsr()[live][:, live].tocsc(), current[live])

    bad = False
    for name, amps in loads.items():
        mv = 1000 * float(np.mean(v[nodes(name)]))
        bad |= mv > a.max_mv
        print(f"{a.net:12} {'+'.join(a.source)} -> {name:8} {amps:5.2f} A  {mv:6.1f} mV{'  FAIL' if mv > a.max_mv else ''}")
    per = {}
    for p, q, c, tag in zip(rows, cols, cond, tags):
        if tag:
            per[tag] = per.get(tag, 0) + abs(v[p] - v[q]) * c
    if per:
        tag, amps = max(per.items(), key=lambda kv: kv[1])
        print(f"{'':12} busiest via ({tag[0]}, {tag[1]}): {amps:.2f} A")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
