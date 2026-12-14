# Kubernetes (K3s) Manifests (`k8s/`)

Production-oriented manifests targeting the temporary two-node `m7i-flex.large` (`2` vCPU, `8 GiB` RAM) K3s cluster in `ap-south-1` (`k3s-server` in `ap-south-1a`, `k3s-agent` in `ap-south-1b`).

## Manifest Inventory
1. `00-namespace-storage.yaml` — `deloitte-tx-obs` namespace and `local-path` RWO PVCs (`prometheus-pvc` 2 GiB, `grafana-pvc` 1 GiB).
2. `01-correlator.yaml` — Python L4/L7 correlator (`ClusterIP 10.43.200.20` for HTTP `:9105` and HAProxy UDP syslog `:5514`).
3. `02-otel-collector.yaml` — OTel Collector Contrib `0.111.0` (`spanmetrics` + JSONL file exporter + async `otel-log-shipper` sidecar).
4. `03-tomcat-app.yaml` — `2` Tomcat replicas (`docker.io/library/deloitte-obs-tomcat:phase2`) spread across nodes via `topologySpreadConstraints` (`whenUnsatisfiable: ScheduleAnyway`) + `preferredDuringSchedulingIgnoredDuringExecution` anti-affinity, readiness/liveness probes, and async `tomcat-log-shipper` sidecars.
5. `04-proxies-network.yaml` — Envoy `v1.31.2` (L7), HAProxy `2.9.9-alpine` (L4 `mode tcp`), Synthetic Firewall, and Synthetic Router (internal `ClusterIP` Services, accessed via SSH tunnel only).
6. `05-prometheus.yaml` — Prometheus `v2.53.0` with read-only K8s RBAC scraping both Tomcat pods individually, all network/proxy targets, OTel Collector, Correlator, `node-exporter`, `kube-state-metrics`, and kubelet `cAdvisor`.
7. `06-grafana.yaml` — Grafana `11.1.0` with PVC persistence and provisioned `tx-observability-overview.json` + `k8s-cluster-observability.json` dashboards (`grafana-admin-secret`).
8. `07-kube-metrics.yaml` — `node-exporter` (`v1.8.2`) DaemonSet and `kube-state-metrics` (`v2.13.0`) Deployment.

## Image Strategy & Security Boundaries
- Custom Tomcat image `deloitte-obs-tomcat:phase2` is imported directly via `k3s ctr images import` on both nodes (no paid ECR repository or registry credentials stored in repo/cluster).
- Upstream CNCF/proxy images use pinned tags directly from DockerHub / `registry.k8s.io` (zero `:latest` tags).
- Control plane API (`6443`) remains restricted strictly to private node IPs; Prometheus, Grafana, and ingress are never exposed publicly (`ClusterIP` + SSH local port-forwarding).
