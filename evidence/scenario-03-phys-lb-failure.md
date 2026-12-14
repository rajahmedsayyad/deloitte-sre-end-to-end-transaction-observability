# Scenario 3 — Physical / L4 Load Balancer Failure (`obs-haproxy-l4` Stopped)

- **Classification:** `PASS` (Simulated HAProxy L4 container failure)
- **Timestamp (UTC):** `2026-12-14T17:36:41.266603Z`
- **Detection Time (`ServiceTargetDown` firing):** `18.06s`
- **Recovery Time (`up` + path healthy):** `1.53s` (`alert_cleared=True` in `8.07s`)

## Commands
- Fault: `docker stop obs-haproxy-l4`
- Workload: `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode normal --concurrency 1 --total-requests 3 --timeout 2.0` (exit `0`)
- Restore: `docker start obs-haproxy-l4`

## Observed Evidence
- **Failure client summary:** `{"total_attempts": 3, "outcomes": {"timeout": 3}, "unique_tx_ids": 3, "expected_tx_ids": 3, "all_tx_ids_unique": true, "unique_trace_ids": 3, "tx_id_propagation_ok": 0, "tx_id_propagation_checked": 0, "trace_id_propagation_ok": 0, "trace_id_propagation_checked": 0, "unique_connections": 3, "reused_socket_requests": 0, "max_tx_on_single_conn": 1, "avg_latency_ms": 2016.278, "p50_latency_ms": 2012.578, "p95_latency_ms": 2024.73, "p99_latency_ms": 2024.73, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
- **Prometheus `up{job="haproxy-l4"}`:** `[{"metric": {"__name__": "up", "instance": "haproxy-l4:8404", "job": "haproxy-l4"}, "value": [1797269791.295, "0"]}]`
- **Prometheus alert (`ServiceTargetDown`):** `{"labels": {"alertname": "ServiceTargetDown", "instance": "haproxy-l4:8404", "job": "haproxy-l4", "severity": "critical"}, "annotations": {"description": "Prometheus lost reachability to haproxy-l4:8404 (job=haproxy-l4).", "summary": "Scrape target haproxy-l4 is DOWN"}, "state": "firing", "activeAt": "2026-12-14T17:36:12.590028524Z", "value": "0e+00"}`
- **Correlator RCA (Firewall `UPSTREAM_UNREACHABLE`):** `[{"classification": "CONFIRMED", "hop": "firewall", "count": 3}]`
- **Post-recovery workload:** `{"total_attempts": 3, "outcomes": {"success": 3}, "unique_tx_ids": 3, "expected_tx_ids": 3, "all_tx_ids_unique": true, "unique_trace_ids": 3, "tx_id_propagation_ok": 3, "tx_id_propagation_checked": 3, "trace_id_propagation_ok": 3, "trace_id_propagation_checked": 3, "unique_connections": 1, "reused_socket_requests": 2, "max_tx_on_single_conn": 3, "avg_latency_ms": 6.352, "p50_latency_ms": 4.209, "p95_latency_ms": 11.549, "p99_latency_ms": 11.549, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
