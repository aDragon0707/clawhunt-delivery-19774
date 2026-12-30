"""Build and run one submission against its own lab and state file."""
import json
import os
import shutil
import subprocess
import time
import urllib.request
import urllib.error
from pathlib import Path
from lab import Lab

ROOT = Path(__file__).resolve().parents[1]


def reset(folder):
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "fixtures/seed.json", folder / "lots.json")
    (folder / "events.json").write_text("{}", encoding="utf8")


class Session:
    def __init__(self, source, folder, fresh=True):
        self.folder = Path(folder).resolve()
        if fresh:
            reset(self.folder)
        self.exe = self.folder / ("plant.exe" if os.name == "nt" else "plant")
        env = dict(os.environ, GOWORK="off", GOPROXY="off", CGO_ENABLED="0", GOTOOLCHAIN="local")
        subprocess.run(["go", "build", "-p=2", "-buildvcs=false", "-o", self.exe, "."],
                       cwd=Path(source).resolve(), check=True, env=env, timeout=420)
        self.lab = Lab(self.folder / "events.json")
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            self.start()
        except BaseException:
            self.close()
            raise

    def start(self):
        ready = self.folder / "address"
        ready.unlink(missing_ok=True)
        self.proc = subprocess.Popen([self.exe, "-lab", self.lab.url], cwd=self.folder)
        for _ in range(300):
            if self.proc.poll() is not None:
                break
            if ready.is_file() and ready.stat().st_size:
                self.url = ready.read_text("utf8")
                from urllib.parse import urlsplit
                addr = urlsplit(self.url)
                if addr.scheme != "http" or addr.hostname != "127.0.0.1" or not addr.port:
                    raise ValueError("invalid bind address")
                return
            time.sleep(.03)
        raise RuntimeError("server unavailable")

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(5)

    def close(self):
        self.stop()
        self.lab.close()

    def call(self, path, body=None, trace="probe-17"):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data,
                                     {"Content-Type": "application/json", "X-Request-ID": trace})
        try:
            with self.http.open(req, timeout=3) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode().strip()
