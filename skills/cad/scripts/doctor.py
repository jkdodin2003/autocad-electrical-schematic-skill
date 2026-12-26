#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
doctor.py — Zero-side-effect environment probe for AutoCAD / AutoCAD Electrical (all versions 2020–2027+).
Outputs structured JSON describing installed accoreconsole.exe, acad.exe, ACADE libraries (GB2/IEC-60617/etc.),
templates (.dwt), plotters (.pc3), .NET SDKs, and Python packages. Never installs or modifies anything.
"""
from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

try:
    import winreg  # type: ignore
except ImportError:
    winreg = None


def _year_from_path(p: Path) -> int:
    m = re.search(r"20(2\d|1\d)", str(p))
    return int(m.group(0)) if m else 0


def _probe_registry_installs() -> list[Path]:
    found: list[Path] = []
    if winreg is None:
        return found
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Autodesk\AutoCAD"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Autodesk\AutoCAD"),
    ]
    for hive, subkey in roots:
        try:
            with winreg.OpenKey(hive, subkey) as k_top:
                i = 0
                while True:
                    try:
                        rel = winreg.EnumKey(k_top, i)
                        i += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(k_top, rel) as k_rel:
                            j = 0
                            while True:
                                try:
                                    prod = winreg.EnumKey(k_rel, j)
                                    j += 1
                                except OSError:
                                    break
                                try:
                                    with winreg.OpenKey(k_rel, prod) as k_prod:
                                        for val_name in ("AcadLocation", "Location", "InstallLocation"):
                                            try:
                                                loc, _ = winreg.QueryValueEx(k_prod, val_name)
                                                if loc and Path(loc).exists():
                                                    found.append(Path(loc))
                                            except OSError:
                                                pass
                                except OSError:
                                    pass
                    except OSError:
                        pass
        except OSError:
            pass
    return found


def find_autocad_installs() -> list[dict[str, Any]]:
    candidates: list[Path] = []

    # 1. Explicit env override
    for env_key in ("ACCORECONSOLE", "ACCORECONSOLE_PATH", "AUTOCAD_DIR", "ACADE_DIR"):
        val = os.environ.get(env_key, "").strip().strip('"')
        if val:
            p = Path(val)
            if p.is_file():
                candidates.append(p.parent)
            elif p.is_dir():
                candidates.append(p)

    # 2. PATH lookup
    which_cc = shutil.which("accoreconsole.exe") or shutil.which("accoreconsole")
    if which_cc:
        candidates.append(Path(which_cc).resolve().parent)

    # 3. Registry discovery
    candidates.extend(_probe_registry_installs())

    # 4. Common install roots across all logical drives (C..G)
    patterns = [
        "Program Files/Autodesk/AutoCAD*",
        "Program Files/Autodesk/AutoCAD Electrical*",
        "Autodesk/AutoCAD*",
        "autocad*/AutoCAD*",
        "autocad*",
        "AutoCAD*",
    ]
    for drv in ("C:", "D:", "E:", "F:", "G:"):
        if not Path(drv + "/").exists():
            continue
        for pat in patterns:
            for hit in glob.glob(f"{drv}/{pat}"):
                p = Path(hit)
                if p.is_dir():
                    candidates.append(p)

    # Deduplicate by resolved lowercase path
    seen: set[str] = set()
    installs: list[dict[str, Any]] = []
    for d in candidates:
        try:
            rd = d.resolve()
        except OSError:
            continue
        key = str(rd).lower()
        if key in seen:
            continue
        cc = rd / "accoreconsole.exe"
        acad = rd / "acad.exe"
        if not cc.exists() and not acad.exists():
            continue
        seen.add(key)

        acade_dir = rd / "Acade"
        is_acade = acade_dir.is_dir() or (rd / "Acade" / "wd_load.lsp").exists()
        year = _year_from_path(rd)

        # Detect truly installed AutoCAD language packs (only real packs contain acadres.dll / AcCoreRes.dll;
        # Qt helper dirs like cs-CZ only have .qm files and are NOT full AutoCAD locales).
        locales: list[str] = []
        for sub in rd.iterdir():
            if sub.is_dir() and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", sub.name):
                if (sub / "acadres.dll").exists() or (sub / "AcCoreRes.dll").exists() or (sub / "acadficn.dll").exists():
                    locales.append(sub.name)
        if not locales:
            locales = ["zh-CN" if (rd / "zh-CN").exists() else "en-US"]
        # Prefer zh-CN / en-US ahead of other locales if multiple full packs are installed
        locales.sort(key=lambda loc: (0 if loc == "zh-CN" else 1 if loc == "en-US" else 2, loc))

        installs.append({
            "install_dir": str(rd),
            "year": year,
            "is_electrical": is_acade,
            "accoreconsole": str(cc) if cc.exists() else None,
            "acad_exe": str(acad) if acad.exists() else None,
            "acade_dir": str(acade_dir) if acade_dir.is_dir() else None,
            "has_accoremgd": (rd / "AcCoreMgd.dll").exists(),
            "has_acdbmgd": (rd / "AcDbMgd.dll").exists(),
            "locales": locales,
        })

    # Prefer Electrical + accoreconsole + newest year
    installs.sort(key=lambda x: (bool(x["accoreconsole"]), bool(x["is_electrical"]), x["year"]), reverse=True)
    return installs


def find_acade_libraries() -> list[dict[str, Any]]:
    libs: list[dict[str, Any]] = []
    roots = [
        Path(r"C:\Users\Public\Documents\Autodesk"),
        Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Documents" / "Autodesk",
    ]
    seen: set[str] = set()
    for r in roots:
        if not r.exists():
            continue
        for acade_folder in sorted(r.glob("Acade*"), reverse=True):
            lib_dir = acade_folder / "Libs"
            if not lib_dir.is_dir():
                continue
            key = str(lib_dir.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            standards: dict[str, int] = {}
            for sub in sorted(lib_dir.iterdir()):
                if sub.is_dir():
                    dwg_cnt = sum(1 for _ in sub.glob("*.dwg"))
                    if dwg_cnt > 0:
                        standards[sub.name] = dwg_cnt
            libs.append({
                "acade_folder": acade_folder.name,
                "year": _year_from_path(acade_folder),
                "libs_root": str(lib_dir.resolve()),
                "standards": standards,
            })
    return libs


def find_templates() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    if not local_app.exists():
        return results
    autodesk = local_app / "Autodesk"
    if not autodesk.exists():
        return results
    for dwt_dir in sorted(autodesk.glob("AutoCAD*/*/???/Template"), reverse=True):
        if not dwt_dir.is_dir():
            continue
        gb = sorted(f.name for f in dwt_dir.glob("ACE_GB*.dwt"))
        elec = sorted(f.name for f in dwt_dir.glob("*ELECTR*.dwt"))
        iso = sorted(f.name for f in dwt_dir.glob("acadiso*.dwt"))
        din = sorted(f.name for f in dwt_dir.glob("ACE_Din*.dwt"))
        results.append({
            "template_dir": str(dwt_dir.resolve()),
            "year": _year_from_path(dwt_dir),
            "locale": dwt_dir.parent.name,
            "ace_gb": gb,
            "acad_electrical": elec,
            "ace_din": din,
            "acadiso": iso,
        })
    return results


def find_python_capabilities() -> dict[str, Any]:
    pkgs = ["ezdxf", "pypdf", "pypdfium2", "PIL", "openpyxl", "numpy", "fitz"]
    avail = {p: (importlib.util.find_spec(p) is not None) for p in pkgs}
    return {
        "executable": sys.executable,
        "version": platform.python_version(),
        "packages": avail,
    }


def _decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8", "gbk", "cp936", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def find_dotnet_sdks() -> list[str]:
    exe = shutil.which("dotnet")
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "--list-sdks"], capture_output=True, timeout=10)
        if r.returncode == 0:
            return [ln.strip() for ln in _decode_bytes(r.stdout).splitlines() if ln.strip()]
    except Exception:
        pass
    return []


def check_running_autocad() -> list[str]:
    if platform.system() != "Windows":
        return []
    try:
        r = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq acad.exe", "/FO", "CSV", "/NH"],
            capture_output=True, timeout=8,
        )
        lines = [ln.strip() for ln in _decode_bytes(r.stdout).splitlines() if "acad.exe" in ln.lower()]
        return lines
    except Exception:
        return []


def collect_report() -> dict[str, Any]:
    installs = find_autocad_installs()
    libs = find_acade_libraries()
    templates = find_templates()
    py_info = find_python_capabilities()
    dotnet = find_dotnet_sdks()
    running_gui = check_running_autocad()

    primary = installs[0] if installs else None
    gb2_path = None
    iec_path = None
    for lb in libs:
        root = Path(lb["libs_root"])
        if not gb2_path and "gb2" in lb["standards"]:
            gb2_path = str(root / "gb2")
        if not iec_path and "iec-60617" in lb["standards"]:
            iec_path = str(root / "iec-60617")

    default_a3 = None
    default_iso = None
    for td in templates:
        troot = Path(td["template_dir"])
        if not default_a3 and "ACE_GB_a3.dwt" in td["ace_gb"]:
            default_a3 = str(troot / "ACE_GB_a3.dwt")
        if not default_iso and "acadiso.dwt" in td["acadiso"]:
            default_iso = str(troot / "acadiso.dwt")

    ready_tracks = {
        "track1_native_schematic": bool(primary and primary["accoreconsole"] and (gb2_path or iec_path)),
        "track2_template_and_revise": bool(primary and primary["accoreconsole"]),
        "track3_cabinet_and_overlay": bool(primary and primary["accoreconsole"] and py_info["packages"].get("ezdxf")),
        "pdf_visual_qa": bool(py_info["packages"].get("pypdf") and py_info["packages"].get("pypdfium2") and py_info["packages"].get("PIL")),
        "dotnet_headless_plugin": bool(primary and primary["has_accoremgd"] and primary["has_acdbmgd"] and dotnet),
    }

    return {
        "status": "ok" if primary and primary["accoreconsole"] else "degraded",
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "recommended": {
            "accoreconsole": primary["accoreconsole"] if primary else None,
            "year": primary["year"] if primary else None,
            "is_electrical": primary["is_electrical"] if primary else False,
            "locale": (primary["locales"][0] if primary and primary["locales"] else "en-US"),
            "default_dwg_version": "2007",
            "default_dwg_header": "AC1021",
            "gb2_lib": gb2_path,
            "iec60617_lib": iec_path,
            "template_gb_a3": default_a3,
            "template_acadiso": default_iso,
        },
        "ready_tracks": ready_tracks,
        "running_acad_gui_instances": len(running_gui),
        "installs": installs,
        "libraries": libs,
        "templates": templates,
        "python": py_info,
        "dotnet_sdks": dotnet,
        "headless_limitations": [
            "accoreconsole.exe cannot refresh AutoCAD Electrical desktop project database (.mdb), run automatic project-wide retag/cross-reference refresh, or execute native ACADE BOM/wire-list reports.",
            "Never invoke GUI-only APIs (AcMgd.dll, PaletteSet, Ribbon) inside accoreconsole.exe; fatal 0xC0000005 crashes occur silently unless checked with crash-marker sentinels.",
        ],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="AutoCAD / AutoCAD Electrical headless environment doctor")
    ap.add_argument("--json", action="store_true", help="Compact JSON output")
    args = ap.parse_args()
    report = collect_report()
    print(json.dumps(report, ensure_ascii=False, indent=None if args.json else 2))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
