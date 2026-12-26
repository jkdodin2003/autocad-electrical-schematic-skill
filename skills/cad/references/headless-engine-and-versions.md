# 无头引擎架构与全版本 AutoCAD 兼容手册（2020–2027+）

本手册规范如何**不打开 AutoCAD 桌面窗口**完成 90% 以上的电气制图、改图、出图与自审工作，并确保生成的图纸能在客户任意版本 CAD 上稳定打开。

---

## 1. 为什么坚持无头 `accoreconsole.exe`，拒绝重型 COM / MCP？

| 方案 | 实测结论 | 原因 |
| :--- | :--- | :--- |
| **`accoreconsole.exe` 无头引擎 + Python/AutoLISP/轻量 `.NET`** | **唯一主推** | 独立子进程 1~3 秒开图/写图/打印/退出，零窗口干扰、不抢焦点、不碰用户桌面上未保存的图纸；与 `ezdxf` 互补覆盖新建与改造全场景 |
| 活体 AutoCAD COM (`pywin32`) | **默认禁用** | 高频调用极易报 `RPC_E_CALL_REJECTED`；用户正在执行命令时直接失败；弹窗或未保存图纸会导致进程死锁 |
| 重型 AutoCAD MCP（如 240+ 工具集 / `AUTOCAD-ELECTRICAL-MCP`） | **默认禁用** | 每轮吞掉数万上下文 token；多个开源 ACADE MCP 经实测以普通直线冒充智能导线、自扫 CSV 冒充原生报表、硬编码旧注册表，性价比远低于 CLI+脚本 |

---

## 2. 全版本运行环境自动探测（禁止硬编码安装路径）

