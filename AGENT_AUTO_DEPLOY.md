# 🤖 给 AI Agent（Claude Code / Codex / Antigravity / Cursor / DeepSeek Harness）的自动部署指令书

> 如果用户把本仓库地址或压缩包发给了你，并要求你**自动安装、部署和体检 AutoCAD / ACADE 电气图纸技能（`cad` v1.1.0）**，请严格按以下 4 步顺序执行，最后输出如实的中文部署回执。

---

## 步骤 1：运行安全不覆盖的一键部署与环境体检脚本

在仓库根目录根据当前 Agent 类型执行（**若目标目录已存在旧版，脚本会自动中止，绝不静默覆盖**）：

```powershell
# 通用 Agent（%USERPROFILE%\.agents\skills\cad）
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Agents

# Antigravity（%USERPROFILE%\.gemini\config\skills\cad）
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Antigravity

# Codex（%USERPROFILE%\.codex\skills\cad）
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Codex

# Claude Code（%USERPROFILE%\.claude\skills\cad）
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Claude

# DeepSeek Harness（%USERPROFILE%\.dsh\skills\cad）
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target DeepSeek
```

该脚本将自动完成：
1. 检查目标目录是否已有旧版 `cad` 技能（如有则报错停下，提示先备份）；
2. 校验 14 个核心文件齐全并逐个核对 SHA-256 后原子落盘；
3. 自动运行 `scripts\doctor.py` 探测本机 `accoreconsole.exe`、年份（2020–2027+）、语言包（`zh-CN`/`en-US`）、`GB2`/`IEC-60617` 符号库、`ACE_GB_*.dwt` 样板、`.NET SDK` 与 Python 依赖。

---

## 步骤 2：补齐 Python 制图与视觉质检依赖（强烈推荐）

查看 `doctor.py` 输出的 `packages` 状态；若 `ezdxf`、`pypdf`、`pypdfium2`、`PIL`、`openpyxl` 有任意缺失，执行：

```powershell
python -m pip install ezdxf pypdf pypdfium2 pillow openpyxl
```

（若本机无 Python，提示用户安装 64 位 Python 3.10+。）

---

## 步骤 3：核查无头引擎就绪度（只读确认，不弹窗）

确认 `doctor.py` 的三条轨道就绪状态：
- **轨道 1（新建原理图）**：需检测到 `accoreconsole.exe` + 官方 `GB2`/`IEC-60617` 符号库；
- **轨道 2（模板/旧图改造）**：需检测到 `accoreconsole.exe` + `ezdxf`；
- **轨道 3（柜体布局/底图叠加）**：需检测到 `accoreconsole.exe` + `ezdxf`；
- **视觉质检门控**：需 `pypdf` + `pypdfium2` + `PIL` 全部就绪。

若本机未安装 AutoCAD / AutoCAD Electrical，如实告知用户当前仅能执行离线静态解析与规划，无法执行 `accoreconsole` 无头固化与原生出图。

---

## 步骤 4：向用户输出标准「部署就绪回执」

如实汇报以下 4 项（未测项标明未测，不伪装通过）：
1. **Skill 安装路径**与 SHA-256 校验通过情况；
2. **本机 AutoCAD / ACADE 探测结果**（版本号、语言包、`GB2`/`IEC-60617` 符号库路径、样板路径）；
3. **Python 依赖与三轨就绪状态**；
4. **生效提醒**：提示用户新开对话加载技能，之后用 `/cad`（Codex 用 `$cad`）即可直接出图/改图，并遵循**「所有元器件强制使用标准库或官网原厂 CAD 图块、严禁散线手绘替代、交付前过四道门控与 PNG 逐页目检」**铁律。
