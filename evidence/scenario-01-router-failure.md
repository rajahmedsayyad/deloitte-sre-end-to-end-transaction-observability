# Scenario 1 — Router Failure (Simulated L3/L4 Hop Disabled)

- **Classification:** `PASS` (Simulated router blackhole; production uses BGP/interface telemetry + NetFlow drops)
- **Timestamp (UTC):** `2026-12-14T17:27:13.844963Z`
- **Detection Time (Prometheus alert):** `6.01s` (`alert_observed=True`)
- **Traffic Recovery Time:** `0.03s` (Alert cleared in `54.2s`, `cleared=True`)

## Commands & Fault Injection
- Inject: `curl http://127.0.0.1:29101/control?mode=blackhole`
- Workload: `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode normal --concurrency 1 --total-requests 3 --timeout 1.5` (exit `0`)
- Restore: `curl http://127.0.0.1:29101/control?mode=normal`

## Observed Evidence
- **Baseline stage counts:** `{"client_http_tx": 0, "client_missing_tx": 0, "router_flows_started": 0, "firewall_accepted": 0, "haproxy_sessions": 0, "envoy_l7_tx": 0, "tomcat_tx": 0, "otel_unique_traces": 0}`
- **Failure client summary:** `{"total_attempts": 3, "outcomes": {"connection_error": 3}, "unique_tx_ids": 3, "expected_tx_ids": 3, "all_tx_ids_unique": true, "unique_trace_ids": 3, "tx_id_propagation_ok": 0, "tx_id_propagation_checked": 0, "trace_id_propagation_ok": 0, "trace_id_propagation_checked": 0, "unique_connections": 3, "reused_socket_requests": 0, "max_tx_on_single_conn": 1, "avg_latency_ms": 253.793, "p50_latency_ms": 252.992, "p95_latency_ms": 255.963, "p99_latency_ms": 255.963, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
- **Prometheus `router_drops_total`:** `[{"metric": {"__name__": "router_drops_total", "instance": "synthetic-router:9101", "job": "synthetic-router", "simulated": "true"}, "value": [1797269179.389, "12"]}]`
- **Prometheus alert (`NetworkConnectionResetsOrDrops`):** `{"labels": {"alertname": "NetworkConnectionResetsOrDrops", "instance": "synthetic-router:9101", "job": "synthetic-router", "severity": "critical", "simulated": "true"}, "annotations": {"description": "Pre-L7 connection failures observed by Router, Firewall, or HAProxy L4.", "summary": "L3/L4 network drops, firewall denials, or LB connection errors detected"}, "state": "pending", "activeAt": "2026-12-14T17:26:17.590028524Z", "value": "3.272667769676915e+00"}`
- **Correlator RCA (`CONFIRMED` router):** `[{"classification": "CONFIRMED", "hop": "router", "count": 3}]`
- **Post-recovery workload:** `{"total_attempts": 3, "outcomes": {"success": 3}, "unique_tx_ids": 3, "expected_tx_ids": 3, "all_tx_ids_unique": true, "unique_trace_ids": 3, "tx_id_propagation_ok": 3, "tx_id_propagation_checked": 3, "trace_id_propagation_ok": 3, "trace_id_propagation_checked": 3, "unique_connections": 1, "reused_socket_requests": 2, "max_tx_on_single_conn": 3, "avg_latency_ms": 30.062, "p50_latency_ms": 9.776, "p95_latency_ms": 76.02, "p99_latency_ms": 76.02, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
