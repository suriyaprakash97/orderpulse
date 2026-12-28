"""Offline demo HTTP API and dashboard. Bind loopback only; never deploy this UI."""
from __future__ import annotations
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit
from .store import EventStore
from .demo import scenario, duplicate, invalid

STATIC = Path(__file__).with_name("static")
MAX_REQUEST = 2_000_000


def make_server(store: EventStore, port: int = 8080) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "OrderPulse/0.1"

        def log_message(self, fmt, *args):
            # Avoid logging body or sensitive identifiers.
            pass

        def send_bytes(self, data, status, mime):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def json(self, obj, status=200):
            self.send_bytes(json.dumps(obj, ensure_ascii=True).encode(), status, "application/json")

        def allowed_host(self):
            return self.headers.get("Host", "").split(":")[0] in ("localhost", "127.0.0.1")

        def read_json(self):
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError("Content-Type application/json required")
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= MAX_REQUEST:
                raise ValueError("Request is empty or exceeds 2 MB")
            return json.loads(self.rfile.read(n), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid number")))

        def do_GET(self):
            if not self.allowed_host():
                return self.json({"error": "Local host only"}, 403)
            path = urlsplit(self.path).path
            if path == "/api/dashboard":
                return self.json(store.dashboard())
            if path == "/health":
                return self.json({"status": "ok", "mode": "local"})
            paths = {"/": ("index.html","text/html; charset=utf-8"),
                     "/app.js": ("app.js","application/javascript; charset=utf-8"),
                     "/style.css": ("style.css","text/css; charset=utf-8")}
            if path in paths:
                file, mime = paths[path]
                return self.send_bytes((STATIC/file).read_bytes(), 200, mime)
            return self.json({"error": "Not found"}, 404)

        def do_POST(self):
            origin = self.headers.get("Origin")
            if not self.allowed_host() or (origin and origin not in (f"http://{self.headers['Host']}",)):
                return self.json({"error": "Local same-origin requests only"}, 403)
            try:
                body = self.read_json()
                path = urlsplit(self.path).path
                if path == "/api/events":
                    events = body if isinstance(body, list) else [body]
                    return self.json({"accepted_into_inbox": store.submit(events)}, 202)
                if not isinstance(body, dict):
                    raise ValueError("Expected an object")
                if path == "/api/pause":
                    if type(body.get("paused")) is not bool:
                        raise ValueError("paused must be true or false")
                    store.pause(body["paused"])
                    return self.json({"paused": body["paused"]})
                if path == "/api/demo":
                    action = body.get("action")
                    if action == "seed":
                        count = body.get("count", 40)
                        if type(count) is not int:
                            raise ValueError("count must be integer")
                        events = scenario(count)
                        if store.dashboard()["inventory"]:
                            events = [e for e in events if e["event_type"] != "inventory.snapshot"]
                        return self.json({"queued": len(store.submit(events))}, 202)
                    last = store.recent_accepted()
                    if last is None:
                        raise ValueError("Generate and process sample events first")
                    if action == "duplicate":
                        return self.json({"queued": len(store.submit([duplicate(last)]))}, 202)
                    if action == "invalid":
                        return self.json({"queued": len(store.submit([invalid(last)]))}, 202)
                    raise ValueError("Unknown demo action")
                if path == "/api/replay":
                    return self.json(store.replay())
                if path == "/api/repair":
                    source_id = body.get("source_id")
                    if type(source_id) is not int or "event" not in body:
                        raise ValueError("source_id and event are required")
                    return self.json({"queued": store.submit([body["event"]], repaired_from=source_id)}, 202)
                return self.json({"error": "Not found"}, 404)
            except (ValueError, TypeError, OverflowError) as exc:
                return self.json({"error": str(exc)}, 400)
            except Exception:
                return self.json({"error": "Local worker/storage error; inspect server logs"}, 500)
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def run_worker(store: EventStore, stop: threading.Event, interval: float = 0.25):
    while not stop.is_set():
        try:
            store.process_batch()
        except Exception as exc:
            print(f"Worker rolled back batch: {type(exc).__name__}", flush=True)
        stop.wait(interval)


def main():
    parser = argparse.ArgumentParser(description="Run OrderPulse without Azure access")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default="data/orderpulse.sqlite")
    parser.add_argument("--seed", action="store_true", help="queue synthetic events if database empty")
    args = parser.parse_args()
    store = EventStore(args.db)
    if args.seed and not sum(store.dashboard()["counts"].values()):
        store.submit(scenario())
    server = make_server(store, args.port)
    stop = threading.Event()
    thread = threading.Thread(target=run_worker, args=(store, stop), daemon=True)
    thread.start()
    print(f"OrderPulse local demo: http://127.0.0.1:{server.server_port} | no Azure resources", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        thread.join(timeout=5)
        server.server_close()


if __name__ == "__main__":
    main()
