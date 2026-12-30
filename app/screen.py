"""MorphyOS - the screen of a virtual machine, in a window on the desktop.

Proxmox has the picture. MorphyOS asks for it with a token of its own that can do one thing only (VM.Console), and
passes the picture on to your browser, where noVNC shows it. The token never leaves MorphyOS.

  * It only opens a machine that Proxmox knows, after a login, the MorphyOS password again, and with a ticket that
    works once and for 30 seconds (the same tickets as the terminal, shell.py).
  * The certificate of Proxmox must be the one MorphyOS knows, otherwise the token is not sent.
  * Nothing you type or see is read or saved here: the bytes go straight through.
"""
import base64
import hashlib
import http.client
import json
import re
import secrets
import select
import socket
import ssl
import threading
import time
import urllib.parse

MOST = 8                                     # screens open at once
ROOM = 1 << 19                               # what may wait for a slow browser before Proxmox is asked to wait too
_open, _lock = set(), threading.Lock()


class ScreenError(Exception):
    pass


def _dial(cfg, timeout=10):
    u = urllib.parse.urlsplit(cfg["pve_url"])
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE          # its own certificate: checked against the one we know, just below
    raw = socket.create_connection((u.hostname, u.port or 8006), timeout=timeout)
    try:
        s = ctx.wrap_socket(raw, server_hostname=u.hostname)
    except OSError:
        raw.close()
        raise
    fp = ":".join(f"{b:02X}" for b in hashlib.sha256(s.getpeercert(binary_form=True)).digest())
    if fp != cfg.get("pve_fingerprint"):
        s.close()
        raise ScreenError("The Proxmox certificate has changed. If you replaced it yourself, connect the Proxmox Host again in Connections")
    return s, u


def _head(c):
    return f"Authorization: PVEAPIToken={c['token']}={c['secret']}\r\n"


def call(cfg, c, method, path, form=None):
    """One question to Proxmox with the screen token."""
    try:
        s, u = _dial(cfg)
        with s:
            body = urllib.parse.urlencode(form or {}).encode() if method == "POST" else b""
            s.sendall((f"{method} /api2/json{path} HTTP/1.1\r\nHost: {u.netloc}\r\n{_head(c)}Connection: close\r\n"
                       + (f"Content-Type: application/x-www-form-urlencoded\r\nContent-Length: {len(body)}\r\n" if method == "POST" else "") + "\r\n").encode() + body)
            r = http.client.HTTPResponse(s, method=method)
            r.begin()
            data = r.read(2_000_000)
    except (OSError, http.client.HTTPException) as exc:
        raise ScreenError(f"Proxmox does not answer ({exc})") from None
    if r.status == 401:
        raise ScreenError("Proxmox does not know the screen token (wrong ID or secret)")
    if r.status == 403:
        raise ScreenError("The screen token may not open this machine. Look at step 3 under Connections, Screens")
    if r.status >= 400:
        raise ScreenError(f"Proxmox said no: {r.reason or r.status}"[:200])
    try:
        return json.loads(data)["data"]
    except (ValueError, KeyError, TypeError):
        raise ScreenError("Proxmox gave an answer that could not be read") from None


def ask(cfg, node, vmid):
    """Proxmox opens the door for about 10 seconds, and gives a password that works once."""
    base = f"/nodes/{urllib.parse.quote(node, safe='')}/qemu/{int(vmid)}"
    d = call(cfg, cfg["screen"], "POST", base + "/vncproxy", {"websocket": 1, "generate-password": 1})
    try:
        return {"path": f"/api2/json{base}/vncwebsocket?port={int(d['port'])}&vncticket={urllib.parse.quote(str(d['ticket']), safe='')}"}, str(d.get("password") or d["ticket"])
    except (KeyError, TypeError, ValueError):
        raise ScreenError("Proxmox gave an answer that could not be read") from None


def enter(cfg, door):
    """Through the door: a WebSocket to Proxmox. Gives the connection and what has already come through."""
    key = base64.b64encode(secrets.token_bytes(16)).decode()
    try:
        s, u = _dial(cfg)
    except OSError as exc:
        raise ScreenError(f"Proxmox does not answer ({exc})") from None
    try:
        s.sendall((f"GET {door['path']} HTTP/1.1\r\nHost: {u.netloc}\r\n{_head(cfg['screen'])}Upgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: binary\r\nSec-WebSocket-Key: {key}\r\n\r\n").encode())
        got = b""
        while b"\r\n\r\n" not in got:
            d = s.recv(4096)
            if not d or len(got) > 20000:
                raise ScreenError("Proxmox closed the door")
            got += d
        top, _, rest = got.partition(b"\r\n\r\n")
        first = top.split(b"\r\n")[0].decode("latin-1")
        if not re.match(r"HTTP/1\.[01] 101\b", first):
            raise ScreenError("Proxmox did not open the screen: " + first[9:120])
        return s, rest
    except OSError as exc:
        s.close()
        raise ScreenError(f"Proxmox does not answer ({exc})") from None
    except ScreenError:
        s.close()
        raise


def alive(s):
    """A computer that fell asleep never says goodbye. Asked for a sign of life, it is noticed after about three minutes."""
    s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    for k, v in (("TCP_KEEPIDLE", 60), ("TCP_KEEPINTVL", 30), ("TCP_KEEPCNT", 4)):
        if hasattr(socket, k):
            s.setsockopt(socket.IPPROTO_TCP, getattr(socket, k), v)


def full():
    return len(_open) >= MOST


def join(browser, pve, first, still_in):
    """Passes everything on, both ways, until one side stops or you log out. The frames of the browser are already
    right for Proxmox and the other way round, so nothing is opened or changed on the way."""
    me = object()
    with _lock:
        _open.add(me)
    wait = {browser: bytearray(first), pve: bytearray()}         # what is on its way to each of them
    other = {browser: pve, pve: browser}
    looked = time.time()
    try:
        for s in other:
            s.setblocking(False)
            alive(s)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)      # a key or a move of the mouse goes on right away
        while True:
            ready = [s for s in other if s.pending() and len(wait[other[s]]) < ROOM]
            r, w, _ = select.select([s for s in other if len(wait[other[s]]) < ROOM], [s for s in other if wait[s]], [], 0 if ready else 5)
            for s in set(r) | set(ready):
                try:
                    d = s.recv(65536)
                except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
                    continue
                if not d:
                    return
                wait[other[s]] += d
            for s in w:
                try:
                    while wait[s]:
                        with memoryview(wait[s]) as v, v[:16384] as part:
                            n = s.send(part)
                        del wait[s][:n]
                except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
                    pass
            if time.time() - looked > 10:
                looked = time.time()
                if not still_in():
                    return
    except (OSError, ValueError):
        return
    finally:
        with _lock:
            _open.discard(me)
        pve.close()
