param(
    [switch]$BuildWebUI,
    [switch]$StageRelease,
    [switch]$Clean,
    [ValidateSet("auto", "mingw64", "msvc", "zig")]
    [string]$Compiler = "auto",
    [ValidateSet("cached", "temporary")]
    [string]$OnefileCacheMode = "cached",
    [int]$Jobs = 0,
    [string]$OutputDir = ""
)

$ErrorActionPreference = "Stop"

$ServerRoot = $PSScriptRoot
if ($ServerRoot.StartsWith("\\")) {
    $Mapped = Get-PSDrive -PSProvider FileSystem | Where-Object {
        $_.DisplayRoot -and $ServerRoot.StartsWith($_.DisplayRoot, [System.StringComparison]::OrdinalIgnoreCase)
    } | Select-Object -First 1
    if ($Mapped) {
        $ServerRoot = $Mapped.Root.TrimEnd("\") + $ServerRoot.Substring($Mapped.DisplayRoot.Length)
    }
}

$PythonExe = Join-Path $ServerRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    throw "Virtual environment python not found: $PythonExe. Create .venv and install requirements first."
}

$null = & $PythonExe -c "import nuitka" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Nuitka is not installed in .venv. Run: .\.venv\Scripts\pip.exe install -r requirements-build.txt"
}

$WebUiSrcDir = Join-Path $ServerRoot "webui"
$WebUiDistDir = Join-Path $ServerRoot "app\static\webui"
$WebUiIndex = Join-Path $WebUiDistDir "index.html"
if ($BuildWebUI -or -not (Test-Path $WebUiIndex)) {
    Write-Host "[1/4] Building WebUI static bundle..."
    Push-Location $WebUiSrcDir
    try {
        if (-not (Test-Path (Join-Path $WebUiSrcDir "node_modules"))) {
            & npm install
            if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
        }
        & npm run build
        if ($LASTEXITCODE -ne 0) { throw "npm run build failed" }
    } finally {
        Pop-Location
    }
}
if (-not (Test-Path $WebUiIndex)) {
    throw "WebUI static bundle missing: $WebUiIndex"
}

$Version = (& $PythonExe -c "import tomllib, pathlib; print(tomllib.loads(pathlib.Path(r'$ServerRoot\pyproject.toml').read_text(encoding='utf-8'))['project']['version'])").Trim()
if (-not $Version) { $Version = "1.0.0" }
$WinVersionParts = @($Version.Split(".") | ForEach-Object { if ($_ -match '^\d+$') { $_ } else { "0" } })
while ($WinVersionParts.Count -lt 4) { $WinVersionParts += "0" }
$WinVersion = ($WinVersionParts[0..3] -join ".")

$LocalTempBase = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "FloriServer\nuitka-build" } else { Join-Path $env:TEMP "FloriServer-nuitka-build" }
if ($Clean -and (Test-Path $LocalTempBase)) {
    Write-Host "Cleaning local Nuitka build directory: $LocalTempBase"
    Remove-Item -Recurse -Force $LocalTempBase
}
New-Item -ItemType Directory -Force -Path $LocalTempBase | Out-Null

$IconPng = Join-Path $ServerRoot "webui\src\assets\app-icon.png"
$IconIco = Join-Path $LocalTempBase "floriserver.ico"
$HasIcon = $false
if (Test-Path $IconPng) {
    Write-Host "[2/4] Generating Windows .ico from app-icon.png..."
    & $PythonExe -c "
import pathlib, struct
png = pathlib.Path(r'$IconPng').read_bytes()
header = struct.pack('<HHH', 0, 1, 1)
entry = struct.pack('<BBBBHHII', 0, 0, 0, 0, 1, 32, len(png), 22)
pathlib.Path(r'$IconIco').write_bytes(header + entry + png)
"
    if ($LASTEXITCODE -eq 0 -and (Test-Path $IconIco)) {
        $HasIcon = $true
    }
}

$DistRoot = if ($OutputDir) { $OutputDir } else { Join-Path $ServerRoot "dist" }
New-Item -ItemType Directory -Force -Path $DistRoot | Out-Null
$TargetExe = Join-Path $DistRoot "FloriServer.exe"
$BuiltTempExe = Join-Path $LocalTempBase "FloriServer.exe"
if (Test-Path $BuiltTempExe) {
    Remove-Item -Force $BuiltTempExe
}

