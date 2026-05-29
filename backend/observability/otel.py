from observability.config import get_observability_settings
from observability.logging_config import get_logger


logger = get_logger(__name__)


def setup_opentelemetry(app) -> None:
    settings = get_observability_settings()
    if not settings.otel_enabled:
        logger.info("opentelemetry_disabled")
        return

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except Exception as exc:
        logger.warning("opentelemetry_unavailable", extra={"error": str(exc)})
        return

    resource = Resource.create({
        "service.name": settings.service_name,
        "deployment.environment": settings.environment,
    })
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)
    logger.info("opentelemetry_enabled", extra={"service_name": settings.service_name})

