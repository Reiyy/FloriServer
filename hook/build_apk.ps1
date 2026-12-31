param(
    [string]$SdkDir = "",
    [string]$ToolsSdkDir = "",
    [string]$BuildToolsVersion = "",
    [string]$PlatformVersion = "",
    [string]$NdkVersion = "",
    [string]$KeystorePath = "$env:USERPROFILE\.android\debug.keystore",
    [string]$KeyAlias = "androiddebugkey",
    [string]$StorePass = "android",
    [string]$KeyPass = "android"
)

$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
if ($Root.StartsWith("\\")) {
    $Mapped = Get-PSDrive -PSProvider FileSystem | Where-Object {
        $_.DisplayRoot -and $Root.StartsWith($_.DisplayRoot, [System.StringComparison]::OrdinalIgnoreCase)
    } | Select-Object -First 1
    if ($Mapped) {
        $Root = $Mapped.Root.TrimEnd("\") + $Root.Substring($Mapped.DisplayRoot.Length)
    }
}

if (-not $SdkDir) {
    foreach ($candidate in @($env:ANDROID_HOME, $env:ANDROID_SDK_ROOT, "D:\AndroidSDK", "$env:LOCALAPPDATA\Android\Sdk")) {
        if ($candidate -and (Test-Path $candidate)) {
            $SdkDir = $candidate
            break
        }
    }
}
if (-not $SdkDir -or -not (Test-Path $SdkDir)) {
    throw "Android SDK directory not found. Set -SdkDir or ANDROID_HOME."
}

if (-not $ToolsSdkDir) {
    $ToolsSdkDir = $SdkDir
}

if (-not $BuildToolsVersion) {
    $btDir = Get-ChildItem -Path (Join-Path $SdkDir "build-tools") -Directory -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | Select-Object -First 1
    if (-not $btDir) { throw "No build-tools found under $SdkDir\build-tools" }
    $BuildToolsVersion = $btDir.Name
}

if (-not $PlatformVersion) {
    $platDir = Get-ChildItem -Path (Join-Path $SdkDir "platforms") -Directory -Filter "android-*" -ErrorAction SilentlyContinue |
        Sort-Object { [int]($_.Name -replace '^android-(\d+).*', '$1') } -Descending | Select-Object -First 1
    if (-not $platDir) { throw "No platforms found under $SdkDir\platforms" }
    $PlatformVersion = $platDir.Name
}

if (-not $NdkVersion) {
    $ndkRoot = Join-Path $ToolsSdkDir "ndk"
    if (-not (Test-Path $ndkRoot)) { $ndkRoot = Join-Path $SdkDir "ndk" }
    $ndkDir = Get-ChildItem -Path $ndkRoot -Directory -ErrorAction SilentlyContinue |
        Sort-Object Name -Descending | Select-Object -First 1
    if (-not $ndkDir) { throw "No NDK found under $ndkRoot" }
    $NdkVersion = $ndkDir.Name
    $ToolsSdkDir = Split-Path $ndkRoot -Parent
}

Write-Host "Using SDK=$SdkDir | build-tools=$BuildToolsVersion | platform=$PlatformVersion | NDK=$NdkVersion"

$AppDir = Join-Path $Root "app\src\main"
$CppDir = Join-Path $AppDir "cpp"
$StubDir = Join-Path $Root "xposed-stub\src\main\java"
$BuildDir = Join-Path $Root "build-cli"
$OutDir = Join-Path $Root "out"

$Aapt2 = Join-Path $SdkDir "build-tools\$BuildToolsVersion\aapt2.exe"
$D8Jar = Join-Path $SdkDir "build-tools\$BuildToolsVersion\lib\d8.jar"
$ZipAlign = Join-Path $SdkDir "build-tools\$BuildToolsVersion\zipalign.exe"
$ApkSignerJar = Join-Path $SdkDir "build-tools\$BuildToolsVersion\lib\apksigner.jar"
$AndroidJar = Join-Path $SdkDir "platforms\$PlatformVersion\android.jar"

$NdkBinDir = Join-Path $ToolsSdkDir "ndk\$NdkVersion\toolchains\llvm\prebuilt\windows-x86_64\bin"
$ClangXx = Join-Path $NdkBinDir "clang++.exe"
$LlvmStrip = Join-Path $NdkBinDir "llvm-strip.exe"
$LlvmReadelf = Join-Path $NdkBinDir "llvm-readelf.exe"

foreach ($p in @($Aapt2, $D8Jar, $ZipAlign, $ApkSignerJar, $AndroidJar, $KeystorePath, $ClangXx)) {
    if (-not (Test-Path $p)) {
        throw "Required tool/file not found: $p"
    }
}

$JavaCmd = Get-Command java -ErrorAction SilentlyContinue
$JavacCmd = Get-Command javac -ErrorAction SilentlyContinue
$JavaExe = if ($JavaCmd) { $JavaCmd.Source } else { "D:\Java\Eclipse Adoptium\jdk-11.0.31.11-hotspot\bin\java.exe" }
$JavacExe = if ($JavacCmd) { $JavacCmd.Source } else { "D:\Java\Eclipse Adoptium\jdk-11.0.31.11-hotspot\bin\javac.exe" }
if (-not (Test-Path $JavaExe) -or -not (Test-Path $JavacExe)) {
    throw "java/javac not found. Add JDK bin to PATH."
}

if (Test-Path $BuildDir) {
    Remove-Item -Recurse -Force $BuildDir
}
New-Item -ItemType Directory -Force -Path $BuildDir, $OutDir | Out-Null

$NativeOutDir = Join-Path $BuildDir "jniLibs"
$ResFlatDir = Join-Path $BuildDir "res-flat"
$StubClassesDir = Join-Path $BuildDir "stub-classes"
$AppClassesDir = Join-Path $BuildDir "app-classes"
$GenDir = Join-Path $BuildDir "gen"
$DexDir = Join-Path $BuildDir "dex"
New-Item -ItemType Directory -Force -Path $NativeOutDir, $ResFlatDir, $StubClassesDir, $AppClassesDir, $GenDir, $DexDir | Out-Null

Write-Host "[0/6] Building native librotaenotime.so (arm64-v8a & armeabi-v7a) with NDK Clang..."
$AbiMatrix = @(
    @{ Abi = "arm64-v8a"; Target = "aarch64-none-linux-android23"; LinkFlags = @("-Wl,-z,max-page-size=16384") },
    @{ Abi = "armeabi-v7a"; Target = "armv7a-linux-androideabi23"; LinkFlags = @() }
)
$TimeCpp = Join-Path $CppDir "time_hook.cpp"
foreach ($Cfg in $AbiMatrix) {
    $Abi = $Cfg.Abi
    $TargetTriple = $Cfg.Target
    $LibOutAbiDir = Join-Path $NativeOutDir $Abi
    New-Item -ItemType Directory -Force -Path $LibOutAbiDir | Out-Null
    $OutSo = Join-Path $LibOutAbiDir "librotaenotime.so"
    $CompileLinkArgs = @(
        "--target=$TargetTriple",
        "-std=c++17",
        "-Os",
        "-fPIC",
        "-fno-exceptions",
        "-fno-rtti",
        "-ffunction-sections",
        "-fdata-sections",
        "-fvisibility=hidden",
        "-Wall",
        "-Wextra",
        "-Wno-unused-parameter",
        "-shared",
        "-nostdlib++",
        "-Wl,--as-needed",
        "-Wl,--gc-sections",
        "-Wl,--exclude-libs,ALL"
    ) + $Cfg.LinkFlags + @($TimeCpp, "-llog", "-ldl", "-o", $OutSo)

    & $ClangXx @CompileLinkArgs
    if ($LASTEXITCODE -ne 0) { throw "Compiling/linking librotaenotime.so failed for $Abi" }
    if (Test-Path $LlvmStrip) {
        & $LlvmStrip --strip-unneeded $OutSo
        if ($LASTEXITCODE -ne 0) { throw "llvm-strip failed for $Abi" }
    }
    if (Test-Path $LlvmReadelf) {
        $DynOut = & $LlvmReadelf -d $OutSo
        if ($LASTEXITCODE -ne 0) { throw "llvm-readelf failed for $Abi" }
        if ($DynOut -match 'libc\+\+_shared\.so') {
            throw "Unexpected DT_NEEDED libc++_shared.so in $Abi/librotaenotime.so"
        }
    }
    Write-Host "  -> Built $Abi/librotaenotime.so ($((Get-Item $OutSo).Length) bytes)"
}

Write-Host "[1/6] Compiling compileOnly Xposed stubs..."
$StubSources = Get-ChildItem -Path $StubDir -Recurse -Filter "*.java" | ForEach-Object { $_.FullName }
& $JavacExe -source 8 -target 8 -encoding UTF-8 -bootclasspath $AndroidJar -d $StubClassesDir @StubSources
if ($LASTEXITCODE -ne 0) { throw "Stub javac failed" }

Push-Location $Root
try {
    $RelAppDir = "app\src\main"
    $RelBuildDir = "build-cli"
    $RelOutDir = "out"
    $RelResFlatDir = "$RelBuildDir\res-flat"
    $RelGenDir = "$RelBuildDir\gen"
    $RelDexDir = "$RelBuildDir\dex"
    $RelAppClassesDir = "$RelBuildDir\app-classes"
    $RelStubClassesDir = "$RelBuildDir\stub-classes"
    $RelUnalignedApk = "$RelBuildDir\unaligned.apk"
    $RelAlignedApk = "$RelBuildDir\aligned.apk"
    $RelFinalApk = "$RelOutDir\FloriServerHelper-v1.0.0.apk"

    $ManifestText = Get-Content -Raw -Encoding UTF8 "$RelAppDir\AndroidManifest.xml"
    if ($ManifestText -notmatch 'package=') {
        $ManifestText = $ManifestText -replace '<manifest\s+', '<manifest package="floriserver.helper" '
    }
    $RelManifest = "$RelBuildDir\AndroidManifest.xml"
    [System.IO.File]::WriteAllText((Join-Path $BuildDir "AndroidManifest.xml"), $ManifestText, [System.Text.UTF8Encoding]::new($false))

    $ResFiles = Get-ChildItem -Path "$RelAppDir\res" -Recurse -File | ForEach-Object {
        $_.FullName.Substring($Root.Length + 1)
    }
    Write-Host "[2/6] Compiling Android resources with aapt2..."
    & $Aapt2 compile -o "$RelResFlatDir\resources.zip" @ResFiles
    if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

    & $Aapt2 link `
        -I $AndroidJar `
        --manifest $RelManifest `
        --min-sdk-version 23 `
        --target-sdk-version 34 `
        --version-code 1 `
        --version-name "1.0.0" `
        -A "$RelAppDir\assets" `
        --java $RelGenDir `
        -o $RelUnalignedApk `
        "$RelResFlatDir\resources.zip"
    if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

    Write-Host "[3/6] Compiling FloriServer Helper Java sources..."
    $AppSources = @(
        Get-ChildItem -Path "$RelAppDir\java" -Recurse -Filter "*.java" | ForEach-Object { $_.FullName.Substring($Root.Length + 1) }
        Get-ChildItem -Path $RelGenDir -Recurse -Filter "*.java" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName.Substring($Root.Length + 1) }
    )
    $ClassPath = $RelStubClassesDir
    & $JavacExe -source 8 -target 8 -encoding UTF-8 -bootclasspath $AndroidJar -classpath $ClassPath -d $RelAppClassesDir @AppSources
    if ($LASTEXITCODE -ne 0) { throw "App javac failed" }

    Write-Host "[4/6] Converting classes to classes.dex via d8 (excluding compileOnly stubs)..."
    $ClassFiles = Get-ChildItem -Path $RelAppClassesDir -Recurse -Filter "*.class" | ForEach-Object { $_.FullName.Substring($Root.Length + 1) }
    & $JavaExe -cp $D8Jar com.android.tools.r8.D8 --release --min-api 23 --lib $AndroidJar --classpath $RelStubClassesDir --output $RelDexDir @ClassFiles
    if ($LASTEXITCODE -ne 0) { throw "d8 failed" }

    Write-Host "[5/6] Packaging classes.dex & uncompressed native .so libs into APK and zipaligning..."
    $ParentDir = Split-Path $Root -Parent
    $PythonCandidates = @(
        (Join-Path $ParentDir "server\.venv\Scripts\python.exe"),
        "D:\Python\Python312\python.exe"
    )
    $PythonExe = $PythonCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $PythonExe) {
        $PythonCmd = Get-Command python -ErrorAction SilentlyContinue
        if (-not $PythonCmd) { throw "Python not found for ZIP_STORED APK packaging" }
        $PythonExe = $PythonCmd.Source
    }
    $PackPy = @'
