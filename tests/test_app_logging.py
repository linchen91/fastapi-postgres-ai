import datetime
import io
import logging
import sys

import pytest

import app_logging

LOG_FORMAT = '%(asctime)s | %(levelname)s %(name)s: %(message)s'


def _remove_backend_handlers():
    for name in ('', 'uvicorn', 'uvicorn.error', 'backend-output'):
        lg = logging.getLogger(name)
        for h in list(lg.handlers):
            if getattr(h, '_backend_output', False):
                lg.removeHandler(h)
                h.close()


@pytest.fixture
def isolated_logging(tmp_path, monkeypatch):
    monkeypatch.setattr(app_logging, 'LOG_DIR', tmp_path)
    monkeypatch.setattr(app_logging, '_configured', False)
    monkeypatch.setattr(app_logging, '_handler', None)
    watched = ('', 'uvicorn', 'uvicorn.error', 'uvicorn.access', 'backend-output', 'routers.news', 'httpx')
    saved_levels = {name: logging.getLogger(name).level for name in watched}
    saved_propagate = {name: logging.getLogger(name).propagate for name in ('uvicorn', 'uvicorn.access')}
    _remove_backend_handlers()
    saved_streams = (sys.stdout, sys.stderr)
    try:
        yield tmp_path
    finally:
        sys.stdout, sys.stderr = saved_streams
        _remove_backend_handlers()
        for name, value in saved_propagate.items():
            logging.getLogger(name).propagate = value
        for name, level in saved_levels.items():
            logging.getLogger(name).setLevel(level)


def _read_log(tmp_path, day=None):
    day = day or datetime.date.today()
    return (tmp_path / f'{day.isoformat()}.log').read_text(encoding='utf-8')


def test_daily_file_handler_rolls_over_at_midnight(tmp_path, monkeypatch):
    class FakeDate(datetime.date):
        current = datetime.date(2026, 1, 1)

        @classmethod
        def today(cls):
            return cls.current

    monkeypatch.setattr(app_logging.datetime, 'date', FakeDate)

    handler = app_logging.DailyFileHandler(tmp_path)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    lg = logging.getLogger('test.rollover')
    lg.setLevel(logging.INFO)
    lg.propagate = False
    lg.addHandler(handler)
    try:
        lg.info('day one')
        # Flushed per record: readable immediately (the live tail relies on this).
        day1 = tmp_path / '2026-01-01.log'
        assert '| INFO test.rollover: day one' in day1.read_text(encoding='utf-8')

        FakeDate.current = datetime.date(2026, 1, 2)
        lg.info('day two')
        day2 = tmp_path / '2026-01-02.log'
        assert '| INFO test.rollover: day two' in day2.read_text(encoding='utf-8')
        # Yesterday's file is untouched after rollover.
        assert 'day two' not in day1.read_text(encoding='utf-8')
    finally:
        lg.removeHandler(handler)
        handler.close()


def test_tee_stream_mirrors_to_console_and_log(tmp_path):
    lg = logging.getLogger('backend-output-test')
    lg.setLevel(logging.INFO)
    lg.propagate = False
    handler = app_logging.DailyFileHandler(tmp_path)
    handler.setFormatter(logging.Formatter(app_logging.API_IO_FORMAT))
    lg.addHandler(handler)

    class FakeConsole:
        def __init__(self):
            self.written = []
            self.marker = 'original-attribute'

        def write(self, text):
            self.written.append(text)
            return len(text)

        def flush(self):
            pass

    console = FakeConsole()
    tee = app_logging._TeeStream(console, 'STDOUT', lg)
    try:
        # print() writes the text and the newline separately.
        tee.write('hello')
        tee.write(' world\n')
        tee.write('next')
        tee.write(' line\n')
        tee.write('\n')  # blank lines are not logged
        tee.write('partial')

        assert ''.join(console.written) == 'hello world\nnext line\n\npartial'
        assert tee.marker == 'original-attribute'  # attribute delegation

        lines = _read_log(tmp_path).splitlines()
        assert len(lines) == 2
        assert lines[0].endswith(' | STDOUT: hello world')
        assert lines[1].endswith(' | STDOUT: next line')

        tee.flush_pending()
        lines = _read_log(tmp_path).splitlines()
        assert len(lines) == 3
        assert lines[2].endswith(' | STDOUT: partial')
    finally:
        lg.removeHandler(handler)
        handler.close()


