"""Read-only access to the dated log files under ``logs/``.

The files mix three kinds of lines (see ``app_logging.py``):

* API I/O written by ``api_io_log.ApiIOMiddleware`` (one line per request)
* Python logging from the backend (app loggers, uvicorn startup/errors)
* ``print()`` / stderr output (``STDOUT:`` / ``STDERR:`` lines)

These endpoints expose the files to the admin frontend:

* ``GET /logs/files``  - log files available on disk (newest first)
* ``GET /logs/tail``   - the last N lines of one file (plain JSON, for initial load)
* ``GET /logs/stream`` - Server-Sent Events tail of the current log (live view)

Only files named ``<YYYY-MM-DD>.log`` inside the log directory are readable, so
the ``file`` query parameter can never be used to escape the log directory.
"""
import asyncio
import datetime
import json
import os
import re
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy import select

from app_logging import LOG_DIR as _LOG_DIR
from core.security import decode_token, get_current_user
from database import AsyncSessionLocal
from models.user import User

router = APIRouter()

# Same directory the logging middleware writes to, resolved once at import time.
LOG_DIR = Path(_LOG_DIR).resolve()

LOG_NAME_RE = re.compile(r'^\d{4}-\d{2}-\d{2}\.log$')

# How often the live stream checks the file for new bytes.
POLL_INTERVAL = 0.5
# Seconds between SSE heartbeats so proxies keep idle connections open.
HEARTBEAT_SECONDS = 15

_oauth2_scheme = OAuth2PasswordBearer(tokenUrl='/auth/token')


def current_log_name() -> str:
    """Name of the log file the middleware is writing to right now."""
    return f'{datetime.date.today().isoformat()}.log'


def _resolve_log(name: Optional[str]) -> Path:
    """Map a client-supplied log name to a path inside LOG_DIR."""
    name = (name or '').strip() or 'current'
    if name == 'current':
        name = current_log_name()
    if not LOG_NAME_RE.match(name):
        raise HTTPException(status_code=400, detail='Invalid log file name')
    path = (LOG_DIR / name).resolve()
    if path.parent != LOG_DIR:
        raise HTTPException(status_code=400, detail='Invalid log file name')
    return path


def _tail_lines(path: Path, count: int) -> list[str]:
    """Return the last ``count`` lines of ``path`` without reading the whole file."""
    if count <= 0 or not path.is_file():
        return []
    block = 8192
    with path.open('rb') as fh:
        fh.seek(0, os.SEEK_END)
        end = fh.tell()
        data = b''
        while end > 0 and data.count(b'\n') <= count:
            step = min(block, end)
            end -= step
            fh.seek(end)
            data = fh.read(step) + data
    return data.decode('utf-8', errors='replace').splitlines()[-count:]


def _sse(event: str, payload: dict) -> str:
    return f'event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n'


async def _log_stream(path: Path, request: Request, initial_lines: int, follow_current: bool):
    """Yield SSE frames as new bytes appear in ``path``."""
    exists = path.is_file()
    # Capture the offset BEFORE the snapshot: anything appended while the
    # snapshot is being read is then picked up by the loop below.
    offset = path.stat().st_size if exists else 0
    yield _sse('init', {
        'file': path.name,
        'exists': exists,
        'lines': _tail_lines(path, initial_lines),
    })

    buffer = ''
    ticks = 0
    heartbeat_every = max(1, int(HEARTBEAT_SECONDS / POLL_INTERVAL))

    while True:
        if await request.is_disconnected():
            break

        # Midnight rollover: the middleware switches to a new dated file.
        if follow_current:
            next_path = LOG_DIR / current_log_name()
            if next_path.name != path.name:
                path = next_path
                offset = 0
                buffer = ''
                yield _sse('rotate', {'file': path.name})

        if path.is_file():
            size = path.stat().st_size
            if size < offset:  # file truncated or replaced
                offset = 0
                buffer = ''
                yield _sse('reset', {'file': path.name})
            if size > offset:
                with path.open('rb') as fh:
                    fh.seek(offset)
                    chunk = fh.read(size - offset)
                    offset = fh.tell()
                buffer += chunk.decode('utf-8', errors='replace')
                *complete, buffer = buffer.split('\n')
                if complete:
                    ticks = 0
                    # Text-mode log files on Windows end lines with "\r\n".
                    lines = [line[:-1] if line.endswith('\r') else line for line in complete]
                    yield _sse('lines', {'file': path.name, 'lines': lines})
                    continue

        ticks += 1
        if ticks >= heartbeat_every:
            ticks = 0
            yield _sse('ping', {
                'ts': datetime.datetime.now().isoformat(timespec='seconds'),
            })
        await asyncio.sleep(POLL_INTERVAL)


async def get_current_user_for_stream(
    token: str = Depends(_oauth2_scheme),
) -> str:
    """Authenticate a streaming request and close the DB session immediately.

    ``get_current_user`` keeps its session open through the request, which for a
    long-lived SSE connection would pin a pool connection per open tab.  Here the
    session is opened and closed before streaming starts.
    """
    try:
        payload = decode_token(token)
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Token check failed',
            headers={'WWW-Authenticate': 'Bearer'},
        )
    account = payload.get('sub')
    if not account:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Token invalid',
            headers={'WWW-Authenticate': 'Bearer'},
        )
    async with AsyncSessionLocal() as session:
        user = await session.scalar(select(User).where(User.Account == account))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='User not found',
            headers={'WWW-Authenticate': 'Bearer'},
        )
    return account


@router.get('/files', dependencies=[Depends(get_current_user)])
async def list_log_files():
    """List the log files on disk, newest first."""
    files = []
    for path in sorted(LOG_DIR.glob('*.log'), reverse=True):
        if not LOG_NAME_RE.match(path.name):
            continue
        stat = path.stat()
        files.append({
            'name': path.name,
            'size': stat.st_size,
            'modified': datetime.datetime.fromtimestamp(stat.st_mtime).isoformat(timespec='seconds'),
            'current': path.name == current_log_name(),
        })
    return {'current': current_log_name(), 'files': files}


@router.get('/tail', dependencies=[Depends(get_current_user)])
async def tail_log(
    file: Optional[str] = Query(default=None, description="Log file name, or 'current'"),
    lines: int = Query(default=200, ge=0, le=5000),
):
    """Return the last ``lines`` lines of a log file (initial page load)."""
    path = _resolve_log(file)
    exists = path.is_file()
    return {
        'file': path.name,
        'exists': exists,
        'size': path.stat().st_size if exists else 0,
        'lines': _tail_lines(path, lines),
    }


@router.get('/stream')
async def stream_log(
    request: Request,
    account: str = Depends(get_current_user_for_stream),  # auth side effect; unused here
    file: Optional[str] = Query(default=None, description="Log file name, or 'current'"),
    lines: int = Query(default=200, ge=0, le=5000),
):
    """Live tail of a log file as Server-Sent Events.

    Events: ``init`` (snapshot), ``lines`` (appended lines), ``rotate`` (new
    day, stream switched file), ``reset`` (file truncated) and ``ping``
    (heartbeat).
    """
    path = _resolve_log(file)
    follow_current = path.name == current_log_name()
    return StreamingResponse(
        _log_stream(path, request, lines, follow_current),
        media_type='text/event-stream',
        headers={
            'Cache-Control': 'no-cache, no-store, must-revalidate',
            'Connection': 'keep-alive',
            'X-Accel-Buffering': 'no',
        },
    )
