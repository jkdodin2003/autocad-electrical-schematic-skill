#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
probe_symbols.py — "Probe before drawing": inspects real AutoCAD Electrical native symbol blocks
(GB2 / IEC-60617 / custom library) and title blocks inside accoreconsole.exe to extract exact
connection pin coordinates (X1TERM01, X2TERM01, X4TERM01, X8TERM01...) and attribute tags.
Never guess pin offsets or block attribute names!
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from cad_core import resolve_env, run_accore


def probe_symbols(
    symbols: list[str],
    standard: str = "gb2",
    template: str | None = None,
    work_dir: Path | None = None,
    accore: str | None = None,
    locale: str | None = None,
) -> dict[str, Any]:
    env = resolve_env(accore=accore, locale=locale)
    lib_dir = env["gb2_lib"] if standard.lower() == "gb2" else env["iec60617_lib"]
    if not lib_dir:
        raise FileNotFoundError(f"Library for standard '{standard}' not found on this machine.")
    lib_posix = Path(lib_dir).resolve().as_posix().rstrip("/") + "/"
    tpl = Path(template) if template else Path(env["template_gb_a3"] or env["template_acadiso"])
    work = (work_dir or Path.cwd() / "_cad_probe").resolve()
    work.mkdir(parents=True, exist_ok=True)

    # Filter symbols that actually exist in library
    existing = [s for s in symbols if (Path(lib_dir) / f"{s}.dwg").exists()]
    missing = [s for s in symbols if s not in existing]

    lsp_lines = [
        f'(setq *sym-dir* "{lib_posix}")',
        '(defun probe-sym (nm / fp en an ad tag pt txt res)',
        '  (setq fp (strcat *sym-dir* nm ".dwg"))',
        '  (command "_.-INSERT" fp (list 0.0 0.0) 1.0 1.0 0.0)',
        '  (setq en (entlast) res "")',
        '  (if (and en (= (cdr (assoc 66 (entget en))) 1))',
        '    (progn',
        '      (setq an (entnext en))',
        '      (while (and an (/= (cdr (assoc 0 (setq ad (entget an)))) "SEQEND"))',
        '        (setq tag (cdr (assoc 2 ad)) pt (cdr (assoc 10 ad)))',
        '        (setq res (strcat res tag "@" (rtos (car pt) 2 3) "," (rtos (cadr pt) 2 3) ";"))',
        '        (setq an (entnext an))',
        '      )',
        '    )',
        '  )',
        '  (princ (strcat "\\nPROBED_SYM|" nm "|" res))',
        '  (if en (entdel en))',
        ')',
        '(defun probe-titleblocks (/ ss i en bname an ad tag pt res)',
        '  (setq ss (ssget "_X" \'((0 . "INSERT"))))',
        '  (if ss (progn (setq i 0)',
        '    (while (< i (sslength ss))',
        '      (setq en (ssname ss i) bname (cdr (assoc 2 (entget en))) res "")',
        '      (if (= (cdr (assoc 66 (entget en))) 1)',
        '        (progn (setq an (entnext en))',
        '          (while (and an (/= (cdr (assoc 0 (setq ad (entget an)))) "SEQEND"))',
        '            (setq tag (cdr (assoc 2 ad)) pt (cdr (assoc 10 ad)))',
        '            (setq res (strcat res tag "@" (rtos (car pt) 2 2) "," (rtos (cadr pt) 2 2) ";"))',
        '            (setq an (entnext an))',
        '          )',
        '          (princ (strcat "\\nPROBED_BLK|" bname "|" res))',
        '        )',
        '      )',
        '      (setq i (1+ i))',
        '    )',
        '  ))',
        ')',
        '(probe-titleblocks)',
    ]
    for s in existing:
        lsp_lines.append(f'(probe-sym "{s}")')

    lsp_path = work / "probe_symbols.lsp"
    lsp_path.write_text("\n".join(lsp_lines) + "\n", encoding="utf-8-sig")

    res = run_accore(
        tpl,
        f'(load "{lsp_path.as_posix()}")\n',
        work,
        label=f"probe_{standard}",
        accore=accore,
        locale=locale,
    )
    log_text = Path(res["log_path"]).read_text(encoding="utf-8", errors="replace")

    probed_syms: dict[str, dict[str, Any]] = {}
    template_blocks: dict[str, dict[str, list[float]]] = {}

    for ln in log_text.splitlines():
        m = re.match(r"PROBED_SYM\|([^|]+)\|(.*)", ln.strip())
        if m:
            nm, raw = m.group(1), m.group(2)
            pins: dict[str, list[float]] = {}
            attrs: dict[str, list[float]] = {}
            for item in raw.split(";"):
                if "@" not in item:
                    continue
                tag, coords = item.split("@", 1)
                x_s, y_s = coords.split(",", 1)
                xy = [float(x_s), float(y_s)]
                if re.match(r"^X[1248]TERM", tag, re.IGNORECASE):
                    pins[tag] = xy
                else:
                    attrs[tag] = xy
            probed_syms[nm] = {"pins": pins, "attrs": attrs}
        m2 = re.match(r"PROBED_BLK\|([^|]+)\|(.*)", ln.strip())
        if m2:
            bn, raw = m2.group(1), m2.group(2)
            amap: dict[str, list[float]] = {}
            for item in raw.split(";"):
                if "@" not in item:
                    continue
                tag, coords = item.split("@", 1)
                x_s, y_s = coords.split(",", 1)
                amap[tag] = [float(x_s), float(y_s)]
            template_blocks[bn] = amap

    return {
        "ok": res["ok"],
        "standard": standard,
        "lib_dir": lib_dir,
        "template": str(tpl),
        "missing_symbols": missing,
        "symbols": probed_syms,
        "template_blocks": template_blocks,
        "log_path": res["log_path"],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Probe real pin coordinates & attributes from local ACADE symbol library")
    ap.add_argument("--standard", default="gb2", choices=["gb2", "iec-60617"])
    ap.add_argument("--symbols", nargs="+", default=["VCB1", "VMS1", "VCR1", "VPB11", "VPB12", "VPB12ML", "VLT1G", "VFU1", "VMO13", "HT0002", "VDS11"])
    ap.add_argument("--template", help="Optional .dwt template to inspect titleblock attributes")
    ap.add_argument("--work-dir", help="Scratch directory")
    ap.add_argument("--out", help="Write JSON output to file")
    args = ap.parse_args()

    out = probe_symbols(args.symbols, standard=args.standard, template=args.template, work_dir=Path(args.work_dir) if args.work_dir else None)
    txt = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(txt, encoding="utf-8")
    print(txt)
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
