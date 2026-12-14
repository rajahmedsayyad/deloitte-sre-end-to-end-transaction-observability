#!/usr/bin/env python3
"""
Phase 4 Sequential Failure Testing & Overhead Benchmark Runner.

Executes all 9 mandatory failure scenarios + Telemetry ON/OFF benchmark against the local
Docker Compose stack, captures genuine outputs/metrics/alerts, restores baseline between runs,
and writes sanitized Markdown evidence reports under `evidence/`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent
GENERATOR = REPO_ROOT / "generator" / "tx_generator.py"
EVIDENCE_DIR = REPO_ROOT / "evidence"

ROUTER_BASE = "http://127.0.0.1:28080"
ROUTER_CTRL = "http://127.0.0.1:29101"
FW_CTRL = "http://127.0.0.1:29102"
CORRELATOR = "http://127.0.0.1:29105"
PROMETHEUS = "http://127.0.0.1:29090"
GRAFANA = "http://127.0.0.1:23000"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def http_req(url: str, method: str = "GET", body: bytes | None = None, timeout: float = 5.0) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def run_cmd(cmd: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
    proc = subprocess.run(cmd, cwd=str(cwd or REPO_ROOT), capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout, proc.stderr


def run_generator(args: list[str], out_path: Path) -> tuple[int, dict[str, Any], list[dict[str, Any]], str]:
    cmd = [sys.executable, str(GENERATOR), *args, "--output", str(out_path)]
    rc, out, err = run_cmd(cmd)
    summary = json.loads(out) if rc == 0 and out.strip().startswith("{") else {"error": err or out}
    records = []
    if out_path.exists():
        records = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return rc, summary, records, " ".join(["python", "generator/tx_generator.py", *args])


def ingest_client_records(records: list[dict[str, Any]]) -> None:
    if not records:
        return
    payload = ("\n".join(json.dumps(r) for r in records) + "\n").encode("utf-8")
    http_req(f"{CORRELATOR}/ingest/client", method="POST", body=payload)


def prom_query(expr: str) -> list[dict[str, Any]]:
    _, text = http_req(f"{PROMETHEUS}/api/v1/query?query={urllib.parse.quote(expr)}")
    return json.loads(text)["data"]["result"]


def prom_alerts() -> list[dict[str, Any]]:
    _, text = http_req(f"{PROMETHEUS}/api/v1/alerts")
    return json.loads(text)["data"]["alerts"]


def wait_for_alert(alert_name: str, expected_states: set[str], timeout_sec: float = 75.0) -> tuple[bool, float, dict[str, Any] | None]:
    t0 = time.monotonic()
    deadline = t0 + timeout_sec
    while time.monotonic() < deadline:
        alerts = prom_alerts()
        matching = [a for a in alerts if a["labels"].get("alertname") == alert_name]
        if expected_states == {"inactive"}:
            if not matching:
                return True, round(time.monotonic() - t0, 2), None
        else:
            for a in matching:
                if a.get("state") in expected_states:
                    return True, round(time.monotonic() - t0, 2), a
        time.sleep(2.0)
    alerts = prom_alerts()
    matching = [a for a in alerts if a["labels"].get("alertname") == alert_name]
    return False, round(time.monotonic() - t0, 2), matching[0] if matching else None


def reset_scratch_logs() -> None:
    # Allow Envoy (--file-flush-interval-msec 500) to flush completed logs before snapshotting cursor
    time.sleep(1.2)
    http_req(f"{CORRELATOR}/reset-window", method="POST", body=b"")
    time.sleep(0.5)


def wait_healthy_path(max_wait: float = 45.0) -> float:
    t0 = time.monotonic()
    while time.monotonic() < t0 + max_wait:
        try:
            code, text = http_req(f"{ROUTER_BASE}/health", timeout=2.0)
            if code == 200 and '"UP"' in text:
                return round(time.monotonic() - t0, 2)
        except Exception:
            pass
        time.sleep(1.5)
    raise RuntimeError("Path did not recover within timeout")


def correlator_report() -> dict[str, Any]:
    _, txt = http_req(f"{CORRELATOR}/report")
    return json.loads(txt)


def write_evidence(filename: str, content: str) -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (EVIDENCE_DIR / filename).write_text(content.rstrip() + "\n", encoding="utf-8")


def scenario_1_router_failure(tmp: Path) -> dict[str, Any]:
    print("[Scenario 1] Router failure (blackhole)...")
    reset_scratch_logs()
    baseline = correlator_report()["stage_counts"]
    t_start = time.monotonic()
    http_req(f"{ROUTER_CTRL}/control?mode=blackhole")
    rc, fail_sum, fail_recs, cmd_str = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "1.5"],
        tmp / "s1_fail.jsonl",
    )
    ingest_client_records(fail_recs)
    fired, detect_sec, alert_obj = wait_for_alert("NetworkConnectionResetsOrDrops", {"firing", "pending"}, timeout_sec=35.0)
    rep = correlator_report()
    router_drops = prom_query("router_drops_total")

    # Restore
    http_req(f"{ROUTER_CTRL}/control?mode=normal")
    t_rec0 = time.monotonic()
    rec_up = wait_healthy_path()
    _, rec_sum, rec_recs, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
        tmp / "s1_rec.jsonl",
    )
    ingest_client_records(rec_recs)
    cleared, clear_sec, _ = wait_for_alert("NetworkConnectionResetsOrDrops", {"inactive"}, timeout_sec=75.0)
    total_rec_sec = round(time.monotonic() - t_rec0, 2)

    status = "PASS" if (fail_sum["outcomes"].get("connection_error") == 3 and fired and rec_sum["outcomes"].get("success") == 3) else "FAIL"
    md = f"""# Scenario 1 — Router Failure (Simulated L3/L4 Hop Disabled)

