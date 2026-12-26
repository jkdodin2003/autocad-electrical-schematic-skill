<#
.SYNOPSIS
    AutoCAD / AutoCAD Electrical (ACADE 2020-2027+) 工业级无头电气制图 AI Skill (v1.1.0)
    一键安全部署与环境体检脚本。支持 Agents / Antigravity / Codex / Claude / DeepSeek。
    首次安装专用，绝不静默覆盖旧版本。
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Agents -InstallDeps
    powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Antigravity -InstallDeps
    powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -Target Codex -InstallDeps
#>
param(
    [switch]$InstallDeps,
    [switch]$SkipDoctor,
    [ValidateSet('Agents', 'Antigravity', 'Codex', 'Claude', 'DeepSeek')]
    [string]$Target = 'Agents'
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$pkgRoot = $PSScriptRoot
$skillSrc = Join-Path $pkgRoot "skills\cad"
if (-not (Test-Path (Join-Path $skillSrc "SKILL.md"))) {
    throw "未找到源技能目录: $skillSrc"
}

$skillName = 'cad'
$targetRootMap = @{
    'Agents'      = Join-Path $env:USERPROFILE ".agents"
    'Antigravity' = Join-Path $env:USERPROFILE ".gemini\config"
    'Codex'       = Join-Path $env:USERPROFILE ".codex"
    'Claude'      = Join-Path $env:USERPROFILE ".claude"
    'DeepSeek'    = Join-Path $env:USERPROFILE ".dsh"
}

$profileRoot = $targetRootMap[$Target]
$parent = Join-Path $profileRoot "skills"
$dst = Join-Path $parent $skillName

if (Test-Path -LiteralPath $dst) {
    throw "目标目录已存在旧版技能，已中止且未覆盖：$dst。请先手动备份确认后再迁移。"
}

$coreFiles = @(
    'SKILL.md',
    'references\three-track-workflows.md',
    'references\headless-engine-and-versions.md',
    'references\electrical-rules-and-pitfalls.md',
    'references\verification-and-delivery.md',
    'scripts\doctor.py',
    'scripts\cad_core.py',
    'scripts\probe_symbols.py',
    'scripts\acade_sheet_engine.py',
    'scripts\normalize_imv.py',
    'scripts\finalize_dxf_to_dwg.py',
    'scripts\audit_and_diff.py',
    'templates\project_profile.example.json',
    'templates\acade_dotnet_headless.csproj.tmpl'
)

foreach ($file in $coreFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $skillSrc $file) -PathType Leaf)) {
        throw "安装包缺核心文件：$file；已中止安装。"
    }
}

New-Item -ItemType Directory -Force -Path $parent | Out-Null
$stage = Join-Path $profileRoot ('.cad-stage-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage | Out-Null

try {
    $stagedSkill = Join-Path $stage $skillName
    Copy-Item -LiteralPath $skillSrc -Destination $stagedSkill -Recurse
    foreach ($file in $coreFiles) {
        $srcHash = (Get-FileHash -LiteralPath (Join-Path $skillSrc $file) -Algorithm SHA256).Hash
        $dstHash = (Get-FileHash -LiteralPath (Join-Path $stagedSkill $file) -Algorithm SHA256).Hash
        if ($srcHash -ne $dstHash) {
            throw "文件完整性校验失败：$file"
        }
    }
    [System.IO.Directory]::Move($stagedSkill, $dst)
} finally {
    if (Test-Path -LiteralPath $stage) {
        Remove-Item -LiteralPath $stage -Recurse -Force
    }
}

Write-Host "[OK] 已通过 SHA-256 校验并安全部署 CAD Skill 到：$dst"

$py = Get-Command python -ErrorAction SilentlyContinue
if ($InstallDeps) {
    if ($py) {
        Write-Host ""
        Write-Host ">>> 正在安装 Python 制图与视觉质检依赖 (ezdxf, pypdf, pypdfium2, pillow, openpyxl)..."
        & python -m pip install -q ezdxf pypdf pypdfium2 pillow openpyxl
        if ($LASTEXITCODE -ne 0) {
            throw "技能已安装，但 Python 依赖安装失败（退出码 $LASTEXITCODE）。"
        }
        Write-Host "[OK] Python 依赖安装完成。"
    } else {
        Write-Warning "未检测到 python 命令，跳过依赖安装，请先安装 64 位 Python 3.10+。"
    }
}

if (-not $SkipDoctor) {
    if ($py) {
        Write-Host ""
        Write-Host ">>> 正在执行本机 AutoCAD / ACADE 环境只读体检 (doctor.py)..."
        & python (Join-Path $dst "scripts\doctor.py")
    } else {
        Write-Warning "未检测到 python 命令，跳过 doctor.py 环境体检。"
    }
}

Write-Host ""
Write-Host "[DONE] 部署流程结束。请新开一个 Agent 对话会话，使用 /cad（Codex 用 `$cad）即可启用。"
