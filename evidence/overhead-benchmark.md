# Telemetry Overhead Benchmark — Enabled vs. Disabled

- **Workload:** `python generator/tx_generator.py --target http://127.0.0.1:28080/api/tx --mode normal --concurrency 4 --total-requests 100 --requests-per-conn 10 --timeout 3.0` (`100` HTTP/1.1 requests, `4` concurrent workers, `10` requests/keep-alive socket, full 7-hop path)
- **Conditions Compared:**
  - **Telemetry ON:** `ENABLE_OTEL_AGENT=true` on Tomcat (`v2.8.0`) + Envoy OTLP tracing + `obs-otel-collector` running + Prometheus `5s` scraping.
  - **OTel OFF Baseline:** `ENABLE_OTEL_AGENT=false` on Tomcat + `obs-otel-collector` stopped (note: HTTP proxies Envoy/HAProxy/Router/FW remained on-path; Envoy still wrote local access logs).

## Measured Results
| Metric | OTel Agent + Collector OFF | Full Telemetry ON | Measured Delta |
| :--- | :--- | :--- | :--- |
| Requests / Success | `100` / `100` | `100` / `100` | `0` failed |
| Avg Latency (ms) | `5.715` | `13.051` | `+7.336 ms` |
| P50 Latency (ms) | `4.42` | `4.634` | `+0.214 ms` |
| P95 Latency (ms) | `15.142` | `67.065` | `+51.923 ms` |
| P99 Latency (ms) | `17.779` | `76.023` | `+58.244 ms` |

## Container CPU & Memory Snapshot (`docker stats --no-stream`)
### Full Telemetry ON
```text
obs-synthetic-router	0.00%	18.71MiB / 96MiB
obs-synthetic-firewall	0.07%	20.62MiB / 96MiB
obs-haproxy-l4	0.13%	11.66MiB / 96MiB
obs-envoy-l7	0.68%	17.8MiB / 192MiB
obs-tomcat-app	0.21%	256.8MiB / 512MiB
obs-otel-collector	0.22%	51.93MiB / 256MiB
obs-correlator	0.02%	17.77MiB / 128MiB
obs-prometheus	0.41%	68.94MiB / 256MiB
obs-grafana	0.08%	44.95MiB / 256MiB
```

### OTel OFF Tomcat + Proxies
```text
obs-tomcat-nootel-tmp	0.83%	110.9MiB / 7.46GiB
obs-envoy-l7	0.67%	18.22MiB / 192MiB
obs-haproxy-l4	0.17%	11.94MiB / 96MiB
```
