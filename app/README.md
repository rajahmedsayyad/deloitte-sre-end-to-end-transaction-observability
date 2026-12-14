# Tomcat Observability Application (`app/`)

## Architecture & Design Decisions
- **Base Runtime:** Pinned `tomcat:10.1.30-jdk21-temurin-jammy` (Jakarta EE Servlet 6.0 / `jakarta.servlet.*`).
- **Keep-Alive Connector (`conf/server.xml`):** Configured `Http11NioProtocol` on port `8080` with `maxKeepAliveRequests="100"` and `keepAliveTimeout="60000"` so persistent HTTP/1.1 client/LB connections serve multiple sequential transactions over a single TCP socket.
- **Endpoints:**
  - `GET|POST /api/tx?mode=normal|slow|error|timeout&delay_ms=...`
    - `normal`: HTTP `200` fast path
    - `slow`: sleeps `delay_ms` (default `400ms`, capped `15000ms`), returns HTTP `200`
    - `error`: returns deterministic HTTP `500` (`SIMULATED_TOMCAT_APP_ERROR`)
    - `timeout`: sleeps `delay_ms` (default `5000ms`, capped `15000ms`), returns HTTP `504` (`SIMULATED_BACKEND_TIMEOUT`) if client waits
  - `GET /health`: Lightweight `200 UP` JSON readiness/liveness endpoint independent of telemetry collectors.
  - `GET /metrics`: Prometheus text metrics (`tomcat_app_requests_total`, `tomcat_app_request_duration_ms_*`, `tomcat_app_inflight_requests`, `jvm_heap_used_bytes`, `jvm_threads_live`, `tomcat_app_uptime_seconds`).
- **Correlation & JSON Logging (`CorrelationAndAccessLogFilter` + `AccessLogValve`):**
  - Preserves incoming `X-Request-ID` and W3C `traceparent` (`00-<trace_id>-<parent_span_id>-<flags>`), or generates valid fallback IDs when missing.
  - Generates a Tomcat hop span ID and propagates `X-Request-ID`, `X-Trace-ID`, and `traceparent` in response headers.
  - Captures L4 connection metadata (`remote_ip`, `remote_port`, `local_ip`, `local_port`) alongside L7 IDs in single-line JSON stdout logs (`log_type: "tomcat_tx"`) and Tomcat's `/usr/local/tomcat/logs/tomcat_access.jsonl` (`log_type: "tomcat_access"`).
- **Non-Blocking OpenTelemetry Agent (`conf/setenv.sh`):**
  - Pinned `opentelemetry-javaagent.jar` (`v2.8.0`) exports traces asynchronously via bounded `BatchSpanProcessor` (`OTEL_BSP_MAX_QUEUE_SIZE=1024`, `OTEL_BSP_EXPORT_TIMEOUT=1000`).
  - If `OTEL_EXPORTER_OTLP_ENDPOINT` is unreachable or down, Tomcat request latency and HTTP `200` availability remain completely unaffected.
