# Stage 2 — Worker Agent Outage (`sudo systemctl stop k3s-agent`)

- **Outage Start (UTC):** `2026-12-14T18:25:46.125938Z`
- **Node `NotReady` Detected (`t+`):** `47.33s`
- **Replacement Tomcat Scheduled on `k3s-server` (`t+`):** `345.95s`
- **Replacement Tomcat Ready on `k3s-server` (`t+`):** `370.75s`
- **Full Data-Plane Restored While Worker Stopped (`t+`):** `376.59s`
- **Outage Continuous Traffic Summary:** `{"total": 106, "outcomes": {"success": 30, "timeout": 66, "connection_error": 10}, "avg_ms": 1571.606, "p95_ms": 2516.964, "p99_ms": 2519.792, "samples": [{"ts": "2026-12-14T18:25:47.452346Z", "tx_id": "tx-1797272747452-000001-4d636629", "trace_id": "0b5abc761791a7e0313f4f2d4220dea1", "status": 200, "outcome": "success", "latency_ms": 28.057}, {"ts": "2026-12-14T18:25:49.607145Z", "tx_id": "tx-1797272749607-000001-daea2b96", "trace_id": "09c1b9564a4ddb47f2434a9fccd2b36a", "status": 200, "outcome": "success", "latency_ms": 26.378}, {"ts": "2026-12-14T18:25:51.760365Z", "tx_id": "tx-1797272751760-000001-4398824e", "trace_id": "3d914a131ef075e5af5f8794e04f80eb", "status": 200, "outcome": "success", "latency_ms": 25.614}, {"ts": "2026-12-14T18:25:53.911560Z", "tx_id": "tx-1797272753911-000001-10ba1302", "trace_id": "a76d6c1488012d00acd3e10920fbe371", "status": 200, "outcome": "success", "latency_ms": 27.979}, {"ts": "2026-12-14T18:25:56.060590Z", "tx_id": "tx-1797272756060-000001-e4a5170d", "trace_id": "1d5632650fc8301bd40e37b06097fdef", "status": 200, "outcome": "success", "latency_ms": 35.131}]}`
- **Timeline Samples:** `[{"t_sec": 0.7, "agent_ready": "True", "tomcat_on_server_active": 1, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 0}, {"t_sec": 35.48, "agent_ready": "True", "tomcat_on_server_active": 1, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 0}, {"t_sec": 70.99, "agent_ready": "Unknown", "tomcat_on_server_active": 1, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 0}, {"t_sec": 105.84, "agent_ready": "Unknown", "tomcat_on_server_active": 1, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 0}, {"t_sec": 140.93, "agent_ready": "Unknown", "tomcat_on_server_active": 1, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 0}, {"t_sec": 176.73, "agent_ready": "Unknown", "tomcat_on_server_active": 1, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 0}, {"t_sec": 211.64, "agent_ready": "Unknown", "tomcat_on_server_active": 1, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 0}, {"t_sec": 246.75, "agent_ready": "Unknown", "tomcat_on_server_active": 1, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 0}, {"t_sec": 281.71, "agent_ready": "Unknown", "tomcat_on_server_active": 1, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 0}, {"t_sec": 316.85, "agent_ready": "Unknown", "tomcat_on_server_active": 1, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 0}, {"t_sec": 352.31, "agent_ready": "Unknown", "tomcat_on_server_active": 2, "tomcat_on_server_ready": 1, "envoy_ready_on_server": 0, "fw_ready_on_server": 1}]`
- **Prometheus Targets During Outage:** `{"correlator": ["up"], "envoy-l7": ["up"], "haproxy-l4": ["up"], "kube-state-metrics": ["up"], "kubernetes-cadvisor": ["down", "up"], "node-exporter": ["up", "up"], "otel-collector": ["up"], "otel-spanmetrics": ["up"], "prometheus": ["up"], "synthetic-firewall": ["up"], "synthetic-router": ["up"], "tomcat-app": ["up", "up", "up"]}`
- **Prometheus Alerts During Outage:** `[{"labels": {"alertname": "ServiceTargetDown", "beta_kubernetes_io_arch": "amd64", "beta_kubernetes_io_instance_type": "k3s", "beta_kubernetes_io_os": "linux", "instance": "k3s-agent", "job": "kubernetes-cadvisor", "kubernetes_io_arch": "amd64", "kubernetes_io_hostname": "k3s-agent", "kubernetes_io_os": "linux", "node_kubernetes_io_instance_type": "k3s", "severity": "critical"}, "annotations": {"description": "Prometheus lost reachability to k3s-agent (job=kubernetes-cadvisor).", "summary": "Scrape target kubernetes-cadvisor is DOWN"}, "state": "firing", "activeAt": "2026-12-14T18:25:53.620984335Z", "value": "0e+00"}, {"labels": {"alertname": "NetworkConnectionResetsOrDrops", "instance": "synthetic-router.deloitte-tx-obs.svc.cluster.local:9101", "job": "synthetic-router", "severity": "critical", "simulated": "true"}, "annotations": {"description": "Pre-L7 connection failures observed by Router, Firewall, or HAProxy L4.", "summary": "L3/L4 network drops, firewall denials, or LB connection errors detected"}, "state": "firing", "activeAt": "2026-12-14T18:26:43.620984335Z", "value": "8.727272727272727e+00"}, {"labels": {"alertname": "NetworkConnectionResetsOrDrops", "instance": "haproxy-l4.deloitte-tx-obs.svc.cluster.local:8404", "job": "haproxy-l4", "proxy": "bk_envoy_l7", "severity": "critical"}, "annotations": {"description": "Pre-L7 connection failures observed by Router, Firewall, or HAProxy L4.", "summary": "L3/L4 network drops, firewall denials, or LB connection errors detected"}, "state": "firing", "activeAt": "2026-12-14T18:31:43.620984335Z", "value": "1.2954981818181817e+01"}]`

