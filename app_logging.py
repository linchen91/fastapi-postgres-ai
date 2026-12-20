"""Backend logging setup: Python logging + stdout/stderr -> logs/<YYYY-MM-DD>.log.

``api_io_log.py`` writes one line per HTTP request; this module routes the rest
of the backend's output into the same dated file so the Logs page shows
everything in one live stream:

    API I/O  : <time> | <METHOD> <path> - <status> (<ms> ms) | reqCT=... | ...
    logging  : <time> | <LEVEL> <logger>: <message>
    print()  : <time> | STDOUT: <line>
    stderr   : <time> | STDERR: <line>

``setup_backend_logging()`` is called once from ``main.py`` at import time.
"""
import atexit
import datetime
import logging
import os
import re
import sys
import threading
from pathlib import Path

LOG_DIR = 'logs'
os.makedirs(LOG_DIR, exist_ok=True)

API_IO_FORMAT = '%(asctime)s | %(message)s'
BACKEND_FORMAT = '%(asctime)s | %(levelname)s %(name)s: %(message)s'

# Third-party loggers that are chatty at INFO and would drown the app's own logs.
NOISY_LOGGERS = (
    'httpx',
    'httpcore',
    'urllib3',
    'openai',
    'asyncio',
    'watchfiles',
    'multipart',
    'python_multipart',
)

# SQLAlchemy's echo=True (DB_ECHO) logs every statement at INFO; that output is
# meant for the console and would flood the Logs page on every request.
EXCLUDED_FROM_FILE = (
    'sqlalchemy.engine',
)

_ANSI_RE = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub('', text)


class _ExcludeLoggers(logging.Filter):
    """Drop records from the given logger prefixes before they reach the file."""

    def __init__(self, prefixes):
        super().__init__()
        self.prefixes = tuple(prefixes)

    def filter(self, record):
        return not record.name.startswith(self.prefixes)


class DailyFileHandler(logging.Handler):
    """Append records to ``<log_dir>/<YYYY-MM-DD>.log``, switching files at midnight."""

    def __init__(self, log_dir: str | os.PathLike = LOG_DIR, encoding: str = 'utf-8'):
        super().__init__()
        self.log_dir = Path(log_dir)
        self.encoding = encoding
        self._day: datetime.date | None = None
        self._stream = None

    def emit(self, record):
        try:
            day = datetime.date.today()
            if self._stream is None or day != self._day:
                self._reopen(day)
            self._stream.write(self.format(record) + '\n')
            # Flush every record so the live SSE tail sees it immediately.
            self._stream.flush()
        except Exception:
            self.handleError(record)

    def _reopen(self, day: datetime.date):
        if self._stream is not None:
            try:
                self._stream.close()
            except OSError:
                pass
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._stream = (self.log_dir / f'{day.isoformat()}.log').open('a', encoding=self.encoding)
        self._day = day

    def close(self):
        if self._stream is not None:
            try:
                self._stream.close()
            finally:
                self._stream = None
        super().close()


class _TeeStream:
    """Mirror writes to the real console stream and to the dated log file.

    ``print()`` calls ``write()`` once per argument and once for the newline, so
    text is buffered until a full line is available; each complete line is
    written to the log as ``STDOUT: <line>`` / ``STDERR: <line>``.
    """

    def __init__(self, original, tag: str, logger: logging.Logger):
        self._original = original
        self._tag = tag
        self._logger = logger
        self._lock = threading.Lock()
        self._pending = ''

    def write(self, text):
        if not isinstance(text, str):
            text = str(text)
        written = self._original.write(text)
        with self._lock:
            self._pending += text
            *lines, self._pending = self._pending.split('\n')
        for line in lines:
            line = _strip_ansi(line.rstrip('\r'))
            if line.strip():
                # Logged outside the lock: the handler lock must never nest
                # inside this lock (a console handler writing back here would
                # otherwise deadlock).
                self._logger.info('%s: %s', self._tag, line)
        return written

    def flush_pending(self):
        with self._lock:
            pending, self._pending = self._pending, ''
        pending = _strip_ansi(pending.rstrip('\r'))
        if pending.strip():
            self._logger.info('%s: %s', self._tag, pending)

    def flush(self):
        self._original.flush()

    def __getattr__(self, name):
        return getattr(self._original, name)