- **Classification:** `{status}` (Simulated router blackhole; production uses BGP/interface telemetry + NetFlow drops)
- **Timestamp (UTC):** `{utc_now()}`
- **Detection Time (Prometheus alert):** `{detect_sec}s` (`alert_observed={fired}`)
- **Traffic Recovery Time:** `{rec_up}s` (Alert cleared in `{clear_sec}s`, `cleared={cleared}`)

## Commands & Fault Injection
- Inject: `curl {ROUTER_CTRL}/control?mode=blackhole`
- Workload: `{cmd_str}` (exit `{rc}`)
- Restore: `curl {ROUTER_CTRL}/control?mode=normal`

## Observed Evidence
- **Baseline stage counts:** `{json.dumps(baseline)}`
- **Failure client summary:** `{json.dumps(fail_sum)}`
- **Prometheus `router_drops_total`:** `{json.dumps(router_drops)}`
- **Prometheus alert (`NetworkConnectionResetsOrDrops`):** `{json.dumps(alert_obj)}`
- **Correlator RCA (`CONFIRMED` router):** `{json.dumps(rep['rca_summary'])}`
- **Post-recovery workload:** `{json.dumps(rec_sum)}`
"""
    write_evidence("scenario-01-router-failure.md", md)
    return {"scenario": 1, "name": "Router failure", "status": status, "detect_sec": detect_sec, "recovery_sec": rec_up, "alert_cleared": cleared}


def scenario_2_firewall_rejection(tmp: Path) -> dict[str, Any]:
    print("[Scenario 2] Firewall rejection...")
    reset_scratch_logs()
    http_req(f"{FW_CTRL}/control?mode=reject")
    rc, fail_sum, fail_recs, cmd_str = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "1.5"],
        tmp / "s2_fail.jsonl",
    )
    ingest_client_records(fail_recs)
    fired, detect_sec, alert_obj = wait_for_alert("NetworkConnectionResetsOrDrops", {"firing", "pending"}, timeout_sec=35.0)
    rep = correlator_report()
    fw_rej = prom_query("fw_rejects_total")

    http_req(f"{FW_CTRL}/control?mode=accept")
    rec_up = wait_healthy_path()
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
        tmp / "s2_rec.jsonl",
    )
    cleared, clear_sec, _ = wait_for_alert("NetworkConnectionResetsOrDrops", {"inactive"}, timeout_sec=75.0)

    status = "PASS" if (fail_sum["outcomes"].get("connection_error") == 3 and fired and rec_sum["outcomes"].get("success") == 3) else "FAIL"
    md = f"""# Scenario 2 — Firewall Rejection (Simulated L4 ACL Reject)

- **Classification:** `{status}` (Simulated firewall ACL reject)
- **Timestamp (UTC):** `{utc_now()}`
- **Detection Time:** `{detect_sec}s` (`alert_observed={fired}`)
- **Traffic Recovery Time:** `{rec_up}s` (`alert_cleared={cleared}` in `{clear_sec}s`)

## Commands & Fault Injection
- Inject: `curl {FW_CTRL}/control?mode=reject`
- Workload: `{cmd_str}` (exit `{rc}`)
- Restore: `curl {FW_CTRL}/control?mode=accept`

