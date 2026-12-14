#!/usr/bin/env python3
"""
Python L4-to-L7 Transaction Correlation & Reconciliation Service.

Reconciles telemetry across all hops:
- Synthetic Router L4 flow logs      (/var/log/obs/router.jsonl)
- Synthetic Firewall conntrack logs  (/var/log/obs/firewall.jsonl)
- HAProxy L4 TCP logs via UDP syslog (/var/log/obs/haproxy_l4.jsonl)
- Envoy L7 HTTP access logs          (/var/log/obs/envoy_l7.jsonl)
- Tomcat JSON access logs            (/tomcat-logs/tomcat_access.jsonl)
- OpenTelemetry Collector JSONL      (/var/log/obs/otel_traces.jsonl)
- Client generator records           (/var/log/obs/client_tx.jsonl or HTTP /ingest/client)

Key SRE principles implemented:
1. Correlates L7 hops by X-Request-ID (`tx_id`) and W3C `trace_id`.
2. Treats TCP 5-tuples and timestamps as supporting L4 evidence, never 1:1 transaction keys.
3. Explicitly supports multiple sequential transactions over persistent keep-alive connections.
4. Classifies root-cause findings strictly as CONFIRMED, INFERRED, or UNKNOWN.
"""

from __future__ import annotations

import argparse
import http.server
import json
import os
import re
import socketserver
import threading
import time
from pathlib import Path
from typing import Any


DEFAULT_LOG_DIR = Path(os.environ.get("OBS_LOG_DIR", "/var/log/obs"))
DEFAULT_TOMCAT_LOG = Path(os.environ.get("TOMCAT_ACCESS_LOG", "/tomcat-logs/tomcat_access.jsonl"))


def extract_trace_id(traceparent: str | None) -> str | None:
    if not traceparent or traceparent == "-":
        return None
    parts = traceparent.strip().lower().split("-")
    if len(parts) == 4 and len(parts[1]) == 32:
        return parts[1]
    return None


def read_jsonl(path: Path, skip_lines: int = 0) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for idx_line, line in enumerate(fh):
                if idx_line < skip_lines:
                    continue
                s = line.strip()
                if not s:
                    continue
                idx = s.find("{")
                if idx > 0:
                    s = s[idx:]
                if s.startswith("{"):
                    try:
                        records.append(json.loads(s))
                    except json.JSONDecodeError:
                        continue
    except OSError:
        return []
    return records


def count_lines(path: Path) -> int:
    if not path.exists():
        return 0
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


def extract_otel_trace_ids(records: list[dict[str, Any]]) -> set[str]:
    """Extract lowercase hex trace IDs from OTel Collector JSON file-exporter lines."""
    trace_ids: set[str] = set()
    hex32_re = re.compile(r'"traceId"\s*:\s*"([0-9a-fA-F]{32})"')
    for rec in records:
        raw = json.dumps(rec)
        for match in hex32_re.findall(raw):
            trace_ids.add(match.lower())
    return trace_ids


def is_business_path(path_or_uri: str | None) -> bool:
    if not path_or_uri:
        return False
    return path_or_uri.startswith("/api/tx")


