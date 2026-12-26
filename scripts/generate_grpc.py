#!/usr/bin/env python3
"""Regenerate committed gRPC Python stubs from proto/fastapi_postgres/v1.

Requires the development-only generator package:

    pip install grpcio-tools==1.71.0
    python scripts/generate_grpc.py

The generated files under grpc_api/gen/ are committed so the runtime image
does not need grpcio-tools or protoc.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTO_DIR = ROOT / "proto"
OUT_DIR = ROOT / "grpc_api" / "gen"
PACKAGE = "fastapi_postgres.v1"


def main() -> int:
    try:
        import grpc_tools
        from grpc_tools import protoc
    except ImportError:
        print(
            "grpcio-tools is not installed; run: pip install grpcio-tools==1.71.0",
            file=sys.stderr,
        )
        return 1

    proto_files = sorted((PROTO_DIR / "fastapi_postgres" / "v1").glob("*.proto"))
    if not proto_files:
        print(f"no .proto files found under {PROTO_DIR}", file=sys.stderr)
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    well_known = Path(grpc_tools.__file__).resolve().parent / "_proto"
    args = [
        "grpc_tools.protoc",
        f"-I{PROTO_DIR}",
        f"-I{well_known}",
        f"--python_out={OUT_DIR}",
        f"--grpc_python_out={OUT_DIR}",
        *[str(path) for path in proto_files],
    ]
    rc = protoc.main(args)
    if rc != 0:
        return rc

    # Turn generated absolute imports ("from fastapi_postgres.v1 import x_pb2")
    # into package-relative imports so grpc_api.gen works without sys.path
    # manipulation.
    import_re = re.compile(
        rf"^from {re.escape(PACKAGE)} import (\w+) as (\w+)$", re.MULTILINE
    )
    for pb2_grpc in OUT_DIR.rglob("*_pb2_grpc.py"):
        text = pb2_grpc.read_text(encoding="utf-8")
        pb2_grpc.write_text(
            import_re.sub(r"from . import \1 as \2", text), encoding="utf-8"
        )

    for directory in [OUT_DIR, *(p for p in OUT_DIR.rglob("*") if p.is_dir())]:
        init = directory / "__init__.py"
        if not init.exists():
            init.write_text("", encoding="utf-8")

    print("Generated gRPC stubs:")
    for path in sorted(OUT_DIR.rglob("*.py")):
        print(f"  {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
