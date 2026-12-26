# 实战提示词模板（中英双语 / Practical Prompts）

## 1. 一键自动部署提示词（中文 / English）

**中文（发给 Claude Code / Codex / Antigravity / Cursor / DeepSeek Harness）：**
```text
请严格按照本仓库的 AGENT_AUTO_DEPLOY.md 帮我部署 AutoCAD 电气图纸技能（cad）：
1. 根据当前环境运行 deploy.ps1（-Target Agents / Antigravity / Codex / Claude / DeepSeek），如果目标目录已有旧版请先停止汇报，绝不静默覆盖；
2. 检查并安装缺失的 Python 依赖（ezdxf pypdf pypdfium2 pillow openpyxl）；
3. 跑完 scripts/doctor.py 环境体检，输出本机 AutoCAD/ACADE 版本、符号库、样板和三条轨道的就绪报告。
```

**English:**
```text
Please follow AGENT_AUTO_DEPLOY.md in this repository to deploy the AutoCAD Electrical CAD Skill (cad):
1. Run deploy.ps1 with the matching -Target (Agents / Antigravity / Codex / Claude / DeepSeek) without overwriting any existing copy;
2. Install missing Python packages (ezdxf pypdf pypdfium2 pillow openpyxl);
3. Run scripts/doctor.py and report detected AutoCAD/ACADE version, GB2/IEC-60617 libraries, templates, and track readiness.
```

---

## 2. 轨道 1：从零新建工业电气原理图（强标准库、零手绘假器件）

```text
请启用 /cad 技能，按轨道 1（原生原理图新建）完成本次电气原理图设计，严格遵守十一条红线：
1. 先跑 scripts/doctor.py 体检环境，再对本次用到的所有 GB2 / IEC-60617 符号跑 scripts/probe_symbols.py 实测真实引脚坐标，绝不盲猜引脚；
2. 所有元器件必须使用官方符号库或品牌官网原厂 CAD 图块，严禁用普通线条/方框手绘拼凑替代元器件；
3. 未确认的供电制式、保护整定、驱动器针脚或开孔尺寸先用虚框标「待确认 / HOLD」，绝不瞎编；
4. 默认输出 AutoCAD 2007 (AC1021) 全版本兼容 DWG + 相对路径 WDP + AutoCAD 原生打印矢量 PDF；
5. 跑完四道硬门控（audit-dwg --strict-geom + check-wdp + pack-check --render-dir），渲染出 PNG 后逐页看整图和密集区确认零压字、零乱码再交付。

以下是本次项目的具体工艺与电气需求：
（在此粘贴设备清单、电压等级、控制逻辑等要求）
```

---

## 3. 轨道 2：客户模板工程 / 既有大套 DWG 精准改造

```text
请启用 /cad 技能，按轨道 2（母版克隆与句柄级改造）修改以下客户图纸：
1. 先把客户原件完整复制到 work/baseline/ 并记录 SHA-256，绝不覆盖原件；
2. 若有新设备表，先用 scripts/normalize_imv.py 标准化并建立 KEEP/MODIFY/ADD/DELETE/BY_OTHERS/BLOCKED 差异矩阵；
3. 新增元器件必须 1:1 克隆原厂图块或从标准库/品牌官网下载原厂 CAD 图块，严禁炸块覆盖或用散线手绘器件；
4. 修改脚本必须句柄级幂等；改完后跑 audit_and_diff.py diff 语义比对 + --blacklist 扫雷旧客户名/旧项目号（要求 0 残留），重开 AUDIT=0 并逐页看 PNG 后输出净包。

原始工程路径与修改清单：
（在此粘贴原图路径和修改要求）
```

---

## 4. 轨道 3：控制柜外形 / 安装板 / 门板开孔图（强原厂图块）

```text
请启用 /cad 技能，按轨道 3（布局构图 + 无头固化）绘制控制柜 1:1（mm）外形、安装板与门板开孔图：
1. 柜内所有断路器、接触器、PLC、变频器、伺服、电源、按钮指示灯与仪表，必须优先调用本机 Panel Footprint 器件库或去品牌官网（西门子/施耐德/ABB/三菱/汇川/正泰/威纶通等）扒取真实原厂 2D DWG/DXF 图块，严禁拿空方框加文字凑数；若极个别型号官网确无公开图档，先明确告诉我并严格按官方手册真实外形与安装孔封装标准 BLOCK；
2. 校核正视/侧视/俯视投影一致、线槽与散热净距合理、门板开孔避开加强筋；
3. 严禁直接交 ezdxf 输出！必须过 scripts/finalize_dxf_to_dwg.py 重刷中文字体缓存、清除 EZDXF_META、切回 Model 空间存正版 TrustedDWG（2007 兼容）并出矢量 PDF；
4. 跑完 audit-dwg --strict-geom 与 pack-check --render-dir，对安装板与门板阵列放大目检零压字后再交付。

控制柜尺寸与器件清册如下：
（在此粘贴柜体规格与器件型号清单）
```