def build_reconciliation_report(
    log_dir: Path = DEFAULT_LOG_DIR,
    tomcat_log_path: Path = DEFAULT_TOMCAT_LOG,
    offsets: dict[str, int] | None = None,
) -> dict[str, Any]:
    off = offsets or {}
    router_logs = read_jsonl(log_dir / "router.jsonl", off.get("router.jsonl", 0))
    fw_logs = read_jsonl(log_dir / "firewall.jsonl", off.get("firewall.jsonl", 0))
    haproxy_logs = read_jsonl(log_dir / "haproxy_l4.jsonl", off.get("haproxy_l4.jsonl", 0))
    envoy_logs = read_jsonl(log_dir / "envoy_l7.jsonl", off.get("envoy_l7.jsonl", 0))
    tomcat_logs = read_jsonl(tomcat_log_path, off.get("tomcat_access.jsonl", 0))
    otel_logs = read_jsonl(log_dir / "otel_traces.jsonl", off.get("otel_traces.jsonl", 0))
    client_logs = read_jsonl(log_dir / "client_tx.jsonl", off.get("client_tx.jsonl", 0))

    otel_trace_ids = extract_otel_trace_ids(otel_logs)

    # 1. Business L7 records (/api/tx only, excluding /health & /metrics noise)
    envoy_txs = [e for e in envoy_logs if is_business_path(e.get("path"))]
    tomcat_txs = [t for t in tomcat_logs if is_business_path(t.get("uri"))]
    client_http_txs = [c for c in client_logs if c.get("tx_id")]
    client_missing_txs = [c for c in client_logs if c.get("mode") == "missing_tx"]

    envoy_by_tx: dict[str, dict[str, Any]] = {}
    envoy_conn_groups: dict[str, list[str]] = {}
    for e in envoy_txs:
        tx_id = e.get("tx_id") or ""
        if tx_id and tx_id != "-":
            envoy_by_tx[tx_id] = e
        conn_key = str(e.get("downstream_remote") or e.get("conn_id") or "unknown")
        envoy_conn_groups.setdefault(conn_key, []).append(tx_id)

    tomcat_by_tx: dict[str, dict[str, Any]] = {}
    tomcat_conn_groups: dict[str, list[str]] = {}
    for t in tomcat_txs:
        tx_id = t.get("tx_id") or ""
        if tx_id and tx_id != "-":
            tomcat_by_tx[tx_id] = t
        conn_key = f"{t.get('remote_ip')}:{t.get('remote_port')}"
        tomcat_conn_groups.setdefault(conn_key, []).append(tx_id)

    # 2. L4 Connection Action Breakdowns
    router_actions: dict[str, int] = {}
    for r in router_logs:
        if r.get("log_type") == "synthetic_router_flow":
            act = str(r.get("action") or "UNKNOWN")
            router_actions[act] = router_actions.get(act, 0) + 1

    fw_actions: dict[str, int] = {}
    for f in fw_logs:
        if f.get("log_type") == "synthetic_firewall":
            act = str(f.get("action") or "UNKNOWN")
            fw_actions[act] = fw_actions.get(act, 0) + 1

    haproxy_term_states: dict[str, int] = {}
    for h in haproxy_logs:
        ts = str(h.get("term_state") or "--")
        haproxy_term_states[ts] = haproxy_term_states.get(ts, 0) + 1

    # 3. Correlate sample transactions end-to-end across L7 + supporting L4 evidence
    correlated_txs: list[dict[str, Any]] = []
    all_tx_ids = list(dict.fromkeys([
        *[c["tx_id"] for c in client_http_txs],
        *envoy_by_tx.keys(),
        *tomcat_by_tx.keys(),
    ]))

    findings: list[dict[str, Any]] = []
    findings_counts: dict[tuple[str, str], int] = {}

    def add_finding(classification: str, hop: str, summary: str, evidence: dict[str, Any]) -> None:
        key = (classification, hop)
        findings_counts[key] = findings_counts.get(key, 0) + 1
        if len(findings) < 50:
            findings.append({
                "classification": classification,
                "hop": hop,
                "summary": summary,
                "evidence": evidence,
            })

    # Inspect Router/FW L4 blocks (CONFIRMED)
    for r in router_logs:
        if r.get("action") in ("FLOW_DROP", "FLOW_RESET", "UPSTREAM_UNREACHABLE"):
            add_finding(
                "CONFIRMED",
                "router",
                f"Synthetic router emitted {r.get('action')}",
                {"conn_id": r.get("conn_id"), "src": f"{r.get('src_ip')}:{r.get('src_port')}"},
            )
    for f in fw_logs:
        if f.get("action") in ("ACL_DENY_REJECT", "ACL_DENY_DROP", "UPSTREAM_UNREACHABLE"):
            add_finding(
                "CONFIRMED",
                "firewall",
                f"Synthetic firewall emitted {f.get('action')}",
                {"conn_id": f.get("conn_id"), "src": f"{f.get('src_ip')}:{f.get('src_port')}"},
            )

    # Inspect HAProxy non-clean L4 termination states
    for h in haproxy_logs:
        ts = str(h.get("term_state") or "--")
        if ts not in ("--", "cD", "CD", "sD", "SD"):
            add_finding(
                "CONFIRMED",
                "haproxy_l4",
                f"HAProxy TCP termination state '{ts}'",
                {"client": f"{h.get('client_ip')}:{h.get('client_port')}", "duration_ms": h.get("duration_ms")},
            )

    # Inspect L7 per-transaction hops
    for tx_id in all_tx_ids[-200:]:
        ev = envoy_by_tx.get(tx_id)
        tm = tomcat_by_tx.get(tx_id)
        trace_id = (
            (ev and extract_trace_id(ev.get("traceparent")))
            or (tm and (tm.get("trace_id") or extract_trace_id(tm.get("traceparent_in"))))
        )
        in_otel = bool(trace_id and trace_id in otel_trace_ids)
        ev_status = int(ev["status"]) if ev and ev.get("status") is not None else None
        tm_status = int(tm["status"]) if tm and tm.get("status") is not None else None

        if ev and tm is None:
            add_finding(
                "CONFIRMED" if (ev_status and ev_status >= 500) or ev.get("response_flags") not in ("-", "", None) else "UNKNOWN",
                "l7_to_tomcat_gap",
                "Envoy observed transaction absent from Tomcat access log",
                {"tx_id": tx_id, "envoy_status": ev_status, "response_flags": ev.get("response_flags")},
            )
        elif ev_status is not None and ev_status >= 500:
            if ev.get("response_flags") == "UT":
                hop = "envoy_l7"
            elif tm_status is not None and tm_status >= 500:
                hop = "tomcat_app"
            else:
                hop = "envoy_l7"
            add_finding(
                "CONFIRMED",
                hop,
                f"L7 failure HTTP {ev_status} observed at {hop}",
                {"tx_id": tx_id, "trace_id": trace_id, "response_flags": ev.get("response_flags")},
            )

        if len(correlated_txs) < 25:
            correlated_txs.append({
                "tx_id": tx_id,
                "trace_id": trace_id,
                "otel_span_recorded": in_otel,
                "envoy": {
                    "status": ev_status,
                    "duration_ms": ev.get("duration_ms"),
                    "downstream_remote": ev.get("downstream_remote"),
                    "upstream_local": ev.get("upstream_local"),
                    "conn_id": ev.get("conn_id"),
                } if ev else None,
                "tomcat": {
                    "status": tm_status,
                    "duration_ms": tm.get("duration_ms"),
                    "remote_socket": f"{tm.get('remote_ip')}:{tm.get('remote_port')}",
                    "thread": tm.get("thread"),
                } if tm else None,
            })

    # Reconcile Missing-TX / Pre-L7 stalls (INFERRED when L4 ACCEPT exists without L7 dispatch)
    fw_accepts = fw_actions.get("ACCEPT", 0)
    router_starts = router_actions.get("FLOW_START", 0)
    for cm in client_missing_txs:
        if fw_accepts > 0 or router_starts > 0:
            add_finding(
                "INFERRED",
                "pre_l7_healthy_tcp_missing_tx",
                "Healthy TCP establishment recorded by L4 hops without corresponding L7 transaction",
                {"attempt_id": cm.get("attempt_id"), "client_conn": cm.get("connection")},
            )
        else:
            add_finding(
                "UNKNOWN",
                "insufficient_telemetry",
                "Client missing_tx recorded with insufficient L4 telemetry to confirm TCP establishment",
                {"attempt_id": cm.get("attempt_id")},
            )

    shared_keepalive_conns = sum(1 for txs in envoy_conn_groups.values() if len(txs) > 1)
    max_tx_per_conn = max((len(txs) for txs in envoy_conn_groups.values()), default=0)

    envoy_count = len(envoy_txs)
    tomcat_count = len(tomcat_txs)
    client_count = len(client_http_txs)

    return {
        "schema_version": "phase3.correlator.v1",
        "stage_counts": {
            "client_http_tx": client_count,
            "client_missing_tx": len(client_missing_txs),
            "router_flows_started": router_starts,
            "firewall_accepted": fw_accepts,
            "haproxy_sessions": len(haproxy_logs),
            "envoy_l7_tx": envoy_count,
            "tomcat_tx": tomcat_count,
            "otel_unique_traces": len(otel_trace_ids),
        },
        "mismatches": {
            "envoy_minus_tomcat": envoy_count - tomcat_count,
            "client_minus_envoy": (client_count - envoy_count) if client_count > 0 else 0,
        },
        "keepalive_summary": {
            "envoy_unique_downstream_sockets": len(envoy_conn_groups),
            "envoy_shared_keepalive_sockets": shared_keepalive_conns,
            "envoy_max_tx_per_socket": max_tx_per_conn,
            "tomcat_unique_upstream_sockets": len(tomcat_conn_groups),
            "tomcat_max_tx_per_socket": max((len(txs) for txs in tomcat_conn_groups.values()), default=0),
        },
        "l4_breakdowns": {
            "router_actions": router_actions,
            "firewall_actions": fw_actions,
            "haproxy_term_states": haproxy_term_states,
        },
        "rca_summary": [
            {"classification": cls, "hop": hop, "count": cnt}
            for (cls, hop), cnt in sorted(findings_counts.items())
        ],
        "findings": findings,
        "sample_correlated_transactions": correlated_txs,
    }


