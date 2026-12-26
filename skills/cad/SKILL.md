---
name: cad
description: >-
  Headless AutoCAD / AutoCAD Electrical (ACADE 2020-2027+) electrical drawing workflow via accoreconsole.
  Use when creating electrical schematics (GB2/IEC-60617, WDP/DWG), modifying existing DWG/templates,
  building cabinet layouts (ezdxf + TrustedDWG finalization), auditing/diffing DWGs, or exporting vector PDFs.
  专用于 AutoCAD 电气图纸无头绘制、改造、校审与净包交付（独立于 EPLAN），强制使用标准库或官网原厂 CAD 元器件图块，严禁线条/方框手绘拼凑，支持 /cad 触发。
version: 1.0.0
license: MIT
platforms: [windows]
metadata:
  hermes:
    tags: [autocad, autocad-electrical, acade, dwg, dxf, wdp, electrical-cad, schematic, cabinet, headless]
---

# AutoCAD 电气版全版本无头制图与零返工技能 (`/cad`)

本技能专攻 **AutoCAD / AutoCAD Electrical（2020–2027+ 全版本）** 电气图纸自动化绘制、改造、校审与净包交付，**独立于 EPLAN**（若客户明确要求 EPLAN `.zw1/.epj`，请切换独立 EPLAN 技能）。

**核心原则**：不打开 AutoCAD 桌面窗口、不依赖脆弱 COM 或重型 MCP，全程以本机无头 **`accoreconsole.exe`** + 官方符号库（`GB2` / `IEC-60617`）+ `ezdxf`/轻量 `.NET` 实现**真 DWG（默认 2007 `AC1021` 全版本兼容）+ 原生矢量 PDF + 四道硬门控验收**。

---

## 一、第一步：先体检、再选轨道（禁止凭记忆开工）

1. **必须先跑环境体检**：
   ```bash
   python scripts/doctor.py
   ```
   自动探测本机 `accoreconsole.exe`、年份、语言包（`zh-CN`/`en-US`）、`GB2`/`IEC-60617` 符号库、`ACE_GB_*.dwt` 样板、Python 依赖（`ezdxf`/`pypdf`/`pypdfium2`/`PIL`/`openpyxl`）与 `.NET SDK`。禁止硬编码安装路径。
2. **三轨智能路由（按输入资料选唯一主路线）**：

| 场景 | 轨道 | 主力脚本 | 必读手册 |
| :--- | :--- | :--- | :--- |
| 无客户底图，从零新建工业/教学**电气原理图** | **轨道 1：原生原理图新建** | `probe_symbols.py` → `acade_sheet_engine.py` | [`references/three-track-workflows.md`](references/three-track-workflows.md) |
| 客户给**模板工程 (WDP/DWG) + 新 IMV/MIV**，或**既有大套 DWG 改造/二审修改** | **轨道 2：母版克隆与句柄级改造** | `normalize_imv.py` → `cad_core.py` → `audit_and_diff.py diff` | [`references/three-track-workflows.md`](references/three-track-workflows.md) |
| **控制柜外形/安装板/门板开孔图**，或**建筑底图叠加消防/强弱电平面** | **轨道 3：`ezdxf` 构图 + 无头固化** | `ezdxf` → `finalize_dxf_to_dwg.py` | [`references/three-track-workflows.md`](references/three-track-workflows.md) |

---

## 二、十一条不可违背的工程红线（防“AI 味”与返工）

1. **【元器件强制库源与官网扒取铁律｜严禁线条手绘替代！】**：
   - **凡是图纸上需要出现元器件（无论是电气原理图符号，还是控制柜安装板/门板/平面图中的断路器、接触器、PLC、变频器、伺服、电源、按钮、仪表、端子等），一律严禁用普通 `LINE` / `POLYLINE` / `RECTANGLE` / `CIRCLE` 散线或空框手绘拼凑替代！**
   - 必须严格按以下三级优先级获取最专业、最真实的元器件：
     1. **第一优先（本机标准库 / 客户原厂块）**：原理图必须调用 ACADE 官方 `GB2` / `IEC-60617` 原生符号块（先跑 `probe_symbols.py` 实测引脚）；柜体布局/旧图改造优先使用本机标准 Panel Footprint 库或 1:1 克隆客户母版中的原厂图块；
     2. **第二优先（去品牌官网扒真实原厂 CAD 图块）**：本机库里没有的型号，必须主动检索并从**品牌官网产品支持/下载页**（如西门子 SIOS/Mall、施耐德、ABB、三菱、欧姆龙、汇川、正泰、德力西、菲尼克斯、魏德米勒、威纶通等）或权威工业零件库（TraceParts / PARTcommunity / CADENAS）下载该型号真实原厂 2D `.dwg` / `.dxf` 轮廓图块或官方符号库，经清洗转为标准 `BLOCK` 后导入使用；
     3. **第三兜底（仅当官网确无公开 CAD 档且已核实）**：严禁随手画空框糊弄！必须明确告知用户“官网无现成 CAD 档”，仅允许严格依据**官方技术手册实测的外形、端子区与安装孔尺寸**封装成带完整属性与安装孔细节的标准 `BLOCK`（标注手册出处与待复核），绝不散线画个框写字交差。
