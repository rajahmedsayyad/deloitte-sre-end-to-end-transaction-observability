# Scenario 5 — Container / Workload Unavailability (Local Approximation of Kubernetes Node Failure)

- **Classification:** `PARTIAL` — **Local Docker approximation only; does NOT validate real multi-node Kubernetes (`K3s`) kubelet/node eviction or pod rescheduling.**
- **Timestamp (UTC):** `2026-12-14T17:31:06.844125Z`
- **Detection Time (`ServiceTargetDown` firing):** `12.05s`
- **Recovery Time (`docker start` + Tomcat healthy):** `11.95s` (`alert_cleared=True` in `4.01s`)

## Commands
- Fault: `docker stop obs-tomcat-app`
- Workload: `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode normal --concurrency 1 --total-requests 3 --timeout 3.0` (exit `0`)
- Restore: `docker start obs-tomcat-app`

## Observed Evidence
- **Failure client summary:** `{"total_attempts": 3, "outcomes": {"app_error": 3}, "unique_tx_ids": 3, "expected_tx_ids": 3, "all_tx_ids_unique": true, "unique_trace_ids": 3, "tx_id_propagation_ok": 0, "tx_id_propagation_checked": 3, "trace_id_propagation_ok": 0, "trace_id_propagation_checked": 3, "unique_connections": 1, "reused_socket_requests": 2, "max_tx_on_single_conn": 3, "avg_latency_ms": 2003.705, "p50_latency_ms": 2002.479, "p95_latency_ms": 2007.624, "p99_latency_ms": 2007.624, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
- **Client HTTP statuses (from Envoy `UF`):** `[503, 503, 503]`
- **Prometheus alert (`ServiceTargetDown`):** `{"labels": {"alertname": "ServiceTargetDown", "instance": "tomcat-app:8080", "job": "tomcat-app", "severity": "critical"}, "annotations": {"description": "Prometheus lost reachability to tomcat-app:8080 (job=tomcat-app).", "summary": "Scrape target tomcat-app is DOWN"}, "state": "firing", "activeAt": "2026-12-14T17:30:32.590028524Z", "value": "0e+00"}`
- **Correlator stage counts & RCA:** `{"client_http_tx": 3, "client_missing_tx": 0, "router_flows_started": 1, "firewall_accepted": 1, "haproxy_sessions": 1, "envoy_l7_tx": 3, "tomcat_tx": 0, "otel_unique_traces": 3}` / `[{"classification": "CONFIRMED", "hop": "l7_to_tomcat_gap", "count": 3}]`
- **Post-recovery workload:** `{"total_attempts": 3, "outcomes": {"success": 3}, "unique_tx_ids": 3, "expected_tx_ids": 3, "all_tx_ids_unique": true, "unique_trace_ids": 3, "tx_id_propagation_ok": 3, "tx_id_propagation_checked": 3, "trace_id_propagation_ok": 3, "trace_id_propagation_checked": 3, "unique_connections": 1, "reused_socket_requests": 2, "max_tx_on_single_conn": 3, "avg_latency_ms": 8.097, "p50_latency_ms": 5.434, "p95_latency_ms": 14.092, "p99_latency_ms": 14.092, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
