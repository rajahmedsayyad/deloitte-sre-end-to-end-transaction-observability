package com.deloitte.sre.obs;

import jakarta.servlet.http.HttpServlet;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.Locale;

/**
 * Lightweight readiness/liveness health endpoint (/health).
 * Never blocks on external OTLP collector availability.
 */
public class HealthServlet extends HttpServlet {

    @Override
    protected void doGet(HttpServletRequest req, HttpServletResponse res) throws IOException {
        AppMetricsRegistry metrics = AppMetricsRegistry.getInstance();
        long uptimeMs = System.currentTimeMillis() - metrics.getStartTimeMs();
        String otelEndpoint = System.getenv().getOrDefault("OTEL_EXPORTER_OTLP_ENDPOINT", "disabled");
        String otelTracesExporter = System.getenv().getOrDefault("OTEL_TRACES_EXPORTER", "none");

        res.setStatus(HttpServletResponse.SC_OK);
        res.setContentType("application/json;charset=UTF-8");
        String body = String.format(
            Locale.US,
            "{\"status\":\"UP\",\"service\":\"tomcat-observability-app\","
                + "\"java_version\":\"%s\",\"uptime_ms\":%d,"
                + "\"otel_traces_exporter\":\"%s\",\"otel_endpoint\":\"%s\","
                + "\"telemetry_blocking\":false}",
            CorrelationAndAccessLogFilter.escapeJson(System.getProperty("java.version")),
            uptimeMs,
            CorrelationAndAccessLogFilter.escapeJson(otelTracesExporter),
            CorrelationAndAccessLogFilter.escapeJson(otelEndpoint)
        );
        res.getWriter().write(body);
    }
}
