"""Loopback server boundary; owns routes, authentication header and HTTP encoding."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .common import PORT, TOKEN


def serve(sim, port=PORT):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def answer(self, status, obj):
            data = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get("X-Demo-Token") != TOKEN:
                return self.answer(403, {"error": "Invalid demo peer token"})
            if self.path != "/snapshot":
                return self.answer(404, {"error": "Unknown route"})
            self.answer(200, sim.snapshot())

        def do_POST(self):
            if self.headers.get("X-Demo-Token") != TOKEN:
                return self.answer(403, {"error": "Invalid demo peer token"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if n > 65536:
                    raise ValueError("Request too large")
                data = json.loads(self.rfile.read(n))
                if self.path == "/recovery":
                    return self.answer(200, sim.recover(data))
                if self.path == "/response":
                    sim.receive_response(data["request_id"], data["result"])
                    return self.answer(200, {"received": True})
                self.answer(404, {"error": "Unknown route"})
            except (ValueError, KeyError) as e:
                self.answer(400, {"error": str(e)})

    class LocalServer(ThreadingHTTPServer):
        allow_reuse_address = False

    server = LocalServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