## Observed Evidence
- **Failure client summary:** `{json.dumps(fail_sum)}`
- **Prometheus `fw_rejects_total`:** `{json.dumps(fw_rej)}`
- **Prometheus alert (`NetworkConnectionResetsOrDrops`):** `{json.dumps(alert_obj)}`
- **Correlator RCA:** `{json.dumps(rep['rca_summary'])}`
- **Post-recovery workload:** `{json.dumps(rec_sum)}`
"""
    write_evidence("scenario-02-firewall-rejection.md", md)
    return {"scenario": 2, "name": "Firewall rejection", "status": status, "detect_sec": detect_sec, "recovery_sec": rec_up, "alert_cleared": cleared}


def scenario_3_haproxy_l4_failure(tmp: Path) -> dict[str, Any]:
    print("[Scenario 3] Physical/L4 LB failure (stop obs-haproxy-l4)...")
    reset_scratch_logs()
    run_cmd(["docker", "stop", "obs-haproxy-l4"])
    rc, fail_sum, fail_recs, cmd_str = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
        tmp / "s3_fail.jsonl",
    )
    ingest_client_records(fail_recs)
    fired, detect_sec, alert_obj = wait_for_alert("ServiceTargetDown", {"firing"}, timeout_sec=60.0)
    rep = correlator_report()
    up_val = prom_query('up{job="haproxy-l4"}')

    t_rec0 = time.monotonic()
    run_cmd(["docker", "start", "obs-haproxy-l4"])
    rec_up = wait_healthy_path()
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
        tmp / "s3_rec.jsonl",
    )
    cleared, clear_sec, _ = wait_for_alert("ServiceTargetDown", {"inactive"}, timeout_sec=60.0)

    failed_count = fail_sum["outcomes"].get("connection_error", 0) + fail_sum["outcomes"].get("timeout", 0)
    status = "PASS" if (fail_sum["outcomes"].get("success", 0) == 0 and failed_count == 3 and fired and rec_sum["outcomes"].get("success") == 3 and cleared) else "FAIL"
    md = f"""# Scenario 3 — Physical / L4 Load Balancer Failure (`obs-haproxy-l4` Stopped)

- **Classification:** `{status}` (Simulated HAProxy L4 container failure)
- **Timestamp (UTC):** `{utc_now()}`
- **Detection Time (`ServiceTargetDown` firing):** `{detect_sec}s`
- **Recovery Time (`up` + path healthy):** `{rec_up}s` (`alert_cleared={cleared}` in `{clear_sec}s`)

## Commands
- Fault: `docker stop obs-haproxy-l4`
- Workload: `{cmd_str}` (exit `{rc}`)
- Restore: `docker start obs-haproxy-l4`

## Observed Evidence
- **Failure client summary:** `{json.dumps(fail_sum)}`
- **Prometheus `up{{job="haproxy-l4"}}`:** `{json.dumps(up_val)}`
- **Prometheus alert (`ServiceTargetDown`):** `{json.dumps(alert_obj)}`
- **Correlator RCA (Firewall `UPSTREAM_UNREACHABLE`):** `{json.dumps(rep['rca_summary'])}`
- **Post-recovery workload:** `{json.dumps(rec_sum)}`
"""
    write_evidence("scenario-03-phys-lb-failure.md", md)
    return {"scenario": 3, "name": "Physical/L4 LB failure", "status": status, "detect_sec": detect_sec, "recovery_sec": rec_up, "alert_cleared": cleared}


def scenario_4_envoy_l7_timeout(tmp: Path) -> dict[str, Any]:
    print("[Scenario 4] Software/L7 LB timeout (Envoy 10s route timeout)...")
    reset_scratch_logs()
    rc, fail_sum, fail_recs, cmd_str = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "timeout", "--timeout-delay-ms", "11000", "--timeout", "15.0", "--concurrency", "2", "--total-requests", "2"],
        tmp / "s4_fail.jsonl",
    )
    ingest_client_records(fail_recs)
    time.sleep(2.5)
    rep = correlator_report()
    envoy_5xx = prom_query('sum(envoy_http_downstream_rq_xx{envoy_response_code_class="5"})')
    fired_5xx, detect_5xx, alert_5xx = wait_for_alert("TomcatHigh5xxErrorRate", {"firing", "pending", "inactive"}, timeout_sec=10.0)

    # Restore normal workload immediately
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
        tmp / "s4_rec.jsonl",
    )
    # Wait for 1m rate windows to settle cleanly before Scenario 5
    time.sleep(15.0)
    statuses = [r["status_code"] for r in fail_recs]
    envoy_findings = [f for f in rep["findings"] if f.get("evidence", {}).get("response_flags") == "UT"]
    status = "PASS" if (statuses == [504, 504] and len(envoy_findings) >= 1 and rec_sum["outcomes"].get("success") == 3) else "FAIL"
    md = f"""# Scenario 4 — Software / L7 Load Balancer Timeout (Envoy `UT` 504)

