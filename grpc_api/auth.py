"""JWT authentication for gRPC via `authorization: Bearer <token>` metadata.

FastAPI's OAuth2PasswordBearer/Depends cannot be reused directly on gRPC
servicers, so this module validates the same JWT and user lookup centrally in a
server interceptor and exposes the authenticated user via a ContextVar.
"""
from __future__ import annotations

import contextvars
import logging
from typing import Any

import grpc
from jose import JWTError
from sqlalchemy import select

from core import security
from database import AsyncSessionLocal
from models.user import User

logger = logging.getLogger(__name__)

AUTH_METADATA_KEY = "authorization"
PUBLIC_METHODS = frozenset({"/fastapi_postgres.v1.AuthService/Login"})

current_grpc_user: contextvars.ContextVar[User | None] = contextvars.ContextVar(
    "current_grpc_user", default=None
)


class AuthError(Exception):
    def __init__(self, message: str, code: grpc.StatusCode = grpc.StatusCode.UNAUTHENTICATED):
        super().__init__(message)
        self.message = message
        self.code = code


def parse_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    if isinstance(authorization, bytes):
        authorization = authorization.decode("utf-8", errors="ignore")
    parts = authorization.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


async def authenticate_token(token: str | None) -> User:
    if not token:
        raise AuthError("Missing bearer token")
    try:
        payload = security.decode_token(token)
    except JWTError:
        raise AuthError("Invalid or expired token") from None
    username = payload.get("sub")
    if not username:
        raise AuthError("Token invalid")
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.Account == username))
        user = result.scalars().first()
    if user is None:
        raise AuthError("User not found")
    return user


def _reject_handler(handler: grpc.RpcMethodHandler, code: grpc.StatusCode, details: str):
    async def reject(request: Any, context: grpc.aio.ServicerContext) -> None:
        await context.abort(code, details)

    kwargs = {
        "request_deserializer": handler.request_deserializer,
        "response_serializer": handler.response_serializer,
    }
    if handler.request_streaming and handler.response_streaming:
        return grpc.stream_stream_rpc_method_handler(reject, **kwargs)
    if handler.request_streaming:
        return grpc.stream_unary_rpc_method_handler(reject, **kwargs)
    if handler.response_streaming:
        return grpc.unary_stream_rpc_method_handler(reject, **kwargs)
    return grpc.unary_unary_rpc_method_handler(reject, **kwargs)


class AuthInterceptor(grpc.aio.ServerInterceptor):
    def __init__(self, public_methods: frozenset[str] = PUBLIC_METHODS):
        self.public_methods = public_methods

    async def intercept_service(self, continuation, handler_call_details):
        handler = await continuation(handler_call_details)
        if handler is None:
            return None
        if handler_call_details.method in self.public_methods:
            return handler

        metadata = {
            str(key).lower(): value
            for key, value in (handler_call_details.invocation_metadata or ())
        }
        token = parse_bearer_token(metadata.get(AUTH_METADATA_KEY))
        try:
            user = await authenticate_token(token)
        except AuthError as exc:
            return _reject_handler(handler, exc.code, exc.message)
        except Exception:
            logger.exception("gRPC authentication failed unexpectedly")
            return _reject_handler(
                handler,
                grpc.StatusCode.UNAVAILABLE,
                "Authentication service unavailable",
            )

        current_grpc_user.set(user)
        return handler