2. **严禁伪 CAD 出图**：禁止用 Python `matplotlib`/`reportlab` 直接画 PDF 充数，禁止直接改 PDF 冒充 CAD 改图；最终 PDF 必须由已落盘的原生 DWG 经 AutoCAD `.pc3` 打印。
3. **先探库后画图，绝不盲猜引脚**：轨道 1 用到任何 `GB2`/`IEC-60617` 符号块，先跑 `scripts/probe_symbols.py` 实测真实 `X?TERM*` 引脚坐标和图签属性，导线端点精确贴合引脚。
4. **默认全版本兼容交付**：客户未指定版本时，一律默认保存为 **AutoCAD 2007 (`AC1021`)**（AutoCAD 2007–2027 / 天正 / 浩辰 / 中望 / 看图王通吃）；客户指定版本时支持 `--dwg-version 2010|2013|2018`（改客户 2018 高版本母版时保持原版）。
5. **过无头固化防错位与乱码**：凡经 `ezdxf` 生成的 DXF，必须经 `finalize_dxf_to_dwg.py` 切换 SHX↔TTF 强制重刷 `simhei.ttf` 对齐缓存、删除 `EZDXF_META` 字典、`_PURGE` + `_AUDIT _Y`、切回 `Model` 空间并 `_ZOOM _E` 后存为正版 TrustedDWG。禁用 `hzdx.shx`。
6. **不覆盖原件，所有改图必须备份 + 幂等**：先复制基线并记录 SHA-256；批处理句柄删改须先读属性再删除，容忍重跑时缺失句柄（防 `eWasErased`/`eUnknownHandle`）；路径不得超过 240 字符。
7. **严禁瞎编型号、开孔尺寸、电流与针脚**：未查证手册或客户未确认的参数（供电制式、保护整定、驱动器针脚、屏幕开孔、安全等级）用虚框标 `待确认 / HOLD`，绝不擅填，未闭环前绝不标“可施工/已审核”。
8. **死守电气安全与隔离常识**：隔离开关在主变上游；漏电跳闸不得切断报警与故障上传电源；安全功能严禁接普通 PLC DI；三线传感器须画独立三引脚；交直流端子分区加隔板；反转/门机先停稳再切向。详见 [`references/electrical-rules-and-pitfalls.md`](references/electrical-rules-and-pitfalls.md)。
9. **如实守住 ACADE 无头边界**：`accoreconsole.exe` 可 100% 完成 DWG/块属性/WDP/PDF/重开 AUDIT，但**无法刷新桌面 ACADE 项目数据库（`.mdb`）、自动重排全项目线号或出原生 ACADE 报表**。不得假装已经刷库通过。详见 [`references/headless-engine-and-versions.md`](references/headless-engine-and-versions.md)。
10. **实测制图，无证据不宣称通过**：每次运行必须检查 **Crash-Marker 哨兵**（防 `0xC0000005` 静默崩）与 `Unknown command == 0`；交付前必须对**最终落盘 DWG 重新打开**完成 `audit-dwg` + `check-wdp` + PNG 视觉逐页目检。
11. **净包隔离与人话沟通**：内部脚本/日志/备份放 `work/`，`delivery/` 客户包经 `pack-check` 做到零脚本、零 `README`/报价/聊天、零 AI 元数据痕迹；向客户追问缺项时用精简工程师口语，只问卡点，不甩机器长料号表。

---

## 三、标准四道门控命令速查

```bash
# 1. 环境体检 & 符号引脚探库
python scripts/doctor.py
python scripts/probe_symbols.py --standard gb2 --symbols VCB1 VMS1 VCR1 VPB11 VPB12ML VLT1G VFU1 VMO13

# 2. 模板改造 IMV 标准化 / DWG 读写与降存
python scripts/normalize_imv.py "<imv.xlsx>" --out-dir work/imv
python scripts/cad_core.py info "<in.dwg>"
python scripts/cad_core.py convert "<in.dwg>" "<out_2007.dwg>" --dwg-version 2007 --purge --audit-fix

# 3. 轨道 3 DXF 原生固化（刷字体缓存 + 去 EZDXF_META + 锁定视口 + TrustedDWG + 矢量 PDF）
python scripts/finalize_dxf_to_dwg.py work/raw.dxf delivery/final.dwg --pdf-out delivery/final.pdf --dwg-version 2007

# 4. 交付前四道硬审查（重开 AUDIT + 几何碰撞 + 残留扫雷 + WDP 一致性 + 语义 Diff + 净包与 PNG 渲染）
python scripts/audit_and_diff.py audit-dwg delivery/final.dwg --expect-version 2007 --frame 0,0,420,297 --strict-geom
python scripts/audit_and_diff.py check-wdp delivery/Project.wdp
python scripts/audit_and_diff.py diff work/rev1.dxf work/rev2.dxf
python scripts/audit_and_diff.py pack-check delivery/ --render-dir work/qa_png
```

渲染出 `work/qa_png/*.png` 后，**必须用视觉工具逐页检视整图与密集区局部**，确认零压字、零截断、零乱码、投影一致，方可交付。

---

## 四、按需查阅专题手册

- **无头引擎、跨版本兼容与 `.NET` 规范**：[`references/headless-engine-and-versions.md`](references/headless-engine-and-versions.md)
- **三轨详细 SOP（新建原理图 / 模板旧图改造 / 柜体与底图叠加）**：[`references/three-track-workflows.md`](references/three-track-workflows.md)
- **电气工程硬规则与 20+ 实战项目 8 大返工坑库**：[`references/electrical-rules-and-pitfalls.md`](references/electrical-rules-and-pitfalls.md)
- **四道验收清单、净包清洗与工程师话术**：[`references/verification-and-delivery.md`](references/verification-and-delivery.md)
- **配置与 `.NET` 模板**：[`templates/project_profile.example.json`](templates/project_profile.example.json)、[`templates/acade_dotnet_headless.csproj.tmpl`](templates/acade_dotnet_headless.csproj.tmpl)
