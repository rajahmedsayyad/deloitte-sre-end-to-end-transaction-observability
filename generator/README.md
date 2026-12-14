# Python Transaction Generator (`generator/`)

## Design & SRE Rationale
- **Zero third-party dependency runtime:** Built purely on Python standard library (`http.client`, `socket`, `threading`, `secrets`, `uuid`) so it runs identically on the host (`Python 3.14`) and inside `python:3.12.5-alpine`.
- **Direct L4/L7 Socket Visibility:** Unlike high-level clients that hide ephemeral sockets, `PersistentWorker` uses `http.client.HTTPConnection` and inspects `sock.getsockname()` / `sock.getpeername()` directly. Every JSONL line proves:
  - Which `conn_id` and `(local_ip, local_port)` handled the request.
  - Whether the TCP socket was newly opened (`socket_reused: false, tx_seq_on_conn: 1`) or reused across persistent HTTP/1.1 keep-alive (`socket_reused: true, tx_seq_on_conn: 2..N`).
- **Unique Request & W3C Trace Context:**
  - `X-Request-ID`: `tx-<epoch_ms>-<seq>-<8hex>` (thread-safe sequence + UUIDv4 suffix).
  - `traceparent`: `00-<32hex_trace_id>-<16hex_span_id>-01` per W3C Trace Context v1.
- **Test Modes:**
  - `normal`: fast `GET /api/tx?mode=normal` -> HTTP `200` (`success`)
  - `slow`: `GET /api/tx?mode=slow&delay_ms=400` -> HTTP `200` (`slow_success`)
  - `error`: `GET /api/tx?mode=error` -> HTTP `500` (`app_error`)
  - `timeout`: `GET /api/tx?mode=timeout&delay_ms=3500` with client `--timeout 1.5` -> `TimeoutError` (`timeout`, socket closed cleanly to prevent HTTP/1.1 frame corruption)
  - `missing_tx`: opens a real TCP socket (`tcp_connected: true`), sends an incomplete HTTP header without `\r\n\r\n`, and closes -> mimics a healthy L4 connection with zero L7/Tomcat transaction records (Phase 4 Scenario 9).
  - `mixed`: weighted workload (`70% normal`, `10% slow`, `10% error`, `5% timeout`, `5% missing_tx`).

## HTTP/2 Status (Explicit Boundary)
- `--protocol http1.1` is implemented and tested in Phase 2.
- `--protocol http2` intentionally exits with status `2` and is tracked as a **planned Phase 3 validation** once `envoyproxy/envoy:v1.31.2` terminates downstream HTTP/2 (`h2`) / upstream `h2c`.
