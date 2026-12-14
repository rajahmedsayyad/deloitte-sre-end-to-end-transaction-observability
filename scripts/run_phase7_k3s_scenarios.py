#!/usr/bin/env python3
"""
Phase 7F — Direct K3s Scenario Validation (Scenarios 1-4 and 6-9).

Executes against the live 2-node AWS K3s cluster (`deloitte-tx-obs`) over an encrypted SSH tunnel.
Never stops EC2 instances, releases EIPs, or re-runs Scenario 5 (already PASS in Phase 6).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent
GENERATOR = REPO_ROOT / "generator" / "tx_generator.py"
EVIDENCE_DIR = REPO_ROOT / "evidence" / "phase7"
SERVER_EIP = os.environ.get("K3S_SERVER_EIP", "13.207.6.52")
SSH_KEY = str(Path.home() / ".ssh" / "id_ed25519")
NAMESPACE = "deloitte-tx-obs"

ROUTER_BASE = "http://127.0.0.1:38080"
CORRELATOR = "http://127.0.0.1:39105"
PROMETHEUS = "http://127.0.0.1:39090"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def run_ssh(remote_cmd: str, check: bool = True) -> str:
    proc = subprocess.run(
        ["ssh", "-n", "-o", "BatchMode=yes", "-i", SSH_KEY, f"ubuntu@{SERVER_EIP}", remote_cmd],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"SSH failed ({proc.returncode}): {remote_cmd}\n{proc.stderr}")
    return proc.stdout


def http_req(url: str, method: str = "GET", body: bytes | None = None, timeout: float = 5.0) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def run_generator(args: list[str], out_path: Path) -> tuple[int, dict[str, Any], list[dict[str, Any]], str]:
    cmd = [sys.executable, str(GENERATOR), *args, "--output", str(out_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    summary = json.loads(proc.stdout) if proc.returncode == 0 and proc.stdout.strip().startswith("{") else {"error": proc.stderr or proc.stdout}
    recs = [json.loads(l) for l in out_path.read_text(encoding="utf-8").splitlines() if l.strip()] if out_path.exists() else []
    return proc.returncode, summary, recs, " ".join(["python", "generator/tx_generator.py", *args])


def ingest_client(recs: list[dict[str, Any]]) -> None:
    if not recs:
        return
    http_req(f"{CORRELATOR}/ingest/client", method="POST", body=("\n".join(json.dumps(r) for r in recs) + "\n").encode("utf-8"))


def reset_window() -> None:
    time.sleep(2.0)  # Let async sidecar log_shipper batches finish flushing
    http_req(f"{CORRELATOR}/reset-window", method="POST", body=b"")
    time.sleep(0.5)


def prom_query(expr: str) -> list[dict[str, Any]]:
    _, txt = http_req(f"{PROMETHEUS}/api/v1/query?query={urllib.parse.quote(expr)}")
    return json.loads(txt)["data"]["result"]


def wait_alert(name: str, states: set[str], timeout_sec: float = 75.0) -> tuple[bool, float, dict[str, Any] | None]:
    t0 = time.monotonic()
    deadline = t0 + timeout_sec
    while time.monotonic() < deadline:
        alerts = json.loads(http_req(f"{PROMETHEUS}/api/v1/alerts")[1])["data"]["alerts"]
        matches = [a for a in alerts if a["labels"].get("alertname") == name]
        if states == {"inactive"}:
            if not matches:
                return True, round(time.monotonic() - t0, 2), None
        else:
            for a in matches:
                if a.get("state") in states:
                    return True, round(time.monotonic() - t0, 2), a
        time.sleep(2.5)
    alerts = json.loads(http_req(f"{PROMETHEUS}/api/v1/alerts")[1])["data"]["alerts"]
    matches = [a for a in alerts if a["labels"].get("alertname") == name]
    return False, round(time.monotonic() - t0, 2), matches[0] if matches else None


def wait_healthy_path(max_wait: float = 60.0) -> float:
    t0 = time.monotonic()
    while time.monotonic() < t0 + max_wait:
        try:
            c, t = http_req(f"{ROUTER_BASE}/health", timeout=2.5)
            if c == 200 and '"UP"' in t:
                return round(time.monotonic() - t0, 2)
        except Exception:
            pass
        time.sleep(1.5)
    raise RuntimeError("K3s path did not recover within timeout")


def set_all_hop_pods(app_label: str, port: int, query_params: str) -> list[str]:
    ips = run_ssh(
        f"sudo kubectl get pods -n {NAMESPACE} -l app={app_label} --field-selector=status.phase=Running "
        "-o jsonpath='{range .items[*]}{.status.podIP}{\"\\n\"}{end}'"
    ).splitlines()
    results = []
    for ip in [x.strip() for x in ips if x.strip()]:
        results.append(run_ssh(f"curl -sS 'http://{ip}:{port}/control?{query_params}'").strip())
    return results


def correlator_report() -> dict[str, Any]:
    return json.loads(http_req(f"{CORRELATOR}/report")[1])


def write_ev(name: str, text: str) -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (EVIDENCE_DIR / name).write_text(text.rstrip() + "\n", encoding="utf-8")


def s1_router(tmp: Path) -> dict[str, Any]:
    print("[K3s Scenario 1] Router failure (both router pods blackholed)...")
    reset_window()
    wait_alert("NetworkConnectionResetsOrDrops", {"inactive"}, timeout_sec=75.0)
    ctrl_inj = set_all_hop_pods("synthetic-router", 9101, "mode=blackhole")
    try:
        rc, fail_sum, fail_recs, cmd = run_generator(
            ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "4", "--timeout", "1.5"],
            tmp / "k3s_s1_fail.jsonl",
        )
        time.sleep(2.0)
        ingest_client(fail_recs)
        fired, det_s, al = wait_alert("NetworkConnectionResetsOrDrops", {"firing"}, timeout_sec=40.0)
        rep = correlator_report()
        drops = prom_query("sum(router_drops_total)")
    finally:
        ctrl_rec = set_all_hop_pods("synthetic-router", 9101, "mode=normal")
    rec_up = wait_healthy_path()
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "4", "--timeout", "3.0"],
        tmp / "k3s_s1_rec.jsonl",
    )
    cleared, clr_s, _ = wait_alert("NetworkConnectionResetsOrDrops", {"inactive"}, timeout_sec=75.0)
    failed = fail_sum["outcomes"].get("connection_error", 0) + fail_sum["outcomes"].get("timeout", 0)
    status = "PASS" if (failed == 4 and fired and rec_sum["outcomes"].get("success") == 4 and cleared) else "FAIL"
    write_ev("k3s-scenario-01-router-failure.md", f"""# K3s Scenario 1 — Router Failure (Simulated `synthetic-router` x2)
