package com.deloitte.sre.obs;

import jakarta.servlet.Filter;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.ServletRequest;
import jakarta.servlet.ServletResponse;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.time.Instant;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ThreadLocalRandom;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Servlet Filter that:
 * 1. Extracts or generates X-Request-ID and W3C traceparent.
 * 2. Propagates correlation headers onto the response.
 * 3. Captures L4 socket metadata (remoteAddr:remotePort -> localAddr:localPort) alongside L7 transaction metadata.
 * 4. Emits one single-line structured JSON log record per HTTP request and updates in-memory metrics.
 */
public class CorrelationAndAccessLogFilter implements Filter {

    public static final String ATTR_TX_ID = "obs.tx_id";
    public static final String ATTR_TX_SOURCE = "obs.tx_source";
    public static final String ATTR_TRACE_ID = "obs.trace_id";
    public static final String ATTR_PARENT_SPAN_ID = "obs.parent_span_id";
    public static final String ATTR_TOMCAT_SPAN_ID = "obs.tomcat_span_id";
    public static final String ATTR_TRACE_SOURCE = "obs.trace_source";
    public static final String ATTR_TRACEPARENT_OUT = "obs.traceparent_out";

    private static final Pattern TRACEPARENT_RE =
        Pattern.compile("^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$");

    @Override
    public void doFilter(ServletRequest request, ServletResponse response, FilterChain chain)
            throws IOException, ServletException {
        if (!(request instanceof HttpServletRequest req) || !(response instanceof HttpServletResponse res)) {
            chain.doFilter(request, response);
            return;
        }

        long startNs = System.nanoTime();
        String startUtc = Instant.now().toString();
        AppMetricsRegistry metrics = AppMetricsRegistry.getInstance();
        metrics.incrementInflight();

        // 1. X-Request-ID correlation
        String txId = req.getHeader("X-Request-ID");
        String txSource = "propagated";
        if (txId == null || txId.isBlank()) {
            txId = "tx-tomcat-" + UUID.randomUUID().toString().replace("-", "").substring(0, 16);
            txSource = "generated_by_tomcat";
            metrics.recordTxIdGenerated();
        } else {
            txId = txId.trim();
        }

        // 2. W3C traceparent extraction & child span ID generation
        String rawTraceparent = req.getHeader("traceparent");
        String traceId;
        String parentSpanId;
        String flags = "01";
        String traceSource = "propagated";

        Matcher matcher = (rawTraceparent != null)
            ? TRACEPARENT_RE.matcher(rawTraceparent.trim().toLowerCase(Locale.ROOT))
            : null;
        if (matcher != null && matcher.matches()
                && !"00000000000000000000000000000000".equals(matcher.group(1))
                && !"0000000000000000".equals(matcher.group(2))) {
            traceId = matcher.group(1);
            parentSpanId = matcher.group(2);
            flags = matcher.group(3);
        } else {
            traceId = randomHex(32);
            parentSpanId = "0000000000000000";
            traceSource = "generated_by_tomcat";
            metrics.recordTraceGenerated();
        }

        String tomcatSpanId = randomHex(16);
        String outTraceparent = "00-" + traceId + "-" + tomcatSpanId + "-" + flags;

        req.setAttribute(ATTR_TX_ID, txId);
        req.setAttribute(ATTR_TX_SOURCE, txSource);
        req.setAttribute(ATTR_TRACE_ID, traceId);
        req.setAttribute(ATTR_PARENT_SPAN_ID, parentSpanId);
        req.setAttribute(ATTR_TOMCAT_SPAN_ID, tomcatSpanId);
        req.setAttribute(ATTR_TRACE_SOURCE, traceSource);
        req.setAttribute(ATTR_TRACEPARENT_OUT, outTraceparent);

        res.setHeader("X-Request-ID", txId);
        res.setHeader("X-Trace-ID", traceId);
        res.setHeader("traceparent", outTraceparent);
        res.setHeader("X-Service-Hop", "tomcat");

        boolean uncaughtError = false;
        try {
            chain.doFilter(request, response);
        } catch (Throwable t) {
            uncaughtError = true;
            throw t;
        } finally {
            metrics.decrementInflight();
            long endNs = System.nanoTime();
            String endUtc = Instant.now().toString();
            double latencyMs = (endNs - startNs) / 1_000_000.0;

            int status = uncaughtError ? 500 : res.getStatus();
            String path = req.getRequestURI();
            String mode = req.getParameter("mode");
            if (mode == null || mode.isBlank()) {
                mode = pathLabel(path);
            }

            if (!"/metrics".equals(path)) {
                metrics.recordRequest(mode, status, latencyMs);
            }

            String outcome = classifyOutcome(status, mode);
            String query = req.getQueryString() == null ? "" : req.getQueryString();
            String connHeader = req.getHeader("Connection") == null ? "" : req.getHeader("Connection");

            // Structured single-line JSON log on stdout for async collectors (Vector / Docker logs)
            String jsonLog = String.format(
                Locale.US,
                "{\"log_type\":\"tomcat_tx\",\"ts_utc\":\"%s\",\"end_ts_utc\":\"%s\","
                    + "\"start_ts_ns\":%d,\"end_ts_ns\":%d,\"latency_ms\":%.3f,"
                    + "\"tx_id\":\"%s\",\"tx_id_source\":\"%s\","
                    + "\"trace_id\":\"%s\",\"parent_span_id\":\"%s\",\"tomcat_span_id\":\"%s\","
                    + "\"trace_source\":\"%s\",\"method\":\"%s\",\"path\":\"%s\",\"query\":\"%s\","
                    + "\"mode\":\"%s\",\"status\":%d,\"outcome\":\"%s\","
                    + "\"remote_ip\":\"%s\",\"remote_port\":%d,\"local_ip\":\"%s\",\"local_port\":%d,"
                    + "\"protocol\":\"%s\",\"connection_header\":\"%s\",\"thread\":\"%s\"}",
                escapeJson(startUtc),
                escapeJson(endUtc),
                startNs,
                endNs,
                latencyMs,
                escapeJson(txId),
                escapeJson(txSource),
                escapeJson(traceId),
                escapeJson(parentSpanId),
                escapeJson(tomcatSpanId),
                escapeJson(traceSource),
                escapeJson(req.getMethod()),
                escapeJson(path),
                escapeJson(query),
                escapeJson(mode),
                status,
                escapeJson(outcome),
                escapeJson(req.getRemoteAddr()),
                req.getRemotePort(),
                escapeJson(req.getLocalAddr()),
                req.getLocalPort(),
                escapeJson(req.getProtocol()),
                escapeJson(connHeader),
                escapeJson(Thread.currentThread().getName())
            );
            System.out.println(jsonLog);
        }
    }

