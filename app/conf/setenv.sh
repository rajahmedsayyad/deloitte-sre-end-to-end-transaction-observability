#!/bin/sh
# Tomcat JVM & OpenTelemetry Java Agent configuration.
# Telemetry export is strictly asynchronous and non-blocking so collector downtime never stalls HTTP threads.

CATALINA_OPTS="${CATALINA_OPTS} -Xms128m -Xmx256m -XX:+UseG1GC"

ENABLE_OTEL_AGENT="${ENABLE_OTEL_AGENT:-true}"
OTEL_AGENT_JAR="/opt/otel/opentelemetry-javaagent.jar"

if [ "${ENABLE_OTEL_AGENT}" = "true" ] && [ -f "${OTEL_AGENT_JAR}" ]; then
  export OTEL_SERVICE_NAME="${OTEL_SERVICE_NAME:-tomcat-observability-app}"
  export OTEL_TRACES_EXPORTER="${OTEL_TRACES_EXPORTER:-otlp}"
  # Keep /metrics on Prometheus text servlet to avoid redundant OTLP metric overhead on 8 GiB budget
  export OTEL_METRICS_EXPORTER="${OTEL_METRICS_EXPORTER:-none}"
  export OTEL_LOGS_EXPORTER="${OTEL_LOGS_EXPORTER:-none}"
  export OTEL_EXPORTER_OTLP_PROTOCOL="${OTEL_EXPORTER_OTLP_PROTOCOL:-grpc}"
  export OTEL_EXPORTER_OTLP_ENDPOINT="${OTEL_EXPORTER_OTLP_ENDPOINT:-http://127.0.0.1:4317}"
  export OTEL_EXPORTER_OTLP_TIMEOUT="${OTEL_EXPORTER_OTLP_TIMEOUT:-1000}"
  export OTEL_BSP_EXPORT_TIMEOUT="${OTEL_BSP_EXPORT_TIMEOUT:-1000}"
  export OTEL_BSP_SCHEDULE_DELAY="${OTEL_BSP_SCHEDULE_DELAY:-2000}"
  export OTEL_BSP_MAX_QUEUE_SIZE="${OTEL_BSP_MAX_QUEUE_SIZE:-1024}"
  export OTEL_BSP_MAX_EXPORT_BATCH_SIZE="${OTEL_BSP_MAX_EXPORT_BATCH_SIZE:-128}"
  export OTEL_PROPAGATORS="${OTEL_PROPAGATORS:-tracecontext,baggage}"

  CATALINA_OPTS="${CATALINA_OPTS} -javaagent:${OTEL_AGENT_JAR}"
fi

export CATALINA_OPTS
