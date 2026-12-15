# Deloitte SRE Assignment 2 — End-to-End Transaction Observability

Multi-hop transaction observability, keep-alive connection reconciliation, OpenTelemetry instrumentation, Prometheus alerting, and Grafana dashboards validated locally in Docker Compose and on a live 2-node AWS K3s cluster (`ap-south-1`).

---

## Architecture & Traffic Path

```text
Python Generator (HTTP/1.1 Keep-Alive, X-Request-ID, W3C traceparent)
  └─> synthetic-router (x2, L3 flow emitter)
        └─> synthetic-firewall (x2, ACL/NAT telemetry)
              └─> haproxy-l4 (x2, L4 TCP proxy / SNAT)
                    └─> envoy-l7 (x2, L7 HTTP + OTLP spans)
                          └─> tomcat-app (x2, Java servlet + OTel Java Agent)
```

Out-of-band telemetry flows into `otel-collector`, `correlator` (UDP syslog `:5514` + HTTP `:9105`), `prometheus` (`kubernetes_sd_configs`, `19/19` targets `up`), and `grafana` (`deloitte-tx-obs-phase3` & `deloitte-k3s-obs-phase5` dashboards). Business HTTP traffic stays decoupled from telemetry pipeline outages.

- [docs/architecture.md](docs/architecture.md) — Two-node K3s topology, two-track correlation design, resilience & PDBs.
- [docs/requirements-matrix.md](docs/requirements-matrix.md) — Fully tested vs. partially simulated vs. unimplemented items.
- [docs/nine-scenario-test-plan.md](docs/nine-scenario-test-plan.md) — All 9 mandatory failure scenarios and K3s verdicts.
- [docs/resource-budget.md](docs/resource-budget.md) — 8 GiB EC2 sizing budget, measured K3s CPU/memory (`kubectl top`), and telemetry overhead.
- [docs/operational-runbooks.md](docs/operational-runbooks.md) — Detection, triage, recovery, and rollback runbooks for L3/L4, L7, K3s, and Correlator incidents.
- [docs/limitations-and-boundaries.md](docs/limitations-and-boundaries.md) — Hardware-vs-simulation boundaries, `local-path` RWO PVC constraints, and `correlator` log rotation gap.
- [evidence/overhead-benchmark.md](evidence/overhead-benchmark.md) — Telemetry enabled vs. disabled latency & container RSS comparison (`100` requests, `c=4`).

---

## AWS K3s Cluster Validation Summary (Phases 5–7)

| Milestone | Scope Verified | Status | Evidence |
| :--- | :--- | :--- | :--- |
| **Phase 2–4** | Local Docker Compose app, generator, pipeline, overhead benchmark, 9 local scenarios | **PASS** *(Scenario 5 Docker partial)* | [phase4-summary.json](evidence/phase4-summary.json) |
| **Phase 5** | Full stack deployed to 2-node AWS K3s (`m7i-flex.large`, Ubuntu 24.04, `deloitte-tx-obs`) | **PASS** | [k3s-cluster-state.txt](evidence/phase5/k3s-cluster-state.txt) |
| **Phase 6** | Genuine K3s worker outage (`sudo systemctl stop k3s-agent`), reschedule (`345.95s`), recovery (`4.1s`) | **PASS** *(Scenario 5)* | [scenario-05-worker-node-failure.md](evidence/phase6/scenario-05-worker-node-failure.md) |
| **Phase 7A–7B** | Cross-node spread (`2` replicas/component + PDBs + `matchLabelKeys`) & Prometheus Pod SD (`19` targets) | **PASS** | [phase7a-rebalance.md](evidence/phase7/phase7a-rebalance.md) |
| **Phase 7C** | Kubernetes alert rules (`KubeNodeNotReady`, `KubePodNotReady`, `KubeDeploymentUnavailableReplicas`, `KubeExcessivePodRestarts`) | **PASS** *(Pod & Deployment alerts fired/cleared)* | [phase7b-resilience-and-7c-alerts.md](evidence/phase7/phase7b-resilience-and-7c-alerts.md) |
| **Phase 7D–7E** | `grafana-pvc` RWO audit (`Recreate`) + `probe.stop()` race fix + clean reconciliation (`20==20==20`, live `30==30==30` over `6` sockets) | **PASS** | [phase7e-reconciliation.md](evidence/phase7/phase7e-reconciliation.md) |
| **Phase 7F** | Scenarios `1, 2, 3, 4, 6, 7, 8, 9` executed directly on AWS K3s (`8/8 PASS`, alerts fired & cleared) | **PASS** *(1–3 simulated network/LB)* | [k3s-scenarios-summary.json](evidence/phase7/k3s-scenarios-summary.json) |
| **Phase 7G** | Live Grafana K3s dashboard captures over SSH tunnel | **PASS** | [grafana-k3s-tx-overview.png](evidence/phase7/grafana-k3s-tx-overview.png) |

---

## Quick Start

### 1. Prerequisites
- Docker Desktop / Docker Engine + Compose v2
- Python 3.11+ (optional host runner)
- `.env` copied from `.env.example` (never commit `.env`, kubeconfig, or SSH keys)

```bash
cp .env.example .env
docker compose up -d --build
```

### 2. Run Transaction Generator & Inspect Correlation
```bash
python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode normal --concurrency 3 --total-requests 30
```

### 3. Deploy / Inspect Kubernetes (`k8s/`)
```bash
python scripts/deploy_k3s.py
python scripts/run_phase7_k3s_scenarios.py
```

---

## Repository Structure

```text
├── app/                     # Java 17 / Tomcat 10 servlet app (Dockerfile, server.xml, /api/tx, /health, /metrics)
├── correlator/              # Python log/trace reconciliation engine, log shipper, unit tests & exporter (:9105)
├── diagrams/                # Mermaid architecture & correlation-flow diagrams
├── docs/                    # Architecture, requirements matrix, test plan, runbooks, resource budget, limitations
├── evidence/                # Phase 4 (Docker), Phase 5 (K3s deploy), Phase 6 (Node failure), Phase 7 (Resilience + Grafana PNGs)
├── generator/               # Python keep-alive transaction generator (X-Request-ID + W3C traceparent) & unit tests
├── k8s/                     # Pinned K3s manifests (Deployments, Services, PDBs, Prometheus Pod SD, Grafana)
├── monitoring/              # HAProxy, Envoy, OTel Collector, Prometheus configs + alert rules, Grafana dashboards
├── scripts/                 # Phase 2/3/4/5/6/7 deployment and automated validation runners
├── synthetic/               # Synthetic L3 router & L4 firewall Python flow/ACL simulators
├── .env.example             # Pinned image versions & non-secret template defaults
└── docker-compose.yml       # Local multi-hop Docker Compose stack (host ports 2xxxx)
```

---

## Cleanup & Destructive Warnings

```bash
# Local Docker Compose stop (preserves named volumes)
docker compose down

# K3s application namespace teardown (only AFTER evaluation concludes)
sudo kubectl delete namespace deloitte-tx-obs
```

- **Destructive Warnings:**
  - `docker compose down -v` deletes local Prometheus TSDB and Grafana persistent volumes; never use `-v` while preserving evidence.
  - Keep both AWS `m7i-flex.large` EC2 instances and Elastic IPs running until assessment review finishes; terminating EC2 instances or deleting `deloitte-tx-obs` removes the live K3s cluster and `local-path` PVCs.