$NuitkaArgs = @(
    "-m", "nuitka",
    "--mode=onefile",
    "--assume-yes-for-downloads",
    "--onefile-cache-mode=$OnefileCacheMode",
    "--company-name=FloriServer",
    "--product-name=FloriServer",
    "--file-version=$WinVersion",
    "--product-version=$WinVersion",
    "--file-description=FloriServer Local Server for Rotaeno",
    "--include-package=app",
    "--include-package=uvicorn",
    "--include-package=httptools",
    "--include-package=h11",
    "--include-package=websockets",
    "--include-data-dir=$WebUiDistDir=app/static/webui",
    "--nofollow-import-to=pytest",
    "--nofollow-import-to=tests",
    "--output-dir=$LocalTempBase",
    "--output-filename=FloriServer.exe"
)

$ProxyPinTemplate = Join-Path $ServerRoot "tools\proxypin-rewrites.config"
if (Test-Path $ProxyPinTemplate) {
    $NuitkaArgs += "--include-data-files=$ProxyPinTemplate=tools/proxypin-rewrites.config"
}

$LocalZigDir = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "FloriServer\ziglang\ziglang" } else { "" }
if ($LocalZigDir -and (Test-Path (Join-Path $LocalZigDir "zig.exe"))) {
    $env:PATH = "$LocalZigDir;$env:PATH"
}

if ($Compiler -eq "mingw64") {
    $NuitkaArgs += "--mingw64"
} elseif ($Compiler -eq "zig") {
    $NuitkaArgs += "--zig"
} elseif ($Compiler -eq "auto") {
    $HasMsvc = $null -ne (Get-Command cl.exe -ErrorAction SilentlyContinue)
    $HasZig = $null -ne (Get-Command zig.exe -ErrorAction SilentlyContinue)
    $HasNuitkaMingw = $env:LOCALAPPDATA -and (Test-Path (Join-Path $env:LOCALAPPDATA "Nuitka\Nuitka\Cache\downloads\gcc\x86_64\*\mingw64\bin\gcc.exe"))
    if (-not $HasMsvc) {
        if ($HasNuitkaMingw) {
            $NuitkaArgs += "--mingw64"
        } elseif ($HasZig) {
            $NuitkaArgs += "--zig"
        } else {
            $NuitkaArgs += "--mingw64"
        }
    }
}

if ($HasIcon) {
    $NuitkaArgs += "--windows-icon-from-ico=$IconIco"
}
if ($Jobs -gt 0) {
    $NuitkaArgs += "--jobs=$Jobs"
}
$NuitkaArgs += "floriserver.py"

Write-Host "[3/4] Compiling single-file executable with Nuitka (v$Version, cache=$OnefileCacheMode)..."
Write-Host "      Intermediate build dir: $LocalTempBase"
Push-Location $ServerRoot
try {
    & $PythonExe @NuitkaArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Nuitka compilation failed with exit code $LASTEXITCODE"
    }
} finally {
    Pop-Location
}

if (-not (Test-Path $BuiltTempExe)) {
    throw "Expected compiled executable not found: $BuiltTempExe"
}

Write-Host "[4/4] Copying final binary to $TargetExe..."
Copy-Item -Path $BuiltTempExe -Destination $TargetExe -Force
$SizeMb = [math]::Round((Get-Item $TargetExe).Length / 1MB, 2)
Write-Host "Build succeeded: $TargetExe ($SizeMb MB)"

if ($StageRelease) {
    $ReleaseDir = Join-Path $DistRoot "FloriServer-v$Version-win-x64"
    if (Test-Path $ReleaseDir) {
        Remove-Item -Recurse -Force $ReleaseDir
    }
    New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null
    Copy-Item -Path $TargetExe -Destination (Join-Path $ReleaseDir "FloriServer.exe") -Force
    $CfgExample = Join-Path $ServerRoot "config.example.json"
    if (Test-Path $CfgExample) {
        Copy-Item -Path $CfgExample -Destination (Join-Path $ReleaseDir "config.example.json") -Force
    }
    $TablesDir = Join-Path $ServerRoot "Tables"
    if (Test-Path $TablesDir) {
        Copy-Item -Path $TablesDir -Destination (Join-Path $ReleaseDir "Tables") -Recurse -Force
    } else {
        Write-Warning "Tables/ not found under $ServerRoot; release folder created without Tables/."
    }
    Write-Host "Release bundle staged at: $ReleaseDir"
}
