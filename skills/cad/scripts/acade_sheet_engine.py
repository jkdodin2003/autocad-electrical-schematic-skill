#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
acade_sheet_engine.py — Track 1 Engine: Native AutoCAD Electrical Schematic & Project Builder.

Drives local accoreconsole.exe on official GB / IEC templates (ACE_GB_a3.dwt etc.), inserts authentic
GB/T 4728 (gb2) or IEC-60617 blocks with preserved smart attributes (TAG1, TERM01.., DESC1, MFG, CAT),
fills GB_TitleBlock natively, saves full-version compatible DWG (default 2007 AC1021), plots high-quality
vector PDF directly from AutoCAD, renders PNG previews, and generates matching .wdp / .aepx / .wdt / .wdl.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cad_core import DWG_VERSIONS, paper_name, read_dwg_header, resolve_env, run_accore


def esc_lisp(s: Any) -> str:
    return str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


@dataclass
class SheetSpec:
    stem: str
    drawing_no: str
    title: str
    sheet_num: int
    total_sheets: int
    section: str = "电气控制系统"
    description: str = ""
    scale: str = "1:1"
    paper: str = "A3"


class AcadeSheet:
    """Native AutoCAD Electrical A3 GB2 / IEC-60617 DWG + PDF builder."""

    def __init__(
        self,
        spec: SheetSpec,
        project_info: dict[str, str],
        *,
        standard: str = "gb2",
        template: str | None = None,
        accore: str | None = None,
        locale: str | None = None,
    ):
        self.spec = spec
        self.project_info = project_info
        self.standard = standard.lower()
        self.env = resolve_env(accore=accore, locale=locale)
        self.lib_dir = self.env["gb2_lib"] if self.standard == "gb2" else self.env["iec60617_lib"]
        if not self.lib_dir:
            raise FileNotFoundError(f"Symbol library '{self.standard}' not found. Run doctor.py first.")
        self.template = Path(template) if template else Path(self.env["template_gb_a3"] or self.env["template_acadiso"])
        self.ops: list[str] = []

    def raw(self, lisp_expr: str) -> None:
        self.ops.append(lisp_expr)

    def line(self, x1: float, y1: float, x2: float, y2: float, layer: str = "WIRES", ltype: str = "BYLAYER", lw: int = -1) -> None:
        self.ops.append(f'(ae-line {x1:.3f} {y1:.3f} {x2:.3f} {y2:.3f} "{esc_lisp(layer)}" "{ltype}" {lw})')

    def polyline(self, pts: list[tuple[float, float]], layer: str = "0", closed: bool = False, width: float = 0.0, ltype: str = "BYLAYER") -> None:
        pts_str = " ".join(f"({x:.3f} {y:.3f})" for x, y in pts)
        self.ops.append(f'(ae-pline \'({pts_str}) "{esc_lisp(layer)}" {1 if closed else 0} {width:.3f} "{ltype}")')

    def rect(self, x1: float, y1: float, x2: float, y2: float, layer: str = "0", width: float = 0.0, ltype: str = "BYLAYER") -> None:
        self.polyline([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], layer=layer, closed=True, width=width, ltype=ltype)

    def circle(self, cx: float, cy: float, r: float, layer: str = "SYMS", ltype: str = "BYLAYER", lw: int = -1) -> None:
        self.ops.append(f'(ae-circle {cx:.3f} {cy:.3f} {r:.3f} "{esc_lisp(layer)}" "{ltype}" {lw})')

    def dot(self, x: float, y: float, r: float = 0.9, layer: str = "WIRES") -> None:
        self.ops.append(f'(ae-dot {x:.3f} {y:.3f} {r:.3f} "{esc_lisp(layer)}")')

    def text(self, x: float, y: float, content: str, h: float = 2.4, layer: str = "DESC", align: str = "ML", rot: float = 0.0, style: str = "CAD_CN") -> None:
        self.ops.append(
            f'(ae-text {x:.3f} {y:.3f} "{esc_lisp(content)}" {h:.2f} "{esc_lisp(layer)}" "{align}" {rot:.3f} "{esc_lisp(style)}")'
        )

    def sym(
        self,
        blk_name: str,
        x: float,
        y: float,
        attrs: dict[str, Any] | None = None,
        *,
        scale: float = 1.0,
        rot: float = 0.0,
        layer: str = "SYMS",
    ) -> None:
        attrs = attrs or {}
        alist = " ".join(f'("{esc_lisp(k.upper())}" . "{esc_lisp(v)}")' for k, v in attrs.items())
        self.ops.append(
            f'(ae-sym "{esc_lisp(blk_name)}" {x:.3f} {y:.3f} {scale:.3f} {rot:.3f} "{esc_lisp(layer)}" \'({alist}))'
        )

    def wire_ortho(self, pts: list[tuple[float, float]], layer: str = "WIRES", lw: int = 25, ltype: str = "BYLAYER") -> None:
        for (x1, y1), (x2, y2) in zip(pts[:-1], pts[1:]):
            self.line(x1, y1, x2, y2, layer=layer, ltype=ltype, lw=lw)

    def wire_no(self, x: float, y: float, num_str: str, align: str = "C", h: float = 1.9) -> None:
        self.text(x, y, str(num_str), h=h, layer="WIRENO", align=align)

    def ground_pe(self, x: float, y: float, layer: str = "PE") -> None:
        self.line(x, y, x, y - 2.6, layer=layer, lw=25)
        self.line(x - 2.8, y - 2.6, x + 2.8, y - 2.6, layer=layer, lw=25)
        self.line(x - 1.9, y - 3.8, x + 1.9, y - 3.8, layer=layer, lw=22)
        self.line(x - 1.0, y - 5.0, x + 1.0, y - 5.0, layer=layer, lw=20)

    def tbd_box(self, x1: float, y1: float, x2: float, y2: float, label: str = "待确认 / HOLD") -> None:
        """Explicit dashed placeholder box for unconfirmed engineering interfaces (never invent specs)."""
        self.rect(x1, y1, x2, y2, layer="TBD", width=0.18, ltype="ACAD_ISO02W100")
        self.text((x1 + x2) / 2.0, (y1 + y2) / 2.0, label, h=2.2, layer="TBD", align="C")

    def note_box(self, title: str, lines: list[str], x1: float = 18.0, y1: float = 16.5, x2: float = 204.0, y2: float = 68.0) -> None:
        self.rect(x1, y1, x2, y2, layer="0", width=0.25)
        self.line(x1, y2 - 7.5, x2, y2 - 7.5, layer="0", lw=22)
        self.text((x1 + x2) / 2.0, y2 - 3.8, title, h=2.5, layer="TAGS", align="C")
        n = max(1, len(lines))
        avail = (y2 - 11.0) - (y1 + 3.0)
        step = min(7.8, avail / max(1, n - 1)) if n > 1 else 7.5
        for i, lt in enumerate(lines):
            self.text(x1 + 3.0, y2 - 11.8 - i * step, lt, h=1.95, layer="DESC", align="ML")

    def build(
        self,
        dwg_dir: Path,
        pdf_dir: Path,
        work_dir: Path,
        *,
        dwg_version: str = "2007",
        plot_pdf: bool = True,
        render_png: bool = True,
        ctb: str = "monochrome.ctb",
        plotter: str = "AutoCAD PDF (High Quality Print).pc3",
        window: tuple[float, float, float, float] = (0.0, 0.0, 420.0, 297.0),
    ) -> dict[str, Any]:
        if dwg_version not in DWG_VERSIONS:
            raise ValueError(f"Unsupported dwg_version={dwg_version}, choose from {list(DWG_VERSIONS)}")
        ver_kw, expected_hdr = DWG_VERSIONS[dwg_version]

        dwg_dir.mkdir(parents=True, exist_ok=True)
        pdf_dir.mkdir(parents=True, exist_ok=True)
        work_dir.mkdir(parents=True, exist_ok=True)

        dwg_path = (dwg_dir / f"{self.spec.stem}.dwg").resolve()
        pdf_path = (pdf_dir / f"{self.spec.stem}.pdf").resolve()
        lsp_path = (work_dir / f"{self.spec.stem}.lsp").resolve()
        for p in (dwg_path, pdf_path):
            if p.exists():
                p.unlink()

        lib_posix = Path(self.lib_dir).resolve().as_posix().rstrip("/") + "/"
        pi = self.project_info
        psize = paper_name(self.spec.paper, self.env["locale"])

        # Layer color palette (ACI) & clean TrueType style (SimHei avoids font substitution across Windows versions)
        lisp_header = f''';;; AutoCAD Electrical Native Builder: {self.spec.stem}
(setq *sym-dir* "{lib_posix}")

(defun ae-ensure-ltype (lt)
  (if (and (/= lt "BYLAYER") (/= lt "Continuous") (not (tblsearch "LTYPE" lt)))
    (command "_.-LINETYPE" "_L" lt "acadiso.lin" "")
  )
)

(defun ae-ensure-layer (lay / col)
  (if (not (tblsearch "LAYER" lay))
    (progn
      (setq col (cond
        ((= lay "WIRES") 7)
        ((= lay "WIRES_PWR") 1)
        ((= lay "WIRES_CTRL") 4)
        ((= lay "PE") 3)
        ((= lay "SYMS") 7)
        ((= lay "TAGS") 5)
        ((= lay "WIRENO") 6)
        ((= lay "DESC") 7)
        ((= lay "TBD") 30)
        (T 7)
      ))
      (entmake (list '(0 . "LAYER") '(100 . "AcDbSymbolTableRecord") '(100 . "AcDbLayerTableRecord")
                     (cons 2 lay) '(70 . 0) (cons 62 col) '(6 . "Continuous")))
    )
  )
)

(defun ae-ensure-style (st fontf)
  (if (not (tblsearch "STYLE" st))
    (command "_.-STYLE" st fontf "0" "0.85" "0" "N" "N")
  )
)

(defun ae-line (x1 y1 x2 y2 lay lt lw / lst)
  (ae-ensure-layer lay)
  (ae-ensure-ltype lt)
  (setq lst (list '(0 . "LINE") (cons 8 lay) (cons 6 lt) (list 10 x1 y1 0.0) (list 11 x2 y2 0.0)))
  (if (>= lw 0) (setq lst (append lst (list (cons 370 lw)))))
  (entmake lst)
)

(defun ae-pline (pts lay closed w lt / lst)
  (ae-ensure-layer lay)
  (ae-ensure-ltype lt)
  (setq lst (list '(0 . "LWPOLYLINE") '(100 . "AcDbEntity") (cons 8 lay) (cons 6 lt)
                  '(100 . "AcDbPolyline") (cons 90 (length pts)) (cons 70 closed) (cons 43 w)))
  (foreach p pts (setq lst (append lst (list (list 10 (car p) (cadr p))))))
  (entmake lst)
)

(defun ae-circle (cx cy r lay lt lw / lst)
  (ae-ensure-layer lay)
  (ae-ensure-ltype lt)
  (setq lst (list '(0 . "CIRCLE") (cons 8 lay) (cons 6 lt) (list 10 cx cy 0.0) (cons 40 r)))
  (if (>= lw 0) (setq lst (append lst (list (cons 370 lw)))))
  (entmake lst)
)

(defun ae-dot (x y r lay)
  (ae-ensure-layer lay)
  (entmake (list '(0 . "LWPOLYLINE") '(100 . "AcDbEntity") (cons 8 lay)
                 '(100 . "AcDbPolyline") '(90 . 2) '(70 . 1)
                 (list 10 (- x (* 0.5 r)) y) (cons 40 r) (cons 41 r) '(42 . 1.0)
                 (list 10 (+ x (* 0.5 r)) y) (cons 40 r) (cons 41 r) '(42 . 1.0)))
)

(defun ae-text (x y txt h lay align rot style / h72 v73 rad lst)
  (ae-ensure-layer lay)
  (ae-ensure-style style "simhei.ttf")
  (setq rad (* rot (/ pi 180.0)))
  (cond
    ((= align "L")  (setq h72 0 v73 0))
    ((= align "ML") (setq h72 0 v73 2))
    ((= align "MR") (setq h72 2 v73 2))
    ((= align "R")  (setq h72 2 v73 0))
    ((= align "C")  (setq h72 1 v73 2))
    ((= align "TC") (setq h72 1 v73 3))
    ((= align "BC") (setq h72 1 v73 1))
    ((= align "TL") (setq h72 0 v73 3))
    ((= align "TR") (setq h72 2 v73 3))
    (T (setq h72 0 v73 0))
  )
  (setq lst (list '(0 . "TEXT") '(100 . "AcDbEntity") (cons 8 lay) '(100 . "AcDbText")
                  (list 10 x y 0.0) (cons 40 h) (cons 1 txt) (cons 50 rad) (cons 7 style)
                  (cons 72 h72) (list 11 x y 0.0) '(100 . "AcDbText") (cons 73 v73)))
  (entmake lst)
)

(defun ae-sym (bname x y sc rot lay attrs / fullpath en an ad tag pair)
  (ae-ensure-layer lay)
  (setvar "ATTDIA" 0)
  (setvar "ATTREQ" 0)
  (setvar "CLAYER" lay)
  (if (tblsearch "BLOCK" bname)
    (command "_.-INSERT" bname (list x y) sc sc rot)
    (progn
      (setq fullpath (strcat *sym-dir* bname ".dwg"))
      (command "_.-INSERT" fullpath (list x y) sc sc rot)
    )
  )
  (setq en (entlast))
  (if (and en (= (cdr (assoc 66 (entget en))) 1))
    (progn
      (setq an (entnext en))
      (while (and an (/= (cdr (assoc 0 (setq ad (entget an)))) "SEQEND"))
        (setq tag (strcase (cdr (assoc 2 ad))))
        (setq pair (assoc tag attrs))
        (if pair
          (progn
            (setq ad (subst (cons 1 (cdr pair)) (assoc 1 ad) ad))
            (entmod ad)
          )
          (if (or (= tag "NO") (= tag "NC") (= tag "DESC1") (= tag "DESC2") (= tag "DESC3"))
            (progn
              (setq ad (subst (cons 1 "") (assoc 1 ad) ad))
              (entmod ad)
            )
          )
        )
        (setq an (entnext an))
      )
      (entupd en)
    )
  )
)

(defun ae-fill-titleblock (pairs / ss en ed an ad tag pair val hnew px py)
  (setq ss (ssget "_X" '((0 . "INSERT") (2 . "GB_TitleBlock"))))
  (if ss
    (progn
      (setq en (ssname ss 0) ed (entget en))
      (if (= (cdr (assoc 66 ed)) 1)
        (progn
          (setq an (entnext en))
          (while (and an (/= (cdr (assoc 0 (setq ad (entget an)))) "SEQEND"))
            (setq tag (cdr (assoc 2 ad)))
            (setq pair (assoc tag pairs))
            (if pair
              (progn
                (setq val (cadr pair) hnew (caddr pair) px (cadddr pair) py (car (cddddr pair)))
                (setq ad (subst (cons 1 val) (assoc 1 ad) ad))
                (if hnew (setq ad (subst (cons 40 hnew) (assoc 40 ad) ad)))
                (if (and px py)
                  (progn
                    (setq ad (subst (cons 72 1) (assoc 72 ad) ad))
                    (setq ad (subst (cons 74 2) (assoc 74 ad) ad))
                    (setq ad (subst (list 10 px py 0.0) (assoc 10 ad) ad))
                    (setq ad (subst (list 11 px py 0.0) (assoc 11 ad) ad))
                  )
                )
                (entmod ad)
              )
            )
            (setq an (entnext an))
          )
          (entupd en)
        )
      )
    )
  )
)

(defun ae-build-sheet ()
  (setvar "CMDECHO" 0)
  (setvar "LTSCALE" 1.5)
  (setvar "LWDISPLAY" 1)
  (ae-ensure-style "CAD_CN" "simhei.ttf")
  (ae-fill-titleblock '(
    ("文件名称" "{esc_lisp(self.spec.title)}" 2.35 335.0 50.0)
    ("图号" "{esc_lisp(self.spec.drawing_no)}" 3.8 385.0 56.5)
    ("XXX1" "{esc_lisp(pi.get('project_name', ''))}" 2.45 385.0 24.0)
    ("数量" "{esc_lisp(pi.get('qty', '1'))}" nil nil nil)
    ("比例" "{esc_lisp(self.spec.scale)}" nil nil nil)
    ("总数" "{self.spec.total_sheets}" nil nil nil)
    ("页数" "{self.spec.sheet_num}" nil nil nil)
    ("设计" "{esc_lisp(pi.get('designer', ''))}" nil nil nil)
    ("制图" "{esc_lisp(pi.get('drafter', ''))}" nil nil nil)
    ("校对" "{esc_lisp(pi.get('checker', ''))}" nil nil nil)
    ("审核" "{esc_lisp(pi.get('reviewer', ''))}" nil nil nil)
    ("工艺" "{esc_lisp(pi.get('process', 'GB 5226.1'))}" nil nil nil)
    ("标准" "{esc_lisp(pi.get('standard', 'GB/T 4728'))}" nil nil nil)
    ("批准" "{esc_lisp(pi.get('approver', ''))}" nil nil nil)
    ("日期" "{esc_lisp(pi.get('date', ''))}" nil nil nil)
    ("REV1" "" nil nil nil) ("REV1DET" "" nil nil nil) ("BY1" "" nil nil nil) ("RD1" "" nil nil nil)
    ("REV2" "" nil nil nil) ("REV2DET" "" nil nil nil) ("BY2" "" nil nil nil) ("RD2" "" nil nil nil)
    ("REV3" "" nil nil nil) ("REV3DET" "" nil nil nil) ("BY3" "" nil nil nil) ("RD3" "" nil nil nil)
  ))
'''
        lisp_body = "\n  ".join(self.ops)
        lisp_footer = '''
  (setvar "CTAB" "Model")
  (setvar "CLAYER" "0")
  (command "_.AUDIT" "_Y")
  (command "_.ZOOM" "_E")
  (command "_.REGENALL")
)
(ae-build-sheet)
'''
        lsp_path.write_text(lisp_header + "\n  " + lisp_body + lisp_footer, encoding="utf-8-sig")

        x1, y1, x2, y2 = window
        plot_block = ""
        if plot_pdf:
            plot_block = f'''_.-PLOT
_Y
Model
{plotter}
{psize}
_M
_L
_N
_W
{x1},{y1}
{x2},{y2}
1:1
_C
_Y
{ctb}
_Y
_A
"{pdf_path.as_posix()}"
_N
_Y
'''
        scr_body = f'''(load "{lsp_path.as_posix()}")
_.SAVEAS
{ver_kw}
"{dwg_path.as_posix()}"
{plot_block}'''

        res = run_accore(
            self.template,
            scr_body,
            work_dir,
            label=f"build_{self.spec.stem}",
            accore=self.env["accoreconsole"],
            locale=self.env["locale"],
        )

        png_path: Path | None = None
        if plot_pdf and render_png and pdf_path.exists():
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(str(pdf_path))
            img = doc[0].render(scale=2.0).to_pil()
            png_path = pdf_path.with_suffix(".png")
            img.save(png_path)
            doc.close()

        hdr = read_dwg_header(dwg_path) if dwg_path.exists() else ""
        ok = (
            res["ok"]
            and dwg_path.exists()
            and hdr.encode("ascii", errors="ignore") == expected_hdr
            and (not plot_pdf or (pdf_path.exists() and pdf_path.stat().st_size > 0))
        )
        return {
            "ok": ok,
            "stem": self.spec.stem,
            "dwg_path": str(dwg_path),
            "dwg_header": hdr,
            "pdf_path": str(pdf_path) if plot_pdf else None,
            "png_path": str(png_path) if png_path else None,
            "console": res,
        }


