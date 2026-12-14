# Stage 3 — Worker Recovery (`sudo systemctl start k3s-agent`)

- **Recovery Start (UTC):** `2026-12-14T18:32:17.101758Z`
- **Worker `k3s-agent` Ready (`rec+`):** `4.1s`
- **All 15 Prometheus Targets Recovered (`rec+`):** `40.08s`
- **Prometheus Alerts Cleared:** `True` (remaining: `[]`)
- **Final 20-Tx Keep-Alive Validation:** `{"total_attempts": 20, "outcomes": {"success": 20}, "unique_tx_ids": 20, "expected_tx_ids": 20, "all_tx_ids_unique": true, "unique_trace_ids": 20, "tx_id_propagation_ok": 20, "tx_id_propagation_checked": 20, "trace_id_propagation_ok": 20, "trace_id_propagation_checked": 20, "unique_connections": 4, "reused_socket_requests": 16, "max_tx_on_single_conn": 5, "avg_latency_ms": 21.497, "p50_latency_ms": 21.627, "p95_latency_ms": 32.624, "p99_latency_ms": 32.808, "target": "http://127.0.0.1:38080/api/tx", "mode": "normal", "protocol": "http1.1"}`
- **Final Correlator Stage Counts / Mismatches:** `{"client_http_tx": 20, "client_missing_tx": 0, "router_flows_started": 6, "firewall_accepted": 6, "haproxy_sessions": 6, "envoy_l7_tx": 21, "tomcat_tx": 22, "otel_unique_traces": 22}` / `{"envoy_minus_tomcat": -1, "client_minus_envoy": -1}`
- **Grafana Datasource Proxy (`Ready Nodes`):** `{"status":"success","data":{"resultType":"vector","result":[{"metric":{},"value":[1797273202.749,"2"]}]}}`
- **Continuous Recovery Traffic Summary:** `{"total": 30, "outcomes": {"success": 30}, "avg_ms": 29.411, "p95_ms": 40.3, "p99_ms": 95.346, "samples": [{"ts": "2026-12-14T18:32:18.818663Z", "tx_id": "tx-1797273138818-000001-27c8b1ee", "trace_id": "4df6f9442dc5872ecf0074464d96ea19", "status": 200, "outcome": "success", "latency_ms": 40.3}, {"ts": "2026-12-14T18:32:20.973559Z", "tx_id": "tx-1797273140973-000001-eba542b6", "trace_id": "027ee83145242f500943bf2c029f47af", "status": 200, "outcome": "success", "latency_ms": 23.031}, {"ts": "2026-12-14T18:32:23.127727Z", "tx_id": "tx-1797273143127-000001-b4bdde1f", "trace_id": "cfa55546c7358305e5b361d683ce0dff", "status": 200, "outcome": "success", "latency_ms": 26.561}, {"ts": "2026-12-14T18:32:25.274265Z", "tx_id": "tx-1797273145274-000001-5a2f0086", "trace_id": "9cbdb2c98709dd687e2a463886a591c1", "status": 200, "outcome": "success", "latency_ms": 29.872}, {"ts": "2026-12-14T18:32:27.427397Z", "tx_id": "tx-1797273147427-000001-e7fcdbdb", "trace_id": "aedf2cc2b231ed8fb45d61a9d68ae492", "status": 200, "outcome": "success", "latency_ms": 31.014}]}`

## Recovered Nodes
```text
NAME         STATUS   ROLES           AGE   VERSION        INTERNAL-IP     EXTERNAL-IP   OS-IMAGE             KERNEL-VERSION           CONTAINER-RUNTIME
k3s-agent    Ready    <none>          27m   v1.37.3+k3s1   172.31.1.25     <none>        Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
k3s-server   Ready    control-plane   35m   v1.37.3+k3s1   172.31.39.230   <none>        Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
```

## Recovered Pods (`deloitte-tx-obs`)
```text
NAME                                  READY   STATUS    RESTARTS   AGE    IP           NODE         NOMINATED NODE   READINESS GATES
correlator-7c86cf6cdf-246vk           1/1     Running   0          113s   10.42.0.14   k3s-server   <none>           <none>
envoy-l7-64cd4c595b-zzglv             2/2     Running   0          113s   10.42.0.16   k3s-server   <none>           <none>
grafana-759f8df658-8m4mg              1/1     Running   0          112s   10.42.1.11   k3s-agent    <none>           <none>
haproxy-l4-869c5977c8-btmpd           1/1     Running   0          20m    10.42.0.7    k3s-server   <none>           <none>
kube-state-metrics-7d858fd65c-dq75n   1/1     Running   0          113s   10.42.0.15   k3s-server   <none>           <none>
node-exporter-qcct5                   1/1     Running   0          20m    10.42.0.10   k3s-server   <none>           <none>
node-exporter-vhzcp                   1/1     Running   0          20m    10.42.1.9    k3s-agent    <none>           <none>
otel-collector-69657b5cf4-4lxjl       2/2     Running   0          113s   10.42.0.13   k3s-server   <none>           <none>
prometheus-54cf95b55d-7g8nk           1/1     Running   0          20m    10.42.0.11   k3s-server   <none>           <none>
synthetic-firewall-7ff78ccf4b-cth9x   2/2     Running   0          113s   10.42.0.12   k3s-server   <none>           <none>
synthetic-router-699867f44b-bxksz     2/2     Running   0          20m    10.42.0.8    k3s-server   <none>           <none>
tomcat-app-9b6978497-8rrg2            2/2     Running   0          20m    10.42.0.6    k3s-server   <none>           <none>
tomcat-app-9b6978497-f82wn            2/2     Running   0          112s   10.42.0.17   k3s-server   <none>           <none>
```

