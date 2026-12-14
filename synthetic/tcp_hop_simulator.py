#!/usr/bin/env python3
"""
Synthetic L3 Router & L4 Firewall Hop Simulator.

Explicitly SIMULATED network components for the local PoC:
- Operates strictly at TCP L4 stream forwarding (zero HTTP payload or X-Request-ID inspection).
- Records real downstream 5-tuple, upstream NAT socket 5-tuple, bytes, resets, drops, rejects,
  and idle timeouts as structured JSONL logs (stdout + shared log file) and Prometheus /metrics.
- Never claims to replace enterprise router NetFlow/IPFIX or hardware/cloud firewall appliances.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
import time
import urllib.parse
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class HopMetricsAndPolicy:
    def __init__(self, role: str, initial_mode: str, idle_timeout_sec: float, delay_ms: int) -> None:
        self.role = role
        self.mode = initial_mode
        self.idle_timeout_sec = idle_timeout_sec
        self.delay_ms = delay_ms

        self.active_connections = 0
        self.connections_total: dict[str, int] = {}
        self.drops_total = 0
        self.rejects_total = 0
        self.resets_total = 0
        self.timeouts_total = 0
        self.bytes_in_total = 0
        self.bytes_out_total = 0
        self.start_time = time.monotonic()

    def inc_conn(self, action: str) -> None:
        self.connections_total[action] = self.connections_total.get(action, 0) + 1

    def render_prometheus(self) -> str:
        prefix = "router" if self.role == "router" else "fw"
        lines = [
            f"# HELP {prefix}_connections_total Synthetic {self.role} L4 connection events by action.",
            f"# TYPE {prefix}_connections_total counter",
        ]
        for action, count in sorted(self.connections_total.items()):
            lines.append(f'{prefix}_connections_total{{action="{action}",simulated="true"}} {count}')

        lines.extend([
            f"# HELP {prefix}_active_connections Currently open TCP connections at {self.role}.",
            f"# TYPE {prefix}_active_connections gauge",
            f'{prefix}_active_connections{{simulated="true"}} {self.active_connections}',
            f"# HELP {prefix}_drops_total Connections dropped silently at {self.role}.",
            f"# TYPE {prefix}_drops_total counter",
            f'{prefix}_drops_total{{simulated="true"}} {self.drops_total}',
            f"# HELP {prefix}_rejects_total Connections actively rejected at {self.role}.",
            f"# TYPE {prefix}_rejects_total counter",
            f'{prefix}_rejects_total{{simulated="true"}} {self.rejects_total}',
            f"# HELP {prefix}_resets_total TCP resets/aborts observed at {self.role}.",
            f"# TYPE {prefix}_resets_total counter",
            f'{prefix}_resets_total{{simulated="true"}} {self.resets_total}',
            f"# HELP {prefix}_timeouts_total Connections closed due to idle/upstream timeout at {self.role}.",
            f"# TYPE {prefix}_timeouts_total counter",
            f'{prefix}_timeouts_total{{simulated="true"}} {self.timeouts_total}',
            f"# HELP {prefix}_bytes_total Bytes forwarded through {self.role}.",
            f"# TYPE {prefix}_bytes_total counter",
            f'{prefix}_bytes_total{{direction="in",simulated="true"}} {self.bytes_in_total}',
            f'{prefix}_bytes_total{{direction="out",simulated="true"}} {self.bytes_out_total}',
            f"# HELP {prefix}_fault_mode_active Current fault injection active (1=non-normal, 0=normal).",
            f"# TYPE {prefix}_fault_mode_active gauge",
            f'{prefix}_fault_mode_active{{mode="{self.mode}",simulated="true"}} {0 if self.mode in ("normal", "accept") else 1}',
            f"# HELP {prefix}_uptime_seconds Uptime of synthetic {self.role} emitter.",
            f"# TYPE {prefix}_uptime_seconds gauge",
            f'{prefix}_uptime_seconds{{simulated="true"}} {time.monotonic() - self.start_time:.3f}',
        ])
        return "\n".join(lines) + "\n"


class JsonLogger:
    def __init__(self, log_file: Path | None) -> None:
        self.log_file = log_file
        if self.log_file is not None:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, separators=(",", ":"))
        print(line, flush=True)
        if self.log_file is not None:
            with self.log_file.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")


async def pipe_stream(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    idle_timeout: float,
    stats: dict[str, Any],
    byte_key: str,
) -> str:
    """Forward raw L4 bytes cleanly until EOF, idle timeout, or reset."""
    try:
        while True:
            data = await asyncio.wait_for(reader.read(65536), timeout=idle_timeout)
            if not data:
                return "eof"
            stats[byte_key] += len(data)
            writer.write(data)
            await writer.drain()
    except asyncio.TimeoutError:
        return "timeout"
    except (ConnectionResetError, BrokenPipeError):
        return "reset"
    except OSError:
        return "reset"


async def handle_tcp_client(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    upstream_host: str,
    upstream_port: int,
    state: HopMetricsAndPolicy,
    logger: JsonLogger,
) -> None:
    conn_id = f"{state.role}-{uuid.uuid4().hex[:12]}"
    start_ns = time.monotonic_ns()
    start_utc = utc_now_iso()

    peer = client_writer.get_extra_info("peername") or ("unknown", 0)
    local = client_writer.get_extra_info("sockname") or ("0.0.0.0", 0)
    src_ip, src_port = str(peer[0]), int(peer[1])
    dst_ip, dst_port = str(local[0]), int(local[1])

    log_type = "synthetic_router_flow" if state.role == "router" else "synthetic_firewall"

    def close_writer(w: asyncio.StreamWriter | None) -> None:
        if w is not None:
            try:
                w.close()
            except Exception:
                pass

    # 1. Fault injection modes: drop / reject / blackhole
    mode = state.mode
    if mode in ("blackhole", "drop"):
        action = "FLOW_DROP" if state.role == "router" else "ACL_DENY_DROP"
        state.inc_conn(action)
        state.drops_total += 1
        logger.emit({
            "log_type": log_type,
            "simulated": True,
            "ts_utc": start_utc,
            "conn_id": conn_id,
            "action": action,
            "src_ip": src_ip,
            "src_port": src_port,
            "dst_ip": dst_ip,
            "dst_port": dst_port,
            "upstream": f"{upstream_host}:{upstream_port}",
            "reason": f"synthetic_{state.role}_{mode}",
        })
        # Brief pause mimics silent packet drop before socket cleanup
        await asyncio.sleep(0.25)
        close_writer(client_writer)
        return

    if mode in ("reset", "reject"):
        action = "FLOW_RESET" if state.role == "router" else "ACL_DENY_REJECT"
        state.inc_conn(action)
        state.rejects_total += 1
        state.resets_total += 1
        logger.emit({
            "log_type": log_type,
            "simulated": True,
            "ts_utc": start_utc,
            "conn_id": conn_id,
            "action": action,
            "src_ip": src_ip,
            "src_port": src_port,
            "dst_ip": dst_ip,
            "dst_port": dst_port,
            "upstream": f"{upstream_host}:{upstream_port}",
            "reason": f"synthetic_{state.role}_{mode}",
        })
        close_writer(client_writer)
        return

    if state.delay_ms > 0:
        await asyncio.sleep(state.delay_ms / 1000.0)

    # 2. Dial upstream hop transparently
    up_writer: asyncio.StreamWriter | None = None
    try:
        up_reader, up_writer = await asyncio.wait_for(
            asyncio.open_connection(upstream_host, upstream_port),
            timeout=5.0,
        )
    except Exception as exc:
        action = "UPSTREAM_UNREACHABLE"
        state.inc_conn(action)
        state.resets_total += 1
        logger.emit({
            "log_type": log_type,
            "simulated": True,
            "ts_utc": utc_now_iso(),
            "conn_id": conn_id,
            "action": action,
            "src_ip": src_ip,
            "src_port": src_port,
            "dst_ip": dst_ip,
            "dst_port": dst_port,
            "upstream": f"{upstream_host}:{upstream_port}",
            "error": str(exc),
        })
        close_writer(client_writer)
        return

    up_local = up_writer.get_extra_info("sockname") or ("0.0.0.0", 0)
    up_peer = up_writer.get_extra_info("peername") or (upstream_host, upstream_port)
    nat_src_ip, nat_src_port = str(up_local[0]), int(up_local[1])
    up_dst_ip, up_dst_port = str(up_peer[0]), int(up_peer[1])

    start_action = "FLOW_START" if state.role == "router" else "ACCEPT"
    state.inc_conn(start_action)
    state.active_connections += 1

    logger.emit({
        "log_type": log_type,
        "simulated": True,
        "ts_utc": start_utc,
        "conn_id": conn_id,
        "action": start_action,
        "src_ip": src_ip,
        "src_port": src_port,
        "dst_ip": dst_ip,
        "dst_port": dst_port,
        "nat_src_ip": nat_src_ip,
        "nat_src_port": nat_src_port,
        "up_dst_ip": up_dst_ip,
        "up_dst_port": up_dst_port,
    })

    counts = {"in": 0, "out": 0}
    try:
        t1 = asyncio.create_task(pipe_stream(client_reader, up_writer, state.idle_timeout_sec, counts, "in"))
        t2 = asyncio.create_task(pipe_stream(up_reader, client_writer, state.idle_timeout_sec, counts, "out"))
        done, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
        reason = "eof"
        for task in done:
            reason = task.result()
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    finally:
        state.active_connections = max(0, state.active_connections - 1)
        state.bytes_in_total += counts["in"]
        state.bytes_out_total += counts["out"]
        close_writer(client_writer)
        close_writer(up_writer)

    if reason == "reset":
        state.resets_total += 1
        end_action = "FLOW_RESET" if state.role == "router" else "RESET"
    elif reason == "timeout":
        state.timeouts_total += 1
        end_action = "FLOW_TIMEOUT" if state.role == "router" else "TIMEOUT"
    else:
        end_action = "FLOW_END" if state.role == "router" else "TEARDOWN"

    state.inc_conn(end_action)
    duration_ms = round((time.monotonic_ns() - start_ns) / 1_000_000.0, 3)

    logger.emit({
        "log_type": log_type,
        "simulated": True,
        "ts_utc": utc_now_iso(),
        "conn_id": conn_id,
        "action": end_action,
        "src_ip": src_ip,
        "src_port": src_port,
        "dst_ip": dst_ip,
        "dst_port": dst_port,
        "nat_src_ip": nat_src_ip,
        "nat_src_port": nat_src_port,
        "up_dst_ip": up_dst_ip,
        "up_dst_port": up_dst_port,
        "bytes_in": counts["in"],
        "bytes_out": counts["out"],
        "duration_ms": duration_ms,
        "close_reason": reason,
    })


async def handle_control_http(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    state: HopMetricsAndPolicy,
) -> None:
    try:
        raw = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=2.0)
    except Exception:
        writer.close()
        return

    first_line = raw.decode("ascii", errors="replace").splitlines()[0]
    parts = first_line.split()
    method = parts[0] if len(parts) > 0 else "GET"
    target = parts[1] if len(parts) > 1 else "/"
    parsed = urllib.parse.urlparse(target)
    qs = urllib.parse.parse_qs(parsed.query)

    status_line = "200 OK"
    content_type = "application/json; charset=utf-8"

    if parsed.path == "/metrics":
        content_type = "text/plain; version=0.0.4; charset=utf-8"
        body = state.render_prometheus()
    elif parsed.path == "/health":
        body = json.dumps({
            "status": "UP",
            "role": state.role,
            "simulated": True,
            "mode": state.mode,
            "active_connections": state.active_connections,
        })
    elif parsed.path == "/control":
        if "mode" in qs:
            new_mode = qs["mode"][0].strip().lower()
            allowed = ("normal", "blackhole", "reset") if state.role == "router" else ("accept", "drop", "reject")
            if new_mode in allowed:
                state.mode = new_mode
            else:
                status_line = "400 Bad Request"
        if "delay_ms" in qs:
            try:
                state.delay_ms = max(0, min(int(qs["delay_ms"][0]), 10000))
            except ValueError:
                status_line = "400 Bad Request"
        if "idle_timeout_sec" in qs:
            try:
                state.idle_timeout_sec = max(0.5, min(float(qs["idle_timeout_sec"][0]), 300.0))
            except ValueError:
                status_line = "400 Bad Request"
        body = json.dumps({
            "role": state.role,
            "simulated": True,
            "method": method,
            "mode": state.mode,
            "delay_ms": state.delay_ms,
            "idle_timeout_sec": state.idle_timeout_sec,
        })
    else:
        status_line = "404 Not Found"
        body = json.dumps({"error": "not_found"})

    body_bytes = body.encode("utf-8")
    resp = (
        f"HTTP/1.1 {status_line}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body_bytes)}\r\n"
        f"Connection: close\r\n\r\n"
    ).encode("ascii") + body_bytes
    writer.write(resp)
    await writer.drain()
    writer.close()


async def serve(args: argparse.Namespace) -> None:
    default_mode = "normal" if args.role == "router" else "accept"
    state = HopMetricsAndPolicy(
        role=args.role,
        initial_mode=args.mode or default_mode,
        idle_timeout_sec=args.idle_timeout_sec,
        delay_ms=args.delay_ms,
    )
    log_path = Path(args.log_file) if args.log_file else None
    logger = JsonLogger(log_path)

    tcp_server = await asyncio.start_server(
        lambda r, w: handle_tcp_client(r, w, args.upstream_host, args.upstream_port, state, logger),
        host=args.listen_host,
        port=args.listen_port,
        reuse_address=True,
    )
    ctrl_server = await asyncio.start_server(
        lambda r, w: handle_control_http(r, w, state),
        host="0.0.0.0",
        port=args.control_port,
        reuse_address=True,
    )

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    logger.emit({
        "log_type": "synthetic_hop_startup",
        "simulated": True,
        "ts_utc": utc_now_iso(),
        "role": args.role,
        "listen": f"{args.listen_host}:{args.listen_port}",
        "upstream": f"{args.upstream_host}:{args.upstream_port}",
        "control_port": args.control_port,
        "mode": state.mode,
    })

    await stop_event.wait()
    tcp_server.close()
    ctrl_server.close()
    await tcp_server.wait_closed()
    await ctrl_server.wait_closed()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Synthetic L4 Router / Firewall Hop Simulator")
    p.add_argument("--role", choices=("router", "firewall"), required=True)
    p.add_argument("--listen-host", default="0.0.0.0")
    p.add_argument("--listen-port", type=int, default=18080)
    p.add_argument("--upstream-host", required=True)
    p.add_argument("--upstream-port", type=int, required=True)
    p.add_argument("--control-port", type=int, default=9101)
    p.add_argument("--mode", default="")
    p.add_argument("--delay-ms", type=int, default=0)
    p.add_argument("--idle-timeout-sec", type=float, default=65.0)
    p.add_argument("--log-file", default=os.environ.get("HOP_LOG_FILE", ""))
    return p.parse_args()


if __name__ == "__main__":
    try:
        asyncio.run(serve(parse_args()))
    except KeyboardInterrupt:
        sys.exit(0)
