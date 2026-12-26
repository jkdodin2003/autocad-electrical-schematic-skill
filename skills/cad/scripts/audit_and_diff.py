#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
audit_and_diff.py — Four-Gate Evidence Verifier & Semantic Diff Engine.

Subcommands:
  audit-dwg   : Gate A + B — Reopens saved DWG in accoreconsole (read-only AUDIT + DXFOUT), checks header,
                binary provenance (0 ezdxf traces), 0 font substitutions, 0 AUDIT errors, geometric text overlap,
                text-on-line collision, out-of-bounds, wire/pin topology, WDP consistency, and residue blacklist.
  diff        : Gate C — Semantic DXF diff filtering out AutoCAD noise (handle renumbering, viewport IDs,
                anonymous block renames) and listing exact text/attribute/geometry additions, removals, and moves.
  pack-check  : Gate D — Verifies customer delivery folder or ZIP for forbidden files (.py/.lsp/.scr/.log/.bak/README/AI),
                PDF readability & clean metadata, and optionally renders PNG previews for visual QA.
  check-wdp   : Verifies WDP/AEPX manifest parity (0 missing DWGs, 0 duplicates, 0 absolute paths).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

import ezdxf

from cad_core import DWG_VERSIONS, read_dwg_header, run_accore, sha256_file

DEFAULT_AI_BLACKLIST = [
    "codex", "claude", "antigravity", "hermes", "chatgpt", "openai", "deepseek",
    "ai生成", "由ai", "ezdxf", "lorem ipsum",
]

FORBIDDEN_DELIVERY_EXTS = {
    ".py", ".pyc", ".lsp", ".scr", ".log", ".bak", ".dwl", ".dwl2",
    ".tmp", ".cs", ".csproj", ".sln", ".ps1", ".sh", ".bat", ".json", ".jsonl",
}

FORBIDDEN_DELIVERY_NAMES = {
    "readme.md", "handoff.md", "blockers.md", "decision_log.md", "audit", "quote", "报价", "聊天", "断点",
}


# ---------- Geometry helpers ----------

def _estimate_text_bbox(x: float, y: float, text: str, h: float, halign: int = 0, valign: int = 0, rot_deg: float = 0.0) -> tuple[float, float, float, float]:
    width = 0.0
    for ch in text:
        width += h * (0.92 if ord(ch) > 127 else 0.55)
    width = max(width, h * 0.4)
    if halign in (1, 4):  # center / middle
        x0, x1 = x - width / 2.0, x + width / 2.0
    elif halign == 2:  # right
        x0, x1 = x - width, x
    else:
        x0, x1 = x, x + width

    if valign == 2 or halign == 4:  # middle
        y0, y1 = y - h * 0.48, y + h * 0.48
    elif valign == 3:  # top
        y0, y1 = y - h * 0.95, y
    else:  # baseline / bottom
        y0, y1 = y, y + h * 0.95

    if abs(rot_deg % 180.0) > 15.0:
        # Rotate corners around (x, y)
        rad = math.radians(rot_deg)
        c, s = math.cos(rad), math.sin(rad)
        corners = []
        for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            rx = x + (px - x) * c - (py - y) * s
            ry = y + (px - x) * s + (py - y) * c
            corners.append((rx, ry))
        return (
            min(p[0] for p in corners), min(p[1] for p in corners),
            max(p[0] for p in corners), max(p[1] for p in corners),
        )
    return (x0, y0, x1, y1)


