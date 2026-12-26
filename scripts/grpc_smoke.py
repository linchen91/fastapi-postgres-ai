#!/usr/bin/env python3
"""Smoke-test the gRPC API on a running API instance.

Examples:
    # Inside the OpenShift pod
    oc exec deployment/api -n fastapi-postgres -- \
        python scripts/grpc_smoke.py --target 127.0.0.1:50051

    # Local Docker Compose
    python scripts/grpc_smoke.py --target 127.0.0.1:50051
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import grpc  # noqa: E402

from grpc_api.gen.fastapi_postgres.v1 import (  # noqa: E402
    auth_pb2,
    auth_pb2_grpc,
    device_pb2,
    device_pb2_grpc,
    event_pb2,
    event_pb2_grpc,
)


async def _run(target: str, account: str, password: str, timeout: float) -> int:
    passed = 0
    failed = 0

    def ok(label: str) -> None:
        nonlocal passed
        passed += 1
        print(f"    ok   {label}")

    def fail(label: str, detail: str) -> None:
        nonlocal failed
        failed += 1
        print(f"    FAIL {label} - {detail}")

    async with grpc.aio.insecure_channel(target) as channel:
        auth = auth_pb2_grpc.AuthServiceStub(channel)
        devices = device_pb2_grpc.DeviceServiceStub(channel)
        events = event_pb2_grpc.EventServiceStub(channel)

        try:
            await devices.ListDevices(
                device_pb2.ListDevicesRequest(), timeout=timeout
            )
            fail("unauthenticated request is rejected", "call unexpectedly succeeded")
        except grpc.aio.AioRpcError as exc:
            if exc.code() == grpc.StatusCode.UNAUTHENTICATED:
                ok(f"unauthenticated request is rejected ({exc.code().name})")
            else:
                fail("unauthenticated request is rejected", f"got {exc.code().name}")

        try:
            login = await auth.Login(
                auth_pb2.LoginRequest(account=account, password=password),
                timeout=timeout,
            )
            if not login.access_token:
                fail("login returns a bearer token", "empty access_token")
                return 1
            ok("login returns a bearer token")
        except grpc.aio.AioRpcError as exc:
            fail("login returns a bearer token", f"{exc.code().name}: {exc.details()}")
            return 1

        metadata = (("authorization", f"Bearer {login.access_token}"),)

        try:
            listed = await devices.ListDevices(
                device_pb2.ListDevicesRequest(), metadata=metadata, timeout=timeout
            )
            ok(f"authenticated ListDevices ({len(listed.devices)} device(s))")
        except grpc.aio.AioRpcError as exc:
            fail("authenticated ListDevices", f"{exc.code().name}: {exc.details()}")

        watch = events.WatchEvents(
            event_pb2.WatchEventsRequest(), metadata=metadata, timeout=timeout
        )
        try:
            first = await watch.read()
            if first.HasField("snapshot"):
                ok(f"WatchEvents snapshot ({len(first.snapshot.events)} event(s))")
            else:
                fail("WatchEvents snapshot", "first message was not a snapshot")
        except grpc.aio.AioRpcError as exc:
            fail("WatchEvents snapshot", f"{exc.code().name}: {exc.details()}")
        finally:
            watch.cancel()

    print(f"==> {passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        default=os.getenv("GRPC_TARGET", "127.0.0.1:50051"),
        help="gRPC host:port (default: %(default)s)",
    )
    parser.add_argument(
        "--account",
        default=os.getenv("OPENSHIFT_ADMIN_ACCOUNT", "admin"),
    )
    parser.add_argument(
        "--password",
        default=os.getenv("OPENSHIFT_ADMIN_PASSWORD", "admin123"),
    )
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()
    return asyncio.run(_run(args.target, args.account, args.password, args.timeout))


if __name__ == "__main__":
    raise SystemExit(main())
