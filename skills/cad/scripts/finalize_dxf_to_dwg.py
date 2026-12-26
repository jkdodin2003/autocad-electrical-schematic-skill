#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
finalize_dxf_to_dwg.py — Track 3 Native Finalizer (ezdxf DXF -> Genuine AutoCAD TrustedDWG + Vector PDF).

Solves real-world pitfalls across industrial cabinet layouts, high-power distribution panels, and architectural overlay projects:
1. Rebuilds TrueType Chinese font (SimHei / SimSun) alignment caches natively inside AutoCAD so text never shifts.
2. Strips EZDXF_META dictionary so the binary DWG carries zero third-party generator fingerprints.
3. Optionally creates locked Paper Space layouts (A3/A2/A1/A4) with exact scale viewports and plots native vector PDFs.
4. Deletes default empty Layout1, switches back to Model Space (so the client opens directly on editable geometry!),
   runs _PURGE (All + RegApps) + _AUDIT _Y + _ZOOM _E, and saves genuine TrustedDWG in 2007 (AC1021, all-version default)
   or 2010/2013/2018.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from cad_core import DWG_VERSIONS, paper_name, read_dwg_header, resolve_env, run_accore

PAPER_DIMS_MM = {
    "A4": (297.0, 210.0),
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
    "A0": (1189.0, 841.0),
}


