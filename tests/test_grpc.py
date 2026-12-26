import asyncio
import contextlib
import types
from datetime import datetime
from decimal import Decimal

import grpc
import pytest
from sqlalchemy.exc import IntegrityError

import grpc_api.auth as grpc_auth
import grpc_api.services as grpc_services
from core import security
from grpc_api.gen.fastapi_postgres.v1 import (
    auth_pb2,
    auth_pb2_grpc,
    device_pb2,
    device_pb2_grpc,
    event_pb2,
    event_pb2_grpc,
)
from grpc_api.server import create_grpc_server, start_grpc_server, stop_grpc_server
from routers import event as event_router

ADMIN_HASH = security.get_password_hash("admin123")


class FakeScalars:
    def __init__(self, value):
        self.value = value

    def first(self):
        if isinstance(self.value, list):
            return self.value[0] if self.value else None
        return self.value

    def all(self):
        if isinstance(self.value, list):
            return self.value
        if self.value is None:
            return []
        return [self.value]


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalars(self):
        return FakeScalars(self.value)


class FakeSession:
    def __init__(self, result_value=None):
        self.result_value = result_value
        self.committed = False
        self.rolled_back = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def execute(self, statement):
        return FakeResult(self.result_value)

    async def commit(self):
        self.committed = True

    async def rollback(self):
        self.rolled_back = True

    async def refresh(self, obj):
        return None

    def add(self, obj):
        return None

    def delete(self, obj):
        return None


@pytest.fixture
def admin_user():
    return types.SimpleNamespace(
        Id=1,
        Account="admin",
        Name="Admin",
        Email="admin@example.com",
        Pwd=ADMIN_HASH,
        IsActive=True,
        RoleId=1,
    )


def _metadata():
    token = security.create_access_token({"sub": "admin"})
    return (("authorization", f"Bearer {token}"),)


@contextlib.asynccontextmanager
async def _running_server():
    server, port = create_grpc_server("127.0.0.1", 0)
    await server.start()
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    try:
        yield channel
    finally:
        await channel.close()
        await server.stop(0)


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, None),
        ("", None),
        ("Bearer", None),
        ("Basic abc", None),
        ("Bearer abc.def.ghi", "abc.def.ghi"),
        ("bearer   abc", "abc"),
        ("  Bearer abc  ", "abc"),
    ],
)
def test_parse_bearer_token(value, expected):
    assert grpc_auth.parse_bearer_token(value) == expected


def test_interceptor_sets_current_user_contextvar(monkeypatch, admin_user):
    monkeypatch.setattr(
        grpc_auth, "AsyncSessionLocal", lambda: FakeSession(result_value=admin_user)
    )
    handler = grpc.unary_unary_rpc_method_handler(lambda request, context: None)
    details = types.SimpleNamespace(
        method="/fastapi_postgres.v1.DeviceService/ListDevices",
        invocation_metadata=_metadata(),
    )
    interceptor = grpc_auth.AuthInterceptor()

    async def continuation(_details):
        return handler

    async def scenario():
        result = await interceptor.intercept_service(continuation, details)
        assert result is handler
        assert grpc_auth.current_grpc_user.get() is admin_user

    asyncio.run(scenario())


def test_login_service_and_errors(monkeypatch, admin_user):
    monkeypatch.setattr(
        grpc_services, "AsyncSessionLocal", lambda: FakeSession(result_value=admin_user)
    )

    async def scenario():
        async with _running_server() as channel:
            stub = auth_pb2_grpc.AuthServiceStub(channel)
            response = await stub.Login(
                auth_pb2.LoginRequest(account="admin", password="admin123")
            )
            assert response.token_type == "bearer"
            assert security.decode_token(response.access_token)["sub"] == "admin"

            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await stub.Login(
                    auth_pb2.LoginRequest(account="admin", password="wrong")
                )
            assert exc.value.code() == grpc.StatusCode.UNAUTHENTICATED

            monkeypatch.setattr(
                grpc_services,
                "AsyncSessionLocal",
                lambda: FakeSession(result_value=None),
            )
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await stub.Login(
                    auth_pb2.LoginRequest(account="ghost", password="admin123")
                )
            assert exc.value.code() == grpc.StatusCode.UNAUTHENTICATED

            inactive = types.SimpleNamespace(**vars(admin_user))
            inactive.IsActive = False
            monkeypatch.setattr(
                grpc_services,
                "AsyncSessionLocal",
                lambda: FakeSession(result_value=inactive),
            )
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await stub.Login(
                    auth_pb2.LoginRequest(account="admin", password="admin123")
                )
            assert exc.value.code() == grpc.StatusCode.PERMISSION_DENIED

    asyncio.run(scenario())


