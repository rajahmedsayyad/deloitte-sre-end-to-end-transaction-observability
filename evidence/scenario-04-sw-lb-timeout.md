# Scenario 4 — Software / L7 Load Balancer Timeout (Envoy `UT` 504)

- **Classification:** `PASS` (Real Envoy L7 `10s` route timeout against `11s` backend stall)
- **Timestamp (UTC):** `2026-12-14T17:30:30.846359Z`
- **Design Note:** Client waited `15.0s`, so `HTTP 504` came directly from `obs-envoy-l7` (`response_flags: "UT"` = UpstreamRequestTimeout) rather than client socket timeout.

## Commands
- Fault/Workload: `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode timeout --timeout-delay-ms 11000 --timeout 15.0 --concurrency 2 --total-requests 2` (exit `0`)

## Observed Evidence
- **Failure client summary:** `{"total_attempts": 2, "outcomes": {"timeout": 2}, "unique_tx_ids": 2, "expected_tx_ids": 2, "all_tx_ids_unique": true, "unique_trace_ids": 2, "tx_id_propagation_ok": 0, "tx_id_propagation_checked": 2, "trace_id_propagation_ok": 0, "trace_id_propagation_checked": 2, "unique_connections": 2, "reused_socket_requests": 0, "max_tx_on_single_conn": 1, "avg_latency_ms": 10012.377, "p50_latency_ms": 10012.115, "p95_latency_ms": 10012.638, "p99_latency_ms": 10012.638, "target": "http://127.0.0.1:28080/api/tx", "mode": "timeout", "protocol": "http1.1"}`
- **Client HTTP statuses:** `[504, 504]`
- **Prometheus `envoy_http_downstream_rq_xx{5xx}`:** `[{"metric": {}, "value": [1797269409.673, "6"]}]`
- **Correlator Envoy `UT` findings:** `[{"classification": "CONFIRMED", "hop": "envoy_l7", "summary": "L7 failure HTTP 504 observed at envoy_l7", "evidence": {"tx_id": "tx-1797269397131-000001-d1cacf6c", "trace_id": "5ccc03521b01f006776f5bc1952b692d", "response_flags": "UT"}}, {"classification": "CONFIRMED", "hop": "envoy_l7", "summary": "L7 failure HTTP 504 observed at envoy_l7", "evidence": {"tx_id": "tx-1797269397131-000002-f152bf6e", "trace_id": "62021d28ecf51460b9c61374dacf2ad4", "response_flags": "UT"}}]`
- **Post-fault normal workload:** `{"total_attempts": 3, "outcomes": {"success": 3}, "unique_tx_ids": 3, "expected_tx_ids": 3, "all_tx_ids_unique": true, "unique_trace_ids": 3, "tx_id_propagation_ok": 3, "tx_id_propagation_checked": 3, "trace_id_propagation_ok": 3, "trace_id_propagation_checked": 3, "unique_connections": 1, "reused_socket_requests": 2, "max_tx_on_single_conn": 3, "avg_latency_ms": 5.814, "p50_latency_ms": 3.437, "p95_latency_ms": 10.689, "p99_latency_ms": 10.689, "target": "http://127.0.0.1:28080/api/tx", "mode": "normal", "protocol": "http1.1"}`
