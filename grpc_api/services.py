"""gRPC servicers for Auth, Device CRUD and Event publish/watch."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import grpc
from google.protobuf.timestamp_pb2 import Timestamp
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from core import security
from crud import device as crud_device
from database import AsyncSessionLocal
from grpc_api.gen.fastapi_postgres.v1 import (
    auth_pb2,
    auth_pb2_grpc,
    device_pb2,
    device_pb2_grpc,
    event_pb2,
    event_pb2_grpc,
)
from models.user import User
from routers import event as event_router
from routers.event import (
    EVENTS,
    EVENTS_LOCK,
    EventIn,
    EventOut,
    manager,
    publish_event,
)
from schemas import device as schemas_device

_DEVICE_OPTIONAL_FIELDS = {
    "name": "Name",
    "device_type": "DeviceType",
    "params": "Params",
    "lat": "Lat",
    "lng": "Lng",
    "is_active": "IsActive",
    "status": "Status",
}


def _is_proto_set(message, field: str) -> bool:
    return message.HasField(field)


def _device_optional_kwargs(message, *, include_code: bool = False) -> dict:
    kwargs = {}
    if include_code and _is_proto_set(message, "code"):
        kwargs["Code"] = message.code
    for proto_name, model_name in _DEVICE_OPTIONAL_FIELDS.items():
        if _is_proto_set(message, proto_name):
            kwargs[model_name] = getattr(message, proto_name)
    return kwargs


def _timestamp(dt: datetime | None) -> Timestamp | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    timestamp = Timestamp()
    timestamp.FromDatetime(dt)
    return timestamp


def _float(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def device_to_proto(device) -> device_pb2.Device:
    message = device_pb2.Device(
        id=device.Id,
        code=device.Code or "",
    )
    for proto_name, model_name in _DEVICE_OPTIONAL_FIELDS.items():
        value = getattr(device, model_name, None)
        if value is not None:
            if proto_name in ("lat", "lng"):
                value = _float(value)
            setattr(message, proto_name, value)
    created = _timestamp(getattr(device, "CreatedDate", None))
    if created is not None:
        message.created_date.CopyFrom(created)
    updated = _timestamp(getattr(device, "UpdatedDate", None))
    if updated is not None:
        message.updated_date.CopyFrom(updated)
    return message


def _event_to_proto(event: EventOut) -> event_pb2.Event:
    return event_pb2.Event(
        device_id=event.deviceid,
        device_name=event.devicename,
        status=event.status,
        type=event.type,
        event_time=event.eventtime,
    )


def _event_payload_to_proto(payload: dict) -> event_pb2.Event:
    return event_pb2.Event(
        device_id=payload.get("deviceid", ""),
        device_name=payload.get("devicename", ""),
        status=payload.get("status", ""),
        type=payload.get("type", ""),
        event_time=payload.get("eventtime", ""),
    )


class AuthServicer(auth_pb2_grpc.AuthServiceServicer):
    async def Login(self, request, context):
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(User).where(User.Account == request.account)
            )
            user = result.scalars().first()
        if not user or not security.verif_password(request.password, user.Pwd):
            await context.abort(
                grpc.StatusCode.UNAUTHENTICATED, "Account or Password error"
            )
        if user.IsActive == 0:
            await context.abort(grpc.StatusCode.PERMISSION_DENIED, "Account is inactive")
        token = security.create_access_token({"sub": user.Account})
        return auth_pb2.LoginResponse(access_token=token, token_type="bearer")


class DeviceServicer(device_pb2_grpc.DeviceServiceServicer):
    async def ListDevices(self, request, context):
        user_account = request.user_account or None
        async with AsyncSessionLocal() as db:
            devices = await crud_device.get_devices(db, user_account)
        return device_pb2.ListDevicesResponse(
            devices=[device_to_proto(device) for device in devices]
        )

    async def GetDevice(self, request, context):
        async with AsyncSessionLocal() as db:
            device = await crud_device.get_device(db, request.device_id)
        if not device:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Device not found")
        return device_to_proto(device)

    async def CreateDevice(self, request, context):
        payload = schemas_device.DeviceCreate(
            Code=request.code,
            **_device_optional_kwargs(request),
        )
        async with AsyncSessionLocal() as db:
            try:
                device = await crud_device.create_device(db, payload)
            except IntegrityError:
                await db.rollback()
                await context.abort(
                    grpc.StatusCode.ALREADY_EXISTS,
                    f'Device with code "{request.code}" already exists',
                )
        return device_to_proto(device)

    async def UpdateDevice(self, request, context):
        payload = schemas_device.DeviceUpdate(
            **_device_optional_kwargs(request, include_code=True)
        )
        async with AsyncSessionLocal() as db:
            device = await crud_device.update_device(db, request.device_id, payload)
        if not device:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Device not found")
        return device_to_proto(device)

    async def DeleteDevice(self, request, context):
        async with AsyncSessionLocal() as db:
            deleted = await crud_device.delete_device(db, request.device_id)
        if not deleted:
            await context.abort(grpc.StatusCode.NOT_FOUND, "Device not found")
        return device_pb2.DeleteDeviceResponse(message="Device deleted")


class EventServicer(event_pb2_grpc.EventServiceServicer):
    async def PublishEvent(self, request, context):
        event_in = EventIn(
            deviceid=request.device_id,
            devicename=request.device_name,
            status=request.status,
            type=request.type,
            eventtime=request.event_time if _is_proto_set(request, "event_time") else None,
        )
        async with AsyncSessionLocal() as db:
            out = await publish_event(event_in, db)
        return _event_to_proto(out)

    async def WatchEvents(self, request, context):
        queue = await manager.subscribe()
        try:
            async with EVENTS_LOCK:
                snapshot = [_event_to_proto(event) for event in EVENTS.values()]
            yield event_pb2.EventStreamMessage(
                snapshot=event_pb2.EventSnapshot(events=snapshot)
            )
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=30.0)
                except asyncio.TimeoutError:
                    if context.cancelled():
                        break
                    continue
                if message.get("kind") == "event":
                    yield event_pb2.EventStreamMessage(
                        event=_event_payload_to_proto(message.get("payload") or {})
                    )
        finally:
            await manager.unsubscribe(queue)
