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
cmake -S $Src -B $Build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
cmake --build $Build --config Release
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$Env:PARAMGATE_GATE_ENFORCE = (Get-ChildItem -Recurse $Build -Filter "paramgate_gate_enforce*" |
    Where-Object { $_.Extension -in ".exe", "" } |
    Select-Object -First 1).FullName
$Env:PARAMGATE_CANONICALIZE = (Get-ChildItem -Recurse $Build -Filter "paramgate_canonicalize*" |
    Where-Object { $_.Extension -in ".exe", "" } |
    Select-Object -First 1).FullName

Write-Host "Built. Run: python -m pytest -q tests/test_cpp_gate_enforce.py"
Write-Host "PARAMGATE_GATE_ENFORCE=$Env:PARAMGATE_GATE_ENFORCE"
