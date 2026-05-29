import os
import time
from contextlib import contextmanager, nullcontext
from functools import wraps
from typing import Any, Callable

from observability.config import get_observability_settings
from observability.context import get_context
from observability.logging_config import get_logger
from observability.metrics import observe_agent_latency, observe_llm_latency, observe_tool_latency


logger = get_logger(__name__)
SENSITIVE_KEYS = {"password", "token", "authorization", "api_key", "secret", "email"}


def _safe_payload(value: Any, max_text: int = 1200) -> Any:
    if isinstance(value, dict):
        safe = {}
        for key, item in value.items():
            if any(part in key.lower() for part in SENSITIVE_KEYS):
                safe[key] = "[REDACTED]"
            else:
                safe[key] = _safe_payload(item, max_text=max_text)
        return safe
    if isinstance(value, list):
        return [_safe_payload(item, max_text=max_text) for item in value[:10]]
    if isinstance(value, str):
        return value[:max_text]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:max_text]


def _langfuse_client():
    settings = get_observability_settings()
    if not settings.langfuse_enabled:
        return None

    if not os.getenv("LANGFUSE_PUBLIC_KEY") or not os.getenv("LANGFUSE_SECRET_KEY"):
        logger.warning("langfuse_missing_credentials")
        return None

    try:
        from langfuse import get_client
        return get_client()
    except Exception as exc:
        logger.warning("langfuse_unavailable", extra={"error": str(exc)})
        return None


@contextmanager
def trace_observation(name: str, as_type: str = "span", input_data: Any = None, metadata: dict | None = None):
    langfuse = _langfuse_client()
    safe_metadata = _safe_payload({**get_context(), **(metadata or {})})
    safe_input = _safe_payload(input_data)

    if langfuse is None:
        yield None
        return

    observation_cm = nullcontext()
    try:
        observation_cm = langfuse.start_as_current_observation(
            as_type=as_type,
            name=name,
            input=safe_input,
            metadata=safe_metadata,
        )
    except TypeError:
        observation_cm = langfuse.start_as_current_observation(as_type=as_type, name=name)
    except Exception as exc:
        logger.warning("langfuse_start_failed", extra={"error": str(exc), "trace_name": name})

    with observation_cm as observation:
        try:
            if observation is not None and hasattr(observation, "update"):
                observation.update(input=safe_input, metadata=safe_metadata)
            yield observation
        except Exception as exc:
            if observation is not None and hasattr(observation, "update"):
                observation.update(level="ERROR", status_message=str(exc))
            raise


def update_observation(observation: Any, output: Any = None, metadata: dict | None = None, error: str | None = None) -> None:
    if observation is None or not hasattr(observation, "update"):
        return
    payload = {}
    if output is not None:
        payload["output"] = _safe_payload(output)
    if metadata:
        payload["metadata"] = _safe_payload(metadata)
    if error:
        payload["level"] = "ERROR"
        payload["status_message"] = error
    try:
        observation.update(**payload)
    except Exception as exc:
        logger.warning("langfuse_update_failed", extra={"error": str(exc)})


def observe_agent(agent_name: str) -> Callable:
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(state: dict, *args, **kwargs):
            started = time.perf_counter()
            query = state.get("query") or state.get("input")
            metadata = {
                "agent": agent_name,
                "session_id": state.get("session_id"),
                "user_id": state.get("user_id"),
            }
            with trace_observation(agent_name, as_type="span", input_data={"query": query}, metadata=metadata) as span:
                try:
                    result = func(state, *args, **kwargs)
                    latency = time.perf_counter() - started
                    observe_agent_latency(agent_name, latency)
                    update_observation(
                        span,
                        output={
                            "status": result.get("status"),
                            "selected_agent": result.get("agent") or agent_name,
                            "output": result.get("output"),
                        },
                        metadata={
                            "latency_ms": round(latency * 1000, 2),
                            "retrieved_chunks_count": len(result.get("context", []) or []),
                            "error": result.get("error"),
                        },
                        error=result.get("error"),
                    )
                    return result
                except Exception as exc:
                    latency = time.perf_counter() - started
                    observe_agent_latency(agent_name, latency)
                    update_observation(span, metadata={"latency_ms": round(latency * 1000, 2)}, error=str(exc))
                    raise
        return wrapper
    return decorator


@contextmanager
def observe_tool_call(tool_name: str, input_data: Any = None, metadata: dict | None = None):
    started = time.perf_counter()
    with trace_observation(tool_name, as_type="span", input_data=input_data, metadata=metadata) as span:
        try:
            yield span
            latency = time.perf_counter() - started
            observe_tool_latency(tool_name, latency)
            update_observation(span, metadata={"latency_ms": round(latency * 1000, 2)})
        except Exception as exc:
            latency = time.perf_counter() - started
            observe_tool_latency(tool_name, latency)
            update_observation(span, metadata={"latency_ms": round(latency * 1000, 2)}, error=str(exc))
            raise


@contextmanager
def observe_llm_call(operation: str, model: str = "unknown", input_data: Any = None, metadata: dict | None = None):
    started = time.perf_counter()
    with trace_observation(operation, as_type="generation", input_data=input_data, metadata=metadata) as span:
        try:
            yield span
            latency = time.perf_counter() - started
            observe_llm_latency(operation, model, latency)
            update_observation(span, metadata={"latency_ms": round(latency * 1000, 2), "model": model})
        except Exception as exc:
            latency = time.perf_counter() - started
            observe_llm_latency(operation, model, latency)
            update_observation(span, metadata={"latency_ms": round(latency * 1000, 2), "model": model}, error=str(exc))
            raise

