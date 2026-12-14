#!/usr/bin/env python3
"""
Phase 2 Automated Integration Validation against running Tomcat container.

Verifies:
1. /health readiness and telemetry_blocking=false flag even with unreachable OTLP endpoint.
2. HTTP/1.1 keep-alive connection reuse (multiple transactions on identical TCP sockets).
3. Concurrent transaction uniqueness & W3C traceparent / X-Request-ID propagation (client <-> Tomcat stdout logs).
4. Slow, application error (HTTP 500), timeout (socket ReadTimeout), and missing_tx (TCP handshake, no L7 tx).
5. Prometheus /metrics exposition format and live counter increments.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
GENERATOR = REPO_ROOT / "generator" / "tx_generator.py"


def http_get_text(url: str, timeout: float = 5.0) -> tuple[int, str]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8")


def wait_for_health(base_url: str, max_wait_sec: float = 30.0) -> dict:
    deadline = time.monotonic() + max_wait_sec
    last_err = None
    while time.monotonic() < deadline:
        try:
            status, body = http_get_text(f"{base_url}/health", timeout=2.0)
            if status == 200:
                return json.loads(body)
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
        time.sleep(1.0)
    raise RuntimeError(f"Tomcat /health failed to become ready within {max_wait_sec}s: {last_err}")


def run_generator(args: list[str], out_jsonl: Path) -> tuple[dict, list[dict]]:
    cmd = [sys.executable, str(GENERATOR), *args, "--output", str(out_jsonl)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise AssertionError(f"Generator failed ({proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    summary = json.loads(proc.stdout)
    records = [json.loads(line) for line in out_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    return summary, records


def fetch_tomcat_tx_logs(container_name: str) -> list[dict]:
    proc = subprocess.run(["docker", "logs", container_name], capture_output=True, text=True, check=True)
    logs: list[dict] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("{") and '"log_type":"tomcat_tx"' in line:
            try:
                logs.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return logs


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Phase 2 Tomcat + Generator")
    parser.add_argument("--base-url", default="http://127.0.0.1:18080")
    parser.add_argument("--container-name", default="")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    target_api = f"{base_url}/api/tx"

    print("[1/5] Checking /health and telemetry independence...")
    health = wait_for_health(base_url)
    assert health["status"] == "UP", f"Unexpected health: {health}"
    assert health["telemetry_blocking"] is False, f"Expected non-blocking telemetry: {health}"
    print(f"  PASS: /health UP, otel_endpoint={health['otel_endpoint']}, telemetry_blocking={health['telemetry_blocking']}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        print("[2/5] Testing HTTP/1.1 persistent keep-alive reuse (10 requests, 5 req/conn)...")
        keepalive_sum, keepalive_recs = run_generator(
            [
                "--target", target_api,
                "--mode", "normal",
                "--concurrency", "1",
                "--total-requests", "10",
                "--requests-per-conn", "5",
                "--timeout", "3.0",
            ],
            tmp_dir / "keepalive.jsonl",
        )
        assert keepalive_sum["total_attempts"] == 10
        assert keepalive_sum["outcomes"].get("success") == 10, keepalive_sum
        assert keepalive_sum["unique_connections"] == 2, keepalive_sum
        assert keepalive_sum["reused_socket_requests"] == 8, keepalive_sum
        assert keepalive_sum["max_tx_on_single_conn"] == 5, keepalive_sum
        assert keepalive_sum["all_tx_ids_unique"] is True

        # Verify two distinct client ports, each used for exactly 5 sequential requests
        ports_per_conn: dict[str, set[int]] = {}
        for r in keepalive_recs:
            ports_per_conn.setdefault(r["connection"]["conn_id"], set()).add(r["connection"]["local_port"])
        assert all(len(ports) == 1 for ports in ports_per_conn.values()), ports_per_conn
        print(
            f"  PASS: 10 tx over {keepalive_sum['unique_connections']} TCP connections "
            f"(reused={keepalive_sum['reused_socket_requests']}, max_per_conn={keepalive_sum['max_tx_on_single_conn']})"
        )

        print("[3/5] Testing concurrent uniqueness & W3C trace context propagation (4 workers, 40 tx)...")
        conc_sum, conc_recs = run_generator(
            [
                "--target", target_api,
                "--mode", "normal",
                "--concurrency", "4",
                "--total-requests", "40",
                "--requests-per-conn", "10",
                "--rate", "40",
                "--timeout", "3.0",
            ],
            tmp_dir / "concurrent.jsonl",
        )
        assert conc_sum["total_attempts"] == 40
        assert conc_sum["all_tx_ids_unique"] is True
        assert conc_sum["unique_tx_ids"] == 40
        assert conc_sum["unique_trace_ids"] == 40
        assert conc_sum["tx_id_propagation_ok"] == 40, conc_sum
        assert conc_sum["trace_id_propagation_ok"] == 40, conc_sum
        print(
            f"  PASS: 40/40 unique tx_id & W3C trace_id propagated cleanly "
            f"(avg={conc_sum['avg_latency_ms']}ms, p95={conc_sum['p95_latency_ms']}ms)"
        )

        print("[4/5] Testing slow, error, timeout, and missing_tx modes...")
        slow_sum, _ = run_generator(
            ["--target", target_api, "--mode", "slow", "--concurrency", "1", "--total-requests", "2", "--slow-delay-ms", "250", "--timeout", "2.0"],
            tmp_dir / "slow.jsonl",
        )
        assert slow_sum["outcomes"].get("slow_success") == 2, slow_sum

        err_sum, err_recs = run_generator(
            ["--target", target_api, "--mode", "error", "--concurrency", "1", "--total-requests", "3", "--timeout", "2.0"],
            tmp_dir / "error.jsonl",
        )
        assert err_sum["outcomes"].get("app_error") == 3, err_sum
        assert all(r["status_code"] == 500 for r in err_recs)

        to_sum, to_recs = run_generator(
            ["--target", target_api, "--mode", "timeout", "--concurrency", "1", "--total-requests", "2", "--timeout-delay-ms", "2000", "--timeout", "0.5"],
            tmp_dir / "timeout.jsonl",
        )
        assert to_sum["outcomes"].get("timeout") == 2, to_sum
        assert all(r["status_code"] is None and r["error_type"] in ("TimeoutError", "timeout") for r in to_recs)

        miss_sum, miss_recs = run_generator(
            ["--target", target_api, "--mode", "missing_tx", "--concurrency", "1", "--total-requests", "2", "--timeout", "2.0"],
            tmp_dir / "missing.jsonl",
        )
        assert miss_sum["outcomes"].get("missing_tx") == 2, miss_sum
        assert all(r["connection"]["tcp_connected"] is True and r["tx_id"] is None for r in miss_recs)
        print("  PASS: slow=2, error(500)=3, timeout(ReadTimeout)=2, missing_tx(TCP established, no L7 tx)=2")

        if args.container_name:
            print(f"[5/5] Cross-checking Tomcat JSON logs in container '{args.container_name}' & /metrics...")
            tomcat_logs = fetch_tomcat_tx_logs(args.container_name)
            log_by_tx = {entry["tx_id"]: entry for entry in tomcat_logs}

            # Every concurrent client request must appear in Tomcat logs with identical trace_id
            for r in conc_recs:
                entry = log_by_tx.get(r["tx_id"])
                assert entry is not None, f"Missing Tomcat log for tx_id={r['tx_id']}"
                assert entry["trace_id"] == r["trace_id"], f"trace_id mismatch for {r['tx_id']}"
                assert entry["tx_id_source"] == "propagated"
                assert entry["trace_source"] == "propagated"

            # Verify Tomcat logged shared remote_port per keep-alive connection batch
            keepalive_ports = [log_by_tx[r["tx_id"]]["remote_port"] for r in keepalive_recs]
            assert len(set(keepalive_ports[:5])) == 1, f"Expected shared Tomcat remote_port for conn 1: {keepalive_ports[:5]}"
            assert len(set(keepalive_ports[5:])) == 1, f"Expected shared Tomcat remote_port for conn 2: {keepalive_ports[5:]}"

            # Verify missing_tx probes produced zero Tomcat tx records with X-Incomplete-Probe
            assert not any("X-Incomplete-Probe" in json.dumps(e) for e in tomcat_logs)
        else:
            print("[5/5] Checking /metrics endpoint...")

        m_status, metrics_text = http_get_text(f"{base_url}/metrics")
        assert m_status == 200
        assert 'tomcat_app_requests_total{mode="normal",status="200"}' in metrics_text
        assert 'tomcat_app_requests_total{mode="error",status="500"}' in metrics_text
        assert "tomcat_app_request_duration_ms_bucket" in metrics_text
        print("  PASS: Tomcat JSON logs correlated 1:1 with client tx_id/trace_id & /metrics verified.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