def test_device_service_requires_auth(monkeypatch, admin_user):
    monkeypatch.setattr(
        grpc_auth, "AsyncSessionLocal", lambda: FakeSession(result_value=admin_user)
    )

    async def fake_get_devices(db, user_account=None):
        return []

    monkeypatch.setattr(
        grpc_services.crud_device, "get_devices", fake_get_devices
    )

    async def scenario():
        async with _running_server() as channel:
            stub = device_pb2_grpc.DeviceServiceStub(channel)
            for metadata in (None, (("authorization", "Basic abc"),), (("authorization", "Bearer bad"),)):
                with pytest.raises(grpc.aio.AioRpcError) as exc:
                    await stub.ListDevices(
                        device_pb2.ListDevicesRequest(), metadata=metadata
                    )
                assert exc.value.code() == grpc.StatusCode.UNAUTHENTICATED

            response = await stub.ListDevices(
                device_pb2.ListDevicesRequest(), metadata=_metadata()
            )
            assert list(response.devices) == []

    asyncio.run(scenario())


def test_device_crud_services(monkeypatch, admin_user):
    monkeypatch.setattr(
        grpc_auth, "AsyncSessionLocal", lambda: FakeSession(result_value=admin_user)
    )
    sessions = []

    def session_factory():
        session = FakeSession(result_value=None)
        sessions.append(session)
        return session

    monkeypatch.setattr(grpc_services, "AsyncSessionLocal", session_factory)

    device = types.SimpleNamespace(
        Id=7,
        Code="cam-1",
        Name="Camera 1",
        DeviceType="camera",
        Params="{}",
        Lat=Decimal("48.123456"),
        Lng=Decimal("11.654321"),
        IsActive=True,
        Status="active",
        CreatedDate=datetime(2026, 1, 1, 12, 0, 0),
        UpdatedDate=datetime(2026, 1, 2, 12, 0, 0),
    )
    calls = {}

    async def fake_get_devices(db, user_account=None):
        calls["list"] = user_account
        return [device]

    async def fake_get_device(db, device_id):
        calls["get"] = device_id
        return device if device_id == 7 else None

    async def fake_create_device(db, payload):
        calls["create"] = payload
        return device

    async def fake_update_device(db, device_id, payload):
        calls["update"] = (device_id, payload)
        return device if device_id == 7 else None

    async def fake_delete_device(db, device_id):
        calls["delete"] = device_id
        return device if device_id == 7 else None

    monkeypatch.setattr(grpc_services.crud_device, "get_devices", fake_get_devices)
    monkeypatch.setattr(grpc_services.crud_device, "get_device", fake_get_device)
    monkeypatch.setattr(grpc_services.crud_device, "create_device", fake_create_device)
    monkeypatch.setattr(grpc_services.crud_device, "update_device", fake_update_device)
    monkeypatch.setattr(grpc_services.crud_device, "delete_device", fake_delete_device)

    async def scenario():
        async with _running_server() as channel:
            stub = device_pb2_grpc.DeviceServiceStub(channel)
            metadata = _metadata()

            listed = await stub.ListDevices(
                device_pb2.ListDevicesRequest(user_account="admin"),
                metadata=metadata,
            )
            assert calls["list"] == "admin"
            assert len(listed.devices) == 1
            listed_device = listed.devices[0]
            assert listed_device.id == 7
            assert listed_device.code == "cam-1"
            assert listed_device.name == "Camera 1"
            assert listed_device.device_type == "camera"
            assert listed_device.lat == pytest.approx(48.123456)
            assert listed_device.lng == pytest.approx(11.654321)
            assert listed_device.is_active is True
            assert listed_device.HasField("created_date")
            assert listed_device.created_date.ToDatetime() == datetime(2026, 1, 1, 12, 0, 0)
            assert listed_device.updated_date.ToDatetime() == datetime(2026, 1, 2, 12, 0, 0)

            fetched = await stub.GetDevice(
                device_pb2.GetDeviceRequest(device_id=7), metadata=metadata
            )
            assert fetched.code == "cam-1"
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await stub.GetDevice(
                    device_pb2.GetDeviceRequest(device_id=8), metadata=metadata
                )
            assert exc.value.code() == grpc.StatusCode.NOT_FOUND

            created = await stub.CreateDevice(
                device_pb2.CreateDeviceRequest(
                    code="cam-1",
                    name="Cam 1",
                    lat=48.5,
                    is_active=False,
                    status="active",
                ),
                metadata=metadata,
            )
            assert created.id == 7
            create_payload = calls["create"]
            assert create_payload.model_dump(exclude_unset=True) == {
                "Code": "cam-1",
                "Name": "Cam 1",
                "Lat": 48.5,
                "IsActive": False,
                "Status": "active",
            }

            async def duplicate_create(db, payload):
                raise IntegrityError("insert", {}, Exception("duplicate"))

            monkeypatch.setattr(
                grpc_services.crud_device, "create_device", duplicate_create
            )
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await stub.CreateDevice(
                    device_pb2.CreateDeviceRequest(code="cam-1"), metadata=metadata
                )
            assert exc.value.code() == grpc.StatusCode.ALREADY_EXISTS
            assert sessions[-1].rolled_back is True
            monkeypatch.setattr(
                grpc_services.crud_device, "create_device", fake_create_device
            )

            updated = await stub.UpdateDevice(
                device_pb2.UpdateDeviceRequest(device_id=7, name="Renamed"),
                metadata=metadata,
            )
            assert updated.id == 7
            update_id, update_payload = calls["update"]
            assert update_id == 7
            assert update_payload.model_fields_set == {"Name"}
            assert update_payload.Name == "Renamed"
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await stub.UpdateDevice(
                    device_pb2.UpdateDeviceRequest(device_id=8, name="Ghost"),
                    metadata=metadata,
                )
            assert exc.value.code() == grpc.StatusCode.NOT_FOUND

            deleted = await stub.DeleteDevice(
                device_pb2.DeleteDeviceRequest(device_id=7), metadata=metadata
            )
            assert deleted.message == "Device deleted"
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await stub.DeleteDevice(
                    device_pb2.DeleteDeviceRequest(device_id=8), metadata=metadata
                )
            assert exc.value.code() == grpc.StatusCode.NOT_FOUND

    asyncio.run(scenario())