def finalize_dxf(
    dxf_in: Path,
    dwg_out: Path,
    *,
    pdf_out: Path | None = None,
    sheets_meta: list[dict[str, Any]] | None = None,
    dwg_version: str = "2007",
    paper: str = "A3",
    ctb: str = "acad.ctb",
    plotter: str = "DWG To PDF.pc3",
    text_styles: list[str] | None = None,
    ttf_font: str = "simhei.ttf",
    dimstyle: str | None = None,
    work_dir: Path | None = None,
    accore: str | None = None,
    locale: str | None = None,
    pdf_title: str = "",
) -> dict[str, Any]:
    if dwg_version not in DWG_VERSIONS:
        raise ValueError(f"Unsupported dwg_version={dwg_version}")
    ver_kw, expected_hdr = DWG_VERSIONS[dwg_version]

    dxf_in = dxf_in.resolve()
    dwg_out = dwg_out.resolve()
    dwg_out.parent.mkdir(parents=True, exist_ok=True)
    if dwg_out.exists():
        dwg_out.unlink()

    work = (work_dir or (dwg_out.parent / "_cad_finalize_work")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    pdf_parts_dir = work / "pdf_parts"
    pdf_parts_dir.mkdir(parents=True, exist_ok=True)

    env = resolve_env(accore=accore, locale=locale)
    psize = paper_name(paper, env["locale"])
    pw, ph = PAPER_DIMS_MM.get(paper.upper(), (420.0, 297.0))
    max_w, max_h = pw - 12.0, ph - 12.0

    styles = text_styles or ["HZ", "Standard"]
    lsp_lines = [
        "(defun cad-has-layout (nm / d)",
        '  (setq d (dictsearch (namedobjdict) "ACAD_LAYOUT"))',
        "  (and d (dictsearch (cdr (assoc -1 d)) nm))",
        ")",
        "(defun cad-set-style (st font wf)",
        '  (command "_.-STYLE" st font "0" wf "0" "N" "N")',
        ")",
        "(defun c:CAD_FINALIZE ( / ss_vp)",
        '  (setvar "CMDECHO" 0)',
        '  (setvar "FILEDIA" 0)',
        '  (setvar "EXPERT" 5)',
        '  (setvar "TILEMODE" 1)',
        "  ;; 1. Force AutoCAD to rebuild TrueType alignment caches natively (prevents ezdxf text drift)",
    ]
    for st in styles:
        lsp_lines.append(f'  (cad-set-style "{st}" "simplex.shx" "0.85")')
        lsp_lines.append(f'  (cad-set-style "{st}" "{ttf_font}" "1.0")')
    lsp_lines.append(f'  (setvar "TEXTSTYLE" "{styles[0]}")')
    if dimstyle:
        lsp_lines.append(f'  (if (tblsearch "DIMSTYLE" "{dimstyle}") (command "_.-DIMSTYLE" "_R" "{dimstyle}"))')
    lsp_lines.extend([
        '  ;; 2. Scrub ezdxf metadata dictionary',
        '  (if (dictsearch (namedobjdict) "EZDXF_META") (dictremove (namedobjdict) "EZDXF_META"))',
        '  (command "_.REGENALL")',
    ])

    pdf_parts: list[Path] = []
    if sheets_meta:
        for idx, sh in enumerate(sheets_meta, 1):
            tab = str(sh.get("tab") or f"Sheet_{idx:02d}")
            bx, by, bw, bh = [float(v) for v in sh["bbox"]]
            pad_x, pad_y = bw * 0.012, bh * 0.012
            wx1, wy1, wx2, wy2 = bx - pad_x, by - pad_y, bx + bw + pad_x, by + bh + pad_y
            ww, wh = wx2 - wx1, wy2 - wy1
            denom = sh.get("scale_denom")
            scale = (1.0 / float(denom)) if denom else min(max_w / ww, max_h / wh)
            vp_w, vp_h = ww * scale, wh * scale
            vx1, vy1 = (pw - vp_w) / 2.0, (ph - vp_h) / 2.0
            vx2, vy2 = vx1 + vp_w, vy1 + vp_h
            wcx, wcy = (wx1 + wx2) / 2.0, (wy1 + wy2) / 2.0

            lsp_lines.extend([
                f'  ;; --- Layout {idx}: {tab} ---',
                f'  (command "_.-LAYOUT" "_N" "{tab}")',
                f'  (command "_.-LAYOUT" "_S" "{tab}")',
                f'  (setq ss_vp (ssget "_X" (list (cons 0 "VIEWPORT") (cons 410 "{tab}") (cons -4 ">") (cons 69 1))))',
                '  (if ss_vp (command "_.ERASE" ss_vp ""))',
                f'  (command "_.-PLOT" "Y" "" "{plotter}" "{psize}" "M" "L" "N" "L" "1:1" "0,0" "Y" "{ctb}" "Y" "N" "N" "N" "N" "Y" "N")',
                '  (setvar "CLAYER" "0")',
                f'  (command "_.MVIEW" (list {vx1:.4f} {vy1:.4f}) (list {vx2:.4f} {vy2:.4f}))',
                '  (command "_.MSPACE")',
                f'  (command "_.ZOOM" "_C" (list {wcx:.4f} {wcy:.4f}) {wh:.4f})',
                '  (command "_.PSPACE")',
                '  (command "_.MVIEW" "_L" "_ON" "_ALL" "")',
                '  (command "_.ZOOM" "_E")',
            ])
            if pdf_out is not None:
                p_part = (pdf_parts_dir / f"sheet_{idx:02d}.pdf").resolve()
                if p_part.exists():
                    p_part.unlink()
                pdf_parts.append(p_part)
                lsp_lines.append(
                    f'  (command "_.-PLOT" "Y" "" "{plotter}" "{psize}" "M" "L" "N" "L" "1:1" "0,0" "Y" "{ctb}" "Y" "N" "N" "N" "{p_part.as_posix()}" "Y" "Y")'
                )
        lsp_lines.append('  (if (cad-has-layout "Layout1") (command "_.-LAYOUT" "_D" "Layout1"))')
        lsp_lines.append('  (if (cad-has-layout "Layout2") (command "_.-LAYOUT" "_D" "Layout2"))')
    elif pdf_out is not None:
        # Single-sheet Model Space plot
        p_part = (pdf_parts_dir / "model.pdf").resolve()
        if p_part.exists():
            p_part.unlink()
        pdf_parts.append(p_part)
        lsp_lines.extend([
            '  (setvar "CTAB" "Model")',
            '  (command "_.ZOOM" "_E")',
            f'  (command "_.-PLOT" "Y" "Model" "{plotter}" "{psize}" "M" "L" "N" "E" "F" "C" "Y" "{ctb}" "Y" "A" "{p_part.as_posix()}" "N" "Y")',
        ])

    lsp_lines.extend([
        '  ;; 3. Always return to Model Space, purge unused & RegApps, audit, zoom extents',
        '  (setvar "CTAB" "Model")',
        '  (setvar "CLAYER" "0")',
        '  (command "_.-PURGE" "_A" "*" "_N")',
        '  (command "_.-PURGE" "_A" "*" "_N")',
        '  (command "_.-PURGE" "_R" "*" "_N")',
        '  (command "_.AUDIT" "_Y")',
        '  (command "_.ZOOM" "_E")',
        '  (command "_.REGENALL")',
        "  (princ)",
        ")",
    ])

    lsp_path = work / "cad_finalize.lsp"
    lsp_path.write_text("\n".join(lsp_lines) + "\n", encoding="utf-8-sig")

    # Run _.SAVEAS at top-level in .scr (calling SAVEAS inside defun c:... cancels trailing .scr lines in accoreconsole)
    res = run_accore(
        dxf_in,
        f'(load "{lsp_path.as_posix()}")\nCAD_FINALIZE\n_.SAVEAS\n{ver_kw}\n"{dwg_out.as_posix()}"\n',
        work,
        label=f"finalize_{dwg_out.stem}",
        accore=env["accoreconsole"],
        locale=env["locale"],
        timeout_s=180,
    )

    merged_pdf_ok = True
    if pdf_out is not None:
        pdf_out = pdf_out.resolve()
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        if pdf_out.exists():
            pdf_out.unlink()
        if pdf_parts and all(p.exists() and p.stat().st_size > 0 for p in pdf_parts):
            from pypdf import PdfReader, PdfWriter
            writer = PdfWriter()
            for p in pdf_parts:
                reader = PdfReader(str(p))
                for page in reader.pages:
                    writer.add_page(page)
            writer.add_metadata({
                "/Title": pdf_title or dwg_out.stem,
                "/Creator": "AutoCAD Electrical",
                "/Producer": "Autodesk DWG To PDF",
            })
            with pdf_out.open("wb") as f:
                writer.write(f)
        else:
            merged_pdf_ok = False

    hdr = read_dwg_header(dwg_out) if dwg_out.exists() else ""
    ok = (
        res["ok"]
        and dwg_out.exists()
        and hdr.encode("ascii", errors="ignore") == expected_hdr
        and merged_pdf_ok
    )
    return {
        "ok": ok,
        "dwg_out": str(dwg_out),
        "dwg_header": hdr,
        "dwg_size": dwg_out.stat().st_size if dwg_out.exists() else 0,
        "pdf_out": str(pdf_out) if pdf_out else None,
        "pdf_parts": [str(p) for p in pdf_parts],
        "console": res,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Finalize ezdxf DXF into genuine all-version AutoCAD TrustedDWG + native PDF")
    ap.add_argument("dxf_in", help="Source DXF path")
    ap.add_argument("dwg_out", help="Destination DWG path")
    ap.add_argument("--pdf-out", help="Optional merged native vector PDF path")
    ap.add_argument("--sheets-json", help="Optional JSON file with {'sheets': [{'tab':..., 'bbox':[x,y,w,h], 'scale_denom':20}]}")
    ap.add_argument("--dwg-version", default="2007", choices=list(DWG_VERSIONS), help="Default 2007 (AC1021) for full-version compatibility")
    ap.add_argument("--paper", default="A3")
    ap.add_argument("--ctb", default="acad.ctb")
    ap.add_argument("--plotter", default="DWG To PDF.pc3")
    ap.add_argument("--styles", nargs="+", default=["HZ", "Standard"])
    ap.add_argument("--ttf", default="simhei.ttf")
    ap.add_argument("--dimstyle", help="Optional active DIMSTYLE name")
    ap.add_argument("--work-dir", help="Scratch folder")
    args = ap.parse_args()

    sheets_meta = None
    if args.sheets_json:
        data = json.loads(Path(args.sheets_json).read_text(encoding="utf-8"))
        sheets_meta = data["sheets"] if isinstance(data, dict) else data

    out = finalize_dxf(
        Path(args.dxf_in),
        Path(args.dwg_out),
        pdf_out=Path(args.pdf_out) if args.pdf_out else None,
        sheets_meta=sheets_meta,
        dwg_version=args.dwg_version,
        paper=args.paper,
        ctb=args.ctb,
        plotter=args.plotter,
        text_styles=args.styles,
        ttf_font=args.ttf,
        dimstyle=args.dimstyle,
        work_dir=Path(args.work_dir) if args.work_dir else None,
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