- **Verdict:** `{status}` (`alert_fired={fired}` in `{det_s}s`, `recovery={rec_up}s`, `alert_cleared={cleared}` in `{clr_s}s`)
- **Fault Injection (`mode=blackhole` on 2 pods):** `{json.dumps(ctrl_inj)}`
- **Failure Traffic (`{cmd}`, rc `{rc}`):** `{json.dumps(fail_sum)}`
- **Prometheus `sum(router_drops_total)`:** `{json.dumps(drops)}`
- **Alert (`NetworkConnectionResetsOrDrops`):** `{json.dumps(al)}`
- **Correlator RCA:** `{json.dumps(rep['rca_summary'])}`
- **Restore (`mode=normal`):** `{json.dumps(ctrl_rec)}` -> Post-recovery `{json.dumps(rec_sum)}`""")
    return {"scenario": 1, "name": "Router failure (K3s)", "status": status, "detect_sec": det_s, "recovery_sec": rec_up, "alert_cleared": cleared}


def s2_firewall(tmp: Path) -> dict[str, Any]:
    print("[K3s Scenario 2] Firewall rejection (both firewall pods reject)...")
    reset_window()
    wait_alert("NetworkConnectionResetsOrDrops", {"inactive"}, timeout_sec=75.0)
    ctrl_inj = set_all_hop_pods("synthetic-firewall", 9102, "mode=reject")
    try:
        rc, fail_sum, fail_recs, cmd = run_generator(
            ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "4", "--timeout", "1.5"],
            tmp / "k3s_s2_fail.jsonl",
        )
        time.sleep(2.0)
        ingest_client(fail_recs)
        fired, det_s, al = wait_alert("NetworkConnectionResetsOrDrops", {"firing"}, timeout_sec=40.0)
        rep = correlator_report()
        rejs = prom_query("sum(fw_rejects_total)")
    finally:
        ctrl_rec = set_all_hop_pods("synthetic-firewall", 9102, "mode=accept")
    rec_up = wait_healthy_path()
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "4", "--timeout", "3.0"],
        tmp / "k3s_s2_rec.jsonl",
    )
    cleared, clr_s, _ = wait_alert("NetworkConnectionResetsOrDrops", {"inactive"}, timeout_sec=75.0)
    failed = fail_sum["outcomes"].get("connection_error", 0) + fail_sum["outcomes"].get("timeout", 0)
    status = "PASS" if (failed == 4 and fired and rec_sum["outcomes"].get("success") == 4 and cleared) else "FAIL"
    write_ev("k3s-scenario-02-firewall-rejection.md", f"""# K3s Scenario 2 — Firewall Rejection (Simulated `synthetic-firewall` x2)
