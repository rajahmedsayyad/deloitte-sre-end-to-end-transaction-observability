# Phase 7B & 7C — Multi-Replica Data-Plane Resilience & Kubernetes Alert Validation

- **Timestamp (UTC):** `2026-12-14T19:21:56+00:00`
- **Prometheus Targets (`19` total, all `up`):** `{"correlator": ["up"], "envoy-l7": ["up", "up"], "haproxy-l4": ["up", "up"], "kube-state-metrics": ["up"], "kubernetes-cadvisor": ["up", "up"], "node-exporter": ["up", "up"], "otel-collector": ["up"], "otel-spanmetrics": ["up"], "prometheus": ["up"], "synthetic-firewall": ["up", "up"], "synthetic-router": ["up", "up"], "tomcat-app": ["up", "up"]}`
- **Loaded Rule Groups:** `{"observability-pipeline-alerts": [{"name": "ServiceTargetDown", "health": "ok"}, {"name": "TomcatHigh5xxErrorRate", "health": "ok"}, {"name": "HighTransactionLatencyP99", "health": "ok"}, {"name": "NetworkConnectionResetsOrDrops", "health": "ok"}, {"name": "TransactionCountMismatch", "health": "ok"}, {"name": "HealthyConnectionMissingTransactionInferred", "health": "ok"}], "kubernetes-cluster-and-workload-alerts": [{"name": "KubeNodeNotReady", "health": "ok"}, {"name": "KubePodNotReady", "health": "ok"}, {"name": "KubeDeploymentUnavailableReplicas", "health": "ok"}, {"name": "KubeExcessivePodRestarts", "health": "ok"}]}`
- **Controlled `KubePodNotReady` & `KubeDeploymentUnavailableReplicas` Test (`alert-probe-deploy`):**
  - Initial `kube_pod_status_ready{condition="true"} == 0` test failed to fire for unscheduled `Pending` pods because `kube-state-metrics v2.13.0` omits `kube_pod_status_ready` until pod scheduling occurs.
  - Updated `KubePodNotReady` in `monitoring/prometheus/k8s-alerts.yml` to include `kube_pod_status_phase{namespace="deloitte-tx-obs",phase=~"Pending|Failed|Unknown"} == 1` (`promtool check rules`: `SUCCESS: 4 rules found`).
  - Re-tested with unschedulable Deployment `alert-probe-deploy` (`nodeSelector: nonexistent-zone: test`): BOTH `KubePodNotReady` (`phase="Pending"`, `pod="alert-probe-deploy-64999dbbd-mxc9b"`) AND `KubeDeploymentUnavailableReplicas` (`deployment="alert-probe-deploy"`) reached `state: "firing"` at `2026-12-14T19:21:30Z` and both returned `CLEARED: True` after deleting the probe deployment.
- **Note on `KubeNodeNotReady`:** Rule loaded with `health: ok`; non-destructive reload verified without inducing a second node outage (already tested in Phase 6).
- **Alert Payload (`task-1086`):**
```json
{
  "KubePodNotReady": {
    "labels": {
      "alertname": "KubePodNotReady",
      "namespace": "deloitte-tx-obs",
      "phase": "Pending",
      "pod": "alert-probe-deploy-64999dbbd-mxc9b",
      "severity": "warning"
    },
    "state": "firing",
    "activeAt": "2026-12-14T19:21:30.615757336Z",
    "value": "1e+00"
  },
  "KubeDeploymentUnavailableReplicas": {
    "labels": {
      "alertname": "KubeDeploymentUnavailableReplicas",
      "deployment": "alert-probe-deploy",
      "namespace": "deloitte-tx-obs",
      "severity": "warning"
    },
    "state": "firing",
    "activeAt": "2026-12-14T19:21:30.615757336Z",
    "value": "1e+00"
  }
}
```

