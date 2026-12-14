# Limitations & Hardware-vs-Simulation Boundaries

This document clearly separates **what is deployed on real AWS EC2/K3s**, **what is simulated**, and **what requires enterprise hardware or cloud add-ons in production**.

---

## 1. Deployed AWS K3s Topology vs. Simulated vs. Production Enterprise

| Layer | Phase 3–4 Local Docker PoC | Phase 5–7 AWS K3s Deployment (`ap-south-1`) | Real Enterprise Production Integration | Key Differences & Limitations |
| :--- | :--- | :--- | :--- | :--- |
| **Router (L3)** | `synthetic-router` container (`mode=blackhole/normal`) | `synthetic-router` Deployment (`2` pods across `k3s-server` & `k3s-agent`, PDB `minAvailable: 1`) | Cisco/Juniper hardware routers exporting **NetFlow v9 / IPFIX / sFlow** (`GoFlow2`) + **SNMP** (`snmp_exporter`) + BGP telemetry | Simulates L3 blackhole drops and per-socket flow start/end telemetry, but does not test real ASIC interface buffers, BGP route flaps, or NetFlow sampling ratios (`1:1000`). |
| **Firewall (Security & NAT)** | `synthetic-firewall` container (`mode=reject/drop/accept`) | `synthetic-firewall` Deployment (`2` pods across both nodes, PDB `minAvailable: 1`) | Palo Alto / Fortinet / Check Point / AWS Network Firewall streaming syslog + NAT session logs | Emits structured connection allow/deny/timeout telemetry, whereas enterprise firewalls enforce stateful inspection, threat/SSL policies, and hardware session tables. |
| **Physical LB (L4)** | `haproxy-l4` container (`mode tcp`) | `haproxy-l4` Deployment (`2` pods across both nodes, PDB `minAvailable: 1`) | F5 BIG-IP / Citrix ADC / AWS NLB with High-Speed Logging (**HSL**), iControl REST / SNMP metrics, and `PROXY protocol v2` | Faithfully models TCP-only visibility (zero HTTP parsing) and SNAT ports, but runs as Kubernetes pods rather than dedicated hardware ASICs; Scenario 3 tests Deployment scale-to-0 rather than physical appliance power loss. |
| **Kubernetes Cluster** | Docker Compose approximation (Scenario 5 tested container stop) | Real 2-node K3s cluster on two `m7i-flex.large` Ubuntu 24.04 EC2 instances (`ap-south-1a` & `ap-south-1b`) | Multi-node / multi-AZ **EKS / OpenShift / K8s** with **Cilium Hubble (eBPF)** and HA control plane | Scenario 5 validated genuine `k3s-agent` service outage (`47.33s` `NotReady`, `345.95s` reschedule), but did not physically power off/terminate the EC2 VM; single K3s control plane (`k3s-server`) remains a single point of control-plane failure. |
| **Software LB & Tomcat** | Single Envoy L7 + single Tomcat 10 container + OTel Java Agent | `envoy-l7` (`2` pods) + `tomcat-app` (`2` pods) spread across both nodes (`matchLabelKeys: [pod-template-hash]`) + PDBs | Identical production components scaled with HPA across AZs | Functional HTTP/1.1 keep-alive multiplexing, `X-Request-ID`, W3C `traceparent`, `504 UT` timeouts, and JVM metrics match production. HTTP/2 end-to-end client traffic remains unimplemented/planned. |
| **Observability & Storage** | Ephemeral/local volumes | Single-replica `prometheus`, `grafana`, `otel-collector`, `correlator`; K3s `local-path` RWO PVCs (`prometheus-pvc` on `k3s-server`, `grafana-pvc` on `k3s-agent`) | HA Prometheus / Mimir, Loki/Tempo object storage, RWX/replicated storage, Alertmanager with PagerDuty/Slack | `prometheus` and `grafana` use `strategy: Recreate` to avoid RWO lock contention; **Grafana persistence limitation:** `grafana-pvc` is pinned to `k3s-agent` via `local-path` RWO, so permanent loss of `k3s-agent` without backup/EFS makes Grafana unschedulable until PVC recovery. |

---

## 2. General PoC & Operational Limitations
1. **Stateful Single-Replica Components:** `correlator` (in-memory log window), `otel-collector`, `prometheus` (`local-path` RWO PVC), and `grafana` (`local-path` RWO PVC) run with `replicas: 1` for deterministic PoC state consistency. Stateless scaling of `correlator` or `prometheus` would require shared backing state (Redis/Kafka + Thanos/Mimir).
2. **HTTP/1.1 vs. HTTP/2:** Keep-alive reuse over HTTP/1.1 (`6` TCP connections carrying `30` unique transactions cleanly) is verified end to end. Generator HTTP/2 multiplexing is omitted (`http2_client_not_tested`).
3. **Alert Delivery:** Alert rules evaluate natively inside Prometheus and fire/clear state is verified via `/api/v1/alerts`; external webhook delivery (Slack/PagerDuty/Email Alertmanager receivers) is intentionally not configured.
4. **Sampling & Volume:** 100% span/log capture was validated at low PoC rates (`2–10 RPS`). High-throughput production (`10,000+ TPS`) requires tail/head sampling and distributed storage.
