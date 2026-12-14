# Scenario 9 — Healthy TCP Connection, Missing Transaction (`INFERRED` RCA)

- **Classification:** `PASS`
- **Timestamp (UTC):** `2026-12-14T17:34:45.950949Z`
- **Detection Time (`HealthyConnectionMissingTransactionInferred`):** `12.02s` (`alert_observed=True`)
- **Alert Cleared:** `True` (in `8.05s`)

## Commands
- Probe: `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode missing_tx --concurrency 1 --total-requests 3 --timeout 2.0` (exit `0`)

## Observed Evidence
- **Client probe summary:** `{"total_attempts": 3, "outcomes": {"missing_tx": 3}, "unique_tx_ids": 0, "expected_tx_ids": 0, "all_tx_ids_unique": true, "unique_trace_ids": 0, "tx_id_propagation_ok": 0, "tx_id_propagation_checked": 0, "trace_id_propagation_ok": 0, "trace_id_propagation_checked": 0, "unique_connections": 3, "reused_socket_requests": 0, "max_tx_on_single_conn": 1, "avg_latency_ms": 151.675, "p50_latency_ms": 151.047, "p95_latency_ms": 153.239, "p99_latency_ms": 153.239, "target": "http://127.0.0.1:28080/api/tx", "mode": "missing_tx", "protocol": "http1.1"}`
- **Correlator stage counts (L4 TCP > 0, Tomcat TX = 0):** `{"client_http_tx": 0, "client_missing_tx": 3, "router_flows_started": 3, "firewall_accepted": 3, "haproxy_sessions": 3, "envoy_l7_tx": 12, "tomcat_tx": 0, "otel_unique_traces": 17}`
- **Correlator RCA (`INFERRED`):** `[{"classification": "INFERRED", "hop": "pre_l7_healthy_tcp_missing_tx", "count": 3}, {"classification": "UNKNOWN", "hop": "l7_to_tomcat_gap", "count": 12}]`
- **Prometheus alert (`HealthyConnectionMissingTransactionInferred`):** `{"labels": {"alertname": "HealthyConnectionMissingTransactionInferred", "classification": "INFERRED", "hop": "pre_l7_healthy_tcp_missing_tx", "instance": "correlator:9105", "job": "correlator", "severity": "warning"}, "annotations": {"description": "L4 devices recorded healthy TCP establishment without matching L7 transaction dispatch.", "summary": "Healthy TCP connection with missing L7 transaction (INFERRED)"}, "state": "pending", "activeAt": "2026-12-14T17:34:32.590028524Z", "value": "3e+00"}`
- **Post-recovery workload:** `{"total_attempts": 3, "outcomes": {"success": 3}, "unique_tx_ids": 3, "expected_tx_ids": 3, "all_tx_ids_unique": true, "unique_trace_ids": 3, "tx_id_propagation_ok": 3, "tx_id_propagation_checked": 3, "trace_id_propagation_ok": 3, "trace_id_propagation_checked": 3, "unique_connections": 1, "reused_socket_requests": 2, "max_tx_on_single_conn": 3, "avg_latency_ms": 5.486, "p50_latency_ms": 3.468, "p95_latency_ms": 10.123, "p99_latency_ms": 10.123, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
