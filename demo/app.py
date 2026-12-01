"""Seed a harmless marker in a test container and expose read-only health and status."""
import hashlib
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

artifact = Path("/tmp/dfir-lab-artifact.txt")
marker = None
if os.environ.get("DFIR_LAB_SEED") == "1":
    marker = b"DFIR_PUBLIC_LAB_MARKER"
    artifact.write_text("Synthetic DFIR lab artifact\n", encoding="utf-8")
    print(json.dumps({"event": "synthetic_marker_seeded"}), flush=True)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/healthz":
            status, data = 200, {"status": "ok"}
        elif self.path == "/status":
            status, data = 200, {
                "hostname": os.environ.get("POD_NAME"),
                "marker_sha256": hashlib.sha256(marker).hexdigest() if marker else None,
                "artifact_exists": artifact.exists(),
            }
        else:
            status, data = 404, {"error": "not found"}
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
