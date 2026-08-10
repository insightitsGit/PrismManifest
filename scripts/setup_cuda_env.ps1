# PrismManifest — configure CUDA_HOME shim for Numba on Windows (RTX 50 / CUDA 12 wheels).
# Usage: . .\scripts\setup_cuda_env.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Shim = Join-Path $Root ".cuda_home_shim"
$Site = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\Lib\site-packages"
if (-not (Test-Path $Site)) {
  $py = python -c "import site; print(site.getsitepackages()[-1])"
  $Site = $py.Trim()
}
$PipNvvm = Join-Path $Site "nvidia\cuda_nvcc\nvvm"
$PipRt = Join-Path $Site "nvidia\cuda_runtime\bin"

if (-not (Test-Path (Join-Path $PipNvvm "bin\nvvm64_40_0.dll"))) {
  Write-Error "Missing nvidia-cuda-nvcc-cu12 — run: python -m pip install nvidia-cuda-nvcc-cu12 nvidia-cuda-runtime-cu12"
}
if (-not (Test-Path (Join-Path $PipRt "cudart64_12.dll"))) {
  Write-Error "Missing nvidia-cuda-runtime-cu12 — run: python -m pip install nvidia-cuda-runtime-cu12"
}

New-Item -ItemType Directory -Force -Path "$Shim\nvvm\bin", "$Shim\nvvm\libdevice", "$Shim\bin" | Out-Null
Copy-Item (Join-Path $PipNvvm "bin\nvvm64_40_0.dll") (Join-Path $Shim "nvvm\bin\nvvm64_40_0.dll") -Force
Copy-Item (Join-Path $PipNvvm "bin\nvvm64_40_0.dll") (Join-Path $Shim "nvvm\bin\nvvm.dll") -Force
$bc = Get-ChildItem (Join-Path $PipNvvm "libdevice") -Filter "libdevice*.bc" | Select-Object -First 1
Copy-Item $bc.FullName (Join-Path $Shim "nvvm\libdevice\libdevice.10.bc") -Force
Copy-Item (Join-Path $PipRt "cudart64_12.dll") (Join-Path $Shim "bin\cudart64_12.dll") -Force
Copy-Item (Join-Path $PipRt "cudart64_12.dll") (Join-Path $Shim "bin\cudart.dll") -Force

$env:CUDA_HOME = $Shim
$env:CUDA_PATH = $Shim
$env:PATH = "$Shim\bin;$Shim\nvvm\bin;$PipRt;$env:PATH"
Write-Host "CUDA_HOME=$env:CUDA_HOME (Numba shim ready)"