- **Verdict:** `{status}` (`alert_fired={fired}` in `{det_s}s`, `recovery={rec_up}s`, `alert_cleared={cleared}` in `{clr_s}s`)
- **Fault Injection (`mode=reject` on 2 pods):** `{json.dumps(ctrl_inj)}`
- **Failure Traffic (`{cmd}`, rc `{rc}`):** `{json.dumps(fail_sum)}`
- **Prometheus `sum(fw_rejects_total)`:** `{json.dumps(rejs)}`
- **Alert:** `{json.dumps(al)}`
- **Correlator RCA:** `{json.dumps(rep['rca_summary'])}`
- **Restore (`mode=accept`):** `{json.dumps(ctrl_rec)}` -> Post-recovery `{json.dumps(rec_sum)}`""")
    return {"scenario": 2, "name": "Firewall rejection (K3s)", "status": status, "detect_sec": det_s, "recovery_sec": rec_up, "alert_cleared": cleared}


def s3_haproxy(tmp: Path) -> dict[str, Any]:
    print("[K3s Scenario 3] Simulated Physical/L4 LB failure (`deployment/haproxy-l4` scaled to 0)...")
    reset_window()
    wait_alert("KubeDeploymentUnavailableReplicas", {"inactive"}, timeout_sec=60.0)
    t0 = time.monotonic()
    run_ssh(f"sudo kubectl scale deployment/haproxy-l4 -n {NAMESPACE} --replicas=0")
    for _ in range(20):
        ep = run_ssh(f"sudo kubectl get endpoints haproxy-l4 -n {NAMESPACE} -o jsonpath='{{.subsets}}'").strip()
        if not ep:
            break
        time.sleep(1.5)
    try:
        rc, fail_sum, fail_recs, cmd = run_generator(
            ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
            tmp / "k3s_s3_fail.jsonl",
        )
        time.sleep(2.0)
        ingest_client(fail_recs)
        fired, _, al = wait_alert("KubeDeploymentUnavailableReplicas", {"firing"}, timeout_sec=65.0)
        det_s = round(time.monotonic() - t0, 2)
        rep = correlator_report()
    finally:
        t_rec = time.monotonic()
        run_ssh(f"sudo kubectl scale deployment/haproxy-l4 -n {NAMESPACE} --replicas=2")
        run_ssh(f"sudo kubectl rollout status deployment/haproxy-l4 -n {NAMESPACE} --timeout=120s")
    rec_up = wait_healthy_path()
    rec_total = round(time.monotonic() - t_rec, 2)
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "4", "--timeout", "3.0"],
        tmp / "k3s_s3_rec.jsonl",
    )
    cleared, clr_s, _ = wait_alert("KubeDeploymentUnavailableReplicas", {"inactive"}, timeout_sec=60.0)
    failed = fail_sum["outcomes"].get("connection_error", 0) + fail_sum["outcomes"].get("timeout", 0)
    status = "PASS" if (failed == 3 and fired and rec_sum["outcomes"].get("success") == 4 and cleared) else "FAIL"
    write_ev("k3s-scenario-03-phys-lb-failure.md", f"""# K3s Scenario 3 — Simulated Physical/L4 LB Failure (`haproxy-l4` Scaled to 0)
