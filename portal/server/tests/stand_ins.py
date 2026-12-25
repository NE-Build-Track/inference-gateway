"""Servers for the tests and for trying the portal by hand. Nothing here is sent to anybody."""

import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import uvicorn


@contextmanager
def serving(app, port=0) -> Iterator[int]:
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_config=None, access_log=False))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        end = time.monotonic() + 10
        while not server.started:
            assert thread.is_alive() and time.monotonic() < end, "The server did not start"
            time.sleep(0.005)
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(10)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Resend:
    """Answers as Resend does, and keeps what it was sent."""

    def __init__(self, port=0):
        self.sent, self.keys, self.status, self.delay = [], [], 200, 0.0
        self.arrived = threading.Condition()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                """What has been sent, for a test in a browser to read its code from."""
                self.answer(200, outer.sent)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                time.sleep(outer.delay)
                failed = {"statusCode": outer.status, "name": "x", "message": f"No: {body['to']}"}
                self.answer(outer.status, {"id": "e1"} if outer.status == 200 else failed)
                with outer.arrived:
                    outer.sent.append({"path": self.path, **body})
                    outer.keys.append(self.headers["Authorization"])
                    outer.arrived.notify_all()

            def answer(self, status, body):
                content = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/mail"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def wait(self, count: int = 1) -> dict:
        with self.arrived:
            assert self.arrived.wait_for(lambda: len(self.sent) >= count, 5), "No email came"
            return self.sent[count - 1]