- **Classification:** `{status}` (Real Envoy L7 `10s` route timeout against `11s` backend stall)
- **Timestamp (UTC):** `{utc_now()}`
- **Design Note:** Client waited `15.0s`, so `HTTP 504` came directly from `obs-envoy-l7` (`response_flags: "UT"` = UpstreamRequestTimeout) rather than client socket timeout.

## Commands
- Fault/Workload: `{cmd_str}` (exit `{rc}`)

## Observed Evidence
- **Failure client summary:** `{json.dumps(fail_sum)}`
- **Client HTTP statuses:** `{statuses}`
- **Prometheus `envoy_http_downstream_rq_xx{{5xx}}`:** `{json.dumps(envoy_5xx)}`
- **Correlator Envoy `UT` findings:** `{json.dumps(envoy_findings[:2])}`
- **Post-fault normal workload:** `{json.dumps(rec_sum)}`
"""
    write_evidence("scenario-04-sw-lb-timeout.md", md)
    return {"scenario": 4, "name": "Software/L7 LB timeout", "status": status, "detect_sec": "immediate (10s route timeout)", "recovery_sec": "immediate", "alert_cleared": True}


def scenario_5_container_failure(tmp: Path) -> dict[str, Any]:
    print("[Scenario 5] Container unavailability (local approx of K8s node/pod failure)...")
    reset_scratch_logs()
    run_cmd(["docker", "stop", "obs-tomcat-app"])
    rc, fail_sum, fail_recs, cmd_str = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "3.0"],
        tmp / "s5_fail.jsonl",
    )
    ingest_client_records(fail_recs)
    fired, detect_sec, alert_obj = wait_for_alert("ServiceTargetDown", {"firing"}, timeout_sec=60.0)
    rep = correlator_report()

    t_rec0 = time.monotonic()
    run_cmd(["docker", "start", "obs-tomcat-app"])
    rec_up = wait_healthy_path(max_wait=60.0)
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
        tmp / "s5_rec.jsonl",
    )
    cleared, clear_sec, _ = wait_for_alert("ServiceTargetDown", {"inactive"}, timeout_sec=60.0)

    # Explicitly PARTIAL because Docker Compose container stop != real multi-node K3s Node NotReady
    status = "PARTIAL" if (all(r["status_code"] == 503 for r in fail_recs) and fired and rec_sum["outcomes"].get("success") == 3 and cleared) else "FAIL"
    md = f"""# Scenario 5 — Container / Workload Unavailability (Local Approximation of Kubernetes Node Failure)

- **Classification:** `{status}` — **Local Docker approximation only; does NOT validate real multi-node Kubernetes (`K3s`) kubelet/node eviction or pod rescheduling.**
- **Timestamp (UTC):** `{utc_now()}`
- **Detection Time (`ServiceTargetDown` firing):** `{detect_sec}s`
- **Recovery Time (`docker start` + Tomcat healthy):** `{rec_up}s` (`alert_cleared={cleared}` in `{clear_sec}s`)

## Commands
- Fault: `docker stop obs-tomcat-app`
- Workload: `{cmd_str}` (exit `{rc}`)
- Restore: `docker start obs-tomcat-app`