def render_prometheus_metrics(report: dict[str, Any]) -> str:
    sc = report["stage_counts"]
    mm = report["mismatches"]
    ka = report["keepalive_summary"]
    lines = [
        "# HELP correlator_up Correlator service health status (1=UP).",
        "# TYPE correlator_up gauge",
        "correlator_up 1",
        "# HELP correlator_stage_transactions_total Transaction/trace counts observed per stage.",
        "# TYPE correlator_stage_transactions_total gauge",
        f'correlator_stage_transactions_total{{stage="client"}} {sc["client_http_tx"]}',
        f'correlator_stage_transactions_total{{stage="envoy_l7"}} {sc["envoy_l7_tx"]}',
        f'correlator_stage_transactions_total{{stage="tomcat"}} {sc["tomcat_tx"]}',
        f'correlator_stage_transactions_total{{stage="otel_traces"}} {sc["otel_unique_traces"]}',
        "# HELP correlator_tx_mismatch Stage-to-stage transaction count differences.",
        "# TYPE correlator_tx_mismatch gauge",
        f'correlator_tx_mismatch{{pair="envoy_minus_tomcat"}} {mm["envoy_minus_tomcat"]}',
        f'correlator_tx_mismatch{{pair="client_minus_envoy"}} {mm["client_minus_envoy"]}',
        "# HELP correlator_keepalive_shared_sockets TCP sockets carrying multiple sequential transactions.",
        "# TYPE correlator_keepalive_shared_sockets gauge",
        f'correlator_keepalive_shared_sockets {ka["envoy_shared_keepalive_sockets"]}',
        "# HELP correlator_keepalive_max_tx_per_socket Maximum transactions served over one TCP socket.",
        "# TYPE correlator_keepalive_max_tx_per_socket gauge",
        f'correlator_keepalive_max_tx_per_socket {ka["envoy_max_tx_per_socket"]}',
        "# HELP correlator_rca_findings_total Root cause findings grouped by classification and hop.",
        "# TYPE correlator_rca_findings_total gauge",
    ]
    if report["rca_summary"]:
        for item in report["rca_summary"]:
            lines.append(
                f'correlator_rca_findings_total{{classification="{item["classification"]}",hop="{item["hop"]}"}} {item["count"]}'
            )
    else:
        lines.append('correlator_rca_findings_total{classification="NONE",hop="none"} 0')
    return "\n".join(lines) + "\n"


