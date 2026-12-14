# Phase 7A — Tomcat Rolling Rebalance & Traffic Verification

- **Timestamp (UTC):** `2026-12-14T19:02:28.004564+00:00`
- **Rollout Commands:** `kubectl apply -f 03-tomcat-app.yaml` (`matchLabelKeys: [pod-template-hash]`) -> `Waiting for deployment "tomcat-app" rollout to finish: 1 out of 2 new replicas have been updated...
Waiting for deployment "tomcat-app" rollout to finish: 1 out of 2 new replicas have been updated...
Waiting for deployment "tomcat-app" rollout to finish: 1 out of 2 new replicas have been updated...
Waiting for deployment "tomcat-app" rollout to finish: 1 old replicas are pending termination...
Waiting for deployment "tomcat-app" rollout to finish: 1 old replicas are pending termination...
deployment "tomcat-app" successfully rolled out`
- **Replica Node Distribution:** `{"tomcat-app-5cd84c6686-6bjmf": "k3s-agent", "tomcat-app-5cd84c6686-rc57t": "k3s-server"}`
- **Per-Pod Request Counters:** `{"tomcat-app-5cd84c6686-6bjmf@k3s-agent": 15, "tomcat-app-5cd84c6686-rc57t@k3s-server": 18}`
- **20-Tx Generator Summary:** `{"total_attempts": 20, "outcomes": {"success": 20}, "unique_tx_ids": 20, "expected_tx_ids": 20, "all_tx_ids_unique": true, "unique_trace_ids": 20, "tx_id_propagation_ok": 20, "tx_id_propagation_checked": 20, "trace_id_propagation_ok": 20, "trace_id_propagation_checked": 20, "unique_connections": 4, "reused_socket_requests": 16, "max_tx_on_single_conn": 5, "avg_latency_ms": 21.924, "p50_latency_ms": 17.727, "p95_latency_ms": 37.913, "p99_latency_ms": 41.967, "target": "http://127.0.0.1:38080/api/tx", "mode": "normal", "protocol": "http1.1"}`
- **Correlator Reconciliation (`0` mismatch):** `{"client_http_tx": 20, "client_missing_tx": 0, "router_flows_started": 4, "firewall_accepted": 4, "haproxy_sessions": 4, "envoy_l7_tx": 20, "tomcat_tx": 20, "otel_unique_traces": 22}` / `{"envoy_minus_tomcat": 0, "client_minus_envoy": 0}`

## Tomcat Pods & Endpoints After Rollout
```text
NAME                          READY   STATUS    RESTARTS   AGE   IP           NODE         NOMINATED NODE   READINESS GATES
tomcat-app-5cd84c6686-6bjmf   2/2     Running   0          54s   10.42.1.14   k3s-agent    <none>           <none>
tomcat-app-5cd84c6686-rc57t   2/2     Running   0          75s   10.42.0.18   k3s-server   <none>           <none>
---
NAME         ENDPOINTS                         AGE
tomcat-app   10.42.0.18:8080,10.42.1.14:8080   49m
```
