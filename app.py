import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


APP_DIR = Path(__file__).resolve().parent
ASSETS = {
    "/dashboard": ("dashboard.html", "text/html; charset=utf-8"),
    "/rollback-replay.js": ("rollback-replay.js", "text/javascript; charset=utf-8"),
    "/api/rollback-replay": ("evidence/rollback-replay.json", "application/json"),
}
_simulation_lock = threading.Lock()
_simulation_index = 0


def _env_flag(name):
    return os.getenv(name, "").lower() in {"1", "true", "yes", "on"}


def _identity():
    global _simulation_index

    simulated = _env_flag("KUBE_DEMO_SIMULATE")
    if simulated:
        replicas = max(1, min(int(os.getenv("SIMULATED_REPLICAS", "3")), 6))
        with _simulation_lock:
            replica = _simulation_index % replicas
            _simulation_index += 1
        pod = f"health-api-preview-{replica + 1}"
        node = "local-preview"
        namespace = "simulated"
    else:
        pod = os.getenv("POD_NAME", socket.gethostname())
        node = os.getenv("NODE_NAME", "local-machine")
        namespace = os.getenv("POD_NAMESPACE", "local")

    return {
        "service": "health-api",
        "status": "ok",
        "pod": pod,
        "namespace": namespace,
        "node": node,
        "version": os.getenv("APP_VERSION", "dev"),
        "environment": "local simulation" if simulated else os.getenv("APP_ENVIRONMENT", "local"),
        "simulated": simulated,
    }


def route(path):
    clean_path = urlsplit(path).path
    if clean_path == "/healthz":
        return 200, {"status": "ok"}
    if clean_path == "/":
        return 200, {"service": "health-api"}
    if clean_path == "/api/identity":
        return 200, _identity()
    return 404, {"error": "not found"}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        clean_path = urlsplit(self.path).path
        if clean_path in ASSETS:
            filename, content_type = ASSETS[clean_path]
            try:
                body = (APP_DIR / filename).read_bytes()
            except OSError:
                status = 503 if clean_path == "/api/rollback-replay" else 500
                self._send_json(status, {"error": "requested resource unavailable"})
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if clean_path == "/dashboard":
                self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'")
            self.end_headers()
            self.wfile.write(body)
            return

        status, payload = route(self.path)
        self._send_json(status, payload)

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        if not _env_flag("QUIET_HTTP_LOGS"):
            super().log_message(format, *args)


def serve(host="0.0.0.0", port=8080):
    with ThreadingHTTPServer((host, port), Handler) as server:
        print(f"Kube Delivery Dashboard listening on http://{host}:{port}/dashboard", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    serve()
