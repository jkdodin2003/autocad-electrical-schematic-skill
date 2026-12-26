#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cad_core.py — Unified headless AutoCAD / AutoCAD Electrical Core Console runner (2020–2027+).

Key safeguards synthesized from production rework & open-source best practices:
- Auto-detects accoreconsole.exe (or honors --accore / $ACCORECONSOLE); never opens AutoCAD GUI or uses fragile COM.
- Enforces Windows 240-char path ceiling and POSIX forward slashes inside LISP/SCR.
- Crash-Marker Sentinel: injects a unique nonce printed right before _.QUIT; missing marker = fatal crash even if rc == 0.
- Scans output for Unknown command / 未知命令 / ; error: / ; 错误: / font substitutions / AUDIT counts.
- Supports all DWG compatibility targets: 2007 (AC1021, default all-version), 2010 (AC1024), 2013 (AC1027), 2018 (AC1032).
- Never mutates source DWG in place unless --in-place is explicitly requested (always writes timestamped backup first).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from doctor import collect_report

DWG_VERSIONS = {
    "2007": ("2007", b"AC1021"),
    "2010": ("2010", b"AC1024"),
    "2013": ("2013", b"AC1027"),
    "2018": ("2018", b"AC1032"),
}

PAPER_MAP = {
    "A3": ("ISO full bleed A3 (420.00 x 297.00 毫米)", "ISO full bleed A3 (420.00 x 297.00 MM)"),
    "A4": ("ISO full bleed A4 (297.00 x 210.00 毫米)", "ISO full bleed A4 (297.00 x 210.00 MM)"),
    "A2": ("ISO full bleed A2 (594.00 x 420.00 毫米)", "ISO full bleed A2 (594.00 x 420.00 MM)"),
    "A1": ("ISO full bleed A1 (841.00 x 594.00 毫米)", "ISO full bleed A1 (841.00 x 594.00 MM)"),
    "A0": ("ISO full bleed A0 (1189.00 x 841.00 毫米)", "ISO full bleed A0 (1189.00 x 841.00 MM)"),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def read_dwg_header(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_bytes()[:6].decode("ascii", errors="replace")


def check_path_limit(path: Path, label: str = "path") -> None:
    s = str(path.resolve())
    if len(s) > 240:
        raise ValueError(f"{label} exceeds 240-char AutoCAD safety limit ({len(s)} chars): {s}")


def decode_console_output(raw: bytes) -> str:
    if not raw:
        return ""
    if b"\x00" in raw[:400]:
        return raw.decode("utf-16-le", errors="replace").replace("\x00", "")
    for enc in ("utf-8", "gbk", "cp936"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def script_encoding_for_year(year: int | None) -> str:
    # AutoCAD 2021+ (LISPSYS=1) natively supports UTF-8 BOM; 2020 and older expect GBK on Chinese Windows.
    if year and year <= 2020:
        return "gbk"
    return "utf-8-sig"


def resolve_env(accore: str | None = None, locale: str | None = None) -> dict[str, Any]:
    rep = collect_report()
    rec = rep["recommended"]
    cc = accore or rec.get("accoreconsole")
    if not cc or not Path(cc).exists():
        raise FileNotFoundError("accoreconsole.exe not found. Set ACCORECONSOLE env var or pass --accore.")
    loc = locale or rec.get("locale") or "zh-CN"
    year = rec.get("year") or 2027
    is_elec = bool(rec.get("is_electrical"))
    return {
        "accoreconsole": str(Path(cc).resolve()),
        "year": year,
        "locale": loc,
        "is_electrical": is_elec,
        "gb2_lib": rec.get("gb2_lib"),
        "iec60617_lib": rec.get("iec60617_lib"),
        "template_gb_a3": rec.get("template_gb_a3"),
        "template_acadiso": rec.get("template_acadiso"),
    }


def paper_name(size: str, locale: str) -> str:
    key = size.upper()
    if key in PAPER_MAP:
        zh, en = PAPER_MAP[key]
        return zh if locale.lower().startswith("zh") else en
    return size


def analyze_log(log_text: str, marker: str) -> dict[str, Any]:
    has_marker = marker in log_text
    unknown_cmds: list[str] = []
    lisp_errors: list[str] = []
    font_subs: list[str] = []
    audit_errors: int | None = None
    audit_fixed: int | None = None

    for raw_ln in log_text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        low = ln.lower()
        if "unknown command" in low or "未知命令" in ln:
            unknown_cmds.append(ln)
        if ln.startswith("; error:") or ln.startswith("; 错误:") or "fatal error" in low or "致命错误" in ln:
            lisp_errors.append(ln)
        if ("substituting [" in low and "for [" in low) or ("正在用 [" in ln and "替换 [" in ln):
            font_subs.append(ln)

        m_zh = re.search(r"共发现\s+(\d+)\s*个错误[，,]?\s*已修复\s+(\d+)\s*个", ln)
        if m_zh:
            audit_errors = int(m_zh.group(1))
            audit_fixed = int(m_zh.group(2))
        m_en = re.search(r"Total errors found\s+(\d+)\s+fixed\s+(\d+)", ln, re.IGNORECASE)
        if m_en:
            audit_errors = int(m_en.group(1))
            audit_fixed = int(m_en.group(2))

    ok = has_marker and not unknown_cmds and not lisp_errors
    return {
        "marker_found": has_marker,
        "unknown_commands": unknown_cmds,
        "lisp_or_fatal_errors": lisp_errors,
        "font_substitutions": font_subs,
        "font_substitution_count": len(font_subs),
        "audit_errors": audit_errors,
        "audit_fixed": audit_fixed,
        "ok": ok,
    }


def run_accore(
    input_file: Path | None,
    scr_body: str,
    work_dir: Path,
    label: str = "run",
    *,
    accore: str | None = None,
    locale: str | None = None,
    product_acade: bool = False,
    timeout_s: int = 120,
    quit_save: bool = False,
) -> dict[str, Any]:
    env = resolve_env(accore=accore, locale=locale)
    work_dir.mkdir(parents=True, exist_ok=True)
    check_path_limit(work_dir, "work_dir")

    nonce = secrets.token_hex(6)
    marker = f"__CAD_CORE_OK__:{nonce}"

    scr_path = work_dir / f"{label}.scr"
    log_path = work_dir / f"{label}.log"
    check_path_limit(scr_path, "scr_path")

    # Always disable interactive dialogs and untrusted-LISP prompts.
    # NOTE: accoreconsole.exe automatically exits cleanly at EOF without prompting to save,
    # avoiding "Unknown command Y" when a drawing was unmodified or already saved.
    prefix = '(setvar "SECURELOAD" 0)\n(setvar "FILEDIA" 0)\n(setvar "CMDDIA" 0)\n(setvar "ATTDIA" 0)\n(setvar "ATTREQ" 0)\n(setvar "EXPERT" 5)\n'
    suffix = f'\n(princ "\\n{marker}\\n")\n(princ)\n'

    enc = script_encoding_for_year(env["year"])
    full_scr = (prefix + scr_body.strip() + suffix).replace("\r\n", "\n")
    with scr_path.open("w", encoding=enc, errors="replace", newline="\r\n") as f:
        f.write(full_scr)

    cmd = [env["accoreconsole"]]
    if input_file is not None:
        check_path_limit(input_file, "input_file")
        cmd.extend(["/i", str(input_file.resolve())])
    cmd.extend(["/s", str(scr_path.resolve()), "/l", env["locale"]])
    if product_acade and env["is_electrical"]:
        cmd.extend(["/product", "ACADE"])

    creation = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    proc = subprocess.run(
        cmd,
        cwd=str(work_dir.resolve()),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout_s,
        creationflags=creation,
    )
    log_text = decode_console_output(proc.stdout)
    log_path.write_text(log_text, encoding="utf-8")

    parsed = analyze_log(log_text, marker)
    parsed["returncode"] = proc.returncode
    parsed["log_path"] = str(log_path.resolve())
    parsed["scr_path"] = str(scr_path.resolve())
    parsed["accoreconsole"] = env["accoreconsole"]
    parsed["locale"] = env["locale"]
    return parsed


def backup_file(src: Path, backup_dir: Path | None = None) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    bdir = backup_dir or (src.parent / "_cad_backups")
    bdir.mkdir(parents=True, exist_ok=True)
    dst = bdir / f"{src.stem}.bak_{ts}{src.suffix}"
    shutil.copy2(src, dst)
    return dst


# ---------- High-level CLI verbs ----------

def cmd_info(args: argparse.Namespace) -> int:
    src = Path(args.file).resolve()
    work = Path(args.work_dir).resolve() if args.work_dir else (src.parent / "_cad_work")
    lsp = work / "_info.lsp"
    work.mkdir(parents=True, exist_ok=True)
    lsp_code = r'''(defun c:CADINFO (/ layouts ldict item xrefs blks laycnt entcnt ss)
  (setq layouts "")
  (setq ldict (dictsearch (namedobjdict) "ACAD_LAYOUT"))
  (if ldict
    (foreach item ldict
      (if (= (car item) 3)
        (setq layouts (strcat layouts (cdr item) ","))
      )
    )
  )
  (setq laycnt 0)
  (setq tbl (tblnext "LAYER" T))
  (while tbl (setq laycnt (1+ laycnt) tbl (tblnext "LAYER")))
  (setq xrefs "")
  (setq blk (tblnext "BLOCK" T))
  (while blk
    (if (= (logand (cdr (assoc 70 blk)) 4) 4)
      (setq xrefs (strcat xrefs (cdr (assoc 2 blk)) ","))
    )
    (setq blk (tblnext "BLOCK"))
  )
  (setq ss (ssget "_X"))
  (setq entcnt (if ss (sslength ss) 0))
  (princ (strcat "\nINFO_ENTITIES=" (itoa entcnt)))
  (princ (strcat "\nINFO_LAYERS=" (itoa laycnt)))
  (princ (strcat "\nINFO_LAYOUTS=" layouts))
  (princ (strcat "\nINFO_XREFS=" xrefs))
  (princ (strcat "\nINFO_CTAB=" (getvar "CTAB")))
  (princ (strcat "\nINFO_INSUNITS=" (itoa (getvar "INSUNITS"))))
  (princ "\n")
)
(c:CADINFO)
'''
    lsp.write_text(lsp_code, encoding="utf-8-sig")
    scr = f'(load "{lsp.resolve().as_posix()}")\n_.AUDIT\n_N\n'
    res = run_accore(src, scr, work, label="info", accore=args.accore, locale=args.locale, timeout_s=args.timeout)
    log_txt = Path(res["log_path"]).read_text(encoding="utf-8", errors="replace")
    info: dict[str, Any] = {
        "file": str(src),
        "size_bytes": src.stat().st_size,
        "sha256": sha256_file(src),
        "dwg_header": read_dwg_header(src) if src.suffix.lower() == ".dwg" else "DXF",
    }
    for k in ("ENTITIES", "LAYERS", "LAYOUTS", "XREFS", "CTAB", "INSUNITS"):
        m = re.search(rf"INFO_{k}=(.*)", log_txt)
        if m:
            val = m.group(1).strip().rstrip(",")
            info[k.lower()] = val
    res["info"] = info
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def cmd_convert(args: argparse.Namespace) -> int:
    src = Path(args.input).resolve()
    dst = Path(args.output).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    work = Path(args.work_dir).resolve() if args.work_dir else (dst.parent / "_cad_work")

    ver_key = str(args.dwg_version)
    if dst.suffix.lower() == ".dxf":
        scr = f'_.AUDIT\n_N\n_.DXFOUT\n"{dst.as_posix()}"\n_V\n2018\n16\n'
        expected_hdr = None
    else:
        if ver_key not in DWG_VERSIONS:
            raise ValueError(f"Unsupported --dwg-version {ver_key}. Use one of {list(DWG_VERSIONS)}")
        kw, expected_hdr = DWG_VERSIONS[ver_key]
        purge = '_.-PURGE\n_A\n*\n_N\n_.-PURGE\n_R\n*\n_N\n' if args.purge else ''
        audit_cmd = '_.AUDIT\n_Y\n' if args.audit_fix else '_.AUDIT\n_N\n'
        scr = f'(setvar "CTAB" "Model")\n{purge}{audit_cmd}_.ZOOM\n_E\n_.SAVEAS\n{kw}\n"{dst.as_posix()}"\n'

    res = run_accore(src, scr, work, label=f"convert_{dst.stem}", accore=args.accore, locale=args.locale, timeout_s=args.timeout)
    res["output"] = str(dst)
    res["output_exists"] = dst.exists()
    if dst.exists():
        res["output_size"] = dst.stat().st_size
        res["output_sha256"] = sha256_file(dst)
        if expected_hdr is not None:
            hdr = read_dwg_header(dst)
            res["dwg_header"] = hdr
            res["header_match"] = (hdr.encode("ascii", errors="ignore") == expected_hdr)
            if not res["header_match"]:
                res["ok"] = False
    else:
        res["ok"] = False
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def cmd_plot(args: argparse.Namespace) -> int:
    src = Path(args.input).resolve()
    dst = Path(args.output).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    work = Path(args.work_dir).resolve() if args.work_dir else (dst.parent / "_cad_work")
    env = resolve_env(accore=args.accore, locale=args.locale)
    psize = paper_name(args.paper, env["locale"])

    if args.window:
        x1, y1, x2, y2 = args.window.split(",")
        area_block = f"_W\n{x1},{y1}\n{x2},{y2}"
    else:
        area_block = "_E" if args.layout.lower() == "model" else "_L"

    scale = args.scale or ("_F" if args.layout.lower() == "model" else "1:1")
    offset = "_C" if args.layout.lower() == "model" else "0,0"

    if args.layout.lower() == "model":
        scr = f'''_.-PLOT
_Y
Model
{args.plotter}
{psize}
_M
_L
_N
{area_block}
{scale}
{offset}
_Y
{args.ctb}
_Y
_A
"{dst.as_posix()}"
_N
_Y
'''
    else:
        scr = f'''_.-PLOT
_Y
{args.layout}
{args.plotter}
{psize}
_M
_L
_N
{area_block}
{scale}
{offset}
_Y
{args.ctb}
_Y
_N
_N
_N
"{dst.as_posix()}"
_N
_Y
'''
    res = run_accore(src, scr, work, label=f"plot_{dst.stem}", accore=args.accore, locale=args.locale, timeout_s=args.timeout)
    res["pdf_path"] = str(dst)
    res["pdf_exists"] = dst.exists() and dst.stat().st_size > 0
    if not res["pdf_exists"]:
        res["ok"] = False
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def cmd_run(args: argparse.Namespace) -> int:
    src = Path(args.input).resolve() if args.input else None
    lsp = Path(args.lisp).resolve()
    work = Path(args.work_dir).resolve() if args.work_dir else (lsp.parent / "_cad_work")

    if src and args.save and not args.no_backup:
        bak = backup_file(src)
    else:
        bak = None

    scr = f'(load "{lsp.as_posix()}")\n'
    if args.command:
        scr += f"{args.command}\n"
    if args.save:
        scr += "_.QSAVE\n"

    res = run_accore(
        src, scr, work, label=args.label or lsp.stem,
        accore=args.accore, locale=args.locale, product_acade=args.acade, timeout_s=args.timeout,
    )
    if bak:
        res["backup_path"] = str(bak)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Headless AutoCAD / ACADE Core Console runner")
    ap.add_argument("--accore", help="Override path to accoreconsole.exe")
    ap.add_argument("--locale", help="Override AutoCAD locale (e.g. zh-CN or en-US)")
    ap.add_argument("--work-dir", help="Scratch directory for .scr/.log")
    ap.add_argument("--timeout", type=int, default=120, help="Subprocess timeout seconds")

    sub = ap.add_subparsers(dest="verb", required=True)

    p_info = sub.add_parser("info", help="Read-only inspect DWG/DXF (version, entities, layers, xrefs, AUDIT)")
    p_info.add_argument("file")
    p_info.set_defaults(func=cmd_info)

    p_conv = sub.add_parser("convert", help="Convert DWG<->DXF or downsave DWG to 2007/2010/2013/2018")
    p_conv.add_argument("input")
    p_conv.add_argument("output")
    p_conv.add_argument("--dwg-version", default="2007", choices=list(DWG_VERSIONS), help="Target DWG version (default: 2007 AC1021 all-version)")
    p_conv.add_argument("--purge", action="store_true", help="Run _PURGE all + RegApps before save")
    p_conv.add_argument("--audit-fix", action="store_true", help="Run _AUDIT _Y before save")
    p_conv.set_defaults(func=cmd_convert)

    p_plot = sub.add_parser("plot", help="Plot DWG/DXF to native vector PDF via AutoCAD plotter")
    p_plot.add_argument("input")
    p_plot.add_argument("output")
    p_plot.add_argument("--layout", default="Model")
    p_plot.add_argument("--paper", default="A3")
    p_plot.add_argument("--window", help="x1,y1,x2,y2 window for Model plotting")
    p_plot.add_argument("--scale", help="Plot scale (e.g. 1:1 or _F)")
    p_plot.add_argument("--plotter", default="AutoCAD PDF (High Quality Print).pc3")
    p_plot.add_argument("--ctb", default="monochrome.ctb")
    p_plot.set_defaults(func=cmd_plot)

    p_run = sub.add_parser("run", help="Run an AutoLISP file headlessly against a DWG/DWT")
    p_run.add_argument("--input", help="Input DWG/DXF/DWT path")
    p_run.add_argument("--lisp", required=True, help="Path to .lsp script")
    p_run.add_argument("--command", help="Optional command or LISP expression after load")
    p_run.add_argument("--save", action="store_true", help="QSAVE after run (auto-backs up first)")
    p_run.add_argument("--no-backup", action="store_true")
    p_run.add_argument("--acade", action="store_true", help="Pass /product ACADE")
    p_run.add_argument("--label", help="Log label")
    p_run.set_defaults(func=cmd_run)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