def _overlap_ratio(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    if ix <= 0.0 or iy <= 0.0:
        return 0.0
    inter = ix * iy
    area_a = max((a[2] - a[0]) * (a[3] - a[1]), 1e-6)
    area_b = max((b[2] - b[0]) * (b[3] - b[1]), 1e-6)
    return inter / min(area_a, area_b)


def _seg_pierces_box(x1: float, y1: float, x2: float, y2: float, box: tuple[float, float, float, float]) -> bool:
    bx0, by0, bx1, by1 = box
    # Shrink by 14% to ignore intentional baseline/border touches
    dx = (bx1 - bx0) * 0.14
    dy = (by1 - by0) * 0.14
    x0, y0, x_max, y_max = bx0 + dx, by0 + dy, bx1 - dx, by1 - dy
    if x_max <= x0 or y_max <= y0:
        return False
    if max(x1, x2) <= x0 or min(x1, x2) >= x_max or max(y1, y2) <= y0 or min(y1, y2) >= y_max:
        return False
    # Liang-Barsky clipping
    ddx, ddy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-ddx, x1 - x0), (ddx, x_max - x1), (-ddy, y1 - y0), (ddy, y_max - y1)):
        if abs(p) < 1e-9:
            if q < 0:
                return False
        else:
            r = q / p
            if p < 0:
                if r > t1:
                    return False
                t0 = max(t0, r)
            else:
                if r < t0:
                    return False
                t1 = min(t1, r)
    return t0 < t1


def inspect_dxf_geometry(
    dxf_path: Path,
    *,
    frame_bbox: tuple[float, float, float, float] | None = None,
    blacklist: list[str] | None = None,
    overlap_thresh: float = 0.18,
    ignore_layers_for_collision: set[str] | None = None,
) -> dict[str, Any]:
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    ignore_coll = {l.upper() for l in (ignore_layers_for_collision or {"DEFPOINTS", "GRID", "FRAME", "TITLE"})}
    terms = [t.lower() for t in (blacklist if blacklist is not None else DEFAULT_AI_BLACKLIST)]

    texts: list[dict[str, Any]] = []
    segments: list[tuple[float, float, float, float, str]] = []
    wire_endpoints: list[tuple[float, float, str]] = []
    pin_points: list[tuple[float, float, str]] = []
    residue_hits: list[dict[str, Any]] = []
    out_of_bounds: list[dict[str, Any]] = []
    entity_counts: Counter[str] = Counter()
    unresolved_images: list[str] = []

    # Check IMAGEDEF external paths
    for obj in doc.objects:
        if obj.dxftype() == "IMAGEDEF":
            fn = getattr(obj.dxf, "filename", "")
            if fn and not Path(fn).exists():
                unresolved_images.append(fn)

    for e in msp:
        et = e.dxftype()
        entity_counts[et] += 1
        lay = str(getattr(e.dxf, "layer", "0"))

        if et == "TEXT":
            txt = (e.dxf.text or "").strip()
            if not txt:
                continue
            h = float(e.dxf.height or 2.5)
            halign = int(getattr(e.dxf, "halign", 0) or 0)
            valign = int(getattr(e.dxf, "valign", 0) or 0)
            pt = e.dxf.align_point if (halign != 0 or valign != 0) and e.dxf.hasattr("align_point") else e.dxf.insert
            rot = float(getattr(e.dxf, "rotation", 0.0) or 0.0)
            bb = _estimate_text_bbox(pt.x, pt.y, txt, h, halign, valign, rot)
            texts.append({"handle": e.dxf.handle, "layer": lay, "text": txt, "bbox": bb})
            for kw in terms:
                if kw in txt.lower():
                    residue_hits.append({"handle": e.dxf.handle, "layer": lay, "keyword": kw, "text": txt})
            if frame_bbox and (bb[0] < frame_bbox[0] - 1.0 or bb[1] < frame_bbox[1] - 1.0 or bb[2] > frame_bbox[2] + 1.0 or bb[3] > frame_bbox[3] + 1.0):
                out_of_bounds.append({"handle": e.dxf.handle, "type": "TEXT", "text": txt, "bbox": [round(v, 2) for v in bb]})

        elif et == "MTEXT":
            txt = e.plain_text().strip()
            if not txt:
                continue
            for kw in terms:
                if kw in txt.lower():
                    residue_hits.append({"handle": e.dxf.handle, "layer": lay, "keyword": kw, "text": txt[:120]})

        elif et == "LINE":
            p1, p2 = e.dxf.start, e.dxf.end
            if lay.upper() not in ignore_coll:
                segments.append((p1.x, p1.y, p2.x, p2.y, lay))
            if any(k in lay.upper() for k in ("WIRE", "E-WIRE", "E-POWER", "接线")):
                wire_endpoints.append((p1.x, p1.y, lay))
                wire_endpoints.append((p2.x, p2.y, lay))

        elif et == "LWPOLYLINE":
            pts = list(e.get_points("xy"))
            for a, b in zip(pts[:-1], pts[1:]):
                if lay.upper() not in ignore_coll:
                    segments.append((a[0], a[1], b[0], b[1], lay))
            if e.closed and len(pts) >= 2 and lay.upper() not in ignore_coll:
                segments.append((pts[-1][0], pts[-1][1], pts[0][0], pts[0][1], lay))

        elif et == "INSERT":
            bname = e.dxf.name
            for att in e.attribs:
                tag = (att.dxf.tag or "").upper()
                val = (att.dxf.text or "").strip()
                if re.match(r"^X[1248]TERM", tag):
                    pt = att.dxf.insert
                    pin_points.append((pt.x, pt.y, f"{bname}:{tag}"))
                if val:
                    for kw in terms:
                        if kw in val.lower():
                            residue_hits.append({"handle": att.dxf.handle, "block": bname, "tag": tag, "keyword": kw, "text": val})

    # Text-text overlaps
    text_overlaps: list[dict[str, Any]] = []
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            r = _overlap_ratio(texts[i]["bbox"], texts[j]["bbox"])
            if r >= overlap_thresh:
                text_overlaps.append({
                    "a": texts[i]["text"], "b": texts[j]["text"],
                    "ratio": round(r, 3),
                    "handles": [texts[i]["handle"], texts[j]["handle"]],
                })

    # Text-on-line collisions
    text_line_hits: list[dict[str, Any]] = []
    for t in texts:
        if t["layer"].upper() in ignore_coll:
            continue
        for x1, y1, x2, y2, slay in segments:
            if _seg_pierces_box(x1, y1, x2, y2, t["bbox"]):
                text_line_hits.append({
                    "handle": t["handle"], "text": t["text"],
                    "text_layer": t["layer"], "line_layer": slay,
                })
                break

    # Wire-endpoint connectivity check (dangling wire endpoints not touching another wire end or symbol pin)
    dangling_wire_ends = 0
    if wire_endpoints:
        tol = 0.6
        for idx, (wx, wy, _lay) in enumerate(wire_endpoints):
            connected = False
            for jdx, (ox, oy, _olay) in enumerate(wire_endpoints):
                if idx != jdx and abs(wx - ox) <= tol and abs(wy - oy) <= tol:
                    connected = True
                    break
            if not connected:
                for px, py, _pname in pin_points:
                    if abs(wx - px) <= tol and abs(wy - py) <= tol:
                        connected = True
                        break
            if not connected:
                dangling_wire_ends += 1

    return {
        "dxf_version": doc.dxfversion,
        "entity_counts": dict(entity_counts),
        "text_count": len(texts),
        "text_overlap_count": len(text_overlaps),
        "text_overlaps_sample": text_overlaps[:20],
        "text_line_collision_count": len(text_line_hits),
        "text_line_collisions_sample": text_line_hits[:20],
        "out_of_bounds_count": len(out_of_bounds),
        "out_of_bounds_sample": out_of_bounds[:20],
        "wire_endpoint_count": len(wire_endpoints),
        "symbol_pin_count": len(pin_points),
        "dangling_wire_endpoints": dangling_wire_ends,
        "unresolved_images": unresolved_images,
        "residue_hit_count": len(residue_hits),
        "residue_hits": residue_hits[:30],
    }


