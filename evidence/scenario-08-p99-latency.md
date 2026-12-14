# Scenario 8 — Increased P99 Latency

- **Classification:** `PASS`
- **Timestamp (UTC):** `2026-12-14T17:34:23.042904Z`
- **Detection Time (`HighTransactionLatencyP99`):** `6.02s` (`alert_observed=True`)
- **Alert Cleared After 1m Rate Window:** `True` (in `0.0s`)

## Commands
- Delay injection: `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode slow --slow-delay-ms 1500 --concurrency 4 --total-requests 8 --timeout 4.0` (exit `0`)

## Observed Evidence
- **Baseline client latency summary:** `{"total_attempts": 12, "outcomes": {"success": 12}, "unique_tx_ids": 12, "expected_tx_ids": 12, "all_tx_ids_unique": true, "unique_trace_ids": 12, "tx_id_propagation_ok": 12, "tx_id_propagation_checked": 12, "trace_id_propagation_ok": 12, "trace_id_propagation_checked": 12, "unique_connections": 4, "reused_socket_requests": 8, "max_tx_on_single_conn": 5, "avg_latency_ms": 6.017, "p50_latency_ms": 4.76, "p95_latency_ms": 11.172, "p99_latency_ms": 11.731, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
- **Baseline Prometheus P99 (ms):** `[{"metric": {}, "value": [1797269591.542, "9.750000000000002"]}]`
- **Spiked slow batch client summary:** `{"total_attempts": 8, "outcomes": {"slow_success": 8}, "unique_tx_ids": 8, "expected_tx_ids": 8, "all_tx_ids_unique": true, "unique_trace_ids": 8, "tx_id_propagation_ok": 8, "tx_id_propagation_checked": 8, "trace_id_propagation_ok": 8, "trace_id_propagation_checked": 8, "unique_connections": 4, "reused_socket_requests": 4, "max_tx_on_single_conn": 2, "avg_latency_ms": 1511.622, "p50_latency_ms": 1516.186, "p95_latency_ms": 1516.976, "p99_latency_ms": 1516.976, "target": "http://127.0.0.1:28080/api/tx", "mode": "slow", "protocol": "http1.1"}`
- **Spiked Prometheus P99 (ms):** `[{"metric": {}, "value": [1797269600.865, "2421.2500000000005"]}]`
- **Prometheus alert (`HighTransactionLatencyP99`):** `{"labels": {"alertname": "HighTransactionLatencyP99", "severity": "warning"}, "annotations": {"description": "99th percentile transaction duration breached 1s SLA.", "summary": "Tomcat P99 latency exceeds 1000ms"}, "state": "pending", "activeAt": "2026-12-14T17:33:17.590028524Z", "value": "2.421249999999999e+03"}`
- **Recovered Prometheus P99 (ms):** `[{"metric": {}, "value": [1797269663.041, "4.95"]}]`