def _output_logger() -> logging.Logger:
    """Logger used by the stdout/stderr tee (propagates=False, own file handler)."""
    lg = logging.getLogger('backend-output')
    lg.setLevel(logging.INFO)
    lg.propagate = False
    if not any(getattr(h, '_backend_output', False) for h in lg.handlers):
        handler = DailyFileHandler(LOG_DIR)
        handler.setFormatter(logging.Formatter(API_IO_FORMAT))
        handler._backend_output = True
        lg.addHandler(handler)
    return lg


def _flush_streams_at_exit():
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, _TeeStream):
            try:
                stream.flush_pending()
            except Exception:
                pass


_configured = False
_handler: DailyFileHandler | None = None


def _bind_uvicorn_loggers(handler: logging.Handler) -> None:
    """Make uvicorn's own logs land in the file exactly once.

    Uvicorn may configure its loggers before (``uvicorn main:app``) or after
    (``python main.py`` reload mode, programmatic ``uvicorn.run``) this module
    is imported, so this runs again at startup.
    """
    uvicorn_logger = logging.getLogger('uvicorn')
    if not any(h is handler for h in uvicorn_logger.handlers):
        uvicorn_logger.addHandler(handler)
    # Same as uvicorn's own logging config: stop uvicorn records at this logger
    # so they are not logged a second time through the root handler.
    # 'uvicorn.error' propagates here, so one handler on the parent covers it.
    uvicorn_logger.propagate = False

    # If uvicorn built its console handlers after the tee was installed, they
    # write through the tee and would duplicate lines in the log file. Point
    # them back at the real console stream; the handler above logs the records.
    # 'uvicorn.access' stays console-only: api-io already logs every request.
    for name in ('uvicorn', 'uvicorn.error', 'uvicorn.access'):
        for h in logging.getLogger(name).handlers:
            stream = getattr(h, 'stream', None)
            if isinstance(stream, _TeeStream):
                h.setStream(stream._original)


def setup_backend_logging(level: int = logging.INFO) -> None:
    """Route Python logging and stdout/stderr into the dated log files.

    Idempotent: safe to call more than once (``main.py`` calls it at import
    time and again from the lifespan hook to re-bind uvicorn's loggers).
    """
    global _configured, _handler
    if not _configured:
        _configured = True

        # 1. Root logger -> dated file, so logging.getLogger(__name__) in any
        #    app module (and its propagated records) shows up on the Logs page.
        handler = DailyFileHandler(LOG_DIR)
        handler.setFormatter(logging.Formatter(BACKEND_FORMAT))
        handler.addFilter(_ExcludeLoggers(EXCLUDED_FROM_FILE))
        handler._backend_output = True
        root = logging.getLogger()
        if not any(getattr(h, '_backend_output', False) for h in root.handlers):
            root.addHandler(handler)
        if root.level == logging.NOTSET or root.level > level:
            root.setLevel(level)
        for name in NOISY_LOGGERS:
            logging.getLogger(name).setLevel(logging.WARNING)
        _handler = handler

        # 2. print() and raw stderr writes (tracebacks, warnings) via tee'd streams.
        output_logger = _output_logger()
        for attr, tag in (('stdout', 'STDOUT'), ('stderr', 'STDERR')):
            stream = getattr(sys, attr)
            if not isinstance(stream, _TeeStream):
                setattr(sys, attr, _TeeStream(stream, tag, output_logger))
        atexit.register(_flush_streams_at_exit)

    # 3. Uvicorn startup / error / traceback logs (re-applied every call).
    if _handler is not None:
        _bind_uvicorn_loggers(_handler)
