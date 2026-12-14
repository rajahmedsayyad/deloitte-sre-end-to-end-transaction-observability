#!/usr/bin/env python3
"""Offline unit tests for generator/tx_generator.py (zero network dependencies)."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tx_generator as gen  # noqa: E402


TRACEPARENT_REGEX = re.compile(r"^00-[0-9a-f]{32}-[0-9a-f]{16}-01$")


class TestTransactionGeneratorUnit(unittest.TestCase):
    def test_generate_traceparent_format_and_uniqueness(self) -> None:
        seen_traces: set[str] = set()
        seen_spans: set[str] = set()
        for _ in range(100):
            tp, tid, sid = gen.generate_traceparent()
            self.assertRegex(tp, TRACEPARENT_REGEX)
            self.assertNotEqual(int(tid, 16), 0)
            self.assertNotEqual(int(sid, 16), 0)
            seen_traces.add(tid)
            seen_spans.add(sid)
        self.assertEqual(len(seen_traces), 100)
        self.assertEqual(len(seen_spans), 100)

    def test_parse_trace_id(self) -> None:
        tid = "a" * 32
        sid = "b" * 16
        self.assertEqual(gen.parse_trace_id_from_traceparent(f"00-{tid}-{sid}-01"), tid)
        self.assertIsNone(gen.parse_trace_id_from_traceparent("invalid-header"))
        self.assertIsNone(gen.parse_trace_id_from_traceparent(None))

    def test_http2_explicitly_rejected_in_phase2(self) -> None:
        rc = gen.main(["--protocol", "http2", "--total-requests", "1"])
        self.assertEqual(rc, 2)

    def test_summarize_records_aggregation(self) -> None:
        records = [
            gen.TransactionRecord(
                schema_version="phase2.v1",
                attempt_id="a1",
                tx_id="tx-1",
                traceparent="00-" + ("1" * 32) + "-" + ("2" * 16) + "-01",
                trace_id="1" * 32,
                span_id="2" * 16,
                response_tx_id="tx-1",
                response_trace_id="1" * 32,
                response_traceparent="00-" + ("1" * 32) + "-" + ("3" * 16) + "-01",
                tx_id_propagated=True,
                trace_id_propagated=True,
                mode="normal",
                method="GET",
                path="/api/tx?mode=normal",
                protocol="HTTP/1.1",
                start_ts_utc="2026-01-01T00:00:00Z",
                end_ts_utc="2026-01-01T00:00:00Z",
                start_ts_ns=100,
                end_ts_ns=200,
                latency_ms=4.0,
                status_code=200,
                outcome="success",
                error_type=None,
                error_message=None,
                connection=gen.ConnectionMetadata("c-w1-1", True, False, 1, "127.0.0.1", 50000, "127.0.0.1", 18080),
            ),
            gen.TransactionRecord(
                schema_version="phase2.v1",
                attempt_id="a2",
                tx_id="tx-2",
                traceparent="00-" + ("4" * 32) + "-" + ("5" * 16) + "-01",
                trace_id="4" * 32,
                span_id="5" * 16,
                response_tx_id="tx-2",
                response_trace_id="4" * 32,
                response_traceparent="00-" + ("4" * 32) + "-" + ("6" * 16) + "-01",
                tx_id_propagated=True,
                trace_id_propagated=True,
                mode="normal",
                method="GET",
                path="/api/tx?mode=normal",
                protocol="HTTP/1.1",
                start_ts_utc="2026-01-01T00:00:01Z",
                end_ts_utc="2026-01-01T00:00:01Z",
                start_ts_ns=300,
                end_ts_ns=400,
                latency_ms=6.0,
                status_code=200,
                outcome="success",
                error_type=None,
                error_message=None,
                connection=gen.ConnectionMetadata("c-w1-1", True, True, 2, "127.0.0.1", 50000, "127.0.0.1", 18080),
            ),
        ]
        summary = gen.summarize_records(records)
        self.assertEqual(summary["total_attempts"], 2)
        self.assertTrue(summary["all_tx_ids_unique"])
        self.assertEqual(summary["unique_connections"], 1)
        self.assertEqual(summary["reused_socket_requests"], 1)
        self.assertEqual(summary["max_tx_on_single_conn"], 2)
        self.assertEqual(summary["tx_id_propagation_ok"], 2)
        self.assertEqual(summary["trace_id_propagation_ok"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