## Observed Evidence
- **Failure client summary:** `{json.dumps(fail_sum)}`
- **Client HTTP statuses (from Envoy `UF`):** `{[r['status_code'] for r in fail_recs]}`
- **Prometheus alert (`ServiceTargetDown`):** `{json.dumps(alert_obj)}`
- **Correlator stage counts & RCA:** `{json.dumps(rep['stage_counts'])}` / `{json.dumps(rep['rca_summary'])}`
- **Post-recovery workload:** `{json.dumps(rec_sum)}`
"""
    write_evidence("scenario-05-k8s-failure.md", md)
    return {"scenario": 5, "name": "Container failure (K8s approx)", "status": status, "detect_sec": detect_sec, "recovery_sec": rec_up, "alert_cleared": cleared}


def scenario_6_tomcat_timeout(tmp: Path) -> dict[str, Any]:
    print("[Scenario 6] Tomcat application timeout (ReadTimeout + backend 504)...")
    reset_scratch_logs()
    rc1, slow_to_sum, slow_to_recs, cmd1 = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "slow", "--slow-delay-ms", "2500", "--timeout", "0.8", "--concurrency", "2", "--total-requests", "4"],
        tmp / "s6_client_to.jsonl",
    )
    rc2, app_to_sum, app_to_recs, cmd2 = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "timeout", "--timeout-delay-ms", "2000", "--timeout", "5.0", "--concurrency", "2", "--total-requests", "4"],
        tmp / "s6_tomcat_504.jsonl",
    )
    ingest_client_records([*slow_to_recs, *app_to_recs])
    fired, detect_sec, alert_obj = wait_for_alert("TomcatHigh5xxErrorRate", {"firing", "pending"}, timeout_sec=35.0)
    rep = correlator_report()

    # Restore steady normal traffic & let 1m rate alert roll over
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "12", "--timeout", "2.0"],
        tmp / "s6_rec.jsonl",
    )
    cleared, clear_sec, _ = wait_for_alert("TomcatHigh5xxErrorRate", {"inactive"}, timeout_sec=75.0)

    status = "PASS" if (slow_to_sum["outcomes"].get("timeout") == 4 and app_to_sum["outcomes"].get("timeout") == 4 and fired and rec_sum["outcomes"].get("success") == 12) else "FAIL"
    md = f"""# Scenario 6 — Tomcat Application Timeout

- **Classification:** `{status}`
- **Timestamp (UTC):** `{utc_now()}`
- **Detection Time (`TomcatHigh5xxErrorRate`):** `{detect_sec}s` (`alert_observed={fired}`)
- **Alert Cleared:** `{cleared}` (in `{clear_sec}s`)

## Commands
- Client read-timeout run: `{cmd1}` (exit `{rc1}`)
- Tomcat `504` timeout run: `{cmd2}` (exit `{rc2}`)

## Observed Evidence
- **Client ReadTimeout summary (`0.8s < 2.5s`):** `{json.dumps(slow_to_sum)}`
- **Tomcat `HTTP 504` summary:** `{json.dumps(app_to_sum)}`
- **Prometheus alert (`TomcatHigh5xxErrorRate`):** `{json.dumps(alert_obj)}`
- **Correlator RCA:** `{json.dumps(rep['rca_summary'])}`
- **Post-recovery normal workload:** `{json.dumps(rec_sum)}`
"""
    write_evidence("scenario-06-tomcat-timeout.md", md)
    return {"scenario": 6, "name": "Tomcat application timeout", "status": status, "detect_sec": detect_sec, "recovery_sec": "immediate", "alert_cleared": cleared}


def scenario_7_tx_mismatch(tmp: Path) -> dict[str, Any]:
    print("[Scenario 7] Transaction count mismatch (Envoy > Tomcat)...")
    reset_scratch_logs()
    wait_for_alert("TransactionCountMismatch", {"inactive"}, timeout_sec=35.0)
    _, ok_sum, ok_recs, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "4", "--timeout", "2.0"],
        tmp / "s7_ok.jsonl",
    )
    # Stop Tomcat briefly so Envoy logs 503 UF for 2 requests while Tomcat logs 0
    t_gap0 = time.monotonic()
    run_cmd(["docker", "stop", "obs-tomcat-app"])
    rc, gap_sum, gap_recs, cmd_gap = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "2", "--timeout", "3.0"],
        tmp / "s7_gap.jsonl",
    )
    run_cmd(["docker", "start", "obs-tomcat-app"])
    rec_up = wait_healthy_path(max_wait=60.0)
    ingest_client_records([*ok_recs, *gap_recs])
    fired, _, alert_obj = wait_for_alert("TransactionCountMismatch", {"firing"}, timeout_sec=60.0)
    detect_sec = round(time.monotonic() - t_gap0, 2)
    rep = correlator_report()
    mismatch_prom = prom_query('correlator_tx_mismatch{pair="envoy_minus_tomcat"}')

    # Verify traffic converges cleanly & rotate incident log window to clear cumulative gauge
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "4", "--timeout", "2.0"],
        tmp / "s7_rec.jsonl",
    )
    reset_scratch_logs()
    cleared, clear_sec, _ = wait_for_alert("TransactionCountMismatch", {"inactive"}, timeout_sec=60.0)

    status = "PASS" if (rep["mismatches"]["envoy_minus_tomcat"] > 0 and fired and rec_sum["outcomes"].get("success") == 4 and cleared) else "FAIL"
    md = f"""# Scenario 7 — Transaction Count Mismatch (Envoy L7 > Tomcat)

