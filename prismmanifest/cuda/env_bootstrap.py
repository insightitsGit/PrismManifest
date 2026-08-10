"""Ensure Numba can find NVVM/cudart on Windows via project shim + pip wheels."""

from __future__ import annotations

import os
import shutil
import site
from pathlib import Path


def _site_packages() -> list[Path]:
    paths = []
    try:
        paths.extend(Path(p) for p in site.getsitepackages())
    except Exception:  # noqa: BLE001
        pass
    sp = site.getusersitepackages()
    if sp:
        paths.append(Path(sp))
    return paths


def ensure_cuda_home_shim(root: Path | None = None) -> Path | None:
    """
    Materialize ``.cuda_home_shim`` and set CUDA_HOME/CUDA_PATH/PATH if needed.

    Returns shim path when configured, else None.
    Safe no-op when NVVM already resolves or wheels are absent.
    """
    if os.environ.get("PRISMMANIFEST_SKIP_CUDA_SHIM") == "1":
        return None

    root = root or Path(__file__).resolve().parents[2]
    shim = root / ".cuda_home_shim"

    pip_nvvm_dll = None
    pip_libdevice = None
    pip_cudart = None
    for sp in _site_packages():
        cand = sp / "nvidia" / "cuda_nvcc" / "nvvm" / "bin" / "nvvm64_40_0.dll"
        if cand.is_file():
            pip_nvvm_dll = cand
        for bc in (sp / "nvidia" / "cuda_nvcc" / "nvvm" / "libdevice").glob("libdevice*.bc"):
            pip_libdevice = bc
            break
        cand_rt = sp / "nvidia" / "cuda_runtime" / "bin" / "cudart64_12.dll"
        if cand_rt.is_file():
            pip_cudart = cand_rt

    if not (pip_nvvm_dll and pip_libdevice and pip_cudart):
        return None

    (shim / "nvvm" / "bin").mkdir(parents=True, exist_ok=True)
    (shim / "nvvm" / "libdevice").mkdir(parents=True, exist_ok=True)
    (shim / "bin").mkdir(parents=True, exist_ok=True)

    def _copy_if_needed(src: Path, dst: Path) -> None:
        try:
            if dst.is_file() and dst.stat().st_size == src.stat().st_size:
                return
            shutil.copy2(src, dst)
        except PermissionError:
            # DLL already mapped by another process — leave existing shim file.
            if not dst.is_file():
                raise

    _copy_if_needed(pip_nvvm_dll, shim / "nvvm" / "bin" / "nvvm64_40_0.dll")
    _copy_if_needed(pip_nvvm_dll, shim / "nvvm" / "bin" / "nvvm.dll")
    _copy_if_needed(pip_libdevice, shim / "nvvm" / "libdevice" / "libdevice.10.bc")
    _copy_if_needed(pip_cudart, shim / "bin" / "cudart64_12.dll")
    _copy_if_needed(pip_cudart, shim / "bin" / "cudart.dll")

    os.environ["CUDA_HOME"] = str(shim)
    os.environ["CUDA_PATH"] = str(shim)
    prefix = f"{shim / 'bin'}{os.pathsep}{shim / 'nvvm' / 'bin'}{os.pathsep}{pip_cudart.parent}"
    # Avoid duplicating shim paths on every import
    path = os.environ.get("PATH", "")
    if str(shim / "bin") not in path:
        os.environ["PATH"] = prefix + os.pathsep + path

    # Clear Numba path cache if already imported
    try:
        from numba.cuda import cuda_paths

        if hasattr(cuda_paths.get_cuda_paths, "_cached_result"):
            delattr(cuda_paths.get_cuda_paths, "_cached_result")
    except Exception:  # noqa: BLE001
        pass
    return shim