def write_acade_project_files(
    dwg_dir: Path,
    project_stem: str,
    project_info: dict[str, str],
    sheets: list[SheetSpec],
    *,
    standard: str = "gb2",
) -> dict[str, str]:
    """Generate native relative-path .wdp, .aepx, .wdt, and _wdtitle.wdl for AutoCAD Electrical."""
    dwg_dir.mkdir(parents=True, exist_ok=True)
    pi = project_info
    is_gb = standard.lower() == "gb2"
    sym_path = (
        "%SL_DIR%GB2/;%SL_DIR%GB2/1-/;%SL_DIR%pneu_iso125/;%SL_DIR%hyd_iso125/;%SL_DIR%pid/"
        if is_gb
        else "%SL_DIR%iec-60617/;%SL_DIR%iec-60617/1-/;%SL_DIR%pneu_iso125/;%SL_DIR%hyd_iso125/;%SL_DIR%pid/"
    )
    menu_dat = "ACE_GB_MENU.DAT" if is_gb else "ACE_IEC-60617_MENU.DAT"
    panel_dat = "ACE_PANEL_MENU_GB.DAT" if is_gb else "ACE_PANEL_MENU_IEC-60617.DAT"

    wdp_lines = [
        f"*[1]{pi.get('project_name', project_stem)}",
        f"*[2]{pi.get('designer', '')}",
        f"*[3]{pi.get('drafter', '')}",
        f"*[4]{pi.get('checker', '')}",
        f"*[5]{pi.get('reviewer', '')}",
        f"*[6]{pi.get('process', 'GB 5226.1')}",
        f"*[7]{pi.get('standard', 'GB/T 4728')}",
        f"*[8]{pi.get('approver', '')}",
        f"*[9]{pi.get('date', '')}",
        f"*[10]{pi.get('qty', '1')}",
        f"*[11]{pi.get('scale', '1:1')}",
        f"+[1]{sym_path}",
        f"+[2]{menu_dat}",
        "+[3]%SL_DIR%panel_mm/",
        f"+[4]{panel_dat}",
        "+[5]5", "+[6]0", "+[7]", "+[8]0",
        "+[9]14,13,10,12,11,9,8,6,5,4,3,2,7,1",
        "+[10]3", "+[11]1", "+[12]0", "+[13]0", "+[14]2", "+[15]0",
        "+[16]%T=%W (%2)", "+[17]%W (%2)", "+[18]0", "+[19]0", "+[20]", "+[21]1",
        "+[22]PHASE_L1;%NL1;1;;PHASE_L2;%NL2;1;;PHASE_L3;%NL3;1;;NEUTRAL;%NN;1;;PE;PE%N;1;",
        "+[23]0", "+[24]", "+[25]1", "+[26](0 0.03125 0 )", "+[27]", "+[28]0", "+[29]0", "+[30]0.000000", "+[31]0", "+[32]1",
        "?[0]V", "?[1]5", "?[2]S", "?[3]1", "?[4],A,B,C,D,E,F,G,H,J", "?[5]%F%N", "?[6]S", "?[7]1",
        "?[8],A,B,C,D,E,F,G,H,J,K,L,M,N", "?[9]%N", "?[10]1", "?[11]40", "?[12]400", "?[14]%N",
        "?[15]1", "?[16]0", "?[17]20", "?[20]85", "?[21]50", "?[22]0,1,2,3,4,5,6,7,8", "?[23]1", "?[24]1", "?[25]-",
        "?[26]RED*,BLK*,WHT*,BLU*,YEL*,GRN*,VIO*,TAN*,GRY*,WIRES,WIRES_PWR,WIRES_CTRL,PE",
        "?[27]WIRENO", "?[28]WIRECOPY", "?[29]WIREFIXED", "?[30]1.0", "?[31]2.0",
        "?[32]TAGS", "?[33]XREF", "?[34]DESC", "?[35]TERMS", "?[36]XREFCHILD", "?[37]DESCCHILD",
        "?[38]LOC", "?[39]POS", "?[40]MISC", "?[41]0", "?[42]1", "?[43]1", "?[44]LINK", "?[45]SYMS",
        "?[47]%S.%N", "?[48]TAGFIXED", "?[49]1", "?[50]65", "?[54]WIREREF", "?[56]_MULTI_WIRE",
        "?[57]1", "?[58]LOCBOX", "?[60]1", "?[64]1", "?[65],", "?[67]1", "?[68]NO,NC,NONC",
        "?[69]ACE-METRIC", "?[70]%T", "?[71]1,2,3,5",
        "?[72]W1,T1,TYPE,T2,W2,REF,SH,SHDWGNAM,FILENAME,FULLFILENAME",
        "?[73]MC,MC,MC,MC,MC,MC,MC,MC,L,L", "?[74]0.0", "?[75]1",
    ]
    for sh in sheets:
        wdp_lines.append(f"==={sh.section}/{sh.title}")
        wdp_lines.append(f"=={sh.drawing_no} {sh.description or sh.title}")
        wdp_lines.append(f"{sh.stem}.dwg")

    # Minimal clean .aepx matching WDP order (relative filenames only)
    aepx_items = "\n".join(
        f'    <Drawing Path="{sh.stem}.dwg" Sheet="{sh.sheet_num}" Section="{sh.section}" />'
        for sh in sheets
    )
    aepx_xml = f'''<?xml version="1.0" encoding="utf-8"?>
<Project Name="{project_stem}" Standard="{standard}">
  <Drawings>
{aepx_items}
  </Drawings>
</Project>
'''

    wdt_text = """BLOCK = GB_TitleBlock
XXX1 = LINE1
设计 = LINE2
制图 = LINE3
校对 = LINE4
审核 = LINE5
工艺 = LINE6
标准 = LINE7
批准 = LINE8
日期 = LINE9
数量 = LINE10
比例 = LINE11
文件名称 = DD1
图号 = FILENAME
页数 = SHEET
总数 = SHEETMAX
"""
    wdl_text = """LINE1 = 项目名称
LINE2 = 设计
LINE3 = 制图
LINE4 = 校对
LINE5 = 审核
LINE6 = 工艺
LINE7 = 标准
LINE8 = 批准
LINE9 = 日期
LINE10 = 数量
LINE11 = 比例
"""

    wdp_p = dwg_dir / f"{project_stem}.wdp"
    aepx_p = dwg_dir / f"{project_stem}.aepx"
    wdt_p = dwg_dir / f"{project_stem}.wdt"
    wdl_p = dwg_dir / f"{project_stem}_wdtitle.wdl"
    wdp_p.write_text("\n".join(wdp_lines) + "\n", encoding="utf-8-sig")
    aepx_p.write_text(aepx_xml, encoding="utf-8")
    wdt_p.write_text(wdt_text, encoding="utf-8-sig")
    wdl_p.write_text(wdl_text, encoding="utf-8-sig")
    return {
        "wdp": str(wdp_p),
        "aepx": str(aepx_p),
        "wdt": str(wdt_p),
        "wdl": str(wdl_p),
    }


def merge_pdfs(pdf_paths: list[Path], out_pdf: Path, *, title: str = "", creator: str = "AutoCAD Electrical") -> Path:
    """Merge per-sheet native AutoCAD PDFs cleanly with scrubbed metadata."""
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for p in pdf_paths:
        reader = PdfReader(str(p))
        for page in reader.pages:
            writer.add_page(page)
    writer.add_metadata({
        "/Title": title or out_pdf.stem,
        "/Creator": creator,
        "/Producer": "Autodesk AutoCAD PDF",
    })
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with out_pdf.open("wb") as f:
        writer.write(f)
    return out_pdf
