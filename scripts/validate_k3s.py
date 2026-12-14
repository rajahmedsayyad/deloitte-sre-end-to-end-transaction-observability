#!/usr/bin/env python3
"""
Phase 5 Validation & Evidence Capture against live AWS K3s cluster via SSH Tunnel.
Preserves all private boundaries (never opens AWS SG ports publicly).
"""

from __future__ import annotations

import base64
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


REPO_ROOT = Path(__file__).resolve().parent.parent
GENERATOR = REPO_ROOT / "generator" / "tx_generator.py"
EVIDENCE_DIR = REPO_ROOT / "evidence" / "phase5"
SERVER_EIP = os.environ.get("K3S_SERVER_EIP", "13.207.6.52")
SSH_KEY = str(Path.home() / ".ssh" / "id_ed25519")
NAMESPACE = "deloitte-tx-obs"

GRAFANA_USER = "admin"
GRAFANA_PASS = os.environ.get("GRAFANA_ADMIN_PASSWORD", "deloitte-sre-local")


def run_ssh(remote_cmd: str) -> str:
    cmd = [
        "ssh", "-n",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ConnectTimeout=15",
        "-o", "BatchMode=yes",
        "-i", SSH_KEY,
        f"ubuntu@{SERVER_EIP}",
        remote_cmd,
    ]
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
    return proc.stdout


