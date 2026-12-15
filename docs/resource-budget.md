# Resource Budget & Measured Footprint (`Ubuntu 24.04 + AWS K3s`)

Initial target host assumption: **1 × AWS M-family instance** (`m6i.large` or `m7i-flex.large`: **2 vCPU, 8 GiB RAM, 30 GB EBS `gp3`**) in `ap-south-1`. In Phases 5–7, the cluster expanded cleanly to **2 × `m7i-flex.large` nodes** (`k3s-server` in `ap-south-1a` and `k3s-agent` in `ap-south-1b`) to test multi-node K3s failover and pod spread.

---

## 1. Memory & CPU Allocation Budget (Total Physical RAM: `8,192 MiB`)

| Component | Purpose | Planned Mem Limit | Expected Active RSS | CPU Limit | Priority |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Ubuntu 24.04 OS + systemd + journald** | Host OS & Linux netfilter/conntrack | — | `~500 MiB` | `0.20` | Required |
| **K3s Server (`--disable=traefik`)** | Single-node Kubernetes control plane + Flannel + CoreDNS | — | `~650 MiB` | `0.35` | Required |
| **Tomcat Pod + OTel Java Agent + JMX** | Target Java app (`-Xms256m -Xmx512m`) | `1,024 MiB` | `~600–800 MiB` | `0.50` | Required |
| **HAProxy L4 (`mode tcp`)** | Simulated Physical L4 LB + SNAT + `:8404/metrics` | `128 MiB` | `~25 MiB` | `0.15` | Required |
| **Software L7 LB (`NGINX` or `Envoy`)** | L7 boundary injecting `X-Request-ID` & `traceparent` | `192 MiB` | `~50–100 MiB` | `0.20` | Required |
| **Synthetic Router / FW Emitter** | Netfilter/flow/syslog simulation scripts | `96 MiB` | `~35 MiB` | `0.10` | Required |
| **`node_exporter` + `kube-state-metrics`** | K3s node & pod health metrics | `160 MiB` | `~70 MiB` | `0.10` | Required |
| **Vector (or Fluent Bit)** | Out-of-band log/syslog/flow shipper | `128 MiB` | `~50 MiB` | `0.15` | Required |
| **OpenTelemetry Collector** | Async OTLP trace/metric pipeline (`memory_limiter`) | `256 MiB` | `~120–180 MiB` | `0.20` | Required |
| **Prometheus (24h retention)** | Metrics storage & threshold/anomaly alert rules | `768 MiB` | `~350–550 MiB` | `0.30` | Required |
| **Grafana (`11.1.0`)** | Unified L4 + L7 observability dashboard | `256 MiB` | `~100–160 MiB` | `0.15` | Required |
| **Python Correlation & Reconciler** | L4 5-tuple <-> L7 `X-Request-ID` join + RCA engine | `128 MiB` | `~50–80 MiB` | `0.15` | Required |
| **Grafana Loki (single-binary)** | Central indexed FW/LB/Tomcat logs | `384 MiB` | `~200–300 MiB` | `0.20` | Medium |
| **Grafana Tempo (single-binary)** | Distributed trace backend (`traceparent` spans) | `384 MiB` | `~180–280 MiB` | `0.20` | Medium |
| **Estimated Steady-State Total** | **All components running together** | **~3.8 GiB limits** | **`~3.0–3.8 GiB` RSS** | **~2.0 vCPU shared** | **Fits 8 GiB with ~4 GiB headroom** |

---

## 2. Components Omitted / Deferred on 8 GiB (and Why)

1. **Omitted — Cilium Hubble (eBPF CNI replacement):**
   - Running full Cilium + Hubble + Relay on top of K3s on a 2 vCPU / 8 GiB node adds `~600–900 MiB` RAM and higher CPU overhead, and requires disabling K3s default Flannel.
   - **Pragmatic Replacement:** Keep lightweight K3s Flannel + `conntrack` / `node_exporter` / `iptables` logging locally, and document Cilium Hubble as the proposed production EKS CNI telemetry layer.
2. **Omitted — Elasticsearch / OpenSearch + Logstash + Kafka:**
   - A JVM-based ELK/OpenSearch stack alone demands `4–8 GiB` RAM, which would immediately OOM-kill Tomcat or Prometheus on an 8 GiB VM.
   - **Pragmatic Replacement:** `Vector` + `Grafana Loki` (single-binary mode, `24h` chunk retention) uses ~10× less RAM.
3. **Optional Deferral / Fallback if CPU/RAM Spikes — Grafana Tempo:**
   - If concurrent load generation pushes 2 vCPU above 85% or RSS climbs, **Tempo** can be omitted first while preserving `trace_id` / `span_id` inside `OTel Collector` file/Loki JSON logs (`384 MiB` saved immediately).
4. **Add Later (If Moving to Production):**
   - Multi-node EKS (`m6i.xlarge`+), Cilium Hubble eBPF, HA Prometheus/Mimir, Alertmanager + PagerDuty/Slack receivers, and hardware `GoFlow2` + `snmp_exporter`.

---

## 3. Actual Measured Two-Node AWS K3s Footprint (Phase 7)

Observed via `kubectl top nodes` and `kubectl top pods -n deloitte-tx-obs` on the live `m7i-flex.large` pair (`v1.37.3+k3s1`, Ubuntu 24.04):
- **`k3s-server` (`ap-south-1a`):** `91m` CPU (`4%`), `1,569 MiB` RAM (`20%`)
- **`k3s-agent` (`ap-south-1b`):** `43m` CPU (`2%`), `823 MiB` RAM (`10%`)
- **Spread Data-Plane Pods (x2 each):** `tomcat-app` (`236 MiB` × 2), `synthetic-router` (`29 MiB` × 2), `synthetic-firewall` (`29 MiB` × 2), `envoy-l7` (`26 MiB` × 2), `haproxy-l4` (`7 MiB` × 2), `node-exporter` (`9 MiB` / `8 MiB`).
- **Singletons:** `prometheus` (`136 MiB`), `otel-collector` (`69 MiB`), `grafana` (`54 MiB`), `correlator` (`39 MiB` normal; requires bounded log rotation because unbounded `emptyDir` growth caused `OOMKilled` at `192 MiB` after >6h), `kube-state-metrics` (`12 MiB`).

## 4. Measured Telemetry Overhead (`evidence/overhead-benchmark.md`)

On `100` HTTP/1.1 requests (`concurrency=4`, `10` requests/keep-alive socket) comparing OTel Agent + Collector OFF vs Full Telemetry ON:
- Success rate: `100/100` in both cases (`0` failures).
- Average latency: `5.715 ms` (OFF) vs `13.051 ms` (ON), `+7.336 ms` delta (`P50 +0.214 ms`, `P99 17.779 ms -> 76.023 ms` in local Docker Compose).