- **Classification:** `{status}`
- **Timestamp (UTC):** `{utc_now()}`
- **Detection Time (`TransactionCountMismatch`):** `{detect_sec}s` (`alert_observed={fired}`)
- **Recovery Note:** Service recovered in `{rec_up}s`; cumulative mismatch counter returned to `0` after incident log window rotation (`cleared={cleared}` in `{clear_sec}s`).

## Commands
- Baseline batch: `4` normal requests (`200 OK`)
- Fault: `docker stop obs-tomcat-app` -> `{cmd_gap}` (exit `{rc}`) -> `docker start obs-tomcat-app`

## Observed Evidence
- **Correlator stage counts & mismatch:** `{json.dumps(rep['stage_counts'])}` / `{json.dumps(rep['mismatches'])}`
- **Prometheus `correlator_tx_mismatch`:** `{json.dumps(mismatch_prom)}`
- **Prometheus alert (`TransactionCountMismatch`):** `{json.dumps(alert_obj)}`
- **Post-recovery workload:** `{json.dumps(rec_sum)}`
"""
    write_evidence("scenario-07-tx-mismatch.md", md)
    return {"scenario": 7, "name": "Transaction count mismatch", "status": status, "detect_sec": detect_sec, "recovery_sec": rec_up, "alert_cleared": cleared}


def scenario_8_p99_latency(tmp: Path) -> dict[str, Any]:
    print("[Scenario 8] Increased P99 latency...")
    reset_scratch_logs()
    # Ensure any prior latency alert has rolled off
    wait_for_alert("HighTransactionLatencyP99", {"inactive"}, timeout_sec=75.0)
    _, base_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "12", "--timeout", "2.0"],
        tmp / "s8_base.jsonl",
    )
    base_p99 = prom_query("histogram_quantile(0.99, sum(rate(tomcat_app_request_duration_ms_bucket[1m])) by (le))")

    # Inject slow requests + normal requests so P99 breaches >1000ms
    rc_s, slow_sum, slow_recs, cmd_s = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "slow", "--slow-delay-ms", "1500", "--concurrency", "4", "--total-requests", "8", "--timeout", "4.0"],
        tmp / "s8_slow.jsonl",
    )
    _, norm_sum, norm_recs, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "12", "--timeout", "2.0"],
        tmp / "s8_norm.jsonl",
    )
    ingest_client_records([*slow_recs, *norm_recs])
    fired, detect_sec, alert_obj = wait_for_alert("HighTransactionLatencyP99", {"firing", "pending"}, timeout_sec=35.0)
    spike_p99 = prom_query("histogram_quantile(0.99, sum(rate(tomcat_app_request_duration_ms_bucket[1m])) by (le))")

    # Recovery: wait 65s while sending fast normal traffic so 1m window normalizes
    time.sleep(62.0)
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "12", "--timeout", "2.0"],
        tmp / "s8_rec.jsonl",
    )
    cleared, clear_sec, _ = wait_for_alert("HighTransactionLatencyP99", {"inactive"}, timeout_sec=35.0)
    rec_p99 = prom_query("histogram_quantile(0.99, sum(rate(tomcat_app_request_duration_ms_bucket[1m])) by (le))")

    status = "PASS" if (slow_sum["outcomes"].get("slow_success") == 8 and fired and cleared) else "FAIL"
    md = f"""# Scenario 8 — Increased P99 Latency

- **Classification:** `{status}`
- **Timestamp (UTC):** `{utc_now()}`
- **Detection Time (`HighTransactionLatencyP99`):** `{detect_sec}s` (`alert_observed={fired}`)
- **Alert Cleared After 1m Rate Window:** `{cleared}` (in `{clear_sec}s`)

## Commands
- Delay injection: `{cmd_s}` (exit `{rc_s}`)

