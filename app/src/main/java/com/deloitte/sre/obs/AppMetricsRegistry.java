package com.deloitte.sre.obs;

import java.lang.management.ManagementFactory;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.LongAdder;

/**
 * Thread-safe in-memory Prometheus metrics registry for the Tomcat observability PoC.
 * Kept dependency-free so metrics collection works even if external OTLP collectors are down.
 */
public final class AppMetricsRegistry {

    private static final double[] LATENCY_BUCKETS_MS = {
        5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0, 2500.0, 5000.0, 10000.0
    };
    private static final AppMetricsRegistry INSTANCE = new AppMetricsRegistry();

    private final long startTimeMs = System.currentTimeMillis();
    private final AtomicInteger inflightRequests = new AtomicInteger(0);
    private final ConcurrentHashMap<String, LongAdder> requestsByModeStatus = new ConcurrentHashMap<>();
    private final LongAdder[] latencyBucketCounts = new LongAdder[LATENCY_BUCKETS_MS.length + 1];
    private final LongAdder latencySumMicros = new LongAdder();
    private final LongAdder latencyCount = new LongAdder();
    private final LongAdder txIdGeneratedCount = new LongAdder();
    private final LongAdder traceGeneratedCount = new LongAdder();

    private AppMetricsRegistry() {
        for (int i = 0; i < latencyBucketCounts.length; i++) {
            latencyBucketCounts[i] = new LongAdder();
        }
    }

    public static AppMetricsRegistry getInstance() {
        return INSTANCE;
    }

    public long getStartTimeMs() {
        return startTimeMs;
    }

    public void incrementInflight() {
        inflightRequests.incrementAndGet();
    }

    public void decrementInflight() {
        inflightRequests.decrementAndGet();
    }

    public void recordTxIdGenerated() {
        txIdGeneratedCount.increment();
    }

    public void recordTraceGenerated() {
        traceGeneratedCount.increment();
    }

    public void recordRequest(String mode, int status, double latencyMs) {
        String safeMode = (mode == null || mode.isBlank()) ? "unknown" : sanitizeLabel(mode);
        String key = safeMode + "|" + status;
        requestsByModeStatus.computeIfAbsent(key, k -> new LongAdder()).increment();

        long micros = Math.max(0L, Math.round(latencyMs * 1000.0));
        latencySumMicros.add(micros);
        latencyCount.increment();

        // Cumulative Prometheus histogram buckets
        for (int i = 0; i < LATENCY_BUCKETS_MS.length; i++) {
            if (latencyMs <= LATENCY_BUCKETS_MS[i]) {
                latencyBucketCounts[i].increment();
            }
        }
        latencyBucketCounts[LATENCY_BUCKETS_MS.length].increment(); // +Inf
    }

    public String renderPrometheusText() {
        StringBuilder sb = new StringBuilder(2048);

        sb.append("# HELP tomcat_app_requests_total Total HTTP requests processed by Tomcat observability app.\n");
        sb.append("# TYPE tomcat_app_requests_total counter\n");
        for (Map.Entry<String, LongAdder> entry : requestsByModeStatus.entrySet()) {
            String[] parts = entry.getKey().split("\\|", 2);
            sb.append("tomcat_app_requests_total{mode=\"")
              .append(parts[0])
              .append("\",status=\"")
              .append(parts[1])
              .append("\"} ")
              .append(entry.getValue().sum())
              .append('\n');
        }

        sb.append("# HELP tomcat_app_inflight_requests Current in-flight HTTP requests.\n");
        sb.append("# TYPE tomcat_app_inflight_requests gauge\n");
        sb.append("tomcat_app_inflight_requests ").append(inflightRequests.get()).append('\n');

        sb.append("# HELP tomcat_app_request_duration_ms Request latency histogram in milliseconds.\n");
        sb.append("# TYPE tomcat_app_request_duration_ms histogram\n");
        for (int i = 0; i < LATENCY_BUCKETS_MS.length; i++) {
            sb.append("tomcat_app_request_duration_ms_bucket{le=\"")
              .append((long) LATENCY_BUCKETS_MS[i])
              .append("\"} ")
              .append(latencyBucketCounts[i].sum())
              .append('\n');
        }
        sb.append("tomcat_app_request_duration_ms_bucket{le=\"+Inf\"} ")
          .append(latencyBucketCounts[LATENCY_BUCKETS_MS.length].sum())
          .append('\n');
        sb.append("tomcat_app_request_duration_ms_sum ")
          .append(String.format(java.util.Locale.US, "%.3f", latencySumMicros.sum() / 1000.0))
          .append('\n');
        sb.append("tomcat_app_request_duration_ms_count ")
          .append(latencyCount.sum())
          .append('\n');

        sb.append("# HELP tomcat_app_tx_id_generated_total Requests where Tomcat generated a missing X-Request-ID.\n");
        sb.append("# TYPE tomcat_app_tx_id_generated_total counter\n");
        sb.append("tomcat_app_tx_id_generated_total ").append(txIdGeneratedCount.sum()).append('\n');

        sb.append("# HELP tomcat_app_trace_generated_total Requests where Tomcat generated a missing W3C traceparent.\n");
        sb.append("# TYPE tomcat_app_trace_generated_total counter\n");
        sb.append("tomcat_app_trace_generated_total ").append(traceGeneratedCount.sum()).append('\n');

        Runtime rt = Runtime.getRuntime();
        long usedHeap = rt.totalMemory() - rt.freeMemory();
        sb.append("# HELP jvm_heap_used_bytes Used JVM heap memory in bytes.\n");
        sb.append("# TYPE jvm_heap_used_bytes gauge\n");
        sb.append("jvm_heap_used_bytes ").append(usedHeap).append('\n');

        sb.append("# HELP jvm_heap_max_bytes Maximum JVM heap memory in bytes.\n");
        sb.append("# TYPE jvm_heap_max_bytes gauge\n");
        sb.append("jvm_heap_max_bytes ").append(rt.maxMemory()).append('\n');

        sb.append("# HELP jvm_threads_live Current live JVM threads.\n");
        sb.append("# TYPE jvm_threads_live gauge\n");
        sb.append("jvm_threads_live ").append(ManagementFactory.getThreadMXBean().getThreadCount()).append('\n');

        sb.append("# HELP tomcat_app_uptime_seconds Application uptime in seconds.\n");
        sb.append("# TYPE tomcat_app_uptime_seconds gauge\n");
        sb.append("tomcat_app_uptime_seconds ")
          .append(String.format(java.util.Locale.US, "%.3f", (System.currentTimeMillis() - startTimeMs) / 1000.0))
          .append('\n');

        return sb.toString();
    }

    private static String sanitizeLabel(String raw) {
        return raw.replaceAll("[^a-zA-Z0-9_\\-/]", "_");
    }
}
