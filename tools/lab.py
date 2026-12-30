"""Local contract double. Only the harness can change failure modes."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Lab(ThreadingHTTPServer):
    def __init__(self, path):
        super().__init__(("127.0.0.1", 0), Receiver)
        self.path = Path(path)
        self.lock = threading.Lock()
        self.events = json.loads(self.path.read_text("utf8")) if self.path.exists() else {}
        self.requests = []
        self.mode = ""
        self.entered = threading.Event()
        self.resume = threading.Event()
        self.url = "http://127.0.0.1:%s" % self.server_port
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def close(self):
        self.resume.set()
        self.shutdown()
        self.server_close()


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        lab = self.server
        try:
            obj = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            key = obj["id"]
            if self.path not in ["/jobs", "/events"] or not key:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            self.send_error(400)
            return
        with lab.lock:
            lab.requests.append([self.path, self.headers.get("X-Request-ID"), obj])
            status = 204
            if self.path == "/events":
                if key in lab.events and lab.events[key] != obj:
                    status = 409
                else:
                    lab.events[key] = obj
                    lab.path.write_text(json.dumps(lab.events), encoding="utf8")
                    if lab.mode == "lost":
                        status = 503
            mode = lab.mode
        if self.path == "/jobs" and mode == "slow":
            lab.entered.set()
            lab.resume.wait(4)
        self.send_response(status)
        self.end_headers()
