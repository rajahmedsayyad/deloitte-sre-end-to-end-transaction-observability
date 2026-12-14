# Scenario 2 — Firewall Rejection (Simulated L4 ACL Reject)

- **Classification:** `PASS` (Simulated firewall ACL reject)
- **Timestamp (UTC):** `2026-12-14T17:28:19.265354Z`
- **Detection Time:** `4.01s` (`alert_observed=True`)
- **Traffic Recovery Time:** `0.01s` (`alert_cleared=True` in `60.11s`)

## Commands & Fault Injection
- Inject: `curl http://127.0.0.1:29102/control?mode=reject`
- Workload: `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode normal --concurrency 1 --total-requests 3 --timeout 1.5` (exit `0`)
- Restore: `curl http://127.0.0.1:29102/control?mode=accept`

## Observed Evidence
- **Failure client summary:** `{"total_attempts": 3, "outcomes": {"connection_error": 3}, "unique_tx_ids": 3, "expected_tx_ids": 3, "all_tx_ids_unique": true, "unique_trace_ids": 3, "tx_id_propagation_ok": 0, "tx_id_propagation_checked": 0, "trace_id_propagation_ok": 0, "trace_id_propagation_checked": 0, "unique_connections": 3, "reused_socket_requests": 0, "max_tx_on_single_conn": 1, "avg_latency_ms": 3.839, "p50_latency_ms": 2.828, "p95_latency_ms": 6.162, "p99_latency_ms": 6.162, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
- **Prometheus `fw_rejects_total`:** `[{"metric": {"__name__": "fw_rejects_total", "instance": "synthetic-firewall:9102", "job": "synthetic-firewall", "simulated": "true"}, "value": [1797269239.008, "12"]}]`
- **Prometheus alert (`NetworkConnectionResetsOrDrops`):** `{"labels": {"alertname": "NetworkConnectionResetsOrDrops", "instance": "synthetic-firewall:9102", "job": "synthetic-firewall", "severity": "critical", "simulated": "true"}, "annotations": {"description": "Pre-L7 connection failures observed by Router, Firewall, or HAProxy L4.", "summary": "L3/L4 network drops, firewall denials, or LB connection errors detected"}, "state": "pending", "activeAt": "2026-12-14T17:27:17.590028524Z", "value": "3.272667769676915e+00"}`
- **Correlator RCA:** `[{"classification": "CONFIRMED", "hop": "firewall", "count": 3}, {"classification": "CONFIRMED", "hop": "router", "count": 3}]`
- **Post-recovery workload:** `{"total_attempts": 3, "outcomes": {"success": 3}, "unique_tx_ids": 3, "expected_tx_ids": 3, "all_tx_ids_unique": true, "unique_trace_ids": 3, "tx_id_propagation_ok": 3, "tx_id_propagation_checked": 3, "trace_id_propagation_ok": 3, "trace_id_propagation_checked": 3, "unique_connections": 1, "reused_socket_requests": 2, "max_tx_on_single_conn": 3, "avg_latency_ms": 5.281, "p50_latency_ms": 3.112, "p95_latency_ms": 10.172, "p99_latency_ms": 10.172, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
