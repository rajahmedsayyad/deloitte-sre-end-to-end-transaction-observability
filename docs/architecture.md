# Architecture — End-to-End Transaction Observability

## 1. End-to-End Request & Telemetry Architecture (AWS K3s Multi-Node Topology)

Deployed in namespace `deloitte-tx-obs` across two Ubuntu 24.04 `m7i-flex.large` EC2 nodes in `ap-south-1`:
- **`k3s-server` (`ap-south-1a`):** K3s control plane + data/monitoring workloads (`prometheus-pvc` pinned here).
- **`k3s-agent` (`ap-south-1b`):** K3s worker node (`grafana-pvc` pinned here).

```mermaid
flowchart LR
    Client["Python Tx Generator<br/>(HTTP/1.1 Keep-Alive)<br/>X-Request-ID + traceparent"] -->|SSH Tunnel :38080| Router

    subgraph K3s ["AWS K3s Cluster (ap-south-1a & ap-south-1b, ns: deloitte-tx-obs)"]
        Router["synthetic-router x2<br/>Simulated L3 Router<br/>+ flow JSON / :9101"]
        FW["synthetic-firewall x2<br/>Simulated Firewall<br/>+ ACL/drop JSON / :9102"]
        HAProxy["haproxy-l4 x2<br/>L4 TCP Proxy :18080<br/>+ syslog / :8404"]
        Envoy["envoy-l7 x2<br/>Envoy L7 HTTP Proxy :8080<br/>+ access JSON / OTel / :9901"]
        Tomcat["tomcat-app x2<br/>Tomcat 10 App :8080<br/>+ OTel Java Agent / :9464"]

        OTel["otel-collector x1<br/>OTel Collector :4317/:4318/:8889"]
        Prom["prometheus x1<br/>Pod SD (19 Targets) + Rules<br/>(local-path PVC, Recreate)"]
        Corr["correlator x1<br/>Python Reconciliation Engine<br/>UDP :5514 + HTTP :9105"]
        Graf["grafana x1<br/>Dashboards (Phase 3 & Phase 5)<br/>(local-path PVC on k3s-agent)"]
    end

    Router --> FW --> HAProxy --> Envoy --> Tomcat
    Router -.->|log_shipper| Corr
    FW -.->|log_shipper| Corr
    HAProxy -.->|UDP syslog| Corr
    Envoy -.->|log_shipper| Corr
    Tomcat -.->|log_shipper| Corr
    Envoy -.->|OTLP gRPC| OTel
    Tomcat -.->|OTLP| OTel
    OTel -.->|tx spans| Corr
    Prom -->|scrapes 19 targets| Router
    Prom -->|scrapes| FW
    Prom -->|scrapes| HAProxy
    Prom -->|scrapes| Envoy
    Prom -->|scrapes| Tomcat
    Prom -->|scrapes| OTel
    Prom -->|scrapes| Corr
    Graf -->|PromQL| Prom
```

## 2. Two-Track Correlation Design (Connection vs. Transaction)

1. **L3 / L4 Connection Telemetry (Per-Socket):** `synthetic-router`, `synthetic-firewall`, and `haproxy-l4` cannot inspect encrypted/application headers (`X-Request-ID`) at TCP layer, so they emit socket 5-tuple, TCP handshake, duration, drop/reject, and SNAT source/destination records.
2. **L7 Transaction & Trace Telemetry (Per-Request):** `envoy-l7` and `tomcat-app` (plus OpenTelemetry spans) propagate and log `X-Request-ID` and W3C `traceparent` on every HTTP transaction.
3. **Why Keep-Alive Matters:** Verified live over K3s (`30` HTTP/1.1 transactions multiplexed across `6` persistent TCP sockets — `5` transactions/socket) with `envoy_minus_tomcat == 0` and `client_minus_envoy == 0`. Correlating solely by socket connection count would falsely flag 24 missing transactions; reconciliation joins L7 IDs directly and uses L4 socket counts/errors as supporting RCA (`CONFIRMED` vs `INFERRED` vs `UNKNOWN`).

## 3. High Availability & Resilience Design (Phase 7)
- **Spread Data Plane:** `tomcat-app`, `envoy-l7`, `haproxy-l4`, `synthetic-firewall`, and `synthetic-router` each run `2` replicas across `k3s-server` and `k3s-agent` using `topologySpreadConstraints` with `matchLabelKeys: [pod-template-hash]` (avoiding rolling-update `Terminating` skew traps), preferred `podAntiAffinity`, and `PodDisruptionBudget` (`minAvailable: 1`).
- **Prometheus Service Discovery:** Scrape jobs use `kubernetes_sd_configs` (`role: pod`) so pod IP changes during restarts or node failovers are automatically discovered across all `19` targets (`tomcat-app`, `envoy-l7`, `haproxy-l4`, `synthetic-firewall`, `synthetic-router`, `node-exporter`, `kubernetes-cadvisor`, `kube-state-metrics`, `otel-collector`, `otel-spanmetrics`, `correlator`, `prometheus`).
- **Stateful Singletons:** `prometheus` and `grafana` use `strategy: type: Recreate` because K3s `local-path` PVCs are single-writer `ReadWriteOnce`.
- **Failure Isolation:** Blocking or stopping `otel-collector`, `prometheus`, or `correlator` never blocks `/api/tx` business responses.
