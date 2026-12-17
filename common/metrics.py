"""Métricas Prometheus partilhadas por todos os serviços."""
import os
import time

from fastapi import Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

SERVICE = os.getenv("SERVICE_NAME", "unknown")

EVENTS_PUBLISHED = Counter("events_published_total", "Eventos publicados no broker", ["service", "event_type"])
EVENTS_CONSUMED = Counter("events_consumed_total", "Eventos consumidos do broker", ["service", "event_type", "result"])
EVENT_TIME = Histogram("event_processing_seconds", "Tempo de processamento de eventos", ["service", "event_type"])
HTTP_REQS = Counter("http_requests_total", "Pedidos HTTP", ["service", "method", "path", "status"])
HTTP_TIME = Histogram("http_request_duration_seconds", "Duração dos pedidos HTTP", ["service", "method", "path"])


def instrument(app):
    """Adiciona middleware de métricas HTTP e o endpoint /metrics a uma app FastAPI."""

    @app.middleware("http")
    async def metrics_middleware(request, call_next):
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            path = route.path if route else "unmatched"
            if path != "/metrics":
                HTTP_REQS.labels(SERVICE, request.method, path, str(status)).inc()
                HTTP_TIME.labels(SERVICE, request.method, path).observe(time.perf_counter() - start)

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