## Snapshot at `NotReady`
```text
NAME         STATUS     ROLES           AGE   VERSION        INTERNAL-IP     EXTERNAL-IP   OS-IMAGE             KERNEL-VERSION           CONTAINER-RUNTIME
k3s-agent    NotReady   <none>          20m   v1.37.3+k3s1   172.31.1.25     <none>        Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
k3s-server   Ready      control-plane   28m   v1.37.3+k3s1   172.31.39.230   <none>        Ubuntu 24.04.5 LTS   7.0.0-1021-aws (amd64)   containerd://2.3.7-k3s1
---
NAME                                  READY   STATUS    RESTARTS   AGE   IP           NODE         NOMINATED NODE   READINESS GATES
correlator-7c86cf6cdf-rgp5d           1/1     Running   0          13m   10.42.1.2    k3s-agent    <none>           <none>
envoy-l7-64cd4c595b-5gqk8             2/2     Running   0          13m   10.42.1.5    k3s-agent    <none>           <none>
grafana-759f8df658-54s2w              1/1     Running   0          13m   10.42.1.10   k3s-agent    <none>           <none>
haproxy-l4-869c5977c8-btmpd           1/1     Running   0          13m   10.42.0.7    k3s-server   <none>           <none>
kube-state-metrics-7d858fd65c-4dzhx   1/1     Running   0          13m   10.42.1.8    k3s-agent    <none>           <none>
node-exporter-qcct5                   1/1     Running   0          13m   10.42.0.10   k3s-server   <none>           <none>
node-exporter-vhzcp                   1/1     Running   0          13m   10.42.1.9    k3s-agent    <none>           <none>
otel-collector-69657b5cf4-tptdl       2/2     Running   0          13m   10.42.1.3    k3s-agent    <none>           <none>
prometheus-54cf95b55d-7g8nk           1/1     Running   0          13m   10.42.0.11   k3s-server   <none>           <none>
synthetic-firewall-7ff78ccf4b-tqw9k   2/2     Running   0          13m   10.42.1.6    k3s-agent    <none>           <none>
synthetic-router-699867f44b-bxksz     2/2     Running   0          13m   10.42.0.8    k3s-server   <none>           <none>
tomcat-app-9b6978497-8rrg2            2/2     Running   0          13m   10.42.0.6    k3s-server   <none>           <none>
tomcat-app-9b6978497-t8v8x            2/2     Running   0          13m   10.42.1.4    k3s-agent    <none>           <none>
```