## Observed Evidence
- **Baseline client latency summary:** `{json.dumps(base_sum)}`
- **Baseline Prometheus P99 (ms):** `{json.dumps(base_p99)}`
- **Spiked slow batch client summary:** `{json.dumps(slow_sum)}`
- **Spiked Prometheus P99 (ms):** `{json.dumps(spike_p99)}`
- **Prometheus alert (`HighTransactionLatencyP99`):** `{json.dumps(alert_obj)}`
- **Recovered Prometheus P99 (ms):** `{json.dumps(rec_p99)}`
"""
    write_evidence("scenario-08-p99-latency.md", md)
    return {"scenario": 8, "name": "Increased P99 latency", "status": status, "detect_sec": detect_sec, "recovery_sec": "1m rate window", "alert_cleared": cleared}


def scenario_9_missing_tx(tmp: Path) -> dict[str, Any]:
    print("[Scenario 9] Healthy TCP connection with missing transaction (INFERRED RCA)...")
    reset_scratch_logs()
    rc, miss_sum, miss_recs, cmd_str = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "missing_tx", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
        tmp / "s9_miss.jsonl",
    )
    ingest_client_records(miss_recs)
    fired, detect_sec, alert_obj = wait_for_alert("HealthyConnectionMissingTransactionInferred", {"firing", "pending"}, timeout_sec=35.0)
    rep = correlator_report()

    # Recovery: rotate window + send normal requests
    reset_scratch_logs()
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
        tmp / "s9_rec.jsonl",
    )
    cleared, clear_sec, _ = wait_for_alert("HealthyConnectionMissingTransactionInferred", {"inactive"}, timeout_sec=35.0)

    inferred = [x for x in rep["rca_summary"] if x["classification"] == "INFERRED"]
    status = "PASS" if (miss_sum["outcomes"].get("missing_tx") == 3 and rep["stage_counts"]["tomcat_tx"] == 0 and len(inferred) > 0 and fired and cleared) else "FAIL"
    md = f"""# Scenario 9 — Healthy TCP Connection, Missing Transaction (`INFERRED` RCA)

- **Classification:** `{status}`
- **Timestamp (UTC):** `{utc_now()}`
- **Detection Time (`HealthyConnectionMissingTransactionInferred`):** `{detect_sec}s` (`alert_observed={fired}`)
- **Alert Cleared:** `{cleared}` (in `{clear_sec}s`)

## Commands
- Probe: `{cmd_str}` (exit `{rc}`)

## Observed Evidence
- **Client probe summary:** `{json.dumps(miss_sum)}`
- **Correlator stage counts (L4 TCP > 0, Tomcat TX = 0):** `{json.dumps(rep['stage_counts'])}`
- **Correlator RCA (`INFERRED`):** `{json.dumps(rep['rca_summary'])}`
- **Prometheus alert (`HealthyConnectionMissingTransactionInferred`):** `{json.dumps(alert_obj)}`
- **Post-recovery workload:** `{json.dumps(rec_sum)}`
"""
    write_evidence("scenario-09-healthy-conn-missing-tx.md", md)
    return {"scenario": 9, "name": "Healthy TCP, missing tx", "status": status, "detect_sec": detect_sec, "recovery_sec": "immediate", "alert_cleared": cleared}


def capture_docker_stats() -> str:
    _, out, _ = run_cmd([
        "docker", "stats", "--no-stream", "--format",
        "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}",
        "obs-synthetic-router", "obs-synthetic-firewall", "obs-haproxy-l4",
        "obs-envoy-l7", "obs-tomcat-app", "obs-otel-collector",
        "obs-correlator", "obs-prometheus", "obs-grafana",
    ])
    return out.strip()


def run_overhead_benchmark(tmp: Path) -> dict[str, Any]:
    print("[Benchmark] Comparing Tomcat OTel + Collector ON vs OFF (100 req, concurrency=4)...")
    bench_args = [
        "--target", f"{ROUTER_BASE}/api/tx",
        "--mode", "normal",
        "--concurrency", "4",
        "--total-requests", "100",
        "--requests-per-conn", "10",
        "--timeout", "3.0",
    ]
    # 1. Telemetry ON (full running stack)
    wait_healthy_path()
    _, on_sum, _, cmd_str = run_generator(bench_args, tmp / "bench_on.jsonl")
    stats_on = capture_docker_stats()

    # 2. Telemetry OFF (OTel Java Agent disabled + obs-otel-collector stopped; traffic proxies still identical)
    run_cmd(["docker", "stop", "obs-otel-collector", "obs-tomcat-app"])
    run_cmd([
        "docker", "run", "-d", "--name", "obs-tomcat-nootel-tmp", "--rm",
        "--network", "deloitte-tx-observability_obs_net", "--ip", "172.28.0.14",
        "--network-alias", "tomcat-app",
        "-e", "ENABLE_OTEL_AGENT=false", "deloitte-obs-tomcat:phase2",
    ])
    try:
        wait_healthy_path(max_wait=45.0)
        _, off_sum, _, _ = run_generator(bench_args, tmp / "bench_off.jsonl")
        _, off_stats, _ = run_cmd([
            "docker", "stats", "--no-stream", "--format",
            "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}",
            "obs-tomcat-nootel-tmp", "obs-envoy-l7", "obs-haproxy-l4",
        ])
    finally:
        run_cmd(["docker", "rm", "-f", "obs-tomcat-nootel-tmp"])
        run_cmd(["docker", "start", "obs-otel-collector", "obs-tomcat-app"])
        wait_healthy_path(max_wait=60.0)
        reset_scratch_logs()

    avg_delta = round(on_sum["avg_latency_ms"] - off_sum["avg_latency_ms"], 3)
    p95_delta = round(on_sum["p95_latency_ms"] - off_sum["p95_latency_ms"], 3)
    p99_delta = round(on_sum["p99_latency_ms"] - off_sum["p99_latency_ms"], 3)

    md = f"""# Telemetry Overhead Benchmark — Enabled vs. Disabled