## Pods, PDBs & Endpoints
```text
NAME                                      READY   STATUS    RESTARTS        AGE     IP           NODE         NOMINATED NODE   READINESS GATES
pod/correlator-7c86cf6cdf-246vk           1/1     Running   0               39m     10.42.0.14   k3s-server   <none>           <none>
pod/envoy-l7-5647d946bf-l7qzx             2/2     Running   0               7m1s    10.42.1.16   k3s-agent    <none>           <none>
pod/envoy-l7-5647d946bf-tr28d             2/2     Running   0               6m53s   10.42.0.20   k3s-server   <none>           <none>
pod/grafana-759f8df658-8m4mg              1/1     Running   0               39m     10.42.1.11   k3s-agent    <none>           <none>
pod/haproxy-l4-79bc8dbf97-6bp6s           1/1     Running   0               6m48s   10.42.0.22   k3s-server   <none>           <none>
pod/haproxy-l4-79bc8dbf97-n6lrw           1/1     Running   0               7m1s    10.42.1.18   k3s-agent    <none>           <none>
pod/kube-state-metrics-7d858fd65c-dq75n   1/1     Running   0               39m     10.42.0.15   k3s-server   <none>           <none>
pod/node-exporter-qcct5                   1/1     Running   0               58m     10.42.0.10   k3s-server   <none>           <none>
pod/node-exporter-vhzcp                   1/1     Running   0               58m     10.42.1.9    k3s-agent    <none>           <none>
pod/otel-collector-69657b5cf4-4lxjl       2/2     Running   0               39m     10.42.0.13   k3s-server   <none>           <none>
pod/prometheus-54569f574c-f2h4k           1/1     Running   6 (3m40s ago)   6m39s   10.42.0.23   k3s-server   <none>           <none>
pod/synthetic-firewall-7cb87d889-8c5jx    2/2     Running   0               6m53s   10.42.0.21   k3s-server   <none>           <none>
pod/synthetic-firewall-7cb87d889-jqhml    2/2     Running   0               7m      10.42.1.20   k3s-agent    <none>           <none>
pod/synthetic-router-69f789fcbc-4dnh2     2/2     Running   0               7m      10.42.1.21   k3s-agent    <none>           <none>
pod/synthetic-router-69f789fcbc-fs8pc     2/2     Running   0               6m53s   10.42.0.19   k3s-server   <none>           <none>
pod/tomcat-app-5cd84c6686-6bjmf           2/2     Running   0               9m21s   10.42.1.14   k3s-agent    <none>           <none>
pod/tomcat-app-5cd84c6686-rc57t           2/2     Running   0               9m42s   10.42.0.18   k3s-server   <none>           <none>

NAME                                                MIN AVAILABLE   MAX UNAVAILABLE   ALLOWED DISRUPTIONS   AGE
poddisruptionbudget.policy/envoy-l7-pdb             1               N/A               1                     7m1s
poddisruptionbudget.policy/haproxy-l4-pdb           1               N/A               1                     7m1s
poddisruptionbudget.policy/synthetic-firewall-pdb   1               N/A               1                     7m1s
poddisruptionbudget.policy/synthetic-router-pdb     1               N/A               1                     7m1s
poddisruptionbudget.policy/tomcat-app-pdb           1               N/A               1                     7m2s

NAME                           ENDPOINTS                                                       AGE
endpoints/correlator           10.42.0.14:5514,10.42.0.14:9105                                 58m
endpoints/envoy-l7             10.42.0.20:9901,10.42.1.16:9901,10.42.0.20:8080 + 1 more...     58m
endpoints/grafana              10.42.1.11:3000                                                 58m
endpoints/haproxy-l4           10.42.0.22:8404,10.42.1.18:8404,10.42.0.22:18080 + 1 more...    58m
endpoints/kube-state-metrics   10.42.0.15:8080                                                 58m
endpoints/otel-collector       10.42.0.13:8889,10.42.0.13:4318,10.42.0.13:8888 + 1 more...     58m
endpoints/prometheus           10.42.0.23:9090                                                 58m
endpoints/synthetic-firewall   10.42.0.21:18080,10.42.1.20:18080,10.42.0.21:9102 + 1 more...   58m
endpoints/synthetic-router     10.42.0.19:9101,10.42.1.21:9101,10.42.0.19:18080 + 1 more...    58m
endpoints/tomcat-app           10.42.0.18:8080,10.42.1.14:8080                                 58m
```

## Resource Usage (`kubectl top`)
```text
NAME         CPU(cores)   CPU(%)   MEMORY(bytes)   MEMORY(%)   
k3s-agent    46m          2%       806Mi           10%         
k3s-server   94m          4%       1511Mi          19%         
---
NAME                                  CPU(cores)   MEMORY(bytes)   
correlator-7c86cf6cdf-246vk           10m          46Mi            
envoy-l7-5647d946bf-l7qzx             4m           24Mi            
envoy-l7-5647d946bf-tr28d             3m           24Mi            
grafana-759f8df658-8m4mg              3m           40Mi            
haproxy-l4-79bc8dbf97-6bp6s           1m           7Mi             
haproxy-l4-79bc8dbf97-n6lrw           1m           7Mi             
kube-state-metrics-7d858fd65c-dq75n   1m           12Mi            
node-exporter-qcct5                   3m           9Mi             
node-exporter-vhzcp                   3m           9Mi             
otel-collector-69657b5cf4-4lxjl       3m           59Mi            
prometheus-54569f574c-f2h4k           11m          78Mi            
synthetic-firewall-7cb87d889-8c5jx    1m           28Mi            
synthetic-firewall-7cb87d889-jqhml    1m           29Mi            
synthetic-router-69f789fcbc-4dnh2     1m           28Mi            
synthetic-router-69f789fcbc-fs8pc     1m           28Mi            
tomcat-app-5cd84c6686-6bjmf           6m           229Mi           
tomcat-app-5cd84c6686-rc57t           5m           246Mi
```
