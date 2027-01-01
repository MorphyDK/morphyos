"""A small pretend home for the tests: a Proxmox with four machines, the ntfy server, and MorphyOS itself.

Everything runs on this computer only, with made-up names and passwords, and is gone afterwards.
"""
import http.client
import json
import os
import re
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PASSWORD = "only-for-the-tests"
SECRET = "11111111-2222-3333-4444-555555555555"
MACHINES = {101: ("plex", "lxc"), 102: ("web", "lxc"), 103: ("windows11", "qemu"), 104: ("my<b>box", "lxc")}      # the last one tries to be nasty
PVE, NTFY, HTTP, HTTPS, PLEX = 18006, 18007, 18080, 18443, 18008


class Proxmox(BaseHTTPRequestHandler):
    stopped, rights, answers = set(), {}, True

    def log_message(self, *_):
        pass

    def do_GET(self):
        if not Proxmox.answers:
            return self.connection.close()
        if self.headers.get("Authorization") != f"PVEAPIToken=root@pam!morphyos={SECRET}":
            return self.reply(None, 401)
        p, gb = self.path.removeprefix("/api2/json"), 1024 ** 3
        if p == "/access/permissions":
            return self.reply({"/": {"Sys.Audit": 1, "VM.Audit": 1, "Datastore.Audit": 1, "VM.GuestAgent.Audit": 1, **Proxmox.rights}})
        if p == "/nodes":
            return self.reply([{"node": "pve"}])
        if p == "/nodes/pve/status":
            return self.reply({"cpu": .06, "cpuinfo": {"cpus": 8, "model": "Test"}, "memory": {"used": 8 * gb, "total": 32 * gb}, "uptime": 90000 + int(time.time()) % 80000,
                               "loadavg": ["1", "1", "1"], "pveversion": "pve-manager/9.1.2/x", "current-kernel": {"release": "6.14.8-2-pve"}})
        if p.startswith("/cluster/resources"):
            return self.reply([{"vmid": i, "name": n, "type": t, "node": "pve", "status": "stopped" if i in Proxmox.stopped else "running", "disk": gb, "maxdisk": 8 * gb,
                                "cpu": .01, "maxcpu": 2, "mem": gb, "maxmem": 2 * gb, "uptime": 0 if i in Proxmox.stopped else 90000} for i, (n, t) in MACHINES.items()])
        if p.endswith("/config"):
            return self.reply({"ostype": "debian", "onboot": 1})
        if p == "/nodes/pve/storage":
            return self.reply([{"storage": "local", "type": "dir", "content": "images", "active": 1, "enabled": 1, "used": 20 * gb, "total": 100 * gb}])
        if p == "/nodes/pve/apt/update":
            return self.reply([{"Package": "curl"}, {"Package": "openssl"}])
        if p == "/nodes/pve/lxc/101/interfaces":
            return self.reply([{"name": "eth0", "inet": "10.9.9.101/24", "inet6": ""}])
        return self.reply([])

    def reply(self, data, code=200):
        body = json.dumps({"data": data}).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Ntfy(BaseHTTPRequestHandler):
    got = []

    def log_message(self, *_):
        pass

    def do_POST(self):
        Ntfy.got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


class Plex(BaseHTTPRequestHandler):
    """A program in a machine. It can crash while the machine runs on: then its door may even be open, with nobody behind it."""
    alive = True

    def log_message(self, *_):
        pass

    def do_GET(self):
        if not Plex.alive:
            return self.connection.close()
        self.send_response(401)
        self.send_header("Content-Length", "0")
        self.end_headers()


class Quiet(ThreadingHTTPServer):
    def handle_error(self, *_):              # somebody hung up: that is a part of some tests
        pass


class Home:
    def __init__(self):
        self.dir = tempfile.TemporaryDirectory(prefix="morphyos-test-")
        self.state = os.path.join(self.dir.name, "state")
        os.mkdir(self.state)
        self.env = {**os.environ, "MORPHYOS_STATE": self.state, "PLEX": str(PLEX), "no_proxy": "*"}
        crt, key = (os.path.join(self.dir.name, n) for n in ("pve.crt", "pve.key"))
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=pve", "-keyout", key, "-out", crt], check=True, capture_output=True)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(crt, key)
        self.servers = [Quiet(("127.0.0.1", PVE), Proxmox), Quiet(("127.0.0.1", NTFY), Ntfy), Quiet(("127.0.0.1", PLEX), Plex)]
        self.servers[0].socket = tls.wrap_socket(self.servers[0].socket, server_side=True)
        for s in self.servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.run("--password", say=PASSWORD + "\n")
        self.run("--ports", str(HTTP), str(HTTPS))
        self.log = open(os.path.join(self.dir.name, "log"), "w+", encoding="utf-8")
        self.start()

    def run(self, *args, say=""):
        r = subprocess.run([sys.executable, os.path.join(HERE, "start.py"), *args], input=say, text=True, capture_output=True, env=self.env, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def start(self):
        self.app = subprocess.Popen([sys.executable, os.path.join(HERE, "start.py")], env=self.env, stdout=self.log, stderr=self.log)
        for _ in range(100):
            try:
                if Visitor().get("/ping")[0] == 200:
                    return
            except OSError:
                time.sleep(.2)
        raise RuntimeError("MorphyOS did not start:\n" + self.said())

    def stop(self):
        self.app.terminate()
        self.app.wait(20)

    def said(self):
        self.log.flush()
        with open(self.log.name, encoding="utf-8") as fh:
            return fh.read()

    def close(self):
        self.stop()
        for s in self.servers:
            s.shutdown()
            s.server_close()
        self.log.close()
        self.dir.cleanup()


class Visitor:
    """Somebody with a browser."""

    def __init__(self, browser=""):
        self.cookies, self.browser = {}, browser

    def ask(self, method, path, data=None, header=True):
        c = http.client.HTTPSConnection("127.0.0.1", HTTPS, context=ssl._create_unverified_context(), timeout=30)
        h = {"X-Requested-With": "morphyos"} if header else {}
        if self.browser:
            h["User-Agent"] = self.browser
        if self.cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        try:
            c.request(method, path, None if data is None else json.dumps(data).encode(), h)
            r = c.getresponse()
            body = r.read()
            for line in r.headers.get_all("Set-Cookie") or []:
                k, v = line.split(";")[0].split("=", 1)
                self.cookies[k] = v
            self.last = r
            return r.status, json.loads(body) if body[:1] in b"{[" and body else body
        finally:
            c.close()

    def get(self, path):
        return self.ask("GET", path)

    def post(self, path, data=None, header=True):
        return self.ask("POST", "/api/" + path, data or {}, header)

    def login(self, **more):
        return self.post("login", {"password": PASSWORD, **more})

    def sure(self):
        assert self.post("sure", {"password": PASSWORD})[0] == 200
        return self


def until(what, seconds=60):
    """Waits for something to happen. Returns the last answer, also when it never did."""
    end = time.time() + seconds
    while not (x := what()) and time.time() < end:
        time.sleep(.5)
    return x


def every_change():
    """Everything the page can ask MorphyOS to do, read from the program itself, so that nothing new is forgotten."""
    with open(os.path.join(HERE, "..", "app", "web", "index.html"), encoding="utf-8") as fh:
        found = set(re.findall(r'\bapi\("([a-z0-9]+(?:/[a-z]+)?)"', fh.read()))
    return sorted(found - {"login", "logout", "hello", "state"})