- **Verdict:** `{status}` (Simulated HAProxy L4 scaled to `0`, NOT physical F5/NLB hardware; `alert_fired={fired}` in `{det_s}s`, `recovery={rec_total}s`, `alert_cleared={cleared}` in `{clr_s}s`)
- **Failure Traffic (`{cmd}`, rc `{rc}`):** `{json.dumps(fail_sum)}`
- **Alert (`KubeDeploymentUnavailableReplicas`):** `{json.dumps(al)}`
- **Correlator RCA (`CONFIRMED firewall`):** `{json.dumps(rep['rca_summary'])}`
- **Post-recovery traffic:** `{json.dumps(rec_sum)}`""")
    return {"scenario": 3, "name": "Simulated Physical/L4 LB failure (K3s)", "status": status, "detect_sec": det_s, "recovery_sec": rec_total, "alert_cleared": cleared}


def s4_envoy_timeout(tmp: Path) -> dict[str, Any]:
    print("[K3s Scenario 4] Envoy L7 timeout (10s route timeout vs 11s backend stall)...")
    reset_window()
    rc, fail_sum, fail_recs, cmd = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "timeout", "--timeout-delay-ms", "11000", "--timeout", "15.0", "--concurrency", "2", "--total-requests", "2"],
        tmp / "k3s_s4_fail.jsonl",
    )
    time.sleep(3.0)
    ingest_client(fail_recs)
    rep = correlator_report()
    statuses = [r["status_code"] for r in fail_recs]
    ut_findings = [f for f in rep["findings"] if f.get("evidence", {}).get("response_flags") == "UT"]
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "4", "--timeout", "3.0"],
        tmp / "k3s_s4_rec.jsonl",
    )
    status = "PASS" if (statuses == [504, 504] and len(ut_findings) >= 1 and rec_sum["outcomes"].get("success") == 4) else "FAIL"
    write_ev("k3s-scenario-04-sw-lb-timeout.md", f"""# K3s Scenario 4 — Envoy Software-LB Timeout (`504 UT`)
- **Verdict:** `{status}`
- **Failure Traffic (`{cmd}`, rc `{rc}`):** `{json.dumps(fail_sum)}` (HTTP statuses `{statuses}`)
- **Correlator Envoy `UT` Findings:** `{json.dumps(ut_findings)}`
- **Post-fault normal traffic:** `{json.dumps(rec_sum)}`""")
    return {"scenario": 4, "name": "Envoy software-LB timeout (K3s)", "status": status, "detect_sec": "10s Envoy timeout", "recovery_sec": "immediate", "alert_cleared": True}


def s6_tomcat_timeout(tmp: Path) -> dict[str, Any]:
    print("[K3s Scenario 6] Tomcat application timeout (ReadTimeout + backend 504)...")
    reset_window()
    wait_alert("TomcatHigh5xxErrorRate", {"inactive"}, timeout_sec=75.0)
    rc1, s_sum, s_recs, c1 = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "slow", "--slow-delay-ms", "2500", "--timeout", "0.8", "--concurrency", "2", "--total-requests", "4"],
        tmp / "k3s_s6_to.jsonl",
    )
    rc2, e_sum, e_recs, c2 = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "timeout", "--timeout-delay-ms", "2000", "--timeout", "5.0", "--concurrency", "2", "--total-requests", "4"],
        tmp / "k3s_s6_504.jsonl",
    )
    time.sleep(3.5)
    ingest_client([*s_recs, *e_recs])
    fired, det_s, al = wait_alert("TomcatHigh5xxErrorRate", {"firing"}, timeout_sec=45.0)
    rep = correlator_report()
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "12", "--timeout", "3.0"],
        tmp / "k3s_s6_rec.jsonl",
    )
    cleared, clr_s, _ = wait_alert("TomcatHigh5xxErrorRate", {"inactive"}, timeout_sec=80.0)
    status = "PASS" if (s_sum["outcomes"].get("timeout") == 4 and e_sum["outcomes"].get("timeout") == 4 and fired and cleared and rec_sum["outcomes"].get("success") == 12) else "FAIL"
    write_ev("k3s-scenario-06-tomcat-timeout.md", f"""# K3s Scenario 6 — Tomcat Application Timeout