def test_setup_captures_app_logging_print_stderr_and_uvicorn(isolated_logging, capsys):
    tmp_path = isolated_logging
    app_logging.setup_backend_logging()

    logging.getLogger('routers.news').info('Traffic cache pre-warmed: 5 messages')
    logging.getLogger('uvicorn.error').info('Application startup complete.')
    print('printed from backend')
    print('warning on stderr', file=sys.stderr)

    lines = _read_log(tmp_path).splitlines()
    assert any(line.endswith(' | INFO routers.news: Traffic cache pre-warmed: 5 messages') for line in lines)
    # uvicorn.error propagates to 'uvicorn': must be logged exactly once.
    uvicorn_lines = [line for line in lines if 'Application startup complete.' in line]
    assert len(uvicorn_lines) == 1
    assert uvicorn_lines[0].endswith(' | INFO uvicorn.error: Application startup complete.')
    assert any(line.endswith(' | STDOUT: printed from backend') for line in lines)
    assert any(line.endswith(' | STDERR: warning on stderr') for line in lines)

    # Console output is still produced as before.
    captured = capsys.readouterr()
    assert 'printed from backend' in captured.out
    assert 'warning on stderr' in captured.err

    # Noisy third-party loggers are quieted.
    assert logging.getLogger('httpx').level == logging.WARNING


def test_setup_is_idempotent(isolated_logging):
    app_logging.setup_backend_logging()
    stdout_after_first = sys.stdout
    root = logging.getLogger()
    handlers_after_first = [h for h in root.handlers if getattr(h, '_backend_output', False)]

    app_logging.setup_backend_logging()

    assert sys.stdout is stdout_after_first
    handlers_after_second = [h for h in root.handlers if getattr(h, '_backend_output', False)]
    assert len(handlers_after_second) == len(handlers_after_first) == 1
    uvicorn_handlers = [h for h in logging.getLogger('uvicorn').handlers if getattr(h, '_backend_output', False)]
    assert len(uvicorn_handlers) == 1


def test_tee_strips_ansi_codes(tmp_path):
    lg = logging.getLogger('backend-output-test')
    lg.setLevel(logging.INFO)
    lg.propagate = False
    handler = app_logging.DailyFileHandler(tmp_path)
    handler.setFormatter(logging.Formatter(app_logging.API_IO_FORMAT))
    lg.addHandler(handler)
    try:
        tee = app_logging._TeeStream(io.StringIO(), 'STDOUT', lg)
        tee.write('\x1b[32mINFO\x1b[0m:    127.0.0.1 - "\x1b[1mGET /x\x1b[0m" 200 OK\n')
        line = _read_log(tmp_path).splitlines()[0]
        assert line.endswith(' | STDOUT: INFO:    127.0.0.1 - "GET /x" 200 OK')
        assert '\x1b' not in line
    finally:
        lg.removeHandler(handler)
        handler.close()


def test_sqlalchemy_echo_is_not_written_to_file(isolated_logging):
    tmp_path = isolated_logging
    app_logging.setup_backend_logging()

    logging.getLogger('sqlalchemy.engine.Engine').info('SELECT 1')
    logging.getLogger('routers.device').info('device logger kept')

    text = _read_log(tmp_path)
    assert 'SELECT 1' not in text
    assert 'device logger kept' in text


def test_uvicorn_configured_after_import_is_bound_once(isolated_logging):
    tmp_path = isolated_logging
    app_logging.setup_backend_logging()
    tee_out, tee_err = sys.stdout, sys.stderr
    assert isinstance(tee_out, app_logging._TeeStream)
    assert isinstance(tee_err, app_logging._TeeStream)

    # Simulate uvicorn applying its logging config after main was imported
    # (reload mode): its console handlers are bound to the tee'd streams.
    uvicorn_logger = logging.getLogger('uvicorn')
    access_logger = logging.getLogger('uvicorn.access')
    default_handler = logging.StreamHandler(tee_err)
    access_handler = logging.StreamHandler(tee_out)
    uvicorn_logger.addHandler(default_handler)
    access_logger.addHandler(access_handler)
    access_logger.propagate = False
    try:
        app_logging.setup_backend_logging()  # lifespan hook calls it again

        assert default_handler.stream is tee_err._original
        assert access_handler.stream is tee_out._original
        assert sum(1 for h in uvicorn_logger.handlers if h is app_logging._handler) == 1

        logging.getLogger('uvicorn.error').warning('uvicorn message once')
        logging.getLogger('uvicorn.access').info('access message console only')

        lines = _read_log(tmp_path).splitlines()
        uvicorn_lines = [ln for ln in lines if 'uvicorn message once' in ln]
        assert len(uvicorn_lines) == 1
        assert uvicorn_lines[0].endswith(' | WARNING uvicorn.error: uvicorn message once')
        assert not any('access message console only' in ln for ln in lines)
    finally:
        uvicorn_logger.removeHandler(default_handler)
        access_logger.removeHandler(access_handler)
        access_logger.propagate = True


def test_api_io_logger_uses_daily_handler():
    import api_io_log

    assert any(isinstance(h, app_logging.DailyFileHandler) for h in api_io_log.logger.handlers)
