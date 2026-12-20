import asyncio
import contextlib
import datetime
import json

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import routers.logs as logs
from core.security import get_current_user


class FakeRequest:
    async def is_disconnected(self):
        return False


def _parse_sse(frame: str):
    event, payload = 'message', None
    for line in frame.split('\n'):
        if line.startswith('event:'):
            event = line[6:].strip()
        elif line.startswith('data:'):
            payload = json.loads(line[5:].strip())
    return event, payload


@pytest.fixture
def log_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(logs, 'LOG_DIR', tmp_path)
    return tmp_path


def test_resolve_log_current(log_dir):
    path = logs._resolve_log(None)
    assert path == log_dir / f'{datetime.date.today().isoformat()}.log'
    assert logs._resolve_log('current') == path


@pytest.mark.parametrize('name', [
    '../secret.log',
    '..\\secret.log',
    'not-a-date.log',
    '2026-01-01.log.bak',
    '2026-01-01.txt',
    '',
    '   ',
])
def test_resolve_log_rejects_bad_names(log_dir, name):
    if name.strip() == '':
        # Blank falls back to the current log, same as omitted.
        assert logs._resolve_log(name).name == logs.current_log_name()
        return
    with pytest.raises(HTTPException) as exc:
        logs._resolve_log(name)
    assert exc.value.status_code == 400


def test_resolve_log_rejects_traversal_via_nested_path(log_dir):
    with pytest.raises(HTTPException):
        logs._resolve_log('2026-01-01.log/../../etc/passwd')


def test_tail_lines_returns_last_n(log_dir):
    path = log_dir / '2026-01-01.log'
    path.write_text('\n'.join(f'line {i}' for i in range(100)) + '\n', encoding='utf-8')

    assert logs._tail_lines(path, 10) == [f'line {i}' for i in range(90, 100)]
    assert logs._tail_lines(path, 0) == []
    assert logs._tail_lines(path, 500) == [f'line {i}' for i in range(100)]
    assert logs._tail_lines(log_dir / 'missing.log', 10) == []


def test_tail_lines_handles_multibyte_across_block_boundary(log_dir):
    path = log_dir / '2026-01-01.log'
    # 3-byte UTF-8 characters so the 8 KiB read window can split a character.
    path.write_text('\n'.join('ä' * 20 for _ in range(600)) + '\n', encoding='utf-8')
    lines = logs._tail_lines(path, 5)
    assert lines == ['ä' * 20] * 5


class _StreamReader:
    """Drive an async generator from a queue so timeouts never cancel it."""

    def __init__(self, gen):
        self.gen = gen
        self.queue = asyncio.Queue()
        self.task = asyncio.create_task(self._pump())

    async def _pump(self):
        async for frame in self.gen:
            await self.queue.put(frame)

    async def next(self, timeout=1.0):
        return _parse_sse(await asyncio.wait_for(self.queue.get(), timeout))

    async def close(self):
        self.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.task


def test_log_stream_sends_snapshot_then_appended_lines(log_dir, monkeypatch):
    monkeypatch.setattr(logs, 'POLL_INTERVAL', 0.01)
    monkeypatch.setattr(logs, 'HEARTBEAT_SECONDS', 3600)
    name = logs.current_log_name()
    path = log_dir / name
    path.write_text('first line\n', encoding='utf-8')

    async def scenario():
        reader = _StreamReader(logs._log_stream(path, FakeRequest(), 10, follow_current=True))
        event, payload = await reader.next()
        assert event == 'init'
        assert payload['file'] == name
        assert payload['lines'] == ['first line']

        with path.open('a', encoding='utf-8') as fh:
            fh.write('second line\nthird line\n')

        event, payload = await reader.next()
        assert event == 'lines'
        assert payload['lines'] == ['second line', 'third line']

        await reader.close()

    asyncio.run(scenario())


