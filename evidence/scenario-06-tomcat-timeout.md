# Scenario 6 — Tomcat Application Timeout

- **Classification:** `PASS`
- **Timestamp (UTC):** `2026-12-14T17:32:16.161055Z`
- **Detection Time (`TomcatHigh5xxErrorRate`):** `2.0s` (`alert_observed=True`)
- **Alert Cleared:** `True` (in `60.25s`)

## Commands
- Client read-timeout run: `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode slow --slow-delay-ms 2500 --timeout 0.8 --concurrency 2 --total-requests 4` (exit `0`)
- Tomcat `504` timeout run: `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode timeout --timeout-delay-ms 2000 --timeout 5.0 --concurrency 2 --total-requests 4` (exit `0`)

## Observed Evidence
- **Client ReadTimeout summary (`0.8s < 2.5s`):** `{"total_attempts": 4, "outcomes": {"timeout": 4}, "unique_tx_ids": 4, "expected_tx_ids": 4, "all_tx_ids_unique": true, "unique_trace_ids": 4, "tx_id_propagation_ok": 0, "tx_id_propagation_checked": 0, "trace_id_propagation_ok": 0, "trace_id_propagation_checked": 0, "unique_connections": 4, "reused_socket_requests": 0, "max_tx_on_single_conn": 1, "avg_latency_ms": 810.511, "p50_latency_ms": 818.352, "p95_latency_ms": 818.448, "p99_latency_ms": 818.448, "target": "http://127.0.0.1:28080/api/tx", "mode": "slow", "protocol": "http1.1"}`
- **Tomcat `HTTP 504` summary:** `{"total_attempts": 4, "outcomes": {"timeout": 4}, "unique_tx_ids": 4, "expected_tx_ids": 4, "all_tx_ids_unique": true, "unique_trace_ids": 4, "tx_id_propagation_ok": 4, "tx_id_propagation_checked": 4, "trace_id_propagation_ok": 4, "trace_id_propagation_checked": 4, "unique_connections": 2, "reused_socket_requests": 2, "max_tx_on_single_conn": 2, "avg_latency_ms": 2009.613, "p50_latency_ms": 2013.584, "p95_latency_ms": 2013.606, "p99_latency_ms": 2013.606, "target": "http://127.0.0.1:28080/api/tx", "mode": "timeout", "protocol": "http1.1"}`
- **Prometheus alert (`TomcatHigh5xxErrorRate`):** `{"labels": {"alertname": "TomcatHigh5xxErrorRate", "severity": "warning"}, "annotations": {"description": "Elevated application or timeout errors on tomcat-app.", "summary": "Tomcat HTTP 5xx rate above 5%"}, "state": "pending", "activeAt": "2026-12-14T17:31:12.590028524Z", "value": "2.222222222222222e-01"}`
- **Correlator RCA:** `[{"classification": "CONFIRMED", "hop": "tomcat_app", "count": 4}]`
- **Post-recovery normal workload:** `{"total_attempts": 12, "outcomes": {"success": 12}, "unique_tx_ids": 12, "expected_tx_ids": 12, "all_tx_ids_unique": true, "unique_trace_ids": 12, "tx_id_propagation_ok": 12, "tx_id_propagation_checked": 12, "trace_id_propagation_ok": 12, "trace_id_propagation_checked": 12, "unique_connections": 4, "reused_socket_requests": 8, "max_tx_on_single_conn": 5, "avg_latency_ms": 6.599, "p50_latency_ms": 5.33, "p95_latency_ms": 11.008, "p99_latency_ms": 11.547, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
