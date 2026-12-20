import time, logging
from typing import Optional

from app_logging import API_IO_FORMAT, LOG_DIR, DailyFileHandler  # noqa: F401  (LOG_DIR re-exported for callers)

logger = logging.getLogger('api-io')
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    # DailyFileHandler picks today's file per record, so the handler keeps
    # working across midnight (and matches the file the Logs page follows).
    fh = DailyFileHandler(LOG_DIR)
    fh.setFormatter(logging.Formatter(API_IO_FORMAT))
    logger.addHandler(fh)

def _is_textual(ct: str) -> bool:
    ct = (ct or '').lower()
    return ('application/json' in ct) or ct.startswith('text/') or ct.endswith('+json')

class ApiIOMiddleware:
    """Raw ASGI middleware — does NOT consume or recreate the response,
    so it cannot interfere with CORSMiddleware or any other middleware."""

    def __init__(
        self,
        app,
        *,
        skip_paths: Optional[set[str]] = None,
        extra_skip_paths: Optional[set[str]] = None,
        skip_html: bool = True
    ):
        self.app = app
        self.skip_paths = skip_paths or {
            '/docs',
            '/redoc',
            '/openapi.json',
            '/docs/oauth2-redirect',
            '/favicon.ico'
        }
        # Long-lived streaming endpoints (e.g. the SSE log tail) never finish on
        # their own: logging them would buffer the whole stream in memory, so
        # callers can opt them out without having to restate the defaults.
        if extra_skip_paths:
            self.skip_paths = self.skip_paths | set(extra_skip_paths)
        self.skip_html = skip_html

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "")

        if path in self.skip_paths or method == "OPTIONS":
            await self.app(scope, receive, send)
            return

        t0 = time.perf_counter()

        # --- request: TEE the receive channel, never replay it -------
        # The downstream app must see exactly the message sequence the server
        # produced.  Reading the body up-front and re-yielding a synthetic
        # {"type": "http.request"} on every call breaks any response that
        # waits for http.disconnect while streaming (Starlette's FileResponse
        # does exactly that): it received http.request, raised
        # "Unexpected message received: http.request" and aborted the body —
        # headers were sent, 0 bytes followed, so the browser got a blank page.
        # A passthrough copy keeps the original http.disconnect semantics.
        raw_req = b""

        async def observing_receive():
            nonlocal raw_req
            msg = await receive()
            if msg.get("type") == "http.request":
                raw_req += msg.get("body", b"")
            return msg

        req_ct_val = ""
        for k, v in scope.get("headers", []):
            if k == b"content-type":
                req_ct_val = v.decode("utf-8", errors="replace")
                break

        # --- wrap send() to capture response headers + body ----------
        # Only textual bodies are retained; binary bodies (JS/CSS bundles,
        # uploads) are counted but dropped so big files aren't buffered twice.
        resp_status = 200
        resp_headers_raw: list[tuple[bytes, bytes]] = []
        resp_body = b""
        resp_size = 0
        resp_is_text = False

        original_send = send

        async def logging_send(message):
            nonlocal resp_status, resp_headers_raw, resp_body, resp_size, resp_is_text
            if message["type"] == "http.response.start":
                resp_status = message["status"]
                resp_headers_raw = message.get("headers", [])
                ct = next((v for k, v in resp_headers_raw if k == b"content-type"), b"")
                resp_is_text = _is_textual(ct.decode("utf-8", errors="replace").lower())
                await original_send(message)
            elif message["type"] == "http.response.body":
                chunk = message.get("body", b"")
                resp_size += len(chunk)
                if resp_is_text:
                    resp_body += chunk
                await original_send(message)
            else:
                await original_send(message)

        # --- call downstream app (headers are NEVER touched) ---------
        await self.app(scope, observing_receive, logging_send)

        # --- log ----------------------------------------------------
        resp_ct = b""
        for k, v in resp_headers_raw:
            if k == b"content-type":
                resp_ct = v
                break
        resp_ct_str = resp_ct.decode("utf-8", errors="replace").lower()

        if self.skip_html and "text/html" in resp_ct_str:
            return

        if _is_textual(req_ct_val):
            req_log = raw_req.decode("utf-8", errors="replace")
        else:
            req_log = f"<{len(raw_req)} bytes binary>"

        if resp_is_text:
            resp_log = resp_body.decode("utf-8", errors="replace")
        else:
            resp_log = f"<{resp_size} bytes binary>"

        dt_ms = int((time.perf_counter() - t0) * 1000)
        logger.info(
            "%s %s - %d (%d ms) | reqCT=%s | respCT=%s | req=%s | resp=%s",
            method, path, resp_status, dt_ms,
            req_ct_val, resp_ct_str, req_log, resp_log
        )