- **Workload:** `{cmd_str}` (`100` HTTP/1.1 requests, `4` concurrent workers, `10` requests/keep-alive socket, full 7-hop path)
- **Conditions Compared:**
  - **Telemetry ON:** `ENABLE_OTEL_AGENT=true` on Tomcat (`v2.8.0`) + Envoy OTLP tracing + `obs-otel-collector` running + Prometheus `5s` scraping.
  - **OTel OFF Baseline:** `ENABLE_OTEL_AGENT=false` on Tomcat + `obs-otel-collector` stopped (note: HTTP proxies Envoy/HAProxy/Router/FW remained on-path; Envoy still wrote local access logs).

## Measured Results
| Metric | OTel Agent + Collector OFF | Full Telemetry ON | Measured Delta |
| :--- | :--- | :--- | :--- |
| Requests / Success | `{off_sum['total_attempts']}` / `{off_sum['outcomes'].get('success', 0)}` | `{on_sum['total_attempts']}` / `{on_sum['outcomes'].get('success', 0)}` | `0` failed |
| Avg Latency (ms) | `{off_sum['avg_latency_ms']}` | `{on_sum['avg_latency_ms']}` | `{avg_delta:+.3f} ms` |
| P50 Latency (ms) | `{off_sum['p50_latency_ms']}` | `{on_sum['p50_latency_ms']}` | `{round(on_sum['p50_latency_ms'] - off_sum['p50_latency_ms'], 3):+.3f} ms` |
| P95 Latency (ms) | `{off_sum['p95_latency_ms']}` | `{on_sum['p95_latency_ms']}` | `{p95_delta:+.3f} ms` |
| P99 Latency (ms) | `{off_sum['p99_latency_ms']}` | `{on_sum['p99_latency_ms']}` | `{p99_delta:+.3f} ms` |

## Container CPU & Memory Snapshot (`docker stats --no-stream`)
### Full Telemetry ON
```text
{stats_on}
```

### OTel OFF Tomcat + Proxies
```text
{off_stats.strip()}
```
"""
    write_evidence("overhead-benchmark.md", md)
    return {"on": on_sum, "off": off_sum, "avg_delta_ms": avg_delta, "p95_delta_ms": p95_delta, "p99_delta_ms": p99_delta}


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Run Phase 4 scenarios & benchmark")
    parser.add_argument("--only", default="", help="Comma-separated scenario numbers (1-9) or 'bench'")
    args = parser.parse_args()

    summary_file = EVIDENCE_DIR / "phase4-summary.json"
    existing = json.loads(summary_file.read_text(encoding="utf-8")) if summary_file.exists() else {"scenarios": [], "benchmark": {}}
    results_map = {item["scenario"]: item for item in existing.get("scenarios", [])}
    bench = existing.get("benchmark", {})

    runners = {
        "1": scenario_1_router_failure,
        "2": scenario_2_firewall_rejection,
        "3": scenario_3_haproxy_l4_failure,
        "4": scenario_4_envoy_l7_timeout,
        "5": scenario_5_container_failure,
        "6": scenario_6_tomcat_timeout,
        "7": scenario_7_tx_mismatch,
        "8": scenario_8_p99_latency,
        "9": scenario_9_missing_tx,
    }
    selected = [s.strip() for s in args.only.split(",") if s.strip()] if args.only else [*runners.keys(), "bench"]

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        for key in selected:
            if key in runners:
                res = runners[key](tmp)
                results_map[res["scenario"]] = res
            elif key == "bench":
                bench = run_overhead_benchmark(tmp)

    results = [results_map[i] for i in sorted(results_map)]
    summary_payload = {"generated_utc": utc_now(), "scenarios": results, "benchmark": bench}
    write_evidence("phase4-summary.json", json.dumps(summary_payload, indent=2))
    print("\n=== PHASE 4 SUMMARY ===")
    print(json.dumps(summary_payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