class HAProxySyslogHandler(socketserver.BaseRequestHandler):
    log_path: Path = DEFAULT_LOG_DIR / "haproxy_l4.jsonl"
    write_lock = threading.Lock()

    def handle(self) -> None:
        raw = self.request[0].decode("utf-8", errors="replace").strip()
        idx = raw.find("{")
        if idx < 0:
            return
        payload = raw[idx:]
        try:
            obj = json.loads(payload)
        except json.JSONDecodeError:
            return
        with self.write_lock:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(obj, separators=(",", ":")) + "\n")


class CorrelatorHTTPHandler(http.server.BaseHTTPRequestHandler):
    log_dir: Path = DEFAULT_LOG_DIR
    tomcat_log: Path = DEFAULT_TOMCAT_LOG
    ingest_lock = threading.Lock()
    window_offsets: dict[str, int] = {}

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send(self, code: int, content_type: str, body: str) -> None:
        raw = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, "application/json", json.dumps({"status": "UP", "service": "tx-correlator"}))
        elif self.path == "/metrics":
            with CorrelatorHTTPHandler.ingest_lock:
                offsets_copy = dict(CorrelatorHTTPHandler.window_offsets)
            report = build_reconciliation_report(self.log_dir, self.tomcat_log, offsets_copy)
            self._send(200, "text/plain; version=0.0.4; charset=utf-8", render_prometheus_metrics(report))
        elif self.path == "/report":
            with CorrelatorHTTPHandler.ingest_lock:
                offsets_copy = dict(CorrelatorHTTPHandler.window_offsets)
            report = build_reconciliation_report(self.log_dir, self.tomcat_log, offsets_copy)
            self._send(200, "application/json", json.dumps(report, indent=2))
        else:
            self._send(404, "application/json", json.dumps({"error": "not_found"}))

    def do_POST(self) -> None:
        if self.path == "/reset-window":
            new_offsets = {
                "router.jsonl": count_lines(self.log_dir / "router.jsonl"),
                "firewall.jsonl": count_lines(self.log_dir / "firewall.jsonl"),
                "haproxy_l4.jsonl": count_lines(self.log_dir / "haproxy_l4.jsonl"),
                "envoy_l7.jsonl": count_lines(self.log_dir / "envoy_l7.jsonl"),
                "tomcat_access.jsonl": count_lines(self.tomcat_log),
                "otel_traces.jsonl": count_lines(self.log_dir / "otel_traces.jsonl"),
                "client_tx.jsonl": count_lines(self.log_dir / "client_tx.jsonl"),
            }
            with CorrelatorHTTPHandler.ingest_lock:
                CorrelatorHTTPHandler.window_offsets.clear()
                CorrelatorHTTPHandler.window_offsets.update(new_offsets)
            self._send(200, "application/json", json.dumps({"status": "window_reset", "offsets": new_offsets}))
            return
        stage_files = {
            "/ingest/client": self.log_dir / "client_tx.jsonl",
            "/ingest/router": self.log_dir / "router.jsonl",
            "/ingest/firewall": self.log_dir / "firewall.jsonl",
            "/ingest/haproxy": self.log_dir / "haproxy_l4.jsonl",
            "/ingest/envoy": self.log_dir / "envoy_l7.jsonl",
            "/ingest/tomcat": self.tomcat_log,
            "/ingest/otel": self.log_dir / "otel_traces.jsonl",
        }
        target_log = stage_files.get(self.path)
        if target_log is None:
            self._send(404, "application/json", json.dumps({"error": "not_found"}))
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8", errors="replace")
        lines_written = 0
        with CorrelatorHTTPHandler.ingest_lock:
            target_log.parent.mkdir(parents=True, exist_ok=True)
            with target_log.open("a", encoding="utf-8") as fh:
                for line in body.splitlines():
                    s = line.strip()
                    idx = s.find("{")
                    if idx >= 0:
                        fh.write(s[idx:] + "\n")
                        lines_written += 1
        self._send(200, "application/json", json.dumps({"ingested": lines_written, "stage": self.path.rsplit("/", 1)[-1]}))