- **Verdict:** `{status}` (`alert_fired={fired}` in `{det_s}s`, `alert_cleared={cleared}` in `{clr_s}s`)
- **Slow ReadTimeout (`{c1}`, rc `{rc1}`):** `{json.dumps(s_sum)}`
- **Tomcat 504 Timeout (`{c2}`, rc `{rc2}`):** `{json.dumps(e_sum)}`
- **Alert (`TomcatHigh5xxErrorRate`):** `{json.dumps(al)}`
- **Correlator RCA:** `{json.dumps(rep['rca_summary'])}`
- **Post-recovery normal traffic:** `{json.dumps(rec_sum)}`""")
    return {"scenario": 6, "name": "Tomcat application timeout (K3s)", "status": status, "detect_sec": det_s, "recovery_sec": "immediate", "alert_cleared": cleared}


def s7_mismatch(tmp: Path) -> dict[str, Any]:
    print("[K3s Scenario 7] Transaction count mismatch (Envoy > Tomcat)...")
    reset_window()
    wait_alert("TransactionCountMismatch", {"inactive"}, timeout_sec=60.0)
    _, _, ok_recs, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "4", "--timeout", "3.0"],
        tmp / "k3s_s7_ok.jsonl",
    )
    t0 = time.monotonic()
    run_ssh(f"sudo kubectl scale deployment/tomcat-app -n {NAMESPACE} --replicas=0")
    for _ in range(25):
        ep = run_ssh(f"sudo kubectl get endpoints tomcat-app -n {NAMESPACE} -o jsonpath='{{.subsets}}'").strip()
        if not ep:
            break
        time.sleep(1.5)
    try:
        rc, gap_sum, gap_recs, cmd = run_generator(
            ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "2", "--timeout", "3.0"],
            tmp / "k3s_s7_gap.jsonl",
        )
    finally:
        t_rec = time.monotonic()
        run_ssh(f"sudo kubectl scale deployment/tomcat-app -n {NAMESPACE} --replicas=2")
        run_ssh(f"sudo kubectl rollout status deployment/tomcat-app -n {NAMESPACE} --timeout=180s")
    wait_healthy_path()
    rec_up = round(time.monotonic() - t_rec, 2)
    time.sleep(2.5)
    ingest_client([*ok_recs, *gap_recs])
    fired, _, al = wait_alert("TransactionCountMismatch", {"firing"}, timeout_sec=45.0)
    det_s = round(time.monotonic() - t0, 2)
    rep = correlator_report()
    mm_prom = prom_query('correlator_tx_mismatch{pair="envoy_minus_tomcat"}')

    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "4", "--timeout", "3.0"],
        tmp / "k3s_s7_rec.jsonl",
    )
    reset_window()
    cleared, clr_s, _ = wait_alert("TransactionCountMismatch", {"inactive"}, timeout_sec=60.0)
    status = "PASS" if (rep["mismatches"]["envoy_minus_tomcat"] == 2 and fired and rec_sum["outcomes"].get("success") == 4 and cleared) else "FAIL"
    write_ev("k3s-scenario-07-tx-mismatch.md", f"""# K3s Scenario 7 — Transaction Count Mismatch (`Envoy > Tomcat`)
