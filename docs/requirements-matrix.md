# Requirements-to-Implementation Matrix

Status legend:
- **Fully Tested:** Genuine implementation validated end to end in AWS K3s / application runtime.
- **Partially Simulated:** Pipeline, metrics, and fault injection work end to end, using synthetic Kubernetes services in place of physical network appliances or physical VM power-off.
- **Not Implemented:** Documented only or omitted by design.

| Requirement | Implementation & Verification | Classification | Evidence Reference |
| :--- | :--- | :--- | :--- |
| **AWS EC2 Ubuntu 24.04 K3s Topology** | 2x `m7i-flex.large` (`k3s-server` in `ap-south-1a`, `k3s-agent` in `ap-south-1b`), private K8s API (`:6443`), SSH restricted `/32` | **Fully Tested** | [k3s-cluster-state.txt](../evidence/phase5/k3s-cluster-state.txt) |
| **Multi-Replica Tomcat + Probes + PDB** | `tomcat-app` x2 spread across both nodes (`matchLabelKeys: [pod-template-hash]`), `/health` probes, `tomcat-app-pdb` (`minAvailable: 1`) | **Fully Tested** | [phase7a-rebalance.md](../evidence/phase7/phase7a-rebalance.md) |
| **Python Tx Generator + Keep-Alive + IDs** | Unique UUID `X-Request-ID`, W3C `traceparent`, HTTP/1.1 persistent socket reuse (`30` tx over `6` sockets) | **Fully Tested** | [phase7e-reconciliation.md](../evidence/phase7/phase7e-reconciliation.md) |
| **HTTP/2 End-to-End Multiplexing** | Generator documents `--protocol http2`; live E2E path uses HTTP/1.1 | **Not Implemented** | `generator/tx_generator.py` |
| **HAProxy L4 Proxy (`mode tcp`)** | `haproxy-l4` x2 across both nodes + PDB, TCP-only SNAT telemetry over syslog + `/metrics` | **Partially Simulated** *(real HAProxy software; simulates physical LB hardware)* | [k3s-scenario-03-phys-lb-failure.md](../evidence/phase7/k3s-scenario-03-phys-lb-failure.md) |
| **Envoy L7 Proxy (`HTTP/1.1` + `OTLP`)** | `envoy-l7` x2 across both nodes + PDB, preserves `X-Request-ID` / `traceparent`, `504 UT`, JSON access logs | **Fully Tested** | [k3s-scenario-04-sw-lb-timeout.md](../evidence/phase7/k3s-scenario-04-sw-lb-timeout.md) |
| **Synthetic Router & Firewall Telemetry** | `synthetic-router` x2 & `synthetic-firewall` x2 with PDBs emitting flow drop/reject/timeout telemetry | **Partially Simulated** *(synthetic emitters, not Cisco/Palo Alto hardware)* | [k3s-scenario-01-router-failure.md](../evidence/phase7/k3s-scenario-01-router-failure.md) |
| **OTel Collector + Correlator Engine** | `otel-collector` + `correlator` reconciling Client, L3/L4, Envoy, Tomcat, and OTLP traces (`CONFIRMED` / `INFERRED`) | **Fully Tested** | [k3s-scenario-09-healthy-conn-missing-tx.md](../evidence/phase7/k3s-scenario-09-healthy-conn-missing-tx.md) |
| **Prometheus (`19` Pod SD Targets) + K8s Alerts** | Pod SD across all app/infra targets + KSM + Node Exporter + cAdvisor + 10 alert rules | **Fully Tested** | [phase7b-resilience-and-7c-alerts.md](../evidence/phase7/phase7b-resilience-and-7c-alerts.md) |
| **Grafana Dashboards + PVC Audit** | 2 dashboards rendered with live K3s metrics (`local-path` RWO PVC on `k3s-agent` preserved via `Recreate`) | **Fully Tested** *(RWO node-pinning limitation documented)* | [phase7d-grafana-persistence.md](../evidence/phase7/phase7d-grafana-persistence.md) |
| **External Pager / Alertmanager Webhooks** | Alerts evaluated in Prometheus `/api/v1/alerts`; external PagerDuty/Slack webhook not wired | **Not Implemented** | [limitations-and-boundaries.md](limitations-and-boundaries.md) |
| **Mandatory 9 Scenarios (1–9)** | Scenario 5 (`k3s-agent` stop/start) **PASS** in Phase 6; Scenarios 1–4 & 6–9 **PASS** on K3s in Phase 7F (1–3 remain simulated network hops) | **Scenarios 4,5,6,7,8,9 Fully Tested; Scenarios 1,2,3 Partially Simulated** | [k3s-scenarios-summary.json](../evidence/phase7/k3s-scenarios-summary.json) |