def test_event_publish_and_watch_share_rest_state(monkeypatch, admin_user):
    monkeypatch.setattr(
        grpc_auth, "AsyncSessionLocal", lambda: FakeSession(result_value=admin_user)
    )
    monkeypatch.setattr(
        grpc_services, "AsyncSessionLocal", lambda: FakeSession(result_value=None)
    )
    event_router.EVENTS.clear()

    async def scenario():
        async with _running_server() as channel:
            stub = event_pb2_grpc.EventServiceStub(channel)
            metadata = _metadata()

            watch = stub.WatchEvents(
                event_pb2.WatchEventsRequest(), metadata=metadata, timeout=10
            )
            try:
                first = await watch.read()
                assert first.HasField("snapshot")
                assert list(first.snapshot.events) == []

                published = await stub.PublishEvent(
                    event_pb2.PublishEventRequest(
                        device_id=" cam-1 ",
                        device_name=" Cam 1 ",
                        status="active",
                        type="alarm",
                        event_time="2026-12-26 10:00:00",
                    ),
                    metadata=metadata,
                )
                assert published.device_id == "cam-1"
                assert published.event_time == "2026-12-26 10:00:00"

                message = await watch.read()
                assert message.HasField("event")
                assert message.event.device_id == "cam-1"
                assert message.event.device_name == "Cam 1"
                assert message.event.type == "alarm"

                rest_out = await event_router.publish_event(
                    event_router.EventIn(
                        deviceid="cam-2",
                        devicename="Cam 2",
                        status="error",
                        type="alarm",
                    ),
                    FakeSession(result_value=None),
                )
                assert rest_out.eventtime
                rest_message = await watch.read()
                assert rest_message.HasField("event")
                assert rest_message.event.device_id == "cam-2"
                assert rest_message.event.status == "error"
                assert set(event_router.EVENTS) == {"cam-1", "cam-2"}
            finally:
                watch.cancel()

    try:
        asyncio.run(scenario())
    finally:
        event_router.EVENTS.clear()


def test_event_stream_requires_auth(monkeypatch, admin_user):
    monkeypatch.setattr(
        grpc_auth, "AsyncSessionLocal", lambda: FakeSession(result_value=admin_user)
    )

    async def scenario():
        async with _running_server() as channel:
            stub = event_pb2_grpc.EventServiceStub(channel)
            watch = stub.WatchEvents(event_pb2.WatchEventsRequest(), timeout=5)
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await watch.read()
            assert exc.value.code() == grpc.StatusCode.UNAUTHENTICATED

            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await stub.PublishEvent(
                    event_pb2.PublishEventRequest(
                        device_id="x",
                        device_name="x",
                        status="active",
                        type="info",
                    )
                )
            assert exc.value.code() == grpc.StatusCode.UNAUTHENTICATED

    asyncio.run(scenario())


def test_server_lifecycle_reads_env(monkeypatch):
    monkeypatch.setenv("GRPC_HOST", "127.0.0.1")
    monkeypatch.setenv("GRPC_PORT", "0")

    async def scenario():
        port = await start_grpc_server()
        try:
            assert port > 0
            with pytest.raises(RuntimeError):
                await start_grpc_server()
        finally:
            await stop_grpc_server(grace=0)
        port_again = await start_grpc_server()
        await stop_grpc_server(grace=0)
        assert port_again > 0

    asyncio.run(scenario())