## Services, Endpoints & Deployments
```text
NAME                         TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)                               AGE   SELECTOR
service/correlator           ClusterIP   10.43.200.20    <none>        9105/TCP,5514/UDP                     20m   app=correlator
service/envoy-l7             ClusterIP   10.43.11.70     <none>        8080/TCP,9901/TCP                     20m   app=envoy-l7
service/grafana              ClusterIP   10.43.158.176   <none>        3000/TCP                              20m   app=grafana
service/haproxy-l4           ClusterIP   10.43.165.154   <none>        18080/TCP,8404/TCP                    20m   app=haproxy-l4
service/kube-state-metrics   ClusterIP   10.43.174.81    <none>        8080/TCP                              20m   app=kube-state-metrics
service/otel-collector       ClusterIP   10.43.209.86    <none>        4317/TCP,4318/TCP,8888/TCP,8889/TCP   20m   app=otel-collector
service/prometheus           ClusterIP   10.43.204.38    <none>        9090/TCP                              20m   app=prometheus
service/synthetic-firewall   ClusterIP   10.43.22.199    <none>        18080/TCP,9102/TCP                    20m   app=synthetic-firewall
service/synthetic-router     ClusterIP   10.43.4.61      <none>        18080/TCP,9101/TCP                    20m   app=synthetic-router
service/tomcat-app           ClusterIP   None            <none>        8080/TCP                              20m   app=tomcat-app

NAME                           ENDPOINTS                                                     AGE
endpoints/correlator           10.42.0.14:5514,10.42.0.14:9105                               20m
endpoints/envoy-l7             10.42.0.16:9901,10.42.0.16:8080                               20m
endpoints/grafana              10.42.1.11:3000                                               20m
endpoints/haproxy-l4           10.42.0.7:8404,10.42.0.7:18080                                20m
endpoints/kube-state-metrics   10.42.0.15:8080                                               20m
endpoints/otel-collector       10.42.0.13:8889,10.42.0.13:4318,10.42.0.13:8888 + 1 more...   20m
endpoints/prometheus           10.42.0.11:9090                                               20m
endpoints/synthetic-firewall   10.42.0.12:18080,10.42.0.12:9102                              20m
endpoints/synthetic-router     10.42.0.8:9101,10.42.0.8:18080                                20m
endpoints/tomcat-app           10.42.0.17:8080,10.42.0.6:8080                                20m

NAME                                 READY   UP-TO-DATE   AVAILABLE   AGE   CONTAINERS                        IMAGES                                                              SELECTOR
deployment.apps/correlator           1/1     1            1           20m   correlator                        python:3.12.5-alpine                                                app=correlator
deployment.apps/envoy-l7             1/1     1            1           20m   envoy,envoy-log-shipper           envoyproxy/envoy:v1.31.2,python:3.12.5-alpine                       app=envoy-l7
deployment.apps/grafana              1/1     1            1           20m   grafana                           grafana/grafana:11.1.0                                              app=grafana
deployment.apps/haproxy-l4           1/1     1            1           20m   haproxy                           haproxy:2.9.9-alpine                                                app=haproxy-l4
deployment.apps/kube-state-metrics   1/1     1            1           20m   kube-state-metrics                registry.k8s.io/kube-state-metrics/kube-state-metrics:v2.13.0       app=kube-state-metrics
deployment.apps/otel-collector       1/1     1            1           20m   otel-collector,otel-log-shipper   otel/opentelemetry-collector-contrib:0.111.0,python:3.12.5-alpine   app=otel-collector
deployment.apps/prometheus           1/1     1            1           20m   prometheus                        prom/prometheus:v2.53.0                                             app=prometheus
deployment.apps/synthetic-firewall   1/1     1            1           20m   firewall,fw-log-shipper           python:3.12.5-alpine,python:3.12.5-alpine                           app=synthetic-firewall
deployment.apps/synthetic-router     1/1     1            1           20m   router,router-log-shipper         python:3.12.5-alpine,python:3.12.5-alpine                           app=synthetic-router
deployment.apps/tomcat-app           2/2     2            2           20m   tomcat-app,tomcat-log-shipper     docker.io/library/deloitte-obs-tomcat:phase2,python:3.12.5-alpine   app=tomcat-app
```
