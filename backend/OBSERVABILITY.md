# Observability

This backend exposes Prometheus-compatible metrics at:

```text
GET /metrics
```

## Configuration

Observability is optional. The app runs with local JSON logs and `/metrics` enabled by default.

```env
APP_ENV=production
LOG_LEVEL=INFO
JSON_LOGS=true

METRICS_ENABLED=true

LANGFUSE_ENABLED=false
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_HOST=https://cloud.langfuse.com

OTEL_ENABLED=false
OTEL_SERVICE_NAME=real-time-agent-api
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
OTEL_EXPORTER_OTLP_HEADERS=
```

Do not put passwords, API keys, authorization headers, or user tokens into log messages or trace metadata. The observability helpers redact common sensitive field names.

## Metrics

The `/metrics` endpoint includes:

- `api_requests_total`
- `api_failed_requests_total`
- `api_request_latency_seconds`
- `agent_latency_seconds`
- `tool_latency_seconds`
- `llm_latency_seconds`

## Prometheus

Example scrape config:

```yaml
scrape_configs:
  - job_name: real-time-agent-api
    metrics_path: /metrics
    static_configs:
      - targets: ["localhost:8010"]
```

## Grafana

Add Prometheus as a Grafana data source, then query metrics such as:

```promql
rate(api_requests_total[5m])
histogram_quantile(0.95, rate(api_request_latency_seconds_bucket[5m]))
histogram_quantile(0.95, rate(agent_latency_seconds_bucket[5m]))
histogram_quantile(0.95, rate(llm_latency_seconds_bucket[5m]))
sum(rate(api_failed_requests_total[5m])) by (endpoint)
```

## Langfuse

Set `LANGFUSE_ENABLED=true` and provide `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and optionally `LANGFUSE_HOST`. The agent flow records spans/generations for supervisor, RAG, research, coder, tool executor, final answer, tool calls, and LLM calls.

## OpenTelemetry

Set `OTEL_ENABLED=true` and configure your OTLP endpoint. FastAPI instrumentation is enabled only when the OpenTelemetry packages are installed and the environment flag is on.