# ---------- Subcommands ----------

def cmd_audit_dwg(args: argparse.Namespace) -> int:
    dwg = Path(args.dwg).resolve()
    work = Path(args.work_dir).resolve() if args.work_dir else (dwg.parent / "_cad_audit_work")
    work.mkdir(parents=True, exist_ok=True)
    roundtrip_dxf = work / f"{dwg.stem}_roundtrip.dxf"
    if roundtrip_dxf.exists():
        roundtrip_dxf.unlink()

    # Gate A1: Binary provenance
    raw = dwg.read_bytes()
    hdr = read_dwg_header(dwg)
    prov = {
        "size_bytes": len(raw),
        "sha256": sha256_file(dwg),
        "header": hdr,
        "autodesk_markers": raw.lower().count(b"autodesk") + raw.lower().count(b"trusteddwg"),
        "ezdxf_markers": raw.lower().count(b"ezdxf"),
    }
    header_ok = True
    if args.expect_version:
        _, exp_b = DWG_VERSIONS[args.expect_version]
        header_ok = (hdr.encode("ascii", errors="ignore") == exp_b)

    # Gate A2: Reopen in real accoreconsole (read-only _AUDIT _N + _DXFOUT)
    scr = f'_.AUDIT\n_N\n_.DXFOUT\n"{roundtrip_dxf.as_posix()}"\n_V\n2018\n16\n'
    res = run_accore(dwg, scr, work, label=f"audit_{dwg.stem}", accore=args.accore, locale=args.locale)

    # Gate B: Geometric + Electrical + Residue inspection on round-tripped DXF
    frame_bb = tuple(float(v) for v in args.frame.split(",")) if args.frame else None
    bl = DEFAULT_AI_BLACKLIST + (args.blacklist or [])
    geom = inspect_dxf_geometry(roundtrip_dxf, frame_bbox=frame_bb, blacklist=bl) if roundtrip_dxf.exists() else {"error": "DXFOUT missing"}

    gate_a_ok = (
        res["ok"]
        and header_ok
        and (res["audit_errors"] == 0)
        and (res["font_substitution_count"] == 0 or args.allow_font_subs)
        and (prov["ezdxf_markers"] == 0)
    )
    gate_b_ok = (
        isinstance(geom, dict)
        and "error" not in geom
        and geom["text_overlap_count"] == 0
        and geom["text_line_collision_count"] == 0
        and geom["out_of_bounds_count"] == 0
        and geom["residue_hit_count"] == 0
        and len(geom["unresolved_images"]) == 0
    )

    out = {
        "ok": gate_a_ok and (gate_b_ok if args.strict_geom else True),
        "gate_a_native_reopen_ok": gate_a_ok,
        "gate_b_geometry_clean_ok": gate_b_ok,
        "provenance": prov,
        "console": res,
        "geometry": geom,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


def _extract_semantic_records(dxf_path: Path) -> list[dict[str, Any]]:
    doc = ezdxf.readfile(str(dxf_path))
    recs: list[dict[str, Any]] = []
    for e in doc.modelspace():
        et = e.dxftype()
        lay = str(getattr(e.dxf, "layer", "0"))
        if et == "TEXT":
            pt = e.dxf.insert
            recs.append({"kind": "TEXT", "layer": lay, "text": (e.dxf.text or "").strip(), "xy": [round(pt.x, 1), round(pt.y, 1)]})
        elif et == "MTEXT":
            pt = e.dxf.insert
            recs.append({"kind": "MTEXT", "layer": lay, "text": e.plain_text().strip(), "xy": [round(pt.x, 1), round(pt.y, 1)]})
        elif et == "INSERT":
            bn = e.dxf.name
            if bn.startswith("*"):
                bn = "*ANON"  # normalize anonymous block rename noise
            pt = e.dxf.insert
            attrs = {a.dxf.tag.upper(): (a.dxf.text or "").strip() for a in e.attribs if (a.dxf.text or "").strip()}
            recs.append({"kind": "INSERT", "layer": lay, "block": bn, "attrs": attrs, "xy": [round(pt.x, 1), round(pt.y, 1)]})
        elif et == "LINE":
            p1, p2 = e.dxf.start, e.dxf.end
            a = [round(p1.x, 1), round(p1.y, 1)]
            b = [round(p2.x, 1), round(p2.y, 1)]
            pts = sorted([a, b])
            recs.append({"kind": "LINE", "layer": lay, "pts": pts})
        elif et == "CIRCLE":
            c = e.dxf.center
            recs.append({"kind": "CIRCLE", "layer": lay, "xy": [round(c.x, 1), round(c.y, 1)], "r": round(e.dxf.radius, 1)})
    return recs


def cmd_diff(args: argparse.Namespace) -> int:
    a_recs = _extract_semantic_records(Path(args.dxf_a))
    b_recs = _extract_semantic_records(Path(args.dxf_b))

    ca = Counter(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in a_recs)
    cb = Counter(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in b_recs)

    removed = [json.loads(k) for k, cnt in (ca - cb).items() for _ in range(cnt)]
    added = [json.loads(k) for k, cnt in (cb - ca).items() for _ in range(cnt)]

    # Pair text edits at same (layer, xy)
    text_changed = []
    rem_left = []
    add_by_pos: dict[tuple, list[dict[str, Any]]] = {}
    for r in added:
        if r["kind"] in ("TEXT", "MTEXT"):
            add_by_pos.setdefault((r["kind"], r["layer"], tuple(r["xy"])), []).append(r)

    used_added = set()
    for r in removed:
        if r["kind"] in ("TEXT", "MTEXT"):
            key = (r["kind"], r["layer"], tuple(r["xy"]))
            cands = add_by_pos.get(key)
            if cands:
                new_r = cands.pop(0)
                used_added.add(id(new_r))
                text_changed.append({"layer": r["layer"], "xy": r["xy"], "old": r["text"], "new": new_r["text"]})
                continue
        rem_left.append(r)
    add_left = [r for r in added if id(r) not in used_added]

    out = {
        "identical": (len(text_changed) == 0 and len(rem_left) == 0 and len(add_left) == 0),
        "summary": {
            "text_changed": len(text_changed),
            "removed": len(rem_left),
            "added": len(add_left),
        },
        "text_changed": text_changed[:40],
        "removed_sample": rem_left[:30],
        "added_sample": add_left[:30],
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_check_wdp(args: argparse.Namespace) -> int:
    wdp = Path(args.wdp).resolve()
    base = wdp.parent
    entries: list[str] = []
    for raw in wdp.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        ln = raw.strip()
        if not ln or ln[0] in ("*", "+", "?", "="):
            continue
        if ln.lower().endswith(".dwg"):
            entries.append(ln)

    abs_paths = [e for e in entries if Path(e).is_absolute() or ":" in e]
    dups = [k for k, v in Counter(e.lower() for e in entries).items() if v > 1]
    missing = [e for e in entries if not (base / e).exists()]

    aepx = wdp.with_suffix(".aepx")
    aepx_entries: list[str] = []
    if aepx.exists():
        aepx_entries = re.findall(r'Path="([^"]+\.dwg)"', aepx.read_text(encoding="utf-8", errors="replace"), re.IGNORECASE)

    set_diff = sorted(set(e.lower() for e in entries) ^ set(e.lower() for e in aepx_entries)) if aepx.exists() else []
    ok = (len(entries) > 0 and not abs_paths and not dups and not missing and not set_diff)
    out = {
        "ok": ok,
        "wdp": str(wdp),
        "wdp_count": len(entries),
        "aepx_exists": aepx.exists(),
        "aepx_count": len(aepx_entries),
        "absolute_paths": abs_paths,
        "duplicates": dups,
        "missing_files": missing,
        "wdp_aepx_set_diff": set_diff,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def cmd_pack_check(args: argparse.Namespace) -> int:
    target = Path(args.target).resolve()
    issues: list[str] = []
    files_checked: list[str] = []
    pdf_checks: list[dict[str, Any]] = []
    rendered_pngs: list[str] = []

    def check_name(rel_name: str) -> None:
        files_checked.append(rel_name)
        p = Path(rel_name)
        low = rel_name.lower()
        if p.suffix.lower() in FORBIDDEN_DELIVERY_EXTS:
            issues.append(f"Forbidden file extension in delivery: {rel_name}")
        for bad in FORBIDDEN_DELIVERY_NAMES:
            if bad in low:
                issues.append(f"Forbidden internal/AI keyword '{bad}' in filename: {rel_name}")
        for kw in DEFAULT_AI_BLACKLIST:
            if kw in low:
                issues.append(f"AI trace '{kw}' in filename: {rel_name}")

    def inspect_pdf_file(pdf_path: Path, render_dir: Path | None) -> None:
        from pypdf import PdfReader
        info: dict[str, Any] = {"file": pdf_path.name, "ok": True, "warnings": []}
        try:
            reader = PdfReader(str(pdf_path), strict=False)
            info["pages"] = len(reader.pages)
            meta = {k: str(v) for k, v in (reader.metadata or {}).items()}
            info["metadata"] = meta
            meta_blob = " ".join(meta.values()).lower()
            for kw in DEFAULT_AI_BLACKLIST:
                if kw in meta_blob:
                    info["ok"] = False
                    issues.append(f"AI trace '{kw}' in PDF metadata of {pdf_path.name}")
            if render_dir is not None:
                import pypdfium2 as pdfium
                render_dir.mkdir(parents=True, exist_ok=True)
                pdoc = pdfium.PdfDocument(str(pdf_path))
                for idx in range(len(pdoc)):
                    img = pdoc[idx].render(scale=args.render_scale).to_pil()
                    out_png = render_dir / f"{pdf_path.stem}_p{idx+1:02d}.png"
                    img.save(out_png)
                    rendered_pngs.append(str(out_png))
                pdoc.close()
        except Exception as e:
            info["ok"] = False
            issues.append(f"PDF unreadable ({pdf_path.name}): {e}")
        pdf_checks.append(info)

    render_dir = Path(args.render_dir).resolve() if args.render_dir else None

    if target.is_file() and target.suffix.lower() == ".zip":
        with zipfile.ZipFile(target, "r") as zf:
            bad_zip = zf.testzip()
            if bad_zip:
                issues.append(f"Corrupt ZIP entry: {bad_zip}")
            for name in zf.namelist():
                if name.endswith("/"):
                    continue
                check_name(name)
                if name.lower().endswith(".pdf") and render_dir is not None:
                    tmp_pdf = render_dir / "_zip_tmp" / Path(name).name
                    tmp_pdf.parent.mkdir(parents=True, exist_ok=True)
                    tmp_pdf.write_bytes(zf.read(name))
                    inspect_pdf_file(tmp_pdf, render_dir)
    elif target.is_dir():
        for f in sorted(target.rglob("*")):
            if f.is_file():
                rel = str(f.relative_to(target))
                check_name(rel)
                if f.suffix.lower() == ".pdf":
                    inspect_pdf_file(f, render_dir)
    else:
        issues.append(f"Target not found: {target}")

    out = {
        "ok": len(issues) == 0,
        "target": str(target),
        "file_count": len(files_checked),
        "files": files_checked,
        "pdf_checks": pdf_checks,
        "rendered_pngs": rendered_pngs,
        "issues": issues,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="AutoCAD Electrical 4-Gate Auditor & Semantic Diff")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_aud = sub.add_parser("audit-dwg", help="Gate A+B: native reopen AUDIT + DXFOUT geometric/residue verification")
    p_aud.add_argument("dwg")
    p_aud.add_argument("--expect-version", choices=list(DWG_VERSIONS))
    p_aud.add_argument("--frame", help="Optional x1,y1,x2,y2 sheet bounds to check out-of-frame entities")
    p_aud.add_argument("--blacklist", nargs="*", help="Extra forbidden residue keywords (old project/client names)")
    p_aud.add_argument("--strict-geom", action="store_true", help="Fail exit code if geometric overlaps/collisions exist")
    p_aud.add_argument("--allow-font-subs", action="store_true")
    p_aud.add_argument("--work-dir")
    p_aud.add_argument("--accore")
    p_aud.add_argument("--locale")
    p_aud.set_defaults(func=cmd_audit_dwg)

    p_diff = sub.add_parser("diff", help="Gate C: semantic DXF diff ignoring AutoCAD handle/viewport noise")
    p_diff.add_argument("dxf_a")
    p_diff.add_argument("dxf_b")
    p_diff.set_defaults(func=cmd_diff)

    p_wdp = sub.add_parser("check-wdp", help="Verify WDP/AEPX manifest consistency")
    p_wdp.add_argument("wdp")
    p_wdp.set_defaults(func=cmd_check_wdp)

    p_pack = sub.add_parser("pack-check", help="Gate D: verify delivery directory/ZIP hygiene, PDF metadata, and render QA PNGs")
    p_pack.add_argument("target")
    p_pack.add_argument("--render-dir", help="Optional folder to render PDF pages to PNG for visual QA")
    p_pack.add_argument("--render-scale", type=float, default=2.0)
    p_pack.set_defaults(func=cmd_pack_check)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
