# Operational Runbooks — End-to-End Transaction Observability (AWS K3s & Local PoC)

> **Scope Note:** Commands below target the live 2-node AWS K3s deployment (`namespace: deloitte-tx-obs`, nodes `k3s-server` and `k3s-agent`), with equivalent Docker Compose commands where noted.

---

## Runbook 1: L3/L4 Network Drops or Firewall Rejections (`NetworkConnectionResetsOrDrops`)
- **Detection:** Prometheus alert `NetworkConnectionResetsOrDrops` firing (`router_drops_total`, `router_resets_total`, `fw_drops_total`, `fw_rejects_total`, or `haproxy_backend_connection_errors_total` > 0).
- **Diagnosis:** Query correlator `/report` (`CONFIRMED` `hop: router` or `firewall`), inspect `kubectl logs -l app=synthetic-router -n deloitte-tx-obs` / `synthetic-firewall`, verify pod endpoints.
- **Safety Checks:** Do not restart healthy downstream `tomcat-app` when L3/L4 counters identify pre-L7 connection drops.
- **Execution:** Clear simulated blackhole/reject mode (`/control?mode=normal` on router or `mode=accept` on firewall) or verify `haproxy-l4` endpoints (`kubectl get endpoints haproxy-l4 -n deloitte-tx-obs`, scale back to `2` if zero).
- **Verification:** Confirm `HTTP 200` on `/api/tx`, `NetworkConnectionResetsOrDrops` clears, and `correlator` stage counts reconcile.

## Runbook 2: L7 Proxy Timeouts & Tomcat 5xx Errors (`TomcatHigh5xxErrorRate` / `HighTransactionLatencyP99`)
- **Detection:** `TomcatHigh5xxErrorRate` (>5% 5xx) or `HighTransactionLatencyP99` (>1000ms); Envoy access logs show `response_flags: "UT"` (10s route timeout) or `"UF"` (upstream connect failure).
- **Diagnosis:** Inspect Envoy JSON access logs (`/var/log/obs/envoy_l7.jsonl`) and Tomcat logs (`kubectl logs -l app=tomcat-app -n deloitte-tx-obs -c tomcat-app`) correlated by `X-Request-ID` / `traceparent`.
- **Execution & Verification:** Distinguish `UT` (backend slow past Envoy 10s route timeout) vs Tomcat internal HTTP 500/504; verify `kubectl get endpoints tomcat-app -n deloitte-tx-obs` shows both pods; validate normal traffic clears both alerts after the 1m `rate()` window decays.

## Runbook 3: Transaction Count Mismatch (`TransactionCountMismatch` & `HealthyConnectionMissingTransactionInferred`)
- **Detection:** `abs(correlator_tx_mismatch{pair="envoy_minus_tomcat"}) > 0` or `correlator_rca_findings_total{classification="INFERRED"} > 0`.
- **Diagnosis:** Fetch `GET /report` from `correlator:9105`. If `envoy_l7_tx > tomcat_tx` with Envoy `503 UC`/`UF`, cause is `CONFIRMED` at `l7_to_tomcat_gap`. If `router/firewall/haproxy` show TCP connects while `envoy_l7_tx == 0`, cause is `INFERRED` `pre_l7_healthy_tcp_missing_tx` (incomplete HTTP request over persistent TCP socket).
- **Verification:** Confirm keep-alive traffic parity (`envoy_minus_tomcat == 0`, `client_minus_envoy == 0`) after resetting correlator window (`/reset-window` after log shipper flush).

## Runbook 4: Kubernetes Node / Pod Unavailability (`KubeNodeNotReady`, `KubePodNotReady`, `KubeDeploymentUnavailableReplicas`)
- **Detection:** `KubeNodeNotReady` (`condition="Ready"` == 0), `KubePodNotReady` (`condition="true" == 0` or `phase=~"Pending|Failed|Unknown"`), or `KubeDeploymentUnavailableReplicas` (`replicas_unavailable > 0` or `replicas_available == 0`).
- **Diagnosis:** `kubectl get nodes,pods,pdb,pvc -n deloitte-tx-obs -o wide`, `kubectl get events -n deloitte-tx-obs --sort-by='.lastTimestamp'`.
- **Safety Checks:** Never force-delete stateful PVCs (`prometheus-pvc`, `grafana-pvc`, `local-path` RWO) or terminate EC2 instances. Wait for Kubernetes pod eviction/reschedule (`~5–6 min` observed during Phase 6 `k3s-agent` stop test).
- **Recovery & Verification:** Restore `k3s-agent` (`sudo systemctl start k3s-agent`), verify `2/2` replicas spread across `k3s-server` and `k3s-agent`, and verify all 19 Prometheus targets return `up`.

## Runbook 5: Correlator `emptyDir` Memory Saturation (`OOMKilled` Exit 137)
- **Observed Incident:** After >6 hours of continuous sidecar/HAProxy health-check log shipping into `correlator`'s pod `emptyDir` (`/var/log/obs`), reading accumulated `.jsonl` history exceeded `correlator`'s `192 MiB` memory limit (`OOMKilled`, `CrashLoopBackOff`).
- **Immediate Recovery:** Execute `kubectl rollout restart deployment/correlator -n deloitte-tx-obs` to recycle the `emptyDir` volume cleanly while keeping traffic and Prometheus/Grafana unaffected.
- **Verification & Rollback:** `kubectl rollout status deployment/correlator -n deloitte-tx-obs` and verify `correlator` returns `up` in Prometheus (`/api/v1/targets`) and `0` firing alerts. For long-running production, configure bounded file rotation (`logrotate`) or stream directly to Loki/object storage.
