<div align="center">

# ⚡ AutoCAD / AutoCAD Electrical Headless AI Skill (v1.1.0)

[简体中文](./README.md) | **English**

> **Production-grade headless electrical CAD automation for AutoCAD & AutoCAD Electrical (ACADE `2020–2027+`).**
> Empower **Claude Code, Codex, Antigravity, Cursor, and DeepSeek Harness** to generate, modify, audit, and package **genuine TrustedDWG (default 2007 `AC1021` universal compatibility) + native vector PDFs** using **official `GB2`/`IEC-60617` symbol libraries and authentic vendor 2D CAD blocks — strictly zero amateur line/box fake components.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![AutoCAD Support](https://img.shields.io/badge/AutoCAD%20%2F%20ACADE-2020--2027%2B-success.svg)](#version-compatibility-matrix)
[![Output](https://img.shields.io/badge/Output-TrustedDWG%202007--2018%20%2B%20Vector%20PDF-0A66C2.svg)](#version-compatibility-matrix)
[![Component Policy](https://img.shields.io/badge/Components-Official%20Libs%20%26%20Vendor%20CAD%20Only-crimson.svg)](#strict-component-sourcing-policy-zero-line-drawn-fakes)
[![Agents](https://img.shields.io/badge/Agents-Claude%20Code%20%7C%20Codex%20%7C%20Antigravity%20%7C%20Cursor%20%7C%20DeepSeek-orange.svg)](#30-second-quick-install)

**Sister Project**: Looking for native **EPLAN Electric P8** (`2.7–2.9` & `2022–2027`) `.zw1` schematic automation? Check out 👉 [`eplan-electrical-schematic-skill`](https://github.com/jkdodin2003/eplan-electrical-schematic-skill)

</div>

---

## 🎯 Why Generic AI Agents Fail on Electrical AutoCAD Drawings

Without domain guardrails and headless native tooling, generic AI agents routinely trigger **7 costly engineering failures**:

1. **Drawing fake components with loose lines & rectangles**: Instead of using official symbol libraries or downloading real vendor 2D CAD footprints, AI sketches rectangles and labels text inside — instantly unprofessional and unusable.
2. **Fake "CAD" PDFs via `matplotlib` / `reportlab` or raw `ezdxf` exports**: Missing genuine editable DWGs, shifted CJK/TrueType font alignment caches, and leaked `EZDXF_META` third-party fingerprints.
3. **Brittle COM automation & bloated MCP servers**: Live AutoCAD COM deadlocks on dialogs and hijacks desktop focus; 200+ tool MCP servers burn tens of thousands of context tokens per turn.
4. **Version lockouts & stuck paper-space tabs**: Saving only in R2018 breaks older AutoCAD/ZWCAD/GstarCAD viewers; leaving the active tab in an empty Layout confuses recipients.
5. **Silent `accoreconsole` crashes & visual text/line collisions**: Native access violations (`0xC0000005`) can exit with code `0`; bounding-box checks miss overlapping strokes without rendered PNG visual QA.
6. **Legacy template contamination**: Overwriting client originals, leaving ghost entities outside borders, broken local image paths, old project/cabinet prefixes, and non-idempotent handle patches (`eWasErased`).
7. **Violating electrical safety fundamentals**: Isolator placed downstream of the main transformer, RCD tripping alarm circuits, safety interlocks wired into standard PLC DI, 2-pin symbols faking 3-wire sensors, or shipping `.py`/`.log`/`README` junk inside client deliverables.

**`autocad-electrical-schematic-skill`** distills lessons from **20+ real-world industrial electrical CAD projects** into a zero-GUI **`accoreconsole.exe`** workflow with **7 battle-tested Python scripts, 3 specialized tracks, and 4 hard QA gates**.

---

## 🧱 Strict Component Sourcing Policy (Zero Line-Drawn Fakes)

Every electrical component in schematics, control panels, and layouts must obey this **3-tier sourcing hierarchy**:

| Tier | Mandatory Source | Scope | Enforcement |
| :---: | :--- | :--- | :--- |
| **Tier 1 (First)** | **Local Official Libraries & Client Master Blocks** | Schematics (`GB2` / `IEC-60617` native blocks), template retrofits (1:1 master block cloning), panel layouts (ACADE Panel Footprint libs) | Run `probe_symbols.py` first to measure exact `X?TERM*` pin coordinates (`< 0.5 mm` wire snap tolerance) |
| **Tier 2 (Required)** | **Official Vendor 2D CAD Downloads** | Any model absent locally (Siemens SIOS/Mall, Schneider, ABB, Mitsubishi, Omron, Inovance, CHINT, Phoenix Contact, Weidmüller, Weintek, etc.) | Fetch genuine vendor `.dwg`/`.dxf` footprints from manufacturer portals or TraceParts / PARTcommunity / CADENAS, normalize into clean `BLOCK` definitions |
| **Tier 3 (Last Resort)** | **Only if no vendor CAD exists publicly** | Rare/custom components confirmed absent from vendor sites | **Never draw loose lines/empty boxes.** Inform the user explicitly and build a reusable attributed `BLOCK` strictly from official datasheet dimensions, terminal zones, and mounting holes |

---

## 🏗️ Three-Track Headless Architecture

```mermaid
flowchart LR
    A["0. doctor.py Preflight<br/>Auto-detect accoreconsole<br/>Year / Locale / GB2 & IEC Libs"] --> B{"Select Single Primary Track"}
    B -->|New Electrical Schematics| T1["Track 1: Native Schematic Build<br/>probe_symbols.py pin probing<br/>acade_sheet_engine.py<br/>GB2 / IEC-60617 + WDP/AEPX"]
    B -->|Client WDP/DWG Retrofit| T2["Track 2: Master Clone & Patch<br/>Read-only SHA-256 baseline<br/>normalize_imv.py diff matrix<br/>Idempotent handle edits + block cloning"]
    B -->|Cabinet Layout / Arch Overlay| T3["Track 3: Layout + Native Finalize<br/>Local Footprint / Vendor CAD Blocks<br/>1:1 mm ezdxf composition<br/>finalize_dxf_to_dwg.py TrustedDWG"]
    T1 --> G["4-Gate QA Pipeline (audit_and_diff.py)<br/>1. Reopen AUDIT=0 + Crash-Marker Sentinel<br/>2. 16-Metric Geometry Collision + Semantic Diff<br/>3. Component Sourcing & Residue Blacklist Check<br/>4. Native Vector PDF -> High-DPI PNG Visual QA & Clean Delivery"]
    T2 --> G
    T3 --> G
```

---

## 🧩 Version Compatibility Matrix

| Dimension | Supported Range | Automatic Handling |
| :--- | :--- | :--- |
| **AutoCAD / ACADE Host** | **2020 – 2027+** | `doctor.py` discovers `accoreconsole.exe` via env vars, Windows Registry, and `C:\`–`G:\` drives — zero hardcoded paths |
| **Locales** | `en-US` / `zh-CN` | Auto-switches `-PLOT` paper size strings (`MM` vs `毫米`) and script encodings (`utf-8-sig` vs `gbk`) |
| **DWG Output Format** | **Default `2007` (`AC1021`)** · Optional `2010` / `2013` / `2018` | Universal compatibility across AutoCAD 2007–2027, ZWCAD, GstarCAD, Tangent; verified via binary 6-byte header check |
| **Headless `.NET` Plugins** | `net48` (2020–2024) · `net8.0` (2025–2026) · `net10.0` (2027) | Includes `acade_dotnet_headless.csproj.tmpl` (forbids `AcMgd.dll` to prevent headless UI crash) |
| **AI Coding Agents** | **Claude Code · Codex · Antigravity · Cursor · DeepSeek Harness** | Standard `SKILL.md` format — zero heavy MCP server required |

---

## 🛠️ Included Headless Tooling (`skills/cad/scripts/`)

- **`doctor.py`**: Read-only environment probe for `accoreconsole.exe`, product type, locale, `GB2`/`IEC-60617` libraries, `.dwt` templates, `.pc3` plotters, `.NET` SDKs, and Python packages.
- **`cad_core.py`**: Safe headless runner with silent sysvars, **unique Crash-Marker sentinel verification** (catches silent `0xC0000005` crashes), DWG inspection, version conversion, and native plotting.
- **`probe_symbols.py`**: Probes exact `X1TERM*`–`X8TERM*` pin coordinates and titleblock attributes from local `GB2`/`IEC-60617` libraries before drawing a single wire.
- **`acade_sheet_engine.py`**: Track 1 engine generating multi-sheet native DWGs, relative-path `.wdp/.aepx/.wdt/.wdl` project files, and native vector PDFs.
- **`normalize_imv.py`**: Track 2 preprocessor normalizing client Excel/CSV equipment lists, expanding tag ranges (`M01-M07`), and catching duplicates or ambiguous safety classifications.
- **`finalize_dxf_to_dwg.py`**: Track 3 native finalizer converting `ezdxf` DXF into genuine Autodesk TrustedDWG — forces SHX↔TTF font cache rebuild, strips `EZDXF_META`, builds locked Paper Space viewports for native vector PDFs, returns to `Model` space, runs `_PURGE` + `_AUDIT _Y` + `_ZOOM _E`.
- **`audit_and_diff.py`**: 4-gate verifier (`audit-dwg`, `check-wdp`, `diff`, `pack-check` with PDF-to-PNG rendering for mandatory visual inspection).

---

## 🚀 30-Second Quick Install

### Option 1: Let Your AI Agent Auto-Deploy

Clone or download this repository and send the prompt below to **Claude Code / Codex / Antigravity / Cursor / DeepSeek Harness** (more prompts in [`PROMPTS.md`](./PROMPTS.md)):

```text
Please follow AGENT_AUTO_DEPLOY.md in this repository to install the AutoCAD Electrical CAD Skill (cad):
1. Run deploy.ps1 with the right -Target (Agents / Antigravity / Codex / Claude / DeepSeek) without overwriting any existing copy;
2. Install required Python packages (ezdxf pypdf pypdfium2 pillow openpyxl);
3. Run scripts/doctor.py and report detected AutoCAD/ACADE version, symbol libraries, templates, and track readiness.
```

### Option 2: PowerShell One-Liner

```powershell
# Universal Agents (~/.agents/skills/cad)
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Agents -InstallDeps

# Claude Code (~/.claude/skills/cad)
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Claude -InstallDeps

# Codex (~/.codex/skills/cad)
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Codex -InstallDeps

# Antigravity (~/.gemini/config/skills/cad)
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Antigravity -InstallDeps
```

Open a new session and invoke `/cad` (or `$cad` in Codex)!

---

## 🌐 Industrial Automation AI Ecosystem (`jkdodin2003`)

| Repository | Domain & Capabilities |
| :--- | :--- |
| **[`autocad-electrical-schematic-skill`](https://github.com/jkdodin2003/autocad-electrical-schematic-skill)** *(This Repo)* | Headless AutoCAD / ACADE (2020–2027+) TrustedDWG Electrical Schematic & Cabinet Layout Skill |
| **[`eplan-electrical-schematic-skill`](https://github.com/jkdodin2003/eplan-electrical-schematic-skill)** | EPLAN Electric P8 (2.7–2.9 & 2022–2027) Native API Electrical Schematic Skill |
| **[`inovance-autoshop-mcp`](https://github.com/jkdodin2003/inovance-autoshop-mcp)** | Zero-GUI Headless MCP & Skill for Inovance AutoShop PLCs (`H5U`/`Easy`/`H3U`, 50+ models) |
| **[`xinje-automation-mcp`](https://github.com/jkdodin2003/xinje-automation-mcp)** | Zero-GUI Headless MCP & Skill for Xinje PLC (`XDPPro` LD/C/ST) & TouchWin HMI (`.txp`) |
| **[`proface-gpproex-mcp`](https://github.com/jkdodin2003/proface-gpproex-mcp)** | Zero-GUI Headless MCP & Skill for Pro-face GP-Pro EX (`.prx`/`.prxe`, 231 HMIs, 132 PLC drivers) |
| **[`ai-ics-guide`](https://github.com/jkdodin2003/ai-ics-guide)** | Desktop AI ICS Playbook & Launcher (Tauri v2) for PLC / HMI / EPLAN / AutoCAD Engineers |

---

## 📄 License

Released under the [MIT License](./LICENSE). Star ⭐ the repo if it saves you hours of electrical CAD rework!
