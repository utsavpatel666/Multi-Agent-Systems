import time
from contextlib import contextmanager

from fastapi import Response

from observability.config import get_observability_settings


try:
    from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
except Exception:  # pragma: no cover - lets the app boot without optional deps
    CONTENT_TYPE_LATEST = "text/plain; version=0.0.4; charset=utf-8"
    Counter = None
    Histogram = None
    generate_latest = None


_REQUEST_COUNT = _FAILED_REQUEST_COUNT = _REQUEST_LATENCY = None
_AGENT_LATENCY = _TOOL_LATENCY = _LLM_LATENCY = None


def _init_metrics() -> None:
    global _REQUEST_COUNT, _FAILED_REQUEST_COUNT, _REQUEST_LATENCY
    global _AGENT_LATENCY, _TOOL_LATENCY, _LLM_LATENCY

    if Counter is None or _REQUEST_COUNT is not None:
        return

    _REQUEST_COUNT = Counter(
        "api_requests_total",
        "Total API requests.",
        ["method", "endpoint", "status_code"],
    )
    _FAILED_REQUEST_COUNT = Counter(
        "api_failed_requests_total",
        "Total failed API requests.",
        ["method", "endpoint", "status_code"],
    )
    _REQUEST_LATENCY = Histogram(
        "api_request_latency_seconds",
        "API request latency in seconds.",
        ["method", "endpoint"],
    )
    _AGENT_LATENCY = Histogram(
        "agent_latency_seconds",
        "Agent execution latency in seconds.",
        ["agent"],
    )
    _TOOL_LATENCY = Histogram(
        "tool_latency_seconds",
        "Tool execution latency in seconds.",
        ["tool"],
    )
    _LLM_LATENCY = Histogram(
        "llm_latency_seconds",
        "LLM call latency in seconds.",
        ["operation", "model"],
    )


def record_request(method: str, endpoint: str, status_code: int, latency_seconds: float) -> None:
    if not get_observability_settings().metrics_enabled:
        return
    _init_metrics()
    if _REQUEST_COUNT is None:
        return
    status = str(status_code)
    _REQUEST_COUNT.labels(method, endpoint, status).inc()
    _REQUEST_LATENCY.labels(method, endpoint).observe(latency_seconds)
    if status_code >= 400:
        _FAILED_REQUEST_COUNT.labels(method, endpoint, status).inc()


@contextmanager
def time_agent(agent: str):
    start = time.perf_counter()
    try:
        yield
    finally:
        observe_agent_latency(agent, time.perf_counter() - start)


@contextmanager
def time_tool(tool: str):
    start = time.perf_counter()
    try:
        yield
    finally:
        observe_tool_latency(tool, time.perf_counter() - start)


@contextmanager
def time_llm(operation: str, model: str = "unknown"):
    start = time.perf_counter()
    try:
        yield
    finally:
        observe_llm_latency(operation, model, time.perf_counter() - start)


def observe_agent_latency(agent: str, latency_seconds: float) -> None:
    if not get_observability_settings().metrics_enabled:
        return
    _init_metrics()
    if _AGENT_LATENCY is not None:
        _AGENT_LATENCY.labels(agent).observe(latency_seconds)


def observe_tool_latency(tool: str, latency_seconds: float) -> None:
    if not get_observability_settings().metrics_enabled:
        return
    _init_metrics()
    if _TOOL_LATENCY is not None:
        _TOOL_LATENCY.labels(tool).observe(latency_seconds)


def observe_llm_latency(operation: str, model: str, latency_seconds: float) -> None:
    if not get_observability_settings().metrics_enabled:
        return
    _init_metrics()
    if _LLM_LATENCY is not None:
        _LLM_LATENCY.labels(operation, model or "unknown").observe(latency_seconds)


def metrics_response() -> Response:
    if not get_observability_settings().metrics_enabled:
        return Response("metrics_disabled 1\n", media_type=CONTENT_TYPE_LATEST)

    _init_metrics()
    if generate_latest is None:
        return Response(
            "# prometheus_client is not installed\nobservability_metrics_unavailable 1\n",
            media_type=CONTENT_TYPE_LATEST,
        )
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