import sys, zipfile, os

apk_path, dex_path, arm64_so, arm32_so = sys.argv[1:5]
tmp_path = apk_path + ".tmp"
drop_entries = {
    "classes.dex",
    "lib/arm64-v8a/librotaenotime.so",
    "lib/armeabi-v7a/librotaenotime.so",
}
with zipfile.ZipFile(apk_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
    for info in zin.infolist():
        if info.filename in drop_entries:
            continue
        data = zin.read(info.filename)
        ctype = zipfile.ZIP_STORED if info.filename == "resources.arsc" or info.filename.endswith(".so") else zipfile.ZIP_DEFLATED
        zi = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
        zi.compress_type = ctype
        zi.external_attr = info.external_attr
        zout.writestr(zi, data, compress_type=ctype)
    zout.write(dex_path, "classes.dex", compress_type=zipfile.ZIP_DEFLATED)
    zout.write(arm64_so, "lib/arm64-v8a/librotaenotime.so", compress_type=zipfile.ZIP_STORED)
    zout.write(arm32_so, "lib/armeabi-v7a/librotaenotime.so", compress_type=zipfile.ZIP_STORED)
os.replace(tmp_path, apk_path)
'@
    $PackScript = Join-Path $BuildDir "pack_apk.py"
    [System.IO.File]::WriteAllText($PackScript, $PackPy, [System.Text.UTF8Encoding]::new($false))
    & $PythonExe $PackScript `
        (Join-Path $BuildDir "unaligned.apk") `
        (Join-Path $DexDir "classes.dex") `
        (Join-Path $NativeOutDir "arm64-v8a\librotaenotime.so") `
        (Join-Path $NativeOutDir "armeabi-v7a\librotaenotime.so")
    if ($LASTEXITCODE -ne 0) { throw "APK zip packaging failed" }

    & $ZipAlign -f -p 4 $RelUnalignedApk $RelAlignedApk
    if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }
    & $ZipAlign -c -p 4 $RelAlignedApk
    if ($LASTEXITCODE -ne 0) { throw "zipalign verification failed" }

    Write-Host "[6/6] Signing APK with apksigner..."
    & $JavaExe -jar $ApkSignerJar sign `
        --ks $KeystorePath `
        --ks-key-alias $KeyAlias `
        --ks-pass "pass:$StorePass" `
        --key-pass "pass:$KeyPass" `
        --out $RelFinalApk `
        $RelAlignedApk
    if ($LASTEXITCODE -ne 0) { throw "apksigner sign failed" }

    & $JavaExe -jar $ApkSignerJar verify --verbose $RelFinalApk
    if ($LASTEXITCODE -ne 0) { throw "apksigner verify failed" }

    Write-Host "Build succeeded: $(Join-Path $OutDir 'FloriServerHelper-v1.0.0.apk')"
} finally {
    Pop-Location
    if (Test-Path $BuildDir) {
        Remove-Item -Recurse -Force $BuildDir
    }
}
