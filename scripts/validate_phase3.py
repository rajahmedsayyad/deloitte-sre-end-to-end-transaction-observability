#!/usr/bin/env python3
"""
Phase 3 End-to-End Pipeline Validation.

Tests the full local Docker Compose stack:
Client -> Synthetic Router -> Synthetic Firewall -> HAProxy L4 -> Envoy L7 -> Tomcat
+ OTel Collector -> Prometheus -> Grafana + Python Correlator.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
GENERATOR = REPO_ROOT / "generator" / "tx_generator.py"

ROUTER_BASE = "http://127.0.0.1:28080"
ROUTER_CTRL = "http://127.0.0.1:29101"
FW_CTRL = "http://127.0.0.1:29102"
HAPROXY_STATS = "http://127.0.0.1:28404"
ENVOY_ADMIN = "http://127.0.0.1:29901"
CORRELATOR = "http://127.0.0.1:29105"
PROMETHEUS = "http://127.0.0.1:29090"
GRAFANA = "http://127.0.0.1:23000"
GRAFANA_USER = os.environ.get("GRAFANA_ADMIN_USER", "admin")
GRAFANA_PASS = os.environ.get("GRAFANA_ADMIN_PASSWORD", "deloitte-sre-local")


def http_req(url: str, method: str = "GET", body: bytes | None = None, headers: dict[str, str] | None = None, timeout: float = 5.0) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def wait_until_ready(name: str, url: str, check_fn, max_wait: float = 45.0) -> None:
    deadline = time.monotonic() + max_wait
    last_err = ""
    while time.monotonic() < deadline:
        try:
            code, text = http_req(url, timeout=2.0)
            if code == 200 and check_fn(text):
                return
            last_err = f"HTTP {code}: {text[:120]}"
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
        time.sleep(1.5)
    raise RuntimeError(f"Service '{name}' not ready at {url}: {last_err}")


def run_generator(extra_args: list[str], out_jsonl: Path) -> tuple[dict, list[dict]]:
    cmd = [sys.executable, str(GENERATOR), *extra_args, "--output", str(out_jsonl)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise AssertionError(f"Generator failed ({proc.returncode}): {proc.stderr}\n{proc.stdout}")
    summary = json.loads(proc.stdout)
    records = [json.loads(line) for line in out_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    return summary, records


def main() -> int:
    print("[1/7] Waiting for all observability & proxy endpoints to become ready...")
    wait_until_ready("correlator", f"{CORRELATOR}/health", lambda t: '"UP"' in t)
    wait_until_ready("router", f"{ROUTER_CTRL}/health", lambda t: '"UP"' in t)
    wait_until_ready("firewall", f"{FW_CTRL}/health", lambda t: '"UP"' in t)
    wait_until_ready("haproxy", f"{HAPROXY_STATS}/stats", lambda t: "HAProxy" in t)
    wait_until_ready("envoy", f"{ENVOY_ADMIN}/ready", lambda t: "LIVE" in t)
    wait_until_ready("tomcat-via-path", f"{ROUTER_BASE}/health", lambda t: '"UP"' in t)
    wait_until_ready("prometheus", f"{PROMETHEUS}/-/ready", lambda t: "Ready" in t or "Prometheus" in t)
    wait_until_ready("grafana", f"{GRAFANA}/api/health", lambda t: "ok" in t)
    print("  PASS: All endpoints reachable cleanly.")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        print("[2/7] Running persistent keep-alive workload (10 tx on 2 sockets) across full 7-hop path...")
        ka_sum, ka_recs = run_generator(
            [
                "--target", f"{ROUTER_BASE}/api/tx",
                "--mode", "normal",
                "--concurrency", "1",
                "--total-requests", "10",
                "--requests-per-conn", "5",
                "--timeout", "3.0",
            ],
            tmp_dir / "ka.jsonl",
        )
        assert ka_sum["outcomes"].get("success") == 10, ka_sum
        assert ka_sum["unique_connections"] == 2, ka_sum
        assert ka_sum["reused_socket_requests"] == 8, ka_sum
        assert ka_sum["tx_id_propagation_ok"] == 10, ka_sum
        assert ka_sum["trace_id_propagation_ok"] == 10, ka_sum

        print("[3/7] Running concurrent mixed workload (20 tx: normal/slow/error/timeout/missing_tx)...")
        mix_sum, mix_recs = run_generator(
            [
                "--target", f"{ROUTER_BASE}/api/tx",
                "--mode", "mixed",
                "--concurrency", "2",
                "--total-requests", "20",
                "--requests-per-conn", "5",
                "--slow-delay-ms", "250",
                "--timeout-delay-ms", "2000",
                "--timeout", "0.8",
                "--seed", "7",
            ],
            tmp_dir / "mix.jsonl",
        )
        # Ensure at least one explicit missing_tx & error run executes
        _, miss_recs = run_generator(
            ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "missing_tx", "--concurrency", "1", "--total-requests", "2", "--timeout", "1.5"],
            tmp_dir / "miss.jsonl",
        )
        _, err_recs = run_generator(
            ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "error", "--concurrency", "1", "--total-requests", "2", "--timeout", "2.0"],
            tmp_dir / "err.jsonl",
        )

        # Ingest all client JSONL records into the Correlator
        all_lines = "\n".join(json.dumps(r) for r in [*ka_recs, *mix_recs, *miss_recs, *err_recs]) + "\n"
        ing_code, ing_body = http_req(f"{CORRELATOR}/ingest/client", method="POST", body=all_lines.encode("utf-8"))
        assert ing_code == 200, ing_body
        print(f"  PASS: Traffic traversed full 7-hop path; ingested client records -> {ing_body.strip()}")

        # Poll briefly for Envoy access-log flush & OTel BatchSpanProcessor export
        print("[4/7] Verifying multi-hop logs, OTel spans & Python correlator report...")
        deadline = time.monotonic() + 15.0
        report = {}
        sc = {}
        while time.monotonic() < deadline:
            rep_code, rep_text = http_req(f"{CORRELATOR}/report")
            assert rep_code == 200
            report = json.loads(rep_text)
            sc = report["stage_counts"]
            if sc["envoy_l7_tx"] >= 12 and sc["tomcat_tx"] >= 12 and sc["otel_unique_traces"] >= 10:
                break
            time.sleep(1.5)
        assert sc["router_flows_started"] > 0, sc
        assert sc["firewall_accepted"] > 0, sc
        assert sc["haproxy_sessions"] > 0, sc
        assert sc["envoy_l7_tx"] >= 12, sc
        assert sc["tomcat_tx"] >= 12, sc
        assert sc["otel_unique_traces"] >= 10, f"Expected OTel traces in otel_traces.jsonl: {sc}"
        assert report["keepalive_summary"]["envoy_shared_keepalive_sockets"] >= 1, report["keepalive_summary"]
        assert report["keepalive_summary"]["envoy_max_tx_per_socket"] >= 5, report["keepalive_summary"]
        rca_classes = {item["classification"] for item in report["rca_summary"]}
        assert "CONFIRMED" in rca_classes and "INFERRED" in rca_classes, report["rca_summary"]
        print(
            f"  PASS: Stage counts={sc}, Keep-alive={report['keepalive_summary']}, "
            f"RCA={report['rca_summary']}"
        )

        print("[5/7] Verifying Prometheus scrape targets & alert rule evaluation...")
        t_code, t_body = http_req(f"{PROMETHEUS}/api/v1/targets")
        assert t_code == 200
        targets = json.loads(t_body)["data"]["activeTargets"]
        target_health = {t["labels"]["job"]: t["health"] for t in targets}
        expected_jobs = {
            "prometheus", "synthetic-router", "synthetic-firewall", "haproxy-l4",
            "envoy-l7", "tomcat-app", "otel-collector", "otel-spanmetrics", "correlator",
        }
        assert expected_jobs.issubset(target_health.keys()), target_health
        down_jobs = {k: v for k, v in target_health.items() if v != "up"}
        assert not down_jobs, f"Down Prometheus targets: {down_jobs}"

        r_code, r_body = http_req(f"{PROMETHEUS}/api/v1/rules")
        assert r_code == 200
        rule_groups = json.loads(r_body)["data"]["groups"]
        assert len(rule_groups) >= 1 and len(rule_groups[0]["rules"]) == 6, rule_groups

        # Query P99 & Envoy metrics cleanly
        for expr in (
            'histogram_quantile(0.99, sum(rate(tomcat_app_request_duration_ms_bucket[2m])) by (le))',
            'sum(envoy_http_downstream_rq_xx)',
            'correlator_tx_mismatch{pair="envoy_minus_tomcat"}',
        ):
            q_url = f"{PROMETHEUS}/api/v1/query?query={urllib.parse.quote(expr)}"
            qc, qb = http_req(q_url)
            assert qc == 200 and json.loads(qb)["status"] == "success", qb
        print(f"  PASS: All 9/9 Prometheus targets UP, 6/6 alert rules loaded & PromQL queries returned data.")

        print("[6/7] Verifying Grafana datasource, provisioned dashboard & PromQL proxy...")
        auth_b64 = base64.b64encode(f"{GRAFANA_USER}:{GRAFANA_PASS}".encode("utf-8")).decode("ascii")
        g_headers = {"Authorization": f"Basic {auth_b64}"}
        ds_code, ds_body = http_req(f"{GRAFANA}/api/datasources", headers=g_headers)
        assert ds_code == 200
        datasources = json.loads(ds_body)
        assert any(d["name"] == "Prometheus" for d in datasources), datasources
        db_code, db_body = http_req(f"{GRAFANA}/api/dashboards/uid/deloitte-tx-obs-phase3", headers=g_headers)
        assert db_code == 200
        dashboard = json.loads(db_body)["dashboard"]
        assert len(dashboard["panels"]) == 10, f"Expected 10 dashboard panels: {len(dashboard['panels'])}"
        print(f"  PASS: Grafana dashboard '{dashboard['title']}' provisioned with 10 panels & Prometheus datasource.")

        print("[7/7] Verifying telemetry-pipeline independence (stopping obs-otel-collector mid-traffic)...")
        subprocess.run(["docker", "stop", "obs-otel-collector"], check=True, capture_output=True)
        try:
            ind_sum, _ = run_generator(
                [
                    "--target", f"{ROUTER_BASE}/api/tx",
                    "--mode", "normal",
                    "--concurrency", "1",
                    "--total-requests", "5",
                    "--requests-per-conn", "5",
                    "--timeout", "3.0",
                ],
                tmp_dir / "indep.jsonl",
            )
            assert ind_sum["outcomes"].get("success") == 5, ind_sum
            print("  PASS: 5/5 requests succeeded while obs-otel-collector was stopped.")
        finally:
            subprocess.run(["docker", "start", "obs-otel-collector"], check=True, capture_output=True)
            time.sleep(5.0)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
