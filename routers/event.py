from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, Query
from typing import Optional, Any
from pydantic import BaseModel, Field
from datetime import datetime, timezone, timedelta
import asyncio

from core.security import get_current_user, decode_token
from database import get_db, AsyncSessionLocal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from models.device import Device
from models.user import User

router = APIRouter()

TZ_MUNICH = timezone(timedelta(hours=2))

def now_str() -> str:
    return datetime.now(TZ_MUNICH).strftime('%Y-%m-%d %H:%M:%S')

class EventIn(BaseModel):
    deviceid: str = Field(..., description='device unique id')
    devicename: str = Field(..., description='device name')
    status: str = Field(..., description='status: active; error; offline')
    type: str = Field(..., description='event type: stateChange; alarm; info')
    eventtime: Optional[str] = Field(None, description='YYYY-MM-DD HH:MM:SS (can ignore)')

class EventOut(BaseModel):
    deviceid: str
    devicename: str
    status: str
    type: str
    eventtime: str

EVENTS: dict[str, EventOut] = {}
EVENTS_LOCK = asyncio.Lock()

class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []
        self._subscribers: set[asyncio.Queue] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        async with self._lock:
            self.active_connections.append(websocket)

    async def disconnect(self, websocket: WebSocket):
        async with self._lock:
            if websocket in self.active_connections:
                self.active_connections.remove(websocket)

    async def subscribe(self) -> asyncio.Queue:
        """Register an in-process subscriber (used by the gRPC watch stream)."""
        queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        async with self._lock:
            self._subscribers.add(queue)
        return queue

    async def unsubscribe(self, queue: asyncio.Queue):
        async with self._lock:
            self._subscribers.discard(queue)

    async def broadcast_json(self, data: Any):
        stale: list[WebSocket] = []
        async with self._lock:
            for ws in list(self.active_connections):
                try:
                    await ws.send_json(data)
                except Exception:
                    stale.append(ws)
            for s in stale:
                if s in self.active_connections:
                    self.active_connections.remove(s)
            subscribers = list(self._subscribers)
        for queue in subscribers:
            try:
                queue.put_nowait(data)
            except asyncio.QueueFull:
                # Slow watcher: keep the newest event instead of blocking the API.
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait(data)
                except asyncio.QueueFull:
                    pass

manager = ConnectionManager()

def normalize_time(ts: Optional[str]) -> str:
    if not ts:
        return now_str()
    try:
        try:
            dt = datetime.strptime(ts, '%Y-%m-%d %H:%M:%S')
        except ValueError:
            dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ_MUNICH)
        else:
            dt = dt.astimezone(TZ_MUNICH)
        return dt.strftime('%Y-%m-%d %H:%M:%S')
    except Exception:
        return now_str()

@router.get('', response_model=list[EventOut])
async def get_events(current_user: User = Depends(get_current_user)):
    async with EVENTS_LOCK:
        return list(EVENTS.values())

async def publish_event(event: EventIn, db: AsyncSession) -> EventOut:
    """Update event state, broadcast to WebSocket/gRPC watchers and sync device status.

    Shared by the REST endpoint and EventService.PublishEvent so both transports
    see the same in-memory event state and streams.
    """
    out = EventOut(
        deviceid = event.deviceid.strip(),
        devicename = event.devicename.strip(),
        status = event.status.strip(),
        type = event.type.strip(),
        eventtime = normalize_time(event.eventtime)
    )
    async with EVENTS_LOCK:
        EVENTS[out.deviceid] = out

    await manager.broadcast_json({"kind": "event", "payload": out.dict()})

    try:
        result = await db.execute(select(Device).where(Device.Code == out.deviceid))
        dev = result.scalars().first()
        if not dev and out.deviceid.isdigit():
            result = await db.execute(select(Device).where(Device.Code == int(out.deviceid)))
            dev = result.scalars().first()
        if dev:
            dev.Status = out.status
            dev.UpdatedDate = datetime.strptime(out.eventtime, '%Y-%m-%d %H:%M:%S')
            await db.commit()
    except Exception:
        await db.rollback()

    return out

@router.post('', response_model=EventOut)
async def add_events(event: EventIn, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await publish_event(event, db)

async def _validate_ws_token(token: str, db: AsyncSession) -> User:
    try:
        payload = decode_token(token)
        username = payload.get('sub')
        if not username:
            raise HTTPException(status_code=401, detail='Token invalide')
        result = await db.execute(select(User).where(User.Account == username))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=401, detail='User not exist')
        return user
    except Exception:
        raise

@router.websocket('/ws')
async def ws_events(websocket: WebSocket, token: Optional[str] = Query(default=None)):
    db = AsyncSessionLocal()
    try:
        if not token:
            await websocket.close(code=4401)
            await db.close()
            return
        _ = await _validate_ws_token(token, db)
    except Exception:
        await websocket.close(code=4401)
        await db.close()
        return
    await manager.connect(websocket)
    try:
        async with EVENTS_LOCK:
            snapshot = [e.dict() for e in EVENTS.values()]
        await websocket.send_json({"kind": "snapshot", "payload": snapshot})

        while True:
            try:
                msg = await websocket.receive_text()
                if msg == 'ping':
                    await websocket.send_json({"kind": "pong", "time": now_str()})
            except Exception:
                break
    except WebSocketDisconnect:
        pass
    finally:
        await manager.disconnect(websocket)
        await db.close()
