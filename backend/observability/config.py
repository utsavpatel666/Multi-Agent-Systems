import os
from dataclasses import dataclass

from dotenv import load_dotenv


load_dotenv()


def _enabled(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class ObservabilitySettings:
    service_name: str = os.getenv("OTEL_SERVICE_NAME", "real-time-agent-api")
    environment: str = os.getenv("APP_ENV", "local")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    json_logs: bool = _enabled("JSON_LOGS", "true")
    langfuse_enabled: bool = _enabled("LANGFUSE_ENABLED")
    otel_enabled: bool = _enabled("OTEL_ENABLED")
    metrics_enabled: bool = _enabled("METRICS_ENABLED", "true")


def get_observability_settings() -> ObservabilitySettings:
    return ObservabilitySettings()

