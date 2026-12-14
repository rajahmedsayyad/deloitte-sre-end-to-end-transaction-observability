# Phase 7E — Clean Multi-Replica Correlator Reconciliation Test

- **Timestamp (UTC):** `2026-12-14T19:11:37.915386+00:00`
- **Race Fix Applied:** [run_phase6_node_failure.py](../../scripts/run_phase6_node_failure.py) now stops & joins `ContinuousTrafficProbe` before calling `POST /reset-window`.
- **Generator Summary (`20` normal tx, `concurrency=2`, `5` req/conn):** `{"total_attempts": 20, "outcomes": {"success": 20}, "unique_tx_ids": 20, "expected_tx_ids": 20, "all_tx_ids_unique": true, "unique_trace_ids": 20, "tx_id_propagation_ok": 20, "tx_id_propagation_checked": 20, "trace_id_propagation_ok": 20, "trace_id_propagation_checked": 20, "unique_connections": 4, "reused_socket_requests": 16, "max_tx_on_single_conn": 5, "avg_latency_ms": 23.424, "p50_latency_ms": 17.715, "p95_latency_ms": 55.69, "p99_latency_ms": 56.344, "target": "http://127.0.0.1:38080/api/tx", "mode": "normal", "protocol": "http1.1"}`
- **Correlator Stage Counts:** `{"client_http_tx": 20, "client_missing_tx": 0, "router_flows_started": 4, "firewall_accepted": 4, "haproxy_sessions": 4, "envoy_l7_tx": 20, "tomcat_tx": 20, "otel_unique_traces": 23}`
- **Correlator Mismatches:** `{"envoy_minus_tomcat": 0, "client_minus_envoy": 0}`
- **Keep-Alive Summary:** `{"envoy_unique_downstream_sockets": 4, "envoy_shared_keepalive_sockets": 4, "envoy_max_tx_per_socket": 5, "tomcat_unique_upstream_sockets": 4, "tomcat_max_tx_per_socket": 8}`
