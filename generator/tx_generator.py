#!/usr/bin/env python3
"""
Phase 2 Transaction Generator (HTTP/1.1 Keep-Alive + W3C Trace Context).

Generates configurable HTTP/1.1 workloads against the Tomcat observability PoC:
- Unique X-Request-ID per request
- W3C traceparent (`00-<32hex>-<16hex>-01`) propagation
- Persistent TCP keep-alive connections carrying multiple sequential transactions
- Explicit connection-level metadata (local_ip, local_port, conn_id, socket_reused, tx_seq_on_conn)
- Deterministic modes: normal, slow, error, timeout, missing_tx, mixed
- Structured JSONL transaction log + summary report for Phase 3 correlation

Note: Uses Python stdlib `http.client` (HTTP/1.1). HTTP/2 is documented as a planned Phase 3
validation at the Envoy L7 LB boundary rather than simulated or misrepresented here.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import random
import secrets
import socket
import sys
import threading
import time
import urllib.parse
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SUPPORTED_MODES = ("normal", "slow", "error", "timeout", "missing_tx", "mixed")


@dataclass
class ConnectionMetadata:
    conn_id: str
    tcp_connected: bool
    socket_reused: bool
    tx_seq_on_conn: int
    local_ip: str | None
    local_port: int | None
    remote_ip: str | None
    remote_port: int | None


@dataclass
class TransactionRecord:
    schema_version: str
    attempt_id: str
    tx_id: str | None
    traceparent: str | None
    trace_id: str | None
    span_id: str | None
    response_tx_id: str | None
    response_trace_id: str | None
    response_traceparent: str | None
    tx_id_propagated: bool | None
    trace_id_propagated: bool | None
    mode: str
    method: str
    path: str
    protocol: str
    start_ts_utc: str
    end_ts_utc: str
    start_ts_ns: int
    end_ts_ns: int
    latency_ms: float
    status_code: int | None
    outcome: str
    error_type: str | None
    error_message: str | None
    connection: ConnectionMetadata


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def generate_traceparent() -> tuple[str, str, str]:
    """Return (traceparent, trace_id, span_id) conforming to W3C Trace Context v1."""
    trace_id = secrets.token_hex(16)
    span_id = secrets.token_hex(8)
    # Guard against astronomically unlikely all-zero IDs prohibited by W3C spec
    if int(trace_id, 16) == 0:
        trace_id = "1" + trace_id[1:]
    if int(span_id, 16) == 0:
        span_id = "1" + span_id[1:]
    return f"00-{trace_id}-{span_id}-01", trace_id, span_id


def parse_trace_id_from_traceparent(header_val: str | None) -> str | None:
    if not header_val:
        return None
    parts = header_val.strip().lower().split("-")
    if len(parts) == 4 and len(parts[1]) == 32:
        return parts[1]
    return None


class ThreadSafeSequence:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._val = 0

    def next_id(self) -> int:
        with self._lock:
            self._val += 1
            return self._val


class GlobalRateLimiter:
    """Simple thread-safe pacing limiter for steady target RPS."""

    def __init__(self, rps: float) -> None:
        self._interval = (1.0 / rps) if rps > 0 else 0.0
        self._lock = threading.Lock()
        self._next_ts = time.monotonic()

    def acquire(self) -> None:
        if self._interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            if now < self._next_ts:
                sleep_for = self._next_ts - now
                self._next_ts += self._interval
            else:
                sleep_for = 0.0
                self._next_ts = now + self._interval
        if sleep_for > 0:
            time.sleep(sleep_for)


def choose_mixed_mode(rng: random.Random) -> str:
    roll = rng.random()
    if roll < 0.70:
        return "normal"
    if roll < 0.80:
        return "slow"
    if roll < 0.90:
        return "error"
    if roll < 0.95:
        return "timeout"
    return "missing_tx"


def extract_socket_endpoints(sock: socket.socket | None) -> tuple[str | None, int | None, str | None, int | None]:
    if sock is None:
        return None, None, None, None
    try:
        local_ip, local_port = sock.getsockname()[:2]
    except OSError:
        local_ip, local_port = None, None
    try:
        remote_ip, remote_port = sock.getpeername()[:2]
    except OSError:
        remote_ip, remote_port = None, None
    return local_ip, local_port, remote_ip, remote_port


def execute_missing_tx(
    host: str,
    port: int,
    base_path: str,
    timeout_sec: float,
    worker_id: int,
    conn_seq: int,
    attempt_seq: int,
    hold_sec: float = 0.15,
) -> TransactionRecord:
    """
    Simulate Scenario 9 / missing-transaction traffic:
    TCP 3-way handshake succeeds cleanly, then incomplete HTTP framing is closed
    before L7 dispatch occurs. No X-Request-ID reaches the application.
    """
    attempt_id = f"att-{attempt_seq:06d}-{uuid.uuid4().hex[:8]}"
    conn_id = f"c-w{worker_id}-m{conn_seq}"
    start_utc = utc_now_iso()
    start_ns = time.perf_counter_ns()

    local_ip = local_port = remote_ip = remote_port = None
    tcp_connected = False
    outcome = "missing_tx"
    err_type = None
    err_msg = None
    sock: socket.socket | None = None

    try:
        sock = socket.create_connection((host, port), timeout=timeout_sec)
        tcp_connected = True
        local_ip, local_port, remote_ip, remote_port = extract_socket_endpoints(sock)
        # Send incomplete HTTP request (no terminating \r\n\r\n) so L7/Tomcat never dispatches a tx
        partial = (
            f"GET {base_path}?mode=normal HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"X-Incomplete-Probe: {attempt_id}\r\n"
        ).encode("ascii")
        sock.sendall(partial)
        time.sleep(hold_sec)
    except OSError as exc:
        outcome = "connection_error"
        err_type = type(exc).__name__
        err_msg = str(exc)
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    end_ns = time.perf_counter_ns()
    end_utc = utc_now_iso()
    latency_ms = round((end_ns - start_ns) / 1_000_000.0, 3)

    return TransactionRecord(
        schema_version="phase2.v1",
        attempt_id=attempt_id,
        tx_id=None,
        traceparent=None,
        trace_id=None,
        span_id=None,
        response_tx_id=None,
        response_trace_id=None,
        response_traceparent=None,
        tx_id_propagated=None,
        trace_id_propagated=None,
        mode="missing_tx",
        method="TCP_PARTIAL",
        path=base_path,
        protocol="TCP/HTTP1.1-INCOMPLETE",
        start_ts_utc=start_utc,
        end_ts_utc=end_utc,
        start_ts_ns=start_ns,
        end_ts_ns=end_ns,
        latency_ms=latency_ms,
        status_code=None,
        outcome=outcome,
        error_type=err_type,
        error_message=err_msg,
        connection=ConnectionMetadata(
            conn_id=conn_id,
            tcp_connected=tcp_connected,
            socket_reused=False,
            tx_seq_on_conn=1,
            local_ip=local_ip,
            local_port=local_port,
            remote_ip=remote_ip,
            remote_port=remote_port,
        ),
    )


class PersistentWorker:
    """Executes sequential HTTP/1.1 transactions over reusable TCP connections."""

    def __init__(
        self,
        worker_id: int,
        host: str,
        port: int,
        base_path: str,
        timeout_sec: float,
        requests_per_conn: int,
        slow_delay_ms: int | None,
        timeout_delay_ms: int | None,
    ) -> None:
        self.worker_id = worker_id
        self.host = host
        self.port = port
        self.base_path = base_path.rstrip("/") or "/api/tx"
        self.timeout_sec = timeout_sec
        self.requests_per_conn = max(1, requests_per_conn)
        self.slow_delay_ms = slow_delay_ms
        self.timeout_delay_ms = timeout_delay_ms

        self._conn: http.client.HTTPConnection | None = None
        self._conn_seq = 0
        self._tx_on_conn = 0
        self._local_ip: str | None = None
        self._local_port: int | None = None
        self._remote_ip: str | None = None
        self._remote_port: int | None = None

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except OSError:
                pass
            self._conn = None
        self._tx_on_conn = 0

    def _ensure_connection(self) -> tuple[str, bool, bool]:
        """Ensure an active HTTPConnection exists; return (conn_id, socket_reused, tcp_connected)."""
        if self._conn is not None and self._conn.sock is not None and self._tx_on_conn < self.requests_per_conn:
            return f"c-w{self.worker_id}-{self._conn_seq}", True, True

        self.close()
        self._conn_seq += 1
        self._conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout_sec)
        self._conn.connect()
        self._local_ip, self._local_port, self._remote_ip, self._remote_port = extract_socket_endpoints(self._conn.sock)
        return f"c-w{self.worker_id}-{self._conn_seq}", False, True

    def run_one(self, mode: str, seq_num: int) -> TransactionRecord:
        if mode == "missing_tx":
            self._conn_seq += 1
            return execute_missing_tx(
                host=self.host,
                port=self.port,
                base_path=self.base_path,
                timeout_sec=self.timeout_sec,
                worker_id=self.worker_id,
                conn_seq=self._conn_seq,
                attempt_seq=seq_num,
            )

        attempt_id = f"att-{seq_num:06d}-{uuid.uuid4().hex[:8]}"
        tx_id = f"tx-{int(time.time() * 1000)}-{seq_num:06d}-{uuid.uuid4().hex[:8]}"
        traceparent, trace_id, span_id = generate_traceparent()

        query_parts = [f"mode={urllib.parse.quote(mode)}"]
        if mode == "slow" and self.slow_delay_ms is not None:
            query_parts.append(f"delay_ms={self.slow_delay_ms}")
        elif mode == "timeout" and self.timeout_delay_ms is not None:
            query_parts.append(f"delay_ms={self.timeout_delay_ms}")
        req_path = f"{self.base_path}?{'&'.join(query_parts)}"

        start_utc = utc_now_iso()
        start_ns = time.perf_counter_ns()

        conn_id = f"c-w{self.worker_id}-{self._conn_seq + 1}"
        socket_reused = False
        tcp_connected = False
        tx_seq_on_conn = 1
        status_code: int | None = None
        response_tx_id: str | None = None
        response_trace_id: str | None = None
        response_traceparent: str | None = None
        tx_id_propagated: bool | None = None
        trace_id_propagated: bool | None = None
        outcome = "connection_error"
        err_type: str | None = None
        err_msg: str | None = None

        try:
            conn_id, socket_reused, tcp_connected = self._ensure_connection()
            self._tx_on_conn += 1
            tx_seq_on_conn = self._tx_on_conn

            close_after = self._tx_on_conn >= self.requests_per_conn
            headers = {
                "Host": f"{self.host}:{self.port}",
                "Connection": "close" if close_after else "keep-alive",
                "X-Request-ID": tx_id,
                "traceparent": traceparent,
                "X-Attempt-ID": attempt_id,
            }

            assert self._conn is not None
            self._conn.request("GET", req_path, headers=headers)
            resp = self._conn.getresponse()
            _ = resp.read()  # Drain body so keep-alive framing remains clean
            status_code = resp.status

            response_tx_id = resp.getheader("X-Request-ID")
            response_traceparent = resp.getheader("traceparent")
            response_trace_id = resp.getheader("X-Trace-ID") or parse_trace_id_from_traceparent(response_traceparent)

            tx_id_propagated = response_tx_id == tx_id
            trace_id_propagated = response_trace_id == trace_id

            if 200 <= status_code < 400:
                outcome = "slow_success" if mode == "slow" else "success"
            elif status_code == 504:
                outcome = "timeout"
            else:
                outcome = "app_error"

            resp_conn = (resp.getheader("Connection") or "").lower()
            if close_after or resp_conn == "close":
                self.close()

        except (TimeoutError, socket.timeout) as exc:
            outcome = "timeout"
            err_type = type(exc).__name__
            err_msg = str(exc) or "socket read timed out"
            self.close()  # Never reuse a socket after HTTP/1.1 read timeout
        except (OSError, http.client.HTTPException) as exc:
            outcome = "connection_error"
            err_type = type(exc).__name__
            err_msg = str(exc)
            self.close()

        end_ns = time.perf_counter_ns()
        end_utc = utc_now_iso()
        latency_ms = round((end_ns - start_ns) / 1_000_000.0, 3)

        return TransactionRecord(
            schema_version="phase2.v1",
            attempt_id=attempt_id,
            tx_id=tx_id,
            traceparent=traceparent,
            trace_id=trace_id,
            span_id=span_id,
            response_tx_id=response_tx_id,
            response_trace_id=response_trace_id,
            response_traceparent=response_traceparent,
            tx_id_propagated=tx_id_propagated,
            trace_id_propagated=trace_id_propagated,
            mode=mode,
            method="GET",
            path=req_path,
            protocol="HTTP/1.1",
            start_ts_utc=start_utc,
            end_ts_utc=end_utc,
            start_ts_ns=start_ns,
            end_ts_ns=end_ns,
            latency_ms=latency_ms,
            status_code=status_code,
            outcome=outcome,
            error_type=err_type,
            error_message=err_msg,
            connection=ConnectionMetadata(
                conn_id=conn_id,
                tcp_connected=tcp_connected,
                socket_reused=socket_reused,
                tx_seq_on_conn=tx_seq_on_conn,
                local_ip=self._local_ip,
                local_port=self._local_port,
                remote_ip=self._remote_ip,
                remote_port=self._remote_port,
            ),
        )


def percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def summarize_records(records: list[TransactionRecord]) -> dict[str, Any]:
    outcomes: dict[str, int] = {}
    tx_ids: list[str] = []
    trace_ids: list[str] = []
    conn_tx_counts: dict[str, int] = {}
    reused_count = 0
    tx_prop_ok = 0
    tx_prop_checked = 0
    trace_prop_ok = 0
    trace_prop_checked = 0
    latencies: list[float] = []

    for rec in records:
        outcomes[rec.outcome] = outcomes.get(rec.outcome, 0) + 1
        latencies.append(rec.latency_ms)
        if rec.tx_id:
            tx_ids.append(rec.tx_id)
        if rec.trace_id:
            trace_ids.append(rec.trace_id)
        if rec.connection.socket_reused:
            reused_count += 1
        conn_tx_counts[rec.connection.conn_id] = conn_tx_counts.get(rec.connection.conn_id, 0) + 1
        if rec.tx_id_propagated is not None:
            tx_prop_checked += 1
            if rec.tx_id_propagated:
                tx_prop_ok += 1
        if rec.trace_id_propagated is not None:
            trace_prop_checked += 1
            if rec.trace_id_propagated:
                trace_prop_ok += 1

    latencies.sort()
    total = len(records)
    unique_conns = len(conn_tx_counts)
    return {
        "total_attempts": total,
        "outcomes": outcomes,
        "unique_tx_ids": len(set(tx_ids)),
        "expected_tx_ids": len(tx_ids),
        "all_tx_ids_unique": len(set(tx_ids)) == len(tx_ids),
        "unique_trace_ids": len(set(trace_ids)),
        "tx_id_propagation_ok": tx_prop_ok,
        "tx_id_propagation_checked": tx_prop_checked,
        "trace_id_propagation_ok": trace_prop_ok,
        "trace_id_propagation_checked": trace_prop_checked,
        "unique_connections": unique_conns,
        "reused_socket_requests": reused_count,
        "max_tx_on_single_conn": max(conn_tx_counts.values()) if conn_tx_counts else 0,
        "avg_latency_ms": round(sum(latencies) / total, 3) if total else 0.0,
        "p50_latency_ms": percentile(latencies, 50),
        "p95_latency_ms": percentile(latencies, 95),
        "p99_latency_ms": percentile(latencies, 99),
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="HTTP/1.1 Keep-Alive Transaction Generator")
    parser.add_argument(
        "--target",
        default=os.environ.get("TARGET_BASE_URL", "http://127.0.0.1:18080") + "/api/tx",
        help="Target transaction URL (default: $TARGET_BASE_URL/api/tx or http://127.0.0.1:18080/api/tx)",
    )
    parser.add_argument("--mode", choices=SUPPORTED_MODES, default="normal", help="Workload mode")
    parser.add_argument("--protocol", choices=("http1.1", "http2"), default="http1.1", help="HTTP protocol")
    parser.add_argument("--concurrency", type=int, default=2, help="Number of worker threads")
    parser.add_argument("--rate", type=float, default=0.0, help="Target requests/sec across workers (0 = unthrottled)")
    parser.add_argument("--duration", type=float, default=0.0, help="Run duration in seconds (ignored if --total-requests > 0)")
    parser.add_argument("--total-requests", type=int, default=20, help="Exact total requests across workers (0 = use --duration)")
    parser.add_argument("--requests-per-conn", type=int, default=5, help="Sequential requests before recycling TCP socket")
    parser.add_argument("--timeout", type=float, default=1.5, help="Socket read timeout in seconds")
    parser.add_argument("--slow-delay-ms", type=int, default=400, help="Optional delay_ms parameter for slow mode")
    parser.add_argument("--timeout-delay-ms", type=int, default=3500, help="Optional delay_ms parameter for timeout mode")
    parser.add_argument("--output", default="", help="Optional path to write JSONL transaction records")
    parser.add_argument("--summary-output", default="", help="Optional path to write JSON summary report")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic PRNG seed for mixed mode")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])

    if args.protocol == "http2":
        print(
            "ERROR: HTTP/2 ('http2') is not implemented in Phase 2 stdlib generator. "
            "Python http.client supports HTTP/1.1 only; HTTP/2 (h2/h2c) is a planned Phase 3 "
            "validation at the Envoy L7 LB boundary (see generator/README.md).",
            file=sys.stderr,
        )
        return 2

    parsed = urllib.parse.urlparse(args.target)
    if parsed.scheme != "http" or not parsed.hostname:
        print(f"ERROR: Unsupported target URL '{args.target}'. Expected http://host[:port]/path", file=sys.stderr)
        return 2

    host = parsed.hostname
    port = parsed.port or 80
    base_path = parsed.path or "/api/tx"

    if args.total_requests <= 0 and args.duration <= 0:
        print("ERROR: Specify either --total-requests > 0 or --duration > 0.", file=sys.stderr)
        return 2

    seq = ThreadSafeSequence()
    limiter = GlobalRateLimiter(args.rate)
    deadline = (time.monotonic() + args.duration) if args.duration > 0 and args.total_requests <= 0 else None
    remaining_lock = threading.Lock()
    remaining = args.total_requests

    records: list[TransactionRecord] = []
    records_lock = threading.Lock()

    def take_slot() -> bool:
        nonlocal remaining
        if deadline is not None:
            return time.monotonic() < deadline
        with remaining_lock:
            if remaining <= 0:
                return False
            remaining -= 1
            return True

    def worker_loop(worker_id: int) -> None:
        rng = random.Random(args.seed + worker_id)
        worker = PersistentWorker(
            worker_id=worker_id,
            host=host,
            port=port,
            base_path=base_path,
            timeout_sec=args.timeout,
            requests_per_conn=args.requests_per_conn,
            slow_delay_ms=args.slow_delay_ms,
            timeout_delay_ms=args.timeout_delay_ms,
        )
        local_records: list[TransactionRecord] = []
        try:
            while take_slot():
                limiter.acquire()
                req_mode = choose_mixed_mode(rng) if args.mode == "mixed" else args.mode
                rec = worker.run_one(req_mode, seq.next_id())
                local_records.append(rec)
        finally:
            worker.close()
            with records_lock:
                records.extend(local_records)

    threads = [
        threading.Thread(target=worker_loop, args=(wid,), name=f"tx-worker-{wid}", daemon=True)
        for wid in range(1, max(1, args.concurrency) + 1)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    records.sort(key=lambda r: r.start_ts_ns)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8") as fh:
            for rec in records:
                fh.write(json.dumps(asdict(rec)) + "\n")

    summary = summarize_records(records)
    summary["target"] = args.target
    summary["mode"] = args.mode
    summary["protocol"] = args.protocol

    if args.summary_output:
        sum_path = Path(args.summary_output)
        sum_path.parent.mkdir(parents=True, exist_ok=True)
        sum_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
