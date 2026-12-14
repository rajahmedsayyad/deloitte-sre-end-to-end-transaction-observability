# Stage 1 — Pre-Failure Baseline Snapshot

- **Timestamp (UTC):** `2026-12-14T18:25:46.114611Z`
- **Prometheus Targets (`15` total):** `{"correlator": ["up"], "envoy-l7": ["up"], "haproxy-l4": ["up"], "kube-state-metrics": ["up"], "kubernetes-cadvisor": ["up", "up"], "node-exporter": ["up", "up"], "otel-collector": ["up"], "otel-spanmetrics": ["up"], "prometheus": ["up"], "synthetic-firewall": ["up"], "synthetic-router": ["up"], "tomcat-app": ["up", "up"]}`
- **Active Alerts:** `[]`
- **Continuous Baseline Traffic (~16s):** `{"total": 8, "outcomes": {"success": 8}, "avg_ms": 33.369, "p95_ms": 72.62, "p99_ms": 72.62, "samples": [{"ts": "2026-12-14T18:25:30.224139Z", "tx_id": "tx-1797272730224-000001-10a56184", "trace_id": "e920c57ea4675efa5a555bb8c6d406c8", "status": 200, "outcome": "success", "latency_ms": 72.62}, {"ts": "2026-12-14T18:25:32.420355Z", "tx_id": "tx-1797272732420-000001-c8cef87b", "trace_id": "65d1d4c824ef80fc1fd30af960fb303f", "status": 200, "outcome": "success", "latency_ms": 28.496}, {"ts": "2026-12-14T18:25:34.567246Z", "tx_id": "tx-1797272734567-000001-c4246f5d", "trace_id": "ea1351ef956fdbdc5373387cb33f51a7", "status": 200, "outcome": "success", "latency_ms": 27.176}, {"ts": "2026-12-14T18:25:36.711481Z", "tx_id": "tx-1797272736711-000001-f8695aab", "trace_id": "42a5b30901bb14d1feeb4dac09bed1e5", "status": 200, "outcome": "success", "latency_ms": 30.93}, {"ts": "2026-12-14T18:25:38.867736Z", "tx_id": "tx-1797272738867-000001-8a13e811", "trace_id": "05df7f1a70bbf0a690a3e82e934224c0", "status": 200, "outcome": "success", "latency_ms": 26.587}]}`

## Nodes
```text
NAME         STATUS   ROLES           AGE   VERSION        INTERNAL-IP     EXTERNAL-IP   OS-IMAGE             KERNEL-VERSION           CONTAINER-RUNTIME
k3s-agent    Ready    <none>          19m   v1.37.3+k3s1   172.31.1.25     <none>        Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
k3s-server   Ready    control-plane   27m   v1.37.3+k3s1   172.31.39.230   <none>        Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
```

## Pods (`deloitte-tx-obs`)
```text
NAME                                  READY   STATUS    RESTARTS   AGE   IP           NODE         NOMINATED NODE   READINESS GATES
correlator-7c86cf6cdf-rgp5d           1/1     Running   0          12m   10.42.1.2    k3s-agent    <none>           <none>
envoy-l7-64cd4c595b-5gqk8             2/2     Running   0          12m   10.42.1.5    k3s-agent    <none>           <none>
grafana-759f8df658-54s2w              1/1     Running   0          12m   10.42.1.10   k3s-agent    <none>           <none>
haproxy-l4-869c5977c8-btmpd           1/1     Running   0          12m   10.42.0.7    k3s-server   <none>           <none>
kube-state-metrics-7d858fd65c-4dzhx   1/1     Running   0          12m   10.42.1.8    k3s-agent    <none>           <none>
node-exporter-qcct5                   1/1     Running   0          12m   10.42.0.10   k3s-server   <none>           <none>
node-exporter-vhzcp                   1/1     Running   0          12m   10.42.1.9    k3s-agent    <none>           <none>
otel-collector-69657b5cf4-tptdl       2/2     Running   0          12m   10.42.1.3    k3s-agent    <none>           <none>
prometheus-54cf95b55d-7g8nk           1/1     Running   0          12m   10.42.0.11   k3s-server   <none>           <none>
synthetic-firewall-7ff78ccf4b-tqw9k   2/2     Running   0          12m   10.42.1.6    k3s-agent    <none>           <none>
synthetic-router-699867f44b-bxksz     2/2     Running   0          12m   10.42.0.8    k3s-server   <none>           <none>
tomcat-app-9b6978497-8rrg2            2/2     Running   0          12m   10.42.0.6    k3s-server   <none>           <none>
tomcat-app-9b6978497-t8v8x            2/2     Running   0          12m   10.42.1.4    k3s-agent    <none>           <none>
```

## Deployment & Tomcat Endpoints
```text
NAME         READY   UP-TO-DATE   AVAILABLE   AGE   CONTAINERS                      IMAGES                                                              SELECTOR
tomcat-app   2/2     2            2           12m   tomcat-app,tomcat-log-shipper   docker.io/library/deloitte-obs-tomcat:phase2,python:3.12.5-alpine   app=tomcat-app
---
NAME         ENDPOINTS                       AGE
tomcat-app   10.42.0.6:8080,10.42.1.4:8080   12m
```
