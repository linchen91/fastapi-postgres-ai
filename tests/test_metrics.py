from fastapi import FastAPI
from fastapi.testclient import TestClient

from core.metrics import MetricsMiddleware, metrics_response


def test_metrics_middleware_and_endpoint():
    app = FastAPI()
    app.add_middleware(MetricsMiddleware)

    @app.get("/items/{item_id}")
    def get_item(item_id: int):
        return {"id": item_id}

    @app.get("/metrics")
    def metrics():
        return metrics_response()

    client = TestClient(app)
    assert client.get("/items/42").status_code == 200
    assert client.get("/does-not-exist").status_code == 404

    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    text = resp.text

    assert (
        'fastapi_http_requests_total{method="GET",route="/items/{item_id}",status="200"}'
        in text
    )
    assert (
        'fastapi_http_requests_total{method="GET",route="other",status="404"}'
        in text
    )
    assert 'fastapi_http_request_duration_seconds_count{method="GET",route="/items/{item_id}"}' in text
    assert "fastapi_http_requests_in_progress" in text
    # /metrics scrapes are excluded from the app's own HTTP counters.
    assert 'route="/metrics"' not in text
