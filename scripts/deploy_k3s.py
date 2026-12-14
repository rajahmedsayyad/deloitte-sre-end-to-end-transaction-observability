#!/usr/bin/env python3
"""
Deploy Assignment 2 observability stack onto the two-node AWS K3s cluster over SSH.
Never modifies Assignment 1, AWS infrastructure, or local Docker Compose files.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
SERVER_EIP = os.environ.get("K3S_SERVER_EIP", "13.207.6.52")
SSH_KEY = str(Path.home() / ".ssh" / "id_ed25519")
NAMESPACE = "deloitte-tx-obs"


def run_ssh(remote_cmd: str, stdin_data: str | None = None, check: bool = True) -> str:
    cmd = [
        "ssh",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ConnectTimeout=15",
        "-o", "BatchMode=yes",
        "-i", SSH_KEY,
        f"ubuntu@{SERVER_EIP}",
        remote_cmd,
    ]
    if stdin_data is None:
        cmd.insert(1, "-n")
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    else:
        proc = subprocess.run(cmd, input=stdin_data, capture_output=True, text=True, check=False)
    if check and proc.returncode != 0:
        raise RuntimeError(f"Remote command failed ({proc.returncode}): {remote_cmd}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return proc.stdout


def apply_configmap_from_files(cm_name: str, files: dict[str, Path]) -> None:
    tmp_dir = "/tmp/k3s-cm-build"
    run_ssh(f"rm -rf {tmp_dir} && mkdir -p {tmp_dir}")
    for key, local_path in files.items():
        content = local_path.read_text(encoding="utf-8").replace("\r\n", "\n")
        run_ssh(f"cat > {tmp_dir}/{key}", stdin_data=content)
    from_args = " ".join(f"--from-file={k}={tmp_dir}/{k}" for k in files)
    run_ssh(
        f"sudo kubectl create configmap {cm_name} -n {NAMESPACE} {from_args} --dry-run=client -o yaml | sudo kubectl apply -f - && rm -rf {tmp_dir}"
    )


def main() -> int:
    print("[1/5] Uploading k8s/ manifests to k3s-server and applying namespace + PVCs...")
    run_ssh("mkdir -p /tmp/deloitte-k8s")
    k8s_dir = REPO_ROOT / "k8s"
    yaml_files = sorted(k8s_dir.glob("*.yaml"))
    for yf in yaml_files:
        run_ssh(f"cat > /tmp/deloitte-k8s/{yf.name}", stdin_data=yf.read_text(encoding="utf-8").replace("\r\n", "\n"))

    print(run_ssh("sudo kubectl apply -f /tmp/deloitte-k8s/00-namespace-storage.yaml"))

    print("[2/5] Syncing ConfigMaps & Grafana Secret from single-source repo files...")
    apply_configmap_from_files("obs-python-scripts", {
        "correlator_service.py": REPO_ROOT / "correlator" / "correlator_service.py",
        "log_shipper.py": REPO_ROOT / "correlator" / "log_shipper.py",
    })
    apply_configmap_from_files("obs-synthetic-scripts", {
        "tcp_hop_simulator.py": REPO_ROOT / "synthetic" / "tcp_hop_simulator.py",
    })
    apply_configmap_from_files("prometheus-alert-rules", {
        "alerts.yml": REPO_ROOT / "monitoring" / "prometheus" / "alerts.yml",
        "k8s-alerts.yml": REPO_ROOT / "monitoring" / "prometheus" / "k8s-alerts.yml",
    })
    apply_configmap_from_files("grafana-dashboards", {
        "tx-observability-overview.json": REPO_ROOT / "monitoring" / "grafana" / "dashboards" / "tx-observability-overview.json",
        "k8s-cluster-observability.json": REPO_ROOT / "monitoring" / "grafana" / "dashboards" / "k8s-cluster-observability.json",
    })

    graf_pw = os.environ.get("GRAFANA_ADMIN_PASSWORD", "deloitte-sre-local")
    run_ssh(
        f"sudo kubectl create secret generic grafana-admin-secret -n {NAMESPACE} "
        f"--from-literal=admin-password='{graf_pw}' --dry-run=client -o yaml | sudo kubectl apply -f -"
    )

    print("[3/5] Applying K8s workloads, Services, RBAC, DaemonSets, and Probes...")
    for yf in yaml_files:
        if yf.name == "00-namespace-storage.yaml":
            continue
        print(run_ssh(f"sudo kubectl apply -f /tmp/deloitte-k8s/{yf.name}").strip())

    print("[4/5] Waiting for deployments & daemonset rollouts...")
    deployments = [
        "correlator",
        "otel-collector",
        "tomcat-app",
        "envoy-l7",
        "haproxy-l4",
        "synthetic-firewall",
        "synthetic-router",
        "prometheus",
        "grafana",
        "kube-state-metrics",
    ]
    for dep in deployments:
        print(f"  Waiting rollout: deployment/{dep} ...")
        print(run_ssh(f"sudo kubectl rollout status deployment/{dep} -n {NAMESPACE} --timeout=240s").strip())

    print("  Waiting rollout: daemonset/node-exporter ...")
    print(run_ssh(f"sudo kubectl rollout status daemonset/node-exporter -n {NAMESPACE} --timeout=180s").strip())

    print("[5/5] Cluster state snapshot:")
    print(run_ssh("sudo kubectl get nodes -o wide"))
    print(run_ssh(f"sudo kubectl get pods,svc,pvc -n {NAMESPACE} -o wide"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
