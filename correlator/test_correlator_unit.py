#!/usr/bin/env python3
"""Offline unit tests for correlator/correlator_service.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import correlator_service as corr  # noqa: E402


class TestCorrelatorUnit(unittest.TestCase):
    def test_keepalive_confirmed_and_inferred_classification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp)
            tomcat_log = log_dir / "tomcat_access.jsonl"

            # Router logs: healthy flow + 1 drop
            (log_dir / "router.jsonl").write_text(
                "\n".join([
                    json.dumps({"log_type": "synthetic_router_flow", "action": "FLOW_START", "conn_id": "r1", "src_ip": "10.0.0.1", "src_port": 50001}),
                    json.dumps({"log_type": "synthetic_router_flow", "action": "FLOW_DROP", "conn_id": "r2", "src_ip": "10.0.0.1", "src_port": 50002}),
                ]) + "\n",
                encoding="utf-8",
            )
            # Firewall logs: 1 ACCEPT
            (log_dir / "firewall.jsonl").write_text(
                json.dumps({"log_type": "synthetic_firewall", "action": "ACCEPT", "conn_id": "f1", "src_ip": "10.0.0.2", "src_port": 40001}) + "\n",
                encoding="utf-8",
            )
            # HAProxy syslog logs
            (log_dir / "haproxy_l4.jsonl").write_text(
                json.dumps({"log_type": "haproxy_l4", "client_ip": "172.28.0.11", "client_port": 41000, "term_state": "--", "duration_ms": 120}) + "\n",
                encoding="utf-8",
            )
            # Envoy L7 logs: 2 transactions on SAME downstream_remote socket (keep-alive), one 200, one 500
            tp1 = "00-" + ("a" * 32) + "-1111111111111111-01"
            tp2 = "00-" + ("b" * 32) + "-2222222222222222-01"
            (log_dir / "envoy_l7.jsonl").write_text(
                "\n".join([
                    json.dumps({"log_type": "envoy_l7", "tx_id": "tx-1", "traceparent": tp1, "path": "/api/tx?mode=normal", "status": 200, "response_flags": "-", "duration_ms": 5, "downstream_remote": "172.28.0.12:35000", "conn_id": 7}),
                    json.dumps({"log_type": "envoy_l7", "tx_id": "tx-2", "traceparent": tp2, "path": "/api/tx?mode=error", "status": 500, "response_flags": "-", "duration_ms": 6, "downstream_remote": "172.28.0.12:35000", "conn_id": 7}),
                ]) + "\n",
                encoding="utf-8",
            )
            # Tomcat access log matches tx-1 and tx-2 + /health noise (must be excluded from tx count)
            tomcat_log.write_text(
                "\n".join([
                    json.dumps({"log_type": "tomcat_access", "uri": "/health", "status": 200, "tx_id": "tx-health", "trace_id": "c" * 32, "remote_ip": "172.28.0.13", "remote_port": "44000"}),
                    json.dumps({"log_type": "tomcat_access", "uri": "/api/tx", "status": 200, "tx_id": "tx-1", "trace_id": "a" * 32, "remote_ip": "172.28.0.13", "remote_port": "44002"}),
                    json.dumps({"log_type": "tomcat_access", "uri": "/api/tx", "status": 500, "tx_id": "tx-2", "trace_id": "b" * 32, "remote_ip": "172.28.0.13", "remote_port": "44002"}),
                ]) + "\n",
                encoding="utf-8",
            )
            # Client records include 1 missing_tx (healthy TCP, no L7 dispatch)
            (log_dir / "client_tx.jsonl").write_text(
                "\n".join([
                    json.dumps({"tx_id": "tx-1", "mode": "normal"}),
                    json.dumps({"tx_id": "tx-2", "mode": "error"}),
                    json.dumps({"tx_id": None, "attempt_id": "att-miss", "mode": "missing_tx", "connection": {"tcp_connected": True}}),
                ]) + "\n",
                encoding="utf-8",
            )

            report = corr.build_reconciliation_report(log_dir, tomcat_log)
            self.assertEqual(report["stage_counts"]["envoy_l7_tx"], 2)
            self.assertEqual(report["stage_counts"]["tomcat_tx"], 2)
            self.assertEqual(report["mismatches"]["envoy_minus_tomcat"], 0)
            self.assertEqual(report["keepalive_summary"]["envoy_shared_keepalive_sockets"], 1)
            self.assertEqual(report["keepalive_summary"]["envoy_max_tx_per_socket"], 2)

            classifications = {(x["classification"], x["hop"]): x["count"] for x in report["rca_summary"]}
            self.assertEqual(classifications.get(("CONFIRMED", "router")), 1)
            self.assertEqual(classifications.get(("CONFIRMED", "tomcat_app")), 1)
            self.assertEqual(classifications.get(("INFERRED", "pre_l7_healthy_tcp_missing_tx")), 1)

            # Verify window offset skipping returns 0 counts when skipping all lines
            empty_rep = corr.build_reconciliation_report(
                log_dir,
                tomcat_log,
                offsets={
                    "router.jsonl": 2,
                    "firewall.jsonl": 1,
                    "haproxy_l4.jsonl": 1,
                    "envoy_l7.jsonl": 2,
                    "tomcat_access.jsonl": 3,
                    "client_tx.jsonl": 3,
                },
            )
            self.assertEqual(empty_rep["stage_counts"]["envoy_l7_tx"], 0)
            self.assertEqual(empty_rep["stage_counts"]["tomcat_tx"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
