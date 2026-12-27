"""Prometheus metrics for the FastAPI app.

Exposed at ``GET /metrics`` (scraped by the in-cluster Prometheus in the
``grafana`` namespace). Only route *templates* are used as labels (e.g.
``/users/{user_id}``) so label cardinality stays bounded; paths that do not
match a route (static SPA files, 404s) are grouped under ``static`` / ``other``.
"""
import time

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from starlette.responses import Response

HTTP_REQUESTS_TOTAL = Counter(
    "fastapi_http_requests_total",
    "Total HTTP requests handled by the FastAPI app.",
    ["method", "route", "status"],
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "fastapi_http_request_duration_seconds",
    "HTTP request duration in seconds.",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60),
)
HTTP_REQUESTS_IN_PROGRESS = Gauge(
    "fastapi_http_requests_in_progress",
    "Number of HTTP requests currently being processed.",
)


class MetricsMiddleware:
    """Pure ASGI middleware so streaming responses are not buffered."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path == "/metrics":
            # Do not count Prometheus scrapes in the app's own HTTP metrics.
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET")
        HTTP_REQUESTS_IN_PROGRESS.inc()
        start = time.perf_counter()
        status = 500

        async def send_wrapper(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed = time.perf_counter() - start
            route = scope.get("route")
            route_label = getattr(route, "path", None)
            if not route_label:
                route_label = "static" if path.startswith("/static/") else "other"
            HTTP_REQUESTS_TOTAL.labels(
                method=method, route=route_label, status=str(status)
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=method, route=route_label
            ).observe(elapsed)
            HTTP_REQUESTS_IN_PROGRESS.dec()


def metrics_response() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