    private static String classifyOutcome(int status, String mode) {
        if (status >= 200 && status < 400) {
            return "slow".equalsIgnoreCase(mode) ? "slow_success" : "success";
        }
        if (status == 504 || "timeout".equalsIgnoreCase(mode)) {
            return "timeout";
        }
        return "app_error";
    }

    private static String pathLabel(String path) {
        if ("/health".equals(path)) return "health";
        if ("/metrics".equals(path)) return "metrics";
        return "normal";
    }

    private static String randomHex(int length) {
        ThreadLocalRandom rng = ThreadLocalRandom.current();
        char[] hex = new char[length];
        final char[] digits = "0123456789abcdef".toCharArray();
        for (int i = 0; i < length; i++) {
            hex[i] = digits[rng.nextInt(16)];
        }
        return new String(hex);
    }

    public static String escapeJson(String s) {
        if (s == null) return "";
        StringBuilder sb = new StringBuilder(s.length() + 8);
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '"' -> sb.append("\\\"");
                case '\\' -> sb.append("\\\\");
                case '\b' -> sb.append("\\b");
                case '\f' -> sb.append("\\f");
                case '\n' -> sb.append("\\n");
                case '\r' -> sb.append("\\r");
                case '\t' -> sb.append("\\t");
                default -> {
                    if (c < 0x20) {
                        sb.append(String.format("\\u%04x", (int) c));
                    } else {
                        sb.append(c);
                    }
                }
            }
        }
        return sb.toString();
    }
}
