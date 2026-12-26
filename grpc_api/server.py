"""Lifecycle helpers for the in-process grpc.aio server (port 50051)."""
from __future__ import annotations

import logging
import os

import grpc

from grpc_api.auth import AuthInterceptor
from grpc_api.gen.fastapi_postgres.v1 import (
    auth_pb2_grpc,
    device_pb2_grpc,
    event_pb2_grpc,
)
from grpc_api.services import AuthServicer, DeviceServicer, EventServicer

logger = logging.getLogger(__name__)

DEFAULT_GRPC_HOST = "0.0.0.0"
DEFAULT_GRPC_PORT = 50051

_server: grpc.aio.Server | None = None


def create_grpc_server(
    host: str | None = None, port: int | None = None
) -> tuple[grpc.aio.Server, int]:
    host = host if host is not None else os.getenv("GRPC_HOST", DEFAULT_GRPC_HOST)
    if port is None:
        port = int(os.getenv("GRPC_PORT", str(DEFAULT_GRPC_PORT)))

    server = grpc.aio.server(interceptors=[AuthInterceptor()])
    auth_pb2_grpc.add_AuthServiceServicer_to_server(AuthServicer(), server)
    device_pb2_grpc.add_DeviceServiceServicer_to_server(DeviceServicer(), server)
    event_pb2_grpc.add_EventServiceServicer_to_server(EventServicer(), server)
    bound_port = server.add_insecure_port(f"{host}:{port}")
    if bound_port == 0:
        raise RuntimeError(f"could not bind gRPC server to {host}:{port}")
    return server, bound_port


async def start_grpc_server(
    host: str | None = None, port: int | None = None
) -> int:
    global _server
    if _server is not None:
        raise RuntimeError("gRPC server is already running")
    server, bound_port = create_grpc_server(host=host, port=port)
    await server.start()
    _server = server
    logger.info("gRPC server listening on %s:%s", host or os.getenv("GRPC_HOST", DEFAULT_GRPC_HOST), bound_port)
    return bound_port


async def stop_grpc_server(grace: float = 5.0) -> None:
    global _server
    server, _server = _server, None
    if server is not None:
        await server.stop(grace)
        logger.info("gRPC server stopped")
