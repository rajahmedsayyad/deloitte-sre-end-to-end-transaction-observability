# Scenario 7 — Transaction Count Mismatch (Envoy L7 > Tomcat)

- **Classification:** `PASS`
- **Timestamp (UTC):** `2026-12-14T17:39:52.728012Z`
- **Detection Time (`TransactionCountMismatch`):** `29.64s` (`alert_observed=True`)
- **Recovery Note:** Service recovered in `10.92s`; cumulative mismatch counter returned to `0` after incident log window rotation (`cleared=True` in `8.07s`).

## Commands
- Baseline batch: `4` normal requests (`200 OK`)
- Fault: `docker stop obs-tomcat-app` -> `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode normal --concurrency 1 --total-requests 2 --timeout 3.0` (exit `0`) -> `docker start obs-tomcat-app`

## Observed Evidence
- **Correlator stage counts & mismatch:** `{"client_http_tx": 6, "client_missing_tx": 0, "router_flows_started": 9, "firewall_accepted": 9, "haproxy_sessions": 9, "envoy_l7_tx": 6, "tomcat_tx": 4, "otel_unique_traces": 22}` / `{"envoy_minus_tomcat": 2, "client_minus_envoy": 0}`
- **Prometheus `correlator_tx_mismatch`:** `[{"metric": {"__name__": "correlator_tx_mismatch", "instance": "correlator:9105", "job": "correlator", "pair": "envoy_minus_tomcat"}, "value": [1797269982.802, "2"]}]`
- **Prometheus alert (`TransactionCountMismatch`):** `{"labels": {"alertname": "TransactionCountMismatch", "instance": "correlator:9105", "job": "correlator", "pair": "envoy_minus_tomcat", "severity": "warning"}, "annotations": {"description": "Correlator detected non-zero difference between Envoy L7 and Tomcat transaction logs.", "summary": "Transaction count mismatch between Envoy L7 and Tomcat"}, "state": "firing", "activeAt": "2026-12-14T17:39:22.590028524Z", "value": "2e+00"}`
- **Post-recovery workload:** `{"total_attempts": 4, "outcomes": {"success": 4}, "unique_tx_ids": 4, "expected_tx_ids": 4, "all_tx_ids_unique": true, "unique_trace_ids": 4, "tx_id_propagation_ok": 4, "tx_id_propagation_checked": 4, "trace_id_propagation_ok": 4, "trace_id_propagation_checked": 4, "unique_connections": 1, "reused_socket_requests": 3, "max_tx_on_single_conn": 4, "avg_latency_ms": 6.005, "p50_latency_ms": 4.497, "p95_latency_ms": 11.674, "p99_latency_ms": 11.674, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
