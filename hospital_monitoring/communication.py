"""Loopback HTTP transport isolated from domain logic and Tk widgets."""

import json
import urllib.request
from .common import PORT, TOKEN


class ADCLink:
    def __init__(self, port=PORT):
        self.port = port

    def request(self, route, payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{route}",
            data=data,
            headers={"X-Demo-Token": TOKEN, "Content-Type": "application/json"},
        )
        # This adapter only speaks plain HTTP to loopback. Do not initialize
        # system proxies or HTTPS certificate paths for this local demo.
        opener = urllib.request.OpenerDirector()
        opener.add_handler(urllib.request.HTTPHandler())
        opener.add_handler(urllib.request.HTTPDefaultErrorHandler())
        opener.add_handler(urllib.request.HTTPErrorProcessor())
        with opener.open(req, timeout=1.5) as response:
            return json.load(response)

    def snapshot(self):
        return self.request("/snapshot")

    def recovery(self, cabinet, category, occurrence):
        return self.request(
            "/recovery", {"cabinet": cabinet, "category": category, "occurrence": occurrence}
        )

    def respond(self, request_id, result):
        return self.request("/response", {"request_id": request_id, "result": result})

    def acknowledge(self, identifiers):
        return self.request("/ack", {"ids": identifiers})

    def authorize_ids(self, identifiers):
        return self.request("/authorized-ids", {"identifiers": identifiers})
