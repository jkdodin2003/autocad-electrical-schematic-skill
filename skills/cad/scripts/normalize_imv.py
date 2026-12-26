#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
normalize_imv.py — Track 2 Helper: Normalize Motor/Instrument/Valve (IMV/MIV) Excel or CSV lists
into machine-readable CSV/JSON, expand tag ranges (e.g. M01-M07), flag missing control modes,
duplicate tags, safety classification ambiguities, and generate a delta-matrix skeleton against a template.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

HEADER_ALIASES = {
    "tag": ("item tag", "tag", "device tag", "equipment tag", "位号", "编号", "设备位号"),
    "category": ("category", "type", "类别", "分类", "设备类型"),
    "description": ("description", "miv description", "equipment description", "描述", "名称", "设备名称"),
    "part_spec": ("part/spec", "part number", "model", "spec", "型号", "规格", "型号规格"),
    "power_kw": ("kw", "power", "功率", "额定功率"),
    "remark": ("remark", "remarks", "control", "备注", "控制方式", "说明"),
}


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _norm_header(value: Any) -> str:
    return re.sub(r"\s+", " ", _text(value).lower().replace("_", " "))


def _find_header_map(values: Iterable[Any]) -> dict[str, int]:
    normalized = [_norm_header(v) for v in values]
    result: dict[str, int] = {}
    for canonical, aliases in HEADER_ALIASES.items():
        for idx, cell in enumerate(normalized):
            if any(alias == cell or alias in cell for alias in aliases):
                result[canonical] = idx
                break
    return result


def expand_tag_range(raw: str) -> list[str]:
    raw = raw.strip().upper().replace("–", "-").replace("—", "-").replace("~", "-")
    m = re.fullmatch(r"([A-Z]+)(\d+)\s*-\s*([A-Z]+)?(\d+)", raw)
    if not m:
        return [raw] if raw else []
    p1, s1, p2, s2 = m.groups()
    p2 = p2 or p1
    if p1 != p2:
        return [raw]
    start, end = int(s1), int(s2)
    if end < start or end - start > 500:
        return [raw]
    width = max(len(s1), len(s2))
    return [f"{p1}{n:0{width}d}" for n in range(start, end + 1)]