def http_req(url: str, method: str = "GET", body: bytes | None = None, headers: dict[str, str] | None = None, timeout: float = 8.0) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def main() -> int:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/6] Capturing K3s cluster objects, Tomcat replica distribution & service endpoints...")
    nodes_txt = run_ssh("sudo kubectl get nodes -o wide")
    pods_txt = run_ssh(f"sudo kubectl get pods -n {NAMESPACE} -o wide")
    svc_ep_txt = run_ssh(f"sudo kubectl get svc,endpoints,pvc -n {NAMESPACE} -o wide")
    top_txt = run_ssh(f"sudo kubectl top nodes; echo '---'; sudo kubectl top pods -n {NAMESPACE}")

    # Assert Tomcat has 2 Ready replicas scheduled across BOTH k3s-server & k3s-agent
    pods_json = json.loads(run_ssh(f"sudo kubectl get pods -n {NAMESPACE} -l app=tomcat-app -o json"))
    tomcat_nodes = [p["spec"]["nodeName"] for p in pods_json["items"]]
    assert len(tomcat_nodes) == 2, f"Expected 2 Tomcat pods, got {tomcat_nodes}"
    assert set(tomcat_nodes) == {"k3s-server", "k3s-agent"}, f"Expected spread across both nodes, got {tomcat_nodes}"

    # Look up internal ClusterIPs dynamically for SSH local port-forwarding
    svc_json = json.loads(run_ssh(f"sudo kubectl get svc -n {NAMESPACE} -o json"))
    cluster_ips = {s["metadata"]["name"]: s["spec"]["clusterIP"] for s in svc_json["items"]}

    tunnel_cmd = [
        "ssh", "-N",
        "-o", "ExitOnForwardFailure=yes",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "BatchMode=yes",
        "-i", SSH_KEY,
        "-L", f"38080:{cluster_ips['synthetic-router']}:18080",
        "-L", f"39105:{cluster_ips['correlator']}:9105",
        "-L", f"39090:{cluster_ips['prometheus']}:9090",
        "-L", f"33000:{cluster_ips['grafana']}:3000",
        f"ubuntu@{SERVER_EIP}",
    ]
    print("[2/6] Opening encrypted SSH tunnel to internal K3s ClusterIPs (38080, 39105, 39090, 33000)...")
    tunnel = subprocess.Popen(tunnel_cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        # Wait until tunnel forwards cleanly
        deadline = time.monotonic() + 25.0
        while time.monotonic() < deadline:
            try:
                c, _ = http_req("http://127.0.0.1:39105/health", timeout=2.0)
                if c == 200:
                    break
            except Exception:
                time.sleep(1.0)
        else:
            raise RuntimeError("SSH tunnel did not become ready")

        # Reset correlator window cleanly before K3s Phase 5 test
        http_req("http://127.0.0.1:39105/reset-window", method="POST", body=b"")
        time.sleep(1.0)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            print("[3/6] Executing keep-alive & mixed transaction workload through K3s ingress over SSH tunnel...")
            ka_proc = subprocess.run(
                [
                    sys.executable, str(GENERATOR),
                    "--target", "http://127.0.0.1:38080/api/tx",
                    "--mode", "normal",
                    "--concurrency", "2",
                    "--total-requests", "20",
                    "--requests-per-conn", "5",
                    "--timeout", "5.0",
                    "--output", str(tmp_dir / "k3s_ka.jsonl"),
                ],
                capture_output=True, text=True, check=True,
            )
            ka_sum = json.loads(ka_proc.stdout)
            assert ka_sum["outcomes"].get("success") == 20, ka_sum
            assert ka_sum["tx_id_propagation_ok"] == 20, ka_sum
            assert ka_sum["trace_id_propagation_ok"] == 20, ka_sum
            assert ka_sum["reused_socket_requests"] >= 16, ka_sum

            mix_proc = subprocess.run(
                [
                    sys.executable, str(GENERATOR),
                    "--target", "http://127.0.0.1:38080/api/tx",
                    "--mode", "mixed",
                    "--concurrency", "2",
                    "--total-requests", "20",
                    "--requests-per-conn", "5",
                    "--slow-delay-ms", "250",
                    "--timeout-delay-ms", "2000",
                    "--timeout", "1.0",
                    "--seed", "9",
                    "--output", str(tmp_dir / "k3s_mix.jsonl"),
                ],
                capture_output=True, text=True, check=True,
            )
            mix_sum = json.loads(mix_proc.stdout)

            all_lines = (tmp_dir / "k3s_ka.jsonl").read_text(encoding="utf-8") + (tmp_dir / "k3s_mix.jsonl").read_text(encoding="utf-8")
            http_req("http://127.0.0.1:39105/ingest/client", method="POST", body=all_lines.encode("utf-8"))

        print("[4/6] Polling K3s Correlator report & verifying multi-node Tomcat + OTel span correlation...")
        rep = {}
        for _ in range(15):
            _, rep_txt = http_req("http://127.0.0.1:39105/report")
            rep = json.loads(rep_txt)
            sc = rep["stage_counts"]
            if sc["tomcat_tx"] >= 30 and sc["envoy_l7_tx"] >= 30 and sc["otel_unique_traces"] >= 20:
                break
            time.sleep(1.5)
        sc = rep["stage_counts"]
        assert sc["router_flows_started"] > 0 and sc["firewall_accepted"] > 0 and sc["haproxy_sessions"] > 0, sc
        assert sc["envoy_l7_tx"] >= 30 and sc["tomcat_tx"] >= 30 and sc["otel_unique_traces"] >= 20, sc

        # Verify BOTH Tomcat replicas actually served requests (via /metrics on each pod or tomcat_access logs)
        per_pod_counts: dict[str, int] = {}
        for p in pods_json["items"]:
            pname = p["metadata"]["name"]
            pnode = p["spec"]["nodeName"]
            metrics_out = run_ssh(f"sudo kubectl exec -n {NAMESPACE} {pname} -c tomcat-app -- curl -sS http://127.0.0.1:8080/metrics")
            req_lines = [l for l in metrics_out.splitlines() if l.startswith("tomcat_app_requests_total{")]
            total_pod_req = sum(int(float(l.split()[-1])) for l in req_lines)
            per_pod_counts[f"{pname}@{pnode}"] = total_pod_req
        assert all(v > 0 for v in per_pod_counts.values()), f"Expected traffic load-balanced across both replicas: {per_pod_counts}"

        print("[5/6] Verifying Prometheus targets (including Tomcat x2, NodeExporter x2, KSM, cAdvisor)...")
        # Wait up to 20s so all 5s scrapes complete cleanly
        target_summary: dict[str, list[str]] = {}
        down_targets: list[tuple[str, str]] = []
        for _ in range(10):
            _, t_txt = http_req("http://127.0.0.1:39090/api/v1/targets")
            targets = json.loads(t_txt)["data"]["activeTargets"]
            target_summary = {}
            down_targets = []
            for t in targets:
                job = t["labels"]["job"]
                target_summary.setdefault(job, []).append(t["health"])
                if t["health"] != "up":
                    down_targets.append((job, t.get("lastError", "not_up")))
            if not down_targets and len(target_summary.get("tomcat-app", [])) == 2 and len(target_summary.get("node-exporter", [])) == 2:
                break
            time.sleep(2.5)
        assert not down_targets, f"Unhealthy Prometheus targets: {down_targets}"
        assert len(target_summary.get("tomcat-app", [])) == 2, target_summary
        assert len(target_summary.get("node-exporter", [])) == 2, target_summary
        assert len(target_summary.get("kube-state-metrics", [])) == 1, target_summary
        assert len(target_summary.get("kubernetes-cadvisor", [])) == 2, target_summary

        prom_k8s_checks = {}
        for name, expr in {
            "ready_nodes": 'sum(kube_node_status_condition{condition="Ready",status="true"})',
            "tomcat_ready_pods": 'sum(kube_pod_status_ready{namespace="deloitte-tx-obs",pod=~"tomcat-app.*",condition="true"})',
            "tomcat_restarts": 'sum(kube_pod_container_status_restarts_total{namespace="deloitte-tx-obs"})',
            "node_mem_available_bytes": 'node_memory_MemAvailable_bytes',
            "tomcat_requests_total": 'sum(tomcat_app_requests_total)',
        }.items():
            _, qtxt = http_req(f"http://127.0.0.1:39090/api/v1/query?query={urllib.parse.quote(expr)}")
            prom_k8s_checks[name] = json.loads(qtxt)["data"]["result"]

        print("[6/6] Verifying Grafana dashboards via SSH tunnel...")
        auth_b64 = base64.b64encode(f"{GRAFANA_USER}:{GRAFANA_PASS}".encode("utf-8")).decode("ascii")
        g_hdr = {"Authorization": f"Basic {auth_b64}"}
        _, ds_txt = http_req("http://127.0.0.1:33000/api/datasources", headers=g_hdr)
        uid = json.loads(ds_txt)[0]["uid"]
        _, db1 = http_req("http://127.0.0.1:33000/api/dashboards/uid/deloitte-tx-obs-phase3", headers=g_hdr)
        _, db2 = http_req("http://127.0.0.1:33000/api/dashboards/uid/deloitte-k3s-obs-phase5", headers=g_hdr)
        _, proxy_q = http_req(
            f"http://127.0.0.1:33000/api/datasources/proxy/uid/{uid}/api/v1/query?query="
            + urllib.parse.quote('sum(kube_pod_status_ready{namespace="deloitte-tx-obs",condition="true"})'),
            headers=g_hdr,
        )

        # Save evidence outputs
        (EVIDENCE_DIR / "k3s-cluster-state.txt").write_text(
            f"=== UTC: {datetime.now(timezone.utc).isoformat()} ===\n\n--- NODES ---\n{nodes_txt}\n--- PODS ---\n{pods_txt}\n--- SVC / ENDPOINTS / PVC ---\n{svc_ep_txt}\n--- RESOURCE USAGE (kubectl top) ---\n{top_txt}\n",
            encoding="utf-8",
        )
        (EVIDENCE_DIR / "k3s-deployment-verification.md").write_text(
            f"""# Phase 5 — AWS K3s Deployment & Verification Evidence

- **Timestamp (UTC):** `{datetime.now(timezone.utc).isoformat()}`
- **Nodes & Topology Spread (`tomcat-app` x2):** `{json.dumps(per_pod_counts)}`
- **Keep-Alive Generator Run (20 normal tx over SSH tunnel `127.0.0.1:38080`):** `{json.dumps(ka_sum)}`
- **Mixed Generator Run (20 mixed tx):** `{json.dumps(mix_sum)}`
- **Correlator Stage Counts:** `{json.dumps(rep['stage_counts'])}`
- **Correlator Mismatches:** `{json.dumps(rep['mismatches'])}`
- **Correlator Keep-Alive Summary:** `{json.dumps(rep['keepalive_summary'])}`
- **Correlator RCA Summary:** `{json.dumps(rep['rca_summary'])}`
- **Prometheus Targets Up (`job: [health]`):** `{json.dumps(target_summary, sort_keys=True)}`
- **PromQL Kubernetes Checks:** `{json.dumps(prom_k8s_checks)}`
- **Grafana Dashboards Verified:** `deloitte-tx-obs-phase3` (`{len(json.loads(db1)['dashboard']['panels'])}` panels), `deloitte-k3s-obs-phase5` (`{len(json.loads(db2)['dashboard']['panels'])}` panels)
- **Grafana Datasource Proxy Query (`Ready Pods`):** `{proxy_q.strip()}`
""",
            encoding="utf-8",
        )
        print(f"  PASS: Phase 5 K3s verification succeeded! Per-pod Tomcat requests: {per_pod_counts}")
        print(f"  PASS: Prometheus targets up: { {k: len(v) for k, v in target_summary.items()} }")
        return 0
    finally:
        tunnel.terminate()
        try:
            tunnel.wait(timeout=5)
        except Exception:
            tunnel.kill()


if __name__ == "__main__":
    raise SystemExit(main())
