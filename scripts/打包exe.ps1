# 重新打包 exe（需要 Python 3.10+，第一次会联网装 PyInstaller）
# 用法：在 weread_pc 目录下执行  powershell -ExecutionPolicy Bypass -File .\scripts\打包exe.ps1

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$icon = (Resolve-Path (Join-Path $PSScriptRoot "..\assets\app.ico")).Path

$python = "python"
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    $candidates = @(
        "$env:USERPROFILE\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
    )
    $found = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $found) { throw "没找到 Python，请先安装 Python 3.10+ 并勾选 Add to PATH" }
    $python = $found
}

# 打包解释器必须能 import PIL，否则产物缺 Pillow，exe 的截图/识图全不可用
& $python -c "import PIL" | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "==> 当前 Python 缺少 Pillow，先安装" -ForegroundColor Yellow
    & $python -m pip install pillow
    if ($LASTEXITCODE -ne 0) { throw "打包用的 Python 缺少 Pillow 且自动安装失败，产物将无法截图" }
}

& $python -m pip install --upgrade pyinstaller
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 安装失败" }

Write-Host "==> 单文件版" -ForegroundColor Cyan
& $python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name "微信读书答题助手" --icon "$icon" `
    --distpath dist --workpath ".build\pj_onefile" --specpath .build `
    weread_helper.py

Write-Host "==> 便携文件夹版" -ForegroundColor Cyan
& $python -m PyInstaller --noconfirm --clean --onedir --windowed `
    --name "微信读书答题助手" --icon "$icon" `
    --distpath ".build\portable" --workpath ".build\pj_onedir" --specpath .build `
    weread_helper.py

# 产物守卫：warn 文件出现 missing PIL 说明依赖没打进去，宁可失败也不发布坏 exe
if (Select-String -Path ".build\pj_onefile\*\warn-*.txt",".build\pj_onedir\*\warn-*.txt" -Pattern "missing module named PIL\b" -Quiet) {
    throw "产物缺少 Pillow（见 .build 下 warn 文件），已中止发布"
}

$zip = "dist\微信读书答题助手-便携版.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path ".build\portable\微信读书答题助手" -DestinationPath $zip

Get-ChildItem dist | Select-Object Name, @{n="MB";e={[math]::Round($_.Length/1MB,1)}}
Write-Host "完成。产物在 dist\" -ForegroundColor Green
