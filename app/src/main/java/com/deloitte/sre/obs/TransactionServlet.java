package com.deloitte.sre.obs;

import jakarta.servlet.http.HttpServlet;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.Locale;

/**
 * Core transaction endpoint (/api/tx) supporting deterministic observability test modes:
 * - mode=normal  : fast 200 OK
 * - mode=slow    : configurable delay_ms (default 400ms, max 15000ms), returns 200 OK
 * - mode=error   : deterministic HTTP 500 JSON error payload
 * - mode=timeout : configurable delay_ms (default 5000ms, max 15000ms), returns HTTP 504 if client waits
 */
public class TransactionServlet extends HttpServlet {

    private static final int MAX_DELAY_MS = 15000;

    @Override
    protected void doGet(HttpServletRequest req, HttpServletResponse res) throws IOException {
        handleTransaction(req, res);
    }

    @Override
    protected void doPost(HttpServletRequest req, HttpServletResponse res) throws IOException {
        handleTransaction(req, res);
    }

    private void handleTransaction(HttpServletRequest req, HttpServletResponse res) throws IOException {
        long handlerStartNs = System.nanoTime();
        String mode = req.getParameter("mode");
        if (mode == null || mode.isBlank()) {
            mode = "normal";
        } else {
            mode = mode.trim().toLowerCase(Locale.ROOT);
        }

        int delayMs = parseDelayMs(req.getParameter("delay_ms"), mode);
        if (delayMs > 0) {
            try {
                Thread.sleep(delayMs);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
            }
        }

        String txId = strAttr(req, CorrelationAndAccessLogFilter.ATTR_TX_ID);
        String txSource = strAttr(req, CorrelationAndAccessLogFilter.ATTR_TX_SOURCE);
        String traceId = strAttr(req, CorrelationAndAccessLogFilter.ATTR_TRACE_ID);
        String parentSpanId = strAttr(req, CorrelationAndAccessLogFilter.ATTR_PARENT_SPAN_ID);
        String tomcatSpanId = strAttr(req, CorrelationAndAccessLogFilter.ATTR_TOMCAT_SPAN_ID);
        String traceSource = strAttr(req, CorrelationAndAccessLogFilter.ATTR_TRACE_SOURCE);
        String traceparentOut = strAttr(req, CorrelationAndAccessLogFilter.ATTR_TRACEPARENT_OUT);

        int status;
        String outcome;
        String errorCode = "";

        switch (mode) {
            case "error" -> {
                status = HttpServletResponse.SC_INTERNAL_SERVER_ERROR;
                outcome = "app_error";
                errorCode = "SIMULATED_TOMCAT_APP_ERROR";
            }
            case "timeout" -> {
                status = HttpServletResponse.SC_GATEWAY_TIMEOUT;
                outcome = "timeout";
                errorCode = "SIMULATED_BACKEND_TIMEOUT";
            }
            case "slow" -> {
                status = HttpServletResponse.SC_OK;
                outcome = "slow_success";
            }
            default -> {
                mode = "normal";
                status = HttpServletResponse.SC_OK;
                outcome = "success";
            }
        }

        double handlerDurationMs = (System.nanoTime() - handlerStartNs) / 1_000_000.0;
        res.setStatus(status);
        res.setContentType("application/json;charset=UTF-8");

        String body = String.format(
            Locale.US,
            "{\"service\":\"tomcat-observability-app\",\"mode\":\"%s\",\"status\":%d,"
                + "\"outcome\":\"%s\",\"error_code\":\"%s\",\"delay_ms\":%d,"
                + "\"handler_duration_ms\":%.3f,"
                + "\"tx_id\":\"%s\",\"tx_id_source\":\"%s\","
                + "\"trace_id\":\"%s\",\"parent_span_id\":\"%s\",\"tomcat_span_id\":\"%s\","
                + "\"trace_source\":\"%s\",\"traceparent\":\"%s\","
                + "\"connection\":{\"remote_ip\":\"%s\",\"remote_port\":%d,\"local_ip\":\"%s\",\"local_port\":%d,\"protocol\":\"%s\"}}",
            CorrelationAndAccessLogFilter.escapeJson(mode),
            status,
            CorrelationAndAccessLogFilter.escapeJson(outcome),
            CorrelationAndAccessLogFilter.escapeJson(errorCode),
            delayMs,
            handlerDurationMs,
            CorrelationAndAccessLogFilter.escapeJson(txId),
            CorrelationAndAccessLogFilter.escapeJson(txSource),
            CorrelationAndAccessLogFilter.escapeJson(traceId),
            CorrelationAndAccessLogFilter.escapeJson(parentSpanId),
            CorrelationAndAccessLogFilter.escapeJson(tomcatSpanId),
            CorrelationAndAccessLogFilter.escapeJson(traceSource),
            CorrelationAndAccessLogFilter.escapeJson(traceparentOut),
            CorrelationAndAccessLogFilter.escapeJson(req.getRemoteAddr()),
            req.getRemotePort(),
            CorrelationAndAccessLogFilter.escapeJson(req.getLocalAddr()),
            req.getLocalPort(),
            CorrelationAndAccessLogFilter.escapeJson(req.getProtocol())
        );

        res.getWriter().write(body);
    }

    private static int parseDelayMs(String raw, String mode) {
        if (raw != null && !raw.isBlank()) {
            try {
                int parsed = Integer.parseInt(raw.trim());
                return Math.max(0, Math.min(parsed, MAX_DELAY_MS));
            } catch (NumberFormatException ignored) {
                // Fall back to mode default
            }
        }
        if ("slow".equals(mode)) return 400;
        if ("timeout".equals(mode)) return 5000;
        return 0;
    }

    private static String strAttr(HttpServletRequest req, String key) {
        Object val = req.getAttribute(key);
        return val == null ? "" : val.toString();
    }
}
