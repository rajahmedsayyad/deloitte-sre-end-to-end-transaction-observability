# Scenario 5 — Real Kubernetes Worker Node (`k3s-agent`) Outage & Recovery

- **Classification:** `PASS` (Real K3s worker agent outage; **limitation:** EC2 OS remained reachable while `k3s-agent` daemon stopped, so this does not test hardware/hypervisor EC2 power-off)
- **Timestamp (UTC):** `2026-12-14T18:33:23.414486Z`

## Measured Detection & Recovery Timings
- **`k3s-agent` -> `NotReady` Detection Time:** `47.33s` (Kubernetes default `node-monitor-grace-period`)
- **Replacement Tomcat Scheduled on `k3s-server`:** `345.95s`
- **Replacement Tomcat `Ready` on `k3s-server`:** `370.75s`
- **Data-Plane Continuity Restored (While `k3s-agent` Stopped):** `376.59s`
- **Worker `k3s-agent` Return to `Ready`:** `4.1s`
- **Prometheus `15/15` Targets Recovered:** `40.08s` (Alerts cleared: `True`)

## Key Findings & Real Kubernetes Behaviors Observed
1. **Before Eviction (`t=0s..~370.75s`):** Stopping `k3s-agent` stopped K3s's embedded `containerd` on the worker, taking down single-replica pods that happened to be placed on `k3s-agent` (`envoy-l7`, `synthetic-firewall`, `correlator`, `otel-collector`, `grafana`, `kube-state-metrics`) plus 1 of 2 `tomcat-app` replicas. Continuous synthetic traffic recorded failures (`{"success": 30, "timeout": 66, "connection_error": 10}`) until Kubernetes evicted and recreated stateless pods on `k3s-server` at `t+376.59s`.
2. **Surviving Node Capacity:** `k3s-server` (`m7i-flex.large`, `8 GiB` RAM) successfully hosted all rescheduled stateless workloads (`envoy-l7`, `synthetic-firewall`, `correlator`, `otel-collector`, `kube-state-metrics`, and `2` Tomcat replicas) and resumed serving `HTTP 200 OK` transactions while `k3s-agent` remained down.
3. **Stateful PVC Pinning:** `grafana-pvc` (`local-path` RWO on `k3s-agent`) kept the replacement `grafana` pod unschedulable on `k3s-server` until `k3s-agent` restarted — demonstrating real `RWO` node-local storage behavior vs. stateless workloads.
4. **Post-Recovery Pod Placement:** After `k3s-agent` recovered, previously evicted workloads remained healthy on `k3s-server` (standard Kubernetes behavior without a Descheduler), while `node-exporter` and `grafana` resumed cleanly on `k3s-agent`.

## Evidence Files
- [stage1-baseline.md](stage1-baseline.md)
- [stage2-outage.md](stage2-outage.md)
- [stage2-k8s-events.txt](stage2-k8s-events.txt)
- [nodes-watch.log](nodes-watch.log)
- [stage3-recovery.md](stage3-recovery.md)
- [continuous-traffic.jsonl](continuous-traffic.jsonl)
