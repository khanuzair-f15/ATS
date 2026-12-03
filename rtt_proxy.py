"""Q15: minimal benchmark-only TCP latency-injection proxy (stdlib only).

Forwards a local PostgreSQL connection to the real server, injecting latency
per round trip: 10 ms on the client->server direction + 10 ms on the
server->client direction = ~20 ms added per request/response exchange (NOT
20 ms per direction).

Chunk-based: each recv() burst on one leg is delayed before forwarding. The
benchmark workloads exchange small request/response bursts (20-row pages), so
one burst per direction per exchange is the common case; bulk transfers would
observe additional per-chunk delay (documented ceiling).

Run standalone: python rtt_proxy.py [listen_port] [target_port] [delay_ms_per_leg]
Terminate: Ctrl+C or kill the process; sockets are daemon threads.
"""
from __future__ import annotations

import socket
import sys
import threading
import time

LISTEN_HOST = "127.0.0.1"


def pump(src: socket.socket, dst: socket.socket, delay_ms: float, label: str,
         stats: dict) -> None:
    """Forward one direction, delaying each chunk by delay_ms."""
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            stats[f"{label}_chunks"] += 1
            if delay_ms > 0:
                time.sleep(delay_ms / 1000.0)
            dst.sendall(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def handle(client: socket.socket, target_host: str, target_port: int,
           delay_ms_per_leg: float, stats: dict) -> None:
    try:
        server = socket.create_connection((target_host, target_port), timeout=10)
    except OSError:
        client.close()
        return
    stats["connections"] += 1
    t1 = threading.Thread(target=pump, args=(client, server, delay_ms_per_leg, "c2s", stats), daemon=True)
    t2 = threading.Thread(target=pump, args=(server, client, delay_ms_per_leg, "s2c", stats), daemon=True)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    client.close()
    server.close()
    stats["connections_closed"] += 1


def main() -> None:
    listen_port = int(sys.argv[1]) if len(sys.argv) > 1 else 55433
    target_port = int(sys.argv[2]) if len(sys.argv) > 2 else 55432
    delay_ms = float(sys.argv[3]) if len(sys.argv) > 3 else 10.0

    stats = {"connections": 0, "connections_closed": 0,
             "c2s_chunks": 0, "s2c_chunks": 0}
    lock = threading.Lock()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((LISTEN_HOST, listen_port))
    srv.listen(16)
    print(f"RTT proxy: 127.0.0.1:{listen_port} -> 127.0.0.1:{target_port} "
          f"(+{delay_ms}ms per leg = +{2 * delay_ms}ms per exchange)", flush=True)

    def report():
        while True:
            time.sleep(30)
            with lock:
                print(f"[stats] conns={stats['connections']} closed={stats['connections_closed']} "
                      f"c2s_chunks={stats['c2s_chunks']} s2c_chunks={stats['s2c_chunks']}",
                      flush=True)

    threading.Thread(target=report, daemon=True).start()

    try:
        while True:
            client, _ = srv.accept()
            threading.Thread(
                target=handle,
                args=(client, LISTEN_HOST, target_port, delay_ms, stats),
                daemon=True).start()
    except KeyboardInterrupt:
        print("\nproxy stopping", flush=True)
    finally:
        srv.close()


if __name__ == "__main__":
    main()