## Snapshot After Pod Eviction / Reschedule on Surviving `k3s-server`
```text
NAME                                  READY   STATUS        RESTARTS   AGE   IP           NODE         NOMINATED NODE   READINESS GATES
correlator-7c86cf6cdf-246vk           1/1     Running       0          34s   10.42.0.14   k3s-server   <none>           <none>
correlator-7c86cf6cdf-rgp5d           1/1     Terminating   0          19m   10.42.1.2    k3s-agent    <none>           <none>
envoy-l7-64cd4c595b-5gqk8             2/2     Terminating   0          19m   10.42.1.5    k3s-agent    <none>           <none>
envoy-l7-64cd4c595b-zzglv             2/2     Running       0          34s   10.42.0.16   k3s-server   <none>           <none>
grafana-759f8df658-54s2w              1/1     Terminating   0          19m   10.42.1.10   k3s-agent    <none>           <none>
grafana-759f8df658-8m4mg              0/1     Pending       0          33s   <none>       <none>       <none>           <none>
haproxy-l4-869c5977c8-btmpd           1/1     Running       0          19m   10.42.0.7    k3s-server   <none>           <none>
kube-state-metrics-7d858fd65c-4dzhx   1/1     Terminating   0          19m   10.42.1.8    k3s-agent    <none>           <none>
kube-state-metrics-7d858fd65c-dq75n   1/1     Running       0          34s   10.42.0.15   k3s-server   <none>           <none>
node-exporter-qcct5                   1/1     Running       0          19m   10.42.0.10   k3s-server   <none>           <none>
node-exporter-vhzcp                   1/1     Running       0          19m   10.42.1.9    k3s-agent    <none>           <none>
otel-collector-69657b5cf4-4lxjl       2/2     Running       0          34s   10.42.0.13   k3s-server   <none>           <none>
otel-collector-69657b5cf4-tptdl       2/2     Terminating   0          19m   10.42.1.3    k3s-agent    <none>           <none>
prometheus-54cf95b55d-7g8nk           1/1     Running       0          19m   10.42.0.11   k3s-server   <none>           <none>
synthetic-firewall-7ff78ccf4b-cth9x   2/2     Running       0          34s   10.42.0.12   k3s-server   <none>           <none>
synthetic-firewall-7ff78ccf4b-tqw9k   2/2     Terminating   0          19m   10.42.1.6    k3s-agent    <none>           <none>
synthetic-router-699867f44b-bxksz     2/2     Running       0          19m   10.42.0.8    k3s-server   <none>           <none>
tomcat-app-9b6978497-8rrg2            2/2     Running       0          19m   10.42.0.6    k3s-server   <none>           <none>
tomcat-app-9b6978497-f82wn            2/2     Running       0          33s   10.42.0.17   k3s-server   <none>           <none>
tomcat-app-9b6978497-t8v8x            2/2     Terminating   0          19m   10.42.1.4    k3s-agent    <none>           <none>
---
NAME         ENDPOINTS                        AGE
tomcat-app   10.42.0.17:8080,10.42.0.6:8080   19m
---
NAME                 READY   UP-TO-DATE   AVAILABLE   AGE
correlator           1/1     1            1           19m
envoy-l7             1/1     1            1           19m
grafana              0/1     1            0           19m
haproxy-l4           1/1     1            1           19m
kube-state-metrics   1/1     1            1           19m
otel-collector       1/1     1            1           19m
prometheus           1/1     1            1           19m
synthetic-firewall   1/1     1            1           19m
synthetic-router     1/1     1            1           19m
tomcat-app           2/2     2            2           19m
```
