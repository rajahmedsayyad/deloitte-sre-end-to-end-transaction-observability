#!/usr/bin/env python3
"""
Lightweight non-blocking JSONL tail-and-ship helper for multi-node Kubernetes pods.
Runs asynchronously as a tiny sidecar (`python:3.12.5-alpine`); drops/retries cleanly without
ever blocking main container traffic if the correlator service is unavailable.
"""

from __future__ import annotations

import argparse
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def ship_batch(url: str, lines: list[str]) -> bool:
    if not lines:
        return True
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/x-ndjson"},
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Non-blocking JSONL sidecar shipper")
    parser.add_argument("--file", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--interval", type=float, default=0.5)
    args = parser.parse_args()

    path = Path(args.file)
    offset = 0
    pending: list[str] = []

    while True:
        try:
            if path.exists():
                size = path.stat().st_size
                if size < offset:
                    offset = 0
                if size > offset:
                    with path.open("r", encoding="utf-8", errors="replace") as fh:
                        fh.seek(offset)
                        chunk = fh.read()
                        offset = fh.tell()
                    for line in chunk.splitlines():
                        s = line.strip()
                        if s:
                            pending.append(s)
                            if len(pending) > 2000:
                                pending = pending[-1000:]  # Bounded drop if correlator down long-term
            if pending:
                batch = pending[:200]
                if ship_batch(args.url, batch):
                    pending = pending[len(batch):]
        except Exception as exc:
            print(f"log_shipper warn: {exc}", file=sys.stderr, flush=True)
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
