# Build C++ Group 3 FlatBuffer gate (requires CMake + OpenSSL + C++17 toolchain).
# Usage: powershell -File scripts/build_cpp_gate.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Src = Join-Path $Root "cpp\gate"
$Build = Join-Path $Src "build"

if (-not (Get-Command cmake -ErrorAction SilentlyContinue)) {
    Write-Host "cmake not found on PATH. Install CMake and OpenSSL, then re-run."
    Write-Host "  winget install Kitware.CMake"
    Write-Host "  winget install ShiningLight.OpenSSL"
    exit 2
}

New-Item -ItemType Directory -Force -Path $Build | Out-Null

# Prefer ShiningLight OpenSSL-Win64 Dev (headers + libs) when present.
$OpenSsl = "C:\Program Files\OpenSSL-Win64"
$CmakeArgs = @("-S", $Src, "-B", $Build)
if (Test-Path (Join-Path $OpenSsl "include\openssl\ssl.h")) {
  $CmakeArgs += @(
    "-DOPENSSL_ROOT_DIR=$OpenSsl",
    "-DOPENSSL_INCLUDE_DIR=$OpenSsl\include"
  )
  $env:Path = "$OpenSsl\bin;" + $env:Path
  Write-Host "Using OpenSSL at $OpenSsl"
}

cmake @CmakeArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
cmake --build $Build --config Release
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$Env:PRISMMANIFEST_GATE_ENFORCE = (Get-ChildItem -Recurse $Build -Filter "prismmanifest_gate_enforce*" |
    Where-Object { $_.Extension -in ".exe", "" } |
    Select-Object -First 1).FullName
$Env:PRISMMANIFEST_CANONICALIZE = (Get-ChildItem -Recurse $Build -Filter "prismmanifest_canonicalize*" |
    Where-Object { $_.Extension -in ".exe", "" } |
    Select-Object -First 1).FullName
$Dll = Get-ChildItem -Recurse $Build -Filter "prismmanifest_c.dll" | Select-Object -First 1
if ($Dll) {
  $Env:PRISMMANIFEST_C_DLL = $Dll.FullName
  Write-Host "PRISMMANIFEST_C_DLL=$Env:PRISMMANIFEST_C_DLL"
} else {
  Write-Host "WARN: prismmanifest_c.dll not found (in-process bridge unavailable)"
}

Write-Host "Built. Run: python -m pytest -q tests/test_cpp_gate_enforce.py"
Write-Host "PRISMMANIFEST_GATE_ENFORCE=$Env:PRISMMANIFEST_GATE_ENFORCE"
