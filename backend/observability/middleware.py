import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from observability.context import bind_request_context
from observability.logging_config import get_logger
from observability.metrics import record_request


logger = get_logger(__name__)


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        bind_request_context(request_id=request_id)

        endpoint = request.url.path
        method = request.method
        status_code = 500
        error = None
        started = time.perf_counter()

        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["x-request-id"] = request_id
            return response
        except Exception as exc:
            error = str(exc)
            logger.exception(
                "request_failed",
                extra={"endpoint": endpoint, "method": method, "error": error},
            )
            raise
        finally:
            latency = time.perf_counter() - started
            record_request(method, endpoint, status_code, latency)
            logger.info(
                "request_completed",
                extra={
                    "endpoint": endpoint,
                    "method": method,
                    "status": status_code,
                    "latency_ms": round(latency * 1000, 2),
                    "error": error,
                },
            )