def test_log_stream_partial_line_waits_for_newline(log_dir, monkeypatch):
    monkeypatch.setattr(logs, 'POLL_INTERVAL', 0.01)
    monkeypatch.setattr(logs, 'HEARTBEAT_SECONDS', 3600)
    path = log_dir / logs.current_log_name()

    async def scenario():
        reader = _StreamReader(logs._log_stream(path, FakeRequest(), 10, follow_current=False))
        event, payload = await reader.next()
        assert event == 'init'
        assert payload['exists'] is False
        assert payload['lines'] == []

        path.write_text('half', encoding='utf-8')
        # No newline yet: nothing must be emitted until the line is complete.
        with pytest.raises(asyncio.TimeoutError):
            await reader.next(timeout=0.1)

        with path.open('a', encoding='utf-8') as fh:
            fh.write(' line\n')

        event, payload = await reader.next()
        assert event == 'lines'
        assert payload['lines'] == ['half line']

        await reader.close()

    asyncio.run(scenario())


def test_log_stream_reset_when_file_truncated(log_dir, monkeypatch):
    monkeypatch.setattr(logs, 'POLL_INTERVAL', 0.01)
    monkeypatch.setattr(logs, 'HEARTBEAT_SECONDS', 3600)
    path = log_dir / logs.current_log_name()
    path.write_text('old line\n', encoding='utf-8')

    async def scenario():
        reader = _StreamReader(logs._log_stream(path, FakeRequest(), 10, follow_current=False))
        await reader.next()  # init

        path.write_text('', encoding='utf-8')
        event, _ = await reader.next()
        assert event == 'reset'

        path.write_text('fresh\n', encoding='utf-8')
        event, payload = await reader.next()
        assert event == 'lines'
        assert payload['lines'] == ['fresh']

        await reader.close()

    asyncio.run(scenario())


def test_log_stream_strips_crlf_line_endings(log_dir, monkeypatch):
    monkeypatch.setattr(logs, 'POLL_INTERVAL', 0.01)
    monkeypatch.setattr(logs, 'HEARTBEAT_SECONDS', 3600)
    path = log_dir / logs.current_log_name()
    path.write_bytes(b'old\r\n')

    async def scenario():
        reader = _StreamReader(logs._log_stream(path, FakeRequest(), 10, follow_current=False))
        event, payload = await reader.next()
        assert event == 'init'
        assert payload['lines'] == ['old']

        with path.open('ab') as fh:
            fh.write(b'new\r\n')

        event, payload = await reader.next()
        assert event == 'lines'
        assert payload['lines'] == ['new']

        await reader.close()

    asyncio.run(scenario())


def test_http_endpoints_with_auth_override(log_dir):
    from main import app

    (log_dir / '2026-01-02.log').write_text('a\nb\nc\n', encoding='utf-8')
    (log_dir / '2026-01-01.log').write_text('old\n', encoding='utf-8')
    (log_dir / 'ignore.txt').write_text('not a log\n', encoding='utf-8')

    app.dependency_overrides[get_current_user] = lambda: object()
    try:
        client = TestClient(app)

        files = client.get('/logs/files')
        assert files.status_code == 200
        body = files.json()
        names = [f['name'] for f in body['files']]
        assert names == ['2026-01-02.log', '2026-01-01.log']
        assert 'ignore.txt' not in names
        assert body['current'] == logs.current_log_name()

        tail = client.get('/logs/tail', params={'file': '2026-01-02.log', 'lines': 2})
        assert tail.status_code == 200
        assert tail.json()['lines'] == ['b', 'c']

        missing = client.get('/logs/tail', params={'file': '2020-01-01.log'})
        assert missing.status_code == 200
        assert missing.json()['exists'] is False
        assert missing.json()['lines'] == []

        bad = client.get('/logs/tail', params={'file': '../x.log'})
        assert bad.status_code == 400

        no_auth = TestClient(app)
        del app.dependency_overrides[get_current_user]
        assert no_auth.get('/logs/files').status_code == 401
    finally:
        app.dependency_overrides.pop(get_current_user, None)