def main() -> int:
    parser = argparse.ArgumentParser(description="Transaction Correlation & Reconciliation Service")
    parser.add_argument("--log-dir", default=str(DEFAULT_LOG_DIR))
    parser.add_argument("--tomcat-log", default=str(DEFAULT_TOMCAT_LOG))
    parser.add_argument("--http-port", type=int, default=9105)
    parser.add_argument("--syslog-port", type=int, default=5514)
    parser.add_argument("--once", action="store_true", help="Print reconciliation JSON once and exit")
    args = parser.parse_args()

    log_dir = Path(args.log_dir)
    tomcat_log = Path(args.tomcat_log)

    if args.once:
        print(json.dumps(build_reconciliation_report(log_dir, tomcat_log), indent=2))
        return 0

    log_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(log_dir, 0o777)
    except OSError:
        pass

    HAProxySyslogHandler.log_path = log_dir / "haproxy_l4.jsonl"
    CorrelatorHTTPHandler.log_dir = log_dir
    CorrelatorHTTPHandler.tomcat_log = tomcat_log

    syslog_server = socketserver.ThreadingUDPServer(("0.0.0.0", args.syslog_port), HAProxySyslogHandler)
    syslog_thread = threading.Thread(target=syslog_server.serve_forever, daemon=True)
    syslog_thread.start()

    http_server = http.server.ThreadingHTTPServer(("0.0.0.0", args.http_port), CorrelatorHTTPHandler)
    print(json.dumps({"service": "tx-correlator", "http_port": args.http_port, "syslog_udp_port": args.syslog_port}), flush=True)
    try:
        http_server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        http_server.shutdown()
        syslog_server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
