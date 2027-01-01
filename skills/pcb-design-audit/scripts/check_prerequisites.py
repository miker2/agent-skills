#!/usr/bin/env python3
"""Gate 0: Preflight Tool & Dependency Checker for pcb-design-audit.

Probes all required and optional PCB verification tools across Linux/macOS/Windows,
prints a clean availability table with exact install instructions for anything missing,
and returns:
  - exit 0: all required AND optional tools found
  - exit 2: required tools found, one or more optional tools missing (prompt user!)
  - exit 1: one or more REQUIRED tools missing (must install before auditing!)
"""

import argparse
import glob
import json
import os
import platform
import shutil
import subprocess
import sys


def check_python_import(py_bin, mod_name):
    if not py_bin:
        return None
    try:
        r = subprocess.run(
            [py_bin, "-c", f"import {mod_name}; print(getattr({mod_name}, '__file__', 'ok'))"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=8,
        )
        if r.returncode == 0:
            return f"{py_bin} ({r.stdout.strip().splitlines()[-1]})"
    except Exception:
        pass
    return None


def check_python_imports(py_bin, mod_names):
    if not py_bin:
        return None
    joined = ", ".join(mod_names)
    try:
        r = subprocess.run(
            [py_bin, "-c", f"import {joined}; print('ok')"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=8,
        )
        if r.returncode == 0:
            return f"{py_bin} ({joined})"
    except Exception:
        pass
    return None


def find_python_candidates():
    cands = [sys.executable, shutil.which("python3")]
    venv_pcb = os.path.abspath(os.path.join(".venv-pcb", "bin", "python"))
    if os.path.isfile(venv_pcb):
        cands.append(venv_pcb)
    home = os.path.expanduser("~")
    for p in (
        os.path.join(home, "miniconda3/bin/python"),
        os.path.join(home, "anaconda3/bin/python"),
        os.path.join(home, "mambaforge/bin/python"),
    ):
        if os.path.isfile(p):
            cands.append(p)
    seen, out = set(), []
    for c in cands:
        if c and os.path.realpath(c) not in seen:
            seen.add(os.path.realpath(c))
            out.append(c)
    return out


def detect_hqdfm():
    sys_os = platform.system()
    # 1. Native Windows install locations
    if sys_os == "Windows":
        for pat in (
            r"C:\Program Files*\HQDFM*\*.exe",
            r"C:\Program Files*\NextPCB*\*.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\HQDFM*\*.exe"),
        ):
            hits = glob.glob(pat)
            if hits:
                return f"Windows Desktop ({hits[0]})"
    # 2. Check KiCad 3rd-party NextPCB / HQDFM plugin (cross-platform!)
    home = os.path.expanduser("~")
    plugin_globs = [
        os.path.join(home, ".local/share/kicad/*/3rdparty/plugins/*nextpcb*"),
        os.path.join(home, ".local/share/kicad/*/3rdparty/plugins/*hqdfm*"),
        os.path.join(home, ".local/share/kicad/*/scripting/plugins/*nextpcb*"),
        os.path.join(home, "Documents/KiCad/*/3rdparty/plugins/*nextpcb*"),
    ]
    for g in plugin_globs:
        hits = glob.glob(g)
        if hits:
            return f"KiCad Plugin ({hits[0]})"
    # 3. Check Wine HQDFM on Linux/macOS
    wine_hits = glob.glob(os.path.join(home, ".wine/drive_c/Program Files*/HQDFM*/*.exe"))
    if wine_hits:
        return f"Wine Desktop ({wine_hits[0]})"
    return None


def main():
    ap = argparse.ArgumentParser(description="Preflight tool check for pcb-design-audit")
    ap.add_argument("--json-out", help="Optional JSON output path")
    args = ap.parse_args()

    sys_os = platform.system()
    py_cands = find_python_candidates()

    checks = []

    def add(name, gate, required, found, install_hint, fallback=""):
        checks.append({
            "tool": name,
            "gate": gate,
            "required": required,
            "status": "FOUND" if found else "MISSING",
            "location": found,
            "install_hint": install_hint,
            "fallback": fallback,
        })

    # Required tools
    add("kicad-cli", "Gates 1,2,7", True, shutil.which("kicad-cli"),
        "Install KiCad 8/9/10 (Ubuntu/Debian: `sudo apt install kicad`, macOS: `brew install --cask kicad`)")
    pcbnew_loc = next((check_python_import(p, "pcbnew") for p in py_cands if check_python_import(p, "pcbnew")), None)
    add("pcbnew (Python)", "Gates 1,2,4", True, pcbnew_loc,
        "Installed automatically with KiCad (`python3-pcbnew` on Debian/Ubuntu)")

    # Optional / recommended tools
    pdrop_loc = next(
        (check_python_imports(p, ("pcbnew", "numpy", "scipy"))
         for p in py_cands if check_python_imports(p, ("pcbnew", "numpy", "scipy"))),
        None,
    )
    add("Power-Drop Solver (pcbnew+numpy+scipy)", "Gate 3A", False, pdrop_loc,
        "uv venv --python /usr/bin/python3 --system-site-packages .venv-pcb && uv pip install -p .venv-pcb numpy scipy",
        "Estimate copper drop analytically from track width/length")

    ff_loc = next((check_python_import(p, "mom") for p in py_cands if check_python_import(p, "mom")), None) or shutil.which("fieldforge-mom")
    add("FieldForge (mom)", "Gate 5", False, ff_loc,
        "Install FieldForge into a Python/conda env (e.g. `pip install fieldforge` or clone upstream repo)",
        "Use analytical microstrip/stripline impedance calculator + stackup preset check")

    ant_loc = shutil.which("si-wrapper") or shutil.which("gerber2ems") or next(
        (check_python_import(p, "gerber2ems") for p in py_cands if check_python_import(p, "gerber2ems")), None)
    add("Antmicro (si-wrapper / gerber2ems)", "Gate 5", False, ant_loc,
        "Install Antmicro gerber2ems / si-wrapper (`pip install gerber2ems` + OpenEMS)",
        "Rely on FieldForge MoM full-wave S-parameters")

    add("KiCost", "Gate 6", False, shutil.which("kicost"),
        "`pip install kicost` (or `pipx install kicost`)",
        "Verify pricing & stock directly via distributor portals / JLCPCB Parts Library")

    hq_hint = (
        "Download free Windows desktop app from nextpcb.com (HQDFM, 1,200+ DFM/DFA checks) "
        "OR install the cross-platform NextPCB KiCad Plugin via KiCad Tools -> Plugin and Content Manager"
        if sys_os == "Windows"
        else "Desktop HQDFM is Windows-only (no native Linux/macOS binary or CLI). "
             "Install the cross-platform NextPCB KiCad Plugin (KiCad Tools -> Plugin and Content Manager -> 'NextPCB') "
             "OR use HQDFM Online Gerber/KiCad Viewer via browser"
    )
    add("NextPCB HQDFM", "Gate 8", False, detect_hqdfm(), hq_hint,
        "Use HQDFM Online (`https://www.nextpcb.com/free-online-gerber-viewer.html`) via browser")

    pil_loc = next((check_python_import(p, "PIL") for p in py_cands if check_python_import(p, "PIL")), None)
    add("Pillow (PIL)", "Gate 8", False, pil_loc,
        "`pip install pillow`",
        "Inspect full-resolution 3D screenshots without zoomed crops")

    print(f"================ PCB-DESIGN-AUDIT PREREQUISITES ({sys_os}) ================")
    for c in checks:
        req_tag = "REQ" if c["required"] else "OPT"
        loc = c["location"] or f"MISSING -> {c['install_hint']}"
        print(f"  [{c['status']:7s}] ({req_tag}) {c['tool']:34s} | {c['gate']:11s} | {loc}")
    print("==========================================================================")

    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"os": sys_os, "checks": checks}, f, indent=2)

    missing_req = [c for c in checks if c["required"] and c["status"] == "MISSING"]
    missing_opt = [c for c in checks if not c["required"] and c["status"] == "MISSING"]
    if missing_req:
        print(f"\nBLOCKED: {len(missing_req)} required tool(s) missing. Prompt the user before installing.")
        sys.exit(1)
    if missing_opt:
        print(f"\nNOTICE: {len(missing_opt)} optional tool(s) missing. Prompt the user to install, use fallback, or skip.")
        sys.exit(2)
    print("\nALL TOOLS READY!")
    sys.exit(0)


if __name__ == "__main__":
    main()
