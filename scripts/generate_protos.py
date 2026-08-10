#!/usr/bin/env python3
"""Generate Python gRPC stubs from proto/prismmanifest_gate.proto."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTO = ROOT / "proto" / "prismmanifest_gate.proto"
OUT = ROOT / "prismmanifest" / "pb2"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "__init__.py").write_text('"""Generated gRPC stubs."""\n', encoding="utf-8")
    cmd = [
        sys.executable,
        "-m",
        "grpc_tools.protoc",
        f"-I{ROOT / 'proto'}",
        f"--python_out={OUT}",
        f"--grpc_python_out={OUT}",
        str(PROTO),
    ]
    print("running:", " ".join(cmd))
    subprocess.check_call(cmd)

    # Fix import style for package layout.
    grpc_file = OUT / "prismmanifest_gate_pb2_grpc.py"
    text = grpc_file.read_text(encoding="utf-8")
    text = text.replace(
        "import prismmanifest_gate_pb2 as prismmanifest__gate__pb2",
        "from prismmanifest.pb2 import prismmanifest_gate_pb2 as prismmanifest__gate__pb2",
    )
    grpc_file.write_text(text, encoding="utf-8")
    print(f"generated stubs in {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