def _parse_power_kw(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = re.search(r"[-+]?\d+(?:\.\d+)?", str(value).replace(",", "."))
    return float(m.group()) if m else None


def _infer_control_mode(*values: str) -> str:
    t = " ".join(values).upper()
    if any(k in t for k in ("FVNR", "DOL", "DIRECT ON LINE", "直启", "工频", "不需要变频")):
        return "FVNR"
    if any(k in t for k in ("VFD", "VARIABLE FREQUENCY", "INVERTER", "变频")):
        return "VFD"
    if any(k in t for k in ("SERVO", "伺服", "ETHERCAT")):
        return "SERVO"
    if any(k in t for k in ("SOFT START", "SOFTSTART", "软启动", "软起")):
        return "SOFT_STARTER"
    return ""


def _infer_signal_type(cat: str, desc: str, spec: str, remark: str) -> str:
    t = " ".join((cat, desc, spec, remark)).upper()
    if any(k in t for k in ("SAFETY", "E-STOP", "ESTOP", "急停", "安全门", "光栅", "安全")):
        return "SAFETY"
    if any(k in t for k in ("PT100", "RTD", "热电阻", "热电偶")):
        return "RTD"
    if any(k in t for k in ("4-20", "0-10V", "ANALOG", "模拟量", "变送器")):
        return "AI/AO"
    if any(k in t for k in ("VALVE", "阀", "电磁阀")):
        return "DO/VALVE"
    if any(k in t for k in ("MOTOR", "电机", "风机", "水泵", "PUMP", "FAN")):
        return "MOTOR"
    return "DI/DO"


def normalize_file(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    raw_rows: list[tuple[str, int, list[Any]]] = []
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", errors="replace") as f:
            for r_idx, row in enumerate(csv.reader(f), 1):
                raw_rows.append(("CSV", r_idx, row))
        sheets_data = [("CSV", raw_rows)]
    else:
        from openpyxl import load_workbook
        wb = load_workbook(str(path), data_only=True, read_only=True)
        sheets_data = []
        for ws in wb.worksheets:
            s_rows = [(ws.title, i, list(r)) for i, r in enumerate(ws.iter_rows(values_only=True), 1)]
            sheets_data.append((ws.title, s_rows))

    items: list[dict[str, Any]] = []
    issues: list[str] = []

    for sname, s_rows in sheets_data:
        hdr_idx = None
        hdr_map: dict[str, int] = {}
        for pos, (_sn, _rno, vals) in enumerate(s_rows[:80]):
            cand = _find_header_map(vals)
            if "tag" in cand and len(cand) >= 2:
                hdr_idx = pos
                hdr_map = cand
                break
        if hdr_idx is None:
            continue

        for _sn, rno, vals in s_rows[hdr_idx + 1:]:
            def col(key: str) -> str:
                i = hdr_map.get(key)
                return _text(vals[i]) if i is not None and i < len(vals) else ""

            raw_tag = col("tag")
            if not raw_tag:
                continue
            cat = col("category")
            desc = col("description")
            spec = col("part_spec")
            kw = _parse_power_kw(col("power_kw"))
            rem = col("remark")
            by_others = any(k in f"{desc} {spec} {rem}".lower() for k in ("by others", "甲方自备", "利旧", "不在范围"))
            ctrl = _infer_control_mode(cat, desc, spec, rem)
            sig = _infer_signal_type(cat, desc, spec, rem)

            for tag in expand_tag_range(raw_tag):
                item = {
                    "tag": tag,
                    "raw_tag": raw_tag,
                    "category": cat,
                    "description": desc,
                    "part_spec": spec,
                    "power_kw": kw,
                    "control_mode": ctrl,
                    "signal_type": sig,
                    "by_others": by_others,
                    "status": "BY_OTHERS" if by_others else "PENDING",
                    "source_sheet": sname,
                    "source_row": rno,
                    "remark": rem,
                }
                items.append(item)
                if sig == "MOTOR" and not ctrl and not by_others:
                    issues.append(f"[BLOCKER] {tag} ({sname}:R{rno}) is a motor with unresolved control_mode (VFD vs FVNR vs SERVO).")
                if sig == "SAFETY" and not by_others:
                    issues.append(f"[CHECK] {tag} ({sname}:R{rno}) has safety keywords — confirm safety-rated circuit vs monitoring-only DI.")

    dups = [k for k, v in Counter(it["tag"] for it in items).items() if v > 1]
    for d in dups:
        issues.append(f"[DUPLICATE] Tag '{d}' appears multiple times in IMV.")

    return items, issues


def main() -> int:
    ap = argparse.ArgumentParser(description="Normalize IMV/MIV Excel or CSV into clean engineering JSON/CSV + blocker report")
    ap.add_argument("input", help="Path to .xlsx or .csv IMV/MIV list")
    ap.add_argument("--out-dir", required=True, help="Output directory")
    args = ap.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    items, issues = normalize_file(Path(args.input).resolve())

    (out_dir / "01_normalized_imv.json").write_text(json.dumps({"count": len(items), "items": items, "issues": issues}, ensure_ascii=False, indent=2), encoding="utf-8")

    if items:
        with (out_dir / "01_normalized_imv.csv").open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(items[0].keys()))
            w.writeheader()
            w.writerows(items)

    md_lines = [f"# IMV/MIV Normalization & Blocker Audit ({len(items)} tags)", ""]
    if issues:
        md_lines.extend(f"- {iss}" for iss in issues)
    else:
        md_lines.append("- No duplicate tags or unresolved motor/safety blockers found.")
    (out_dir / "01_imv_issues.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(json.dumps({"ok": True, "count": len(items), "issue_count": len(issues), "out_dir": str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