开工第一步必须运行 `python scripts/doctor.py`，脚本按以下优先级自动定位本机 `accoreconsole.exe`：
1. 环境变量：`ACCORECONSOLE` / `ACCORECONSOLE_PATH` / `AUTOCAD_DIR` / `ACADE_DIR`
2. 系统 `PATH` 中的 `accoreconsole.exe`
3. Windows 注册表 `HKLM/HKCU\SOFTWARE\Autodesk\AutoCAD\*\*\AcadLocation`
4. 磁盘常见安装路径扫描（`C:\`～`G:\` 下 `Program Files\Autodesk\AutoCAD*`、`autocad*\AutoCAD*` 等）

同时自动识别：
- **产品类型**：是否含 `Acade\` 子目录（AutoCAD Electrical vs 标准 AutoCAD）
- **语言包**：`zh-CN` / `en-US`（直接决定 `-PLOT` 纸张名称使用 `毫米` 还是 `MM`）
- **官方电气符号库**：`C:\Users\Public\Documents\Autodesk\Acade <Year>\Libs\gb2\` 与 `iec-60617\`
- **国标样板目录**：`%LOCALAPPDATA%\Autodesk\AutoCAD Electrical <Year>\R*\chs\Template\ACE_GB_a3.dwt`（及 A0/A1/A2、`acadiso.dwt`）

### 脚本编码跨版本规则
- **AutoCAD 2021–2027+**（默认 `LISPSYS=1`）：`.scr` 与 `.lsp` 写 `utf-8-sig`（带 BOM UTF-8），完整支持中文图层名与图签。
- **AutoCAD 2020 及更早版本**：中文 Windows 上自动回落为 `gbk` 编码。
- **控制台标准输出解码**：`accoreconsole.exe` 在 Windows 上默认输出 `UTF-16-LE`（检测前 400 字节含 `\x00` 即按 `utf-16-le` 解码）。

---

## 3. 输出 DWG 全版本兼容矩阵

客户电脑可能是 AutoCAD 2007/2010/2013/2018/2020/2024/2027，也可能是天正、浩辰、中望或 CAD 看图王。

| `--dwg-version` 参数 | DWG 文件头 | 适用范围 | 使用建议 |
| :---: | :---: | :--- | :--- |
| **`2007`（默认）** | `AC1021` | **全版本通吃**（AutoCAD 2007–2027 + 天正/浩辰/中望/看图王） | 客户未指定版本时**默认首选**，彻底杜绝“低版本打不开”返工 |
| `2010` | `AC1024` | AutoCAD 2010–2027 | 客户指定 2010 体系时选用 |
| `2013` | `AC1027` | AutoCAD 2013–2027（高校课设/国内老设计院常见） | 客户明确指定 2013/2014/2016 时选用 |
| `2018` | `AC1032` | AutoCAD 2018–2027（现代高版本原生模板） | 修改高版本客户原图且需保留原生高阶对象（如大型成套模板或变电站二次原图）时保持原版 `2018` |

> **关键规则**：`SAVEAS` 写入前必须先删除已存在的同名目标文件，否则 `accoreconsole` 会停在“是否替换现有文件？”提示处超时；每次保存后必须用二进制读取前 6 字节核验头标识（`AC1021/AC1024/AC1027/AC1032`）。

---

## 4. 无头执行安全红线与 Crash-Marker 哨兵

1. **路径 ≤ 240 字符，统一正斜杠**：LISP/SCR 内全部使用 `C:/...` 形式，短工作路径优先。
2. **强制关闭交互弹窗**：每个脚本开头固定写入：
   ```lisp
   (setvar "SECURELOAD" 0)
   (setvar "FILEDIA" 0)
   (setvar "CMDDIA" 0)
   (setvar "ATTDIA" 0)
   (setvar "ATTREQ" 0)
   (setvar "EXPERT" 5)
   ```
3. **Crash-Marker 哨兵（防静默崩溃）**：
   - `accoreconsole.exe` 触发原生访问违例 (`0xC0000005`) 时可能静默退出且返回码为 `0`！
   - `cad_core.py` 在每个脚本末尾 `_.QUIT` 前自动注入唯一随机哨兵 `(princ "\n__CAD_CORE_OK__:<nonce>\n")`。**日志里没看到哨兵一律判失败**，同时扫描 `Unknown command` / `未知命令` / `; error:` / `; 错误:` / `FATAL ERROR`。
4. **永远先切回模型空间再保存**：保存前强制 `(setvar "CTAB" "Model")` + `(command "_.ZOOM" "_E")`，避免客户打开 DWG 卡在空白打印布局页误以为“画不了线”。

---

## 5. 无头 `.NET` 插件跨版本规范（高阶任务按需使用）

当需要原生操作复杂 `Table`、动态块参数、高速遍历数万实体或调用 `AcDbMgd` 事务时，按以下规则编译并 `NETLOAD`：

| AutoCAD 年份 | 内部版本 | TargetFramework | NuGet / 引用 DLL |
| :--- | :--- | :--- | :--- |
| **2027** | R26.0 | `net10.0-windows` | `AutoCAD.NET.Core` + `AutoCAD.NET.Model` (`26.0.0`) |
| **2025–2026** | R25.0–R25.1 | `net8.0-windows` | `AcCoreMgd.dll` + `AcDbMgd.dll`（本机安装目录） |
| **2020–2024** | R23.1–R24.3 | `net48` | `AcCoreMgd.dll` + `AcDbMgd.dll`（本机安装目录） |

- **铁律 1**：无头插件**严禁引用 `AcMgd.dll`**，严禁构造 `PaletteSet` 或访问 `Ribbon`（无头环境下 `Ribbon == null`，实例化 UI 会直接 `0xC0000005` 闪退）。
- **铁律 2**：`.csproj` 必须使用 `<PlatformTarget>x64</PlatformTarget>`，**不要写 `<RuntimeIdentifier>win-x64</RuntimeIdentifier>`**（否则输出进入 `win-x64/` 子目录导致 AutoCAD 找不到程序集），且 AutoCAD DLL 必须 `<Private>false</Private>`（`ExcludeAssets="runtime"`）。模板见 `templates/acade_dotnet_headless.csproj.tmpl`。

---

## 6. AutoCAD Electrical (ACADE) 无头能力诚实边界

经在 `AutoCAD Electrical 2027` 真实工业图纸实测验证：
- ✅ **无头 100% 可闭环**：插入真实 `gb2` / `iec-60617` 符号块与 `WD_M` 块、读写 `TAG1/TAG2/TERM01..04/SIGCODE/XREF/MFG/CAT` 属性、写入合法相对路径 `.wdp/.aepx/.wdt/.wdl`、校验 WDP 与 DWG 一致性、句柄级精准修改既有 ACADE 图纸、原生 PDF 出图、重开 `AUDIT 0 错` 回读验证。
- ❌ **无头模式不支持**：`accoreconsole.exe /product ACADE` 不会加载完整 Electrical 桌面 ARX 宿主（`AceUtilsArx.arx / WD_Utils.arx / wd_dwg.arx` 返回 `"na"`，缺 `ACE_OPEN_FILE`）。因此：
  - **无法在无头模式刷新 ACADE 活动项目数据库（`.mdb`）**；
  - **无法自动跑全项目线号重排、父子交叉引用自动更新、原生 ACADE BOM/接线表报表、带超链接整集 PDF 发布**。
- **工程纪律**：若客户仅需标准 DWG + WDP + 矢量 PDF（90% 单子），无头即达交付标准，交付说明中客观注明“尚未在 ACADE 桌面项目管理器执行数据库重编”；若客户硬要求 ACADE 原生刷库/联动超链接 PDF，须明确提示客户（或在获得授权后于桌面版 ACADE 执行项目级 `AEREBUILDDB` + `AEUPDATEXREF` + `AEPUBLISH` 末步收尾），**绝不假装已经刷库**。