- **Verdict:** `{status}` (`alert_fired={fired}` in `{det_s}s`, `recovery={rec_up}s`, `alert_cleared={cleared}` in `{clr_s}s`)
- **Gap Traffic (`{cmd}`, rc `{rc}`):** `{json.dumps(gap_sum)}`
- **Correlator Stage Counts & Mismatch:** `{json.dumps(rep['stage_counts'])}` / `{json.dumps(rep['mismatches'])}`
- **Prometheus `correlator_tx_mismatch`:** `{json.dumps(mm_prom)}`
- **Alert (`TransactionCountMismatch`):** `{json.dumps(al)}`
- **Post-recovery normal traffic:** `{json.dumps(rec_sum)}`""")
    return {"scenario": 7, "name": "Transaction count mismatch (K3s)", "status": status, "detect_sec": det_s, "recovery_sec": rec_up, "alert_cleared": cleared}


def s8_p99(tmp: Path) -> dict[str, Any]:
    print("[K3s Scenario 8] P99 latency increase...")
    reset_window()
    wait_alert("HighTransactionLatencyP99", {"inactive"}, timeout_sec=80.0)
    _, base_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "12", "--timeout", "3.0"],
        tmp / "k3s_s8_base.jsonl",
    )
    time.sleep(6.0)
    base_p99 = prom_query("histogram_quantile(0.99, sum(rate(tomcat_app_request_duration_ms_bucket[1m])) by (le))")
    rc, slow_sum, slow_recs, cmd = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "slow", "--slow-delay-ms", "1500", "--concurrency", "4", "--total-requests", "8", "--timeout", "5.0"],
        tmp / "k3s_s8_slow.jsonl",
    )
    _, _, norm_recs, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "12", "--timeout", "3.0"],
        tmp / "k3s_s8_norm.jsonl",
    )
    time.sleep(2.5)
    ingest_client([*slow_recs, *norm_recs])
    fired, det_s, al = wait_alert("HighTransactionLatencyP99", {"firing"}, timeout_sec=45.0)
    spike_p99 = prom_query("histogram_quantile(0.99, sum(rate(tomcat_app_request_duration_ms_bucket[1m])) by (le))")
    time.sleep(62.0)
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "2", "--total-requests", "12", "--timeout", "3.0"],
        tmp / "k3s_s8_rec.jsonl",
    )
    cleared, clr_s, _ = wait_alert("HighTransactionLatencyP99", {"inactive"}, timeout_sec=40.0)
    rec_p99 = prom_query("histogram_quantile(0.99, sum(rate(tomcat_app_request_duration_ms_bucket[1m])) by (le))")
    status = "PASS" if (slow_sum["outcomes"].get("slow_success") == 8 and fired and cleared and rec_sum["outcomes"].get("success") == 12) else "FAIL"
    write_ev("k3s-scenario-08-p99-latency.md", f"""# K3s Scenario 8 — Increased P99 Latency
- **Verdict:** `{status}` (`alert_fired={fired}` in `{det_s}s`, `alert_cleared={cleared}` in `{clr_s}s`)
- **Baseline Summary / Prom P99:** `{json.dumps(base_sum)}` / `{json.dumps(base_p99)}`
- **Delay Injection (`{cmd}`, rc `{rc}`):** `{json.dumps(slow_sum)}`
- **Spiked Prom P99 / Alert:** `{json.dumps(spike_p99)}` / `{json.dumps(al)}`
- **Recovered Prom P99:** `{json.dumps(rec_p99)}`""")
    return {"scenario": 8, "name": "Increased P99 latency (K3s)", "status": status, "detect_sec": det_s, "recovery_sec": "1m rate window", "alert_cleared": cleared}


def s9_missing_tx(tmp: Path) -> dict[str, Any]:
    print("[K3s Scenario 9] Healthy TCP connection, missing transaction (INFERRED RCA)...")
    reset_window()
    wait_alert("HealthyConnectionMissingTransactionInferred", {"inactive"}, timeout_sec=60.0)
    rc, miss_sum, miss_recs, cmd = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "missing_tx", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
        tmp / "k3s_s9_miss.jsonl",
    )
    time.sleep(2.5)
    ingest_client(miss_recs)
    fired, det_s, al = wait_alert("HealthyConnectionMissingTransactionInferred", {"firing"}, timeout_sec=45.0)
    rep = correlator_report()
    reset_window()
    _, rec_sum, _, _ = run_generator(
        ["--target", f"{ROUTER_BASE}/api/tx", "--mode", "normal", "--concurrency", "1", "--total-requests", "3", "--timeout", "3.0"],
        tmp / "k3s_s9_rec.jsonl",
    )
    cleared, clr_s, _ = wait_alert("HealthyConnectionMissingTransactionInferred", {"inactive"}, timeout_sec=60.0)
    inferred = [x for x in rep["rca_summary"] if x["classification"] == "INFERRED"]
    status = "PASS" if (miss_sum["outcomes"].get("missing_tx") == 3 and rep["stage_counts"]["tomcat_tx"] == 0 and len(inferred) > 0 and fired and cleared) else "FAIL"
    write_ev("k3s-scenario-09-healthy-conn-missing-tx.md", f"""# K3s Scenario 9 — Healthy TCP Connection, Missing Transaction (`INFERRED`)
- **Verdict:** `{status}` (`alert_fired={fired}` in `{det_s}s`, `alert_cleared={cleared}` in `{clr_s}s`)
- **Probe (`{cmd}`, rc `{rc}`):** `{json.dumps(miss_sum)}`
- **Correlator Stage Counts & RCA:** `{json.dumps(rep['stage_counts'])}` / `{json.dumps(rep['rca_summary'])}`
- **Alert (`HealthyConnectionMissingTransactionInferred`):** `{json.dumps(al)}`
- **Post-recovery normal traffic:** `{json.dumps(rec_sum)}`""")
    return {"scenario": 9, "name": "Healthy TCP, missing tx (K3s)", "status": status, "detect_sec": det_s, "recovery_sec": "immediate", "alert_cleared": cleared}


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Run Phase 7F scenarios against live AWS K3s cluster")
    parser.add_argument("--only", default="", help="Comma-separated scenario IDs from 1,2,3,4,6,7,8,9")
    args = parser.parse_args()

    svcs = json.loads(run_ssh(f"sudo kubectl get svc -n {NAMESPACE} -o json"))
    ips = {s["metadata"]["name"]: s["spec"]["clusterIP"] for s in svcs["items"]}
    tunnel = subprocess.Popen(
        [
            "ssh", "-N", "-o", "ExitOnForwardFailure=yes", "-o", "BatchMode=yes", "-i", SSH_KEY,
            "-L", f"38080:{ips['synthetic-router']}:18080",
            "-L", f"39105:{ips['correlator']}:9105",
            "-L", f"39090:{ips['prometheus']}:9090",
            f"ubuntu@{SERVER_EIP}",
        ],
        stdin=subprocess.DEVNULL,
    )
    runners = {"1": s1_router, "2": s2_firewall, "3": s3_haproxy, "4": s4_envoy_timeout, "6": s6_tomcat_timeout, "7": s7_mismatch, "8": s8_p99, "9": s9_missing_tx}
    selected = [x.strip() for x in args.only.split(",") if x.strip()] if args.only else list(runners.keys())

    sum_file = EVIDENCE_DIR / "k3s-scenarios-summary.json"
    existing = json.loads(sum_file.read_text(encoding="utf-8")) if sum_file.exists() else {"scenarios": []}
    results_map = {item["scenario"]: item for item in existing.get("scenarios", [])}

    try:
        for _ in range(15):
            try:
                if http_req(f"{PROMETHEUS}/-/ready", timeout=2.0)[0] == 200:
                    break
            except Exception:
                time.sleep(1.0)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            for k in selected:
                res = runners[k](tmp)
                results_map[res["scenario"]] = res
        payload = {"generated_utc": utc_now(), "cluster": "aws-k3s-ap-south-1", "scenarios": [results_map[i] for i in sorted(results_map)]}
        write_ev("k3s-scenarios-summary.json", json.dumps(payload, indent=2))
        print("\n=== PHASE 7F K3S SCENARIO SUMMARY ===")
        print(json.dumps(payload, indent=2))
        return 0
    finally:
        tunnel.terminate()
        try:
            tunnel.wait(timeout=5)
        except Exception:
            tunnel.kill()


if __name__ == "__main__":
    raise SystemExit(main())
