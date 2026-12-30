"""MorphyOS - a real terminal to one of your own machines.

The browser talks to MorphyOS over a WebSocket, and MorphyOS runs the ordinary program ssh. What you type goes
straight to ssh: the password to the machine is never read, saved or written in a log here.

  * It only opens to a machine that Proxmox knows. The address is never taken from the browser.
  * It needs a login, the MorphyOS password again, and a ticket that works once and for 30 seconds.
  * ssh is started without a shell and with everything extra turned off: no forwarding, no agent, no escape key.
"""
import base64
import fcntl
import hashlib
import json
import os
import pty
import re
import secrets
import select
import signal
import socket
import struct
import subprocess
import termios
import threading
import time

USER = re.compile(r"[a-z_][a-z0-9_.-]{0,31}")
IDLE = 3600                                  # an hour without a key pressed or a letter shown: closed
MOST = 8                                     # terminals open at once
_tickets, _lock, _open = {}, threading.Lock(), set()


def ticket(sid, target):
    """target: {id, name, ip, user}. Works once, for the session that asked."""
    with _lock:
        now = time.time()
        for k in [k for k, v in _tickets.items() if v[0] < now]:
            del _tickets[k]
        if len(_open) >= MOST:
            raise ValueError("There are already 8 terminals open. Close one first")
        t = secrets.token_urlsafe(32)
        _tickets[t] = (now + 30, sid, target)
    timer = threading.Timer(31, _drop, (t,))     # never used: a screen that is already open must not stay open
    timer.daemon = True
    timer.start()
    return t


def _drop(t):
    with _lock:
        v = _tickets.pop(t, None)
    if v and v[2].get("pve"):
        v[2]["pve"][0].close()


def take(t, sid):
    with _lock:
        v = _tickets.pop(t, None)
    return v[2] if v and v[0] > time.time() and secrets.compare_digest(v[1], sid) else None


def command(folder, target):
    known, key = os.path.join(folder, "machines", str(int(target["id"])) + ".shell"), os.path.join(folder, "shell_key")
    os.makedirs(os.path.dirname(known), mode=0o700, exist_ok=True)
    off = [f"-o{x}" for x in ("ProxyCommand=none", "PermitLocalCommand=no", "ClearAllForwardings=yes", "ForwardAgent=no", "ForwardX11=no", "ControlMaster=no",
                              "ControlPath=none", "IdentityAgent=none", "IdentitiesOnly=yes", "EnableEscapeCommandline=no", "NumberOfPasswordPrompts=3",
                              "ConnectTimeout=8", "ServerAliveInterval=30", "ServerAliveCountMax=4", "StrictHostKeyChecking=accept-new", "GSSAPIAuthentication=no", "SendEnv=LC_CTYPE")]       # LC_CTYPE: so æ, ø and å work everywhere
    who = [f"-oIdentityFile={key}", "-oPreferredAuthentications=publickey,password,keyboard-interactive"] if os.path.exists(key) else \
        ["-oIdentityFile=none", "-oPubkeyAuthentication=no", "-oPreferredAuthentications=password,keyboard-interactive"]
    return ["ssh", "-F", "/dev/null", "-e", "none", "-tt", *off, *who, f"-oUserKnownHostsFile={known}", "-l", target["user"], "--", target["ip"]]


class Asking:
    """Knows when ssh waits for something that is not shown while you type, so the page can say so. It looks at the
    terminal itself (letters are hidden) and at the question, never at what is typed. Quiet once you are logged in."""

    def __init__(self, fd, folder):
        self.fd, self.line, self.kind, self.n, self.over = fd, b"", "", 0, False
        self.mine = f"Enter passphrase for key '{os.path.join(folder, 'shell_key')}':".encode()

    def look(self, data):
        """The news for the page as text, or None."""
        if self.over:
            return None
        mode = termios.tcgetattr(self.fd)[3]
        self.over = not mode & termios.ICANON            # ssh has handed the keyboard to the machine: logged in
        self.line = (self.line + data).rsplit(b"\n", 1)[-1][-600:]
        q = self.line.strip()
        kind = "" if self.over or mode & termios.ECHO or not q.endswith(b":") else "words" if q == self.mine else "password"
        if not self.over and kind == self.kind and not (kind and b"\n" in data):
            return None
        self.n += kind == "words"
        self.kind = kind
        return json.dumps({"ask": kind, "n": self.n, "in": self.over})


class Socket:
    """The small part of WebSocket (RFC 6455) that is needed. Everything runs in one thread."""

    def __init__(self, conn):
        self.c, self.buf, self.whole = conn, b"", b""
        conn.settimeout(20)
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)       # every letter goes on right away

    def send(self, data, kind=2):
        n = len(data)
        head = bytes([0x80 | kind]) + (bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n) if n < 65536 else b"\x7f" + struct.pack(">Q", n))
        self.c.sendall(head + data)

    def _frames(self):
        out = []
        while len(self.buf) >= 2:
            a, b = self.buf[0], self.buf[1]
            n, i = b & 0x7F, 2
            if not b & 0x80 or n == 127 or a & 0x70:      # a browser always masks, and never needs that much at once
                raise OSError("bad frame")
            if n == 126:
                if len(self.buf) < 4:
                    break
                n, i = struct.unpack(">H", self.buf[2:4])[0], 4
            if len(self.buf) < i + 4 + n:
                break
            mask, body = self.buf[i:i + 4], self.buf[i + 4:i + 4 + n]
            self.buf = self.buf[i + 4 + n:]
            out.append((a & 0x80, a & 15, bytes(x ^ mask[k & 3] for k, x in enumerate(body))))
        return out

    def read(self):
        """Whole messages that have come in. Raises OSError when it is over."""
        data = self.c.recv(65536)
        while data and self.c.pending():
            data += self.c.recv(65536)
        if not data:
            raise OSError("closed")
        self.buf += data
        done = []
        for last, kind, body in self._frames():
            if kind == 8:
                raise OSError("closed")
            if kind == 9:
                self.send(body, 10)
            elif kind in (0, 1, 2):
                self.whole += body
                if len(self.whole) > 1 << 20:
                    raise OSError("too much")
                if last:
                    done.append(self.whole)
                    self.whole = b""
        return done


def accept(key):
    return base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()


def run(conn, folder, target, still_in):
    """Joins the browser and ssh until one of them stops. still_in(): is the person still logged in?"""
    ws, me = Socket(conn), object()
    with _lock:
        if len(_open) >= MOST:
            return "busy"
        _open.add(me)
    pid = fd = None
    try:
        test = os.environ.get("MORPHYOS_SHELL_CMD")       # tests only
        cmd = [test, target["ip"], target["user"]] if test else command(folder, target)
        pid, fd = pty.fork()
        if pid == 0:                         # the child: nothing but ssh, with a clean environment
            try:
                os.execvpe(cmd[0], cmd, {"TERM": "xterm-256color", "PATH": "/usr/bin:/bin", "HOME": folder, "LANG": "C.UTF-8", "LC_CTYPE": "C.UTF-8"})
            finally:
                os._exit(127)
        fcntl.fcntl(fd, fcntl.F_SETFL, fcntl.fcntl(fd, fcntl.F_GETFL) | os.O_NONBLOCK)
        active = looked = time.time()
        asking = Asking(fd, folder)
        todo = b""                           # typed, but not taken by ssh yet (a long paste)
        while True:
            r, w, _ = select.select([conn, fd], [fd] if todo else [], [], 5)
            now = time.time()
            if w and todo:
                try:
                    todo = todo[os.write(fd, todo[:4096]):]
                except BlockingIOError:
                    pass
            if fd in r:
                try:
                    data = os.read(fd, 32768)
                except BlockingIOError:
                    data = None
                except OSError:              # ssh has ended
                    data = b""
                if data == b"":
                    return "ended"
                if data:
                    active = now
                    ws.send(data)
                    news = asking.look(data)
                    if news:
                        ws.send(news.encode(), 1)
            if conn in r:
                for m in ws.read():
                    if m[:1] == b"0":
                        active, todo = now, todo + m[1:]
                    elif m[:1] == b"1":
                        size = json.loads(m[1:])
                        rows, cols = min(500, max(2, int(size["rows"]))), min(1000, max(2, int(size["cols"])))
                        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            if now - looked > 10:
                looked = now
                if not still_in():
                    return "logged out"
                if now - active > IDLE:
                    ws.send(b"\r\n\x1b[33mClosed after an hour without use.\x1b[0m\r\n")
                    return "idle"
    except (OSError, ValueError, KeyError, TypeError):
        return "closed"
    finally:
        with _lock:
            _open.discard(me)
        if fd is not None:
            os.close(fd)
        if pid:
            _reap(pid)
        try:
            ws.send(struct.pack(">H", 1000), 8)
        except OSError:
            pass


def _reap(pid):
    for sig in (signal.SIGHUP, signal.SIGKILL):
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass
        for _ in range(20):
            try:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    return
            except ChildProcessError:
                return
            time.sleep(.05)


def make_key(folder, phrase):
    """A key that is locked with your own words. The words are asked for in the terminal every time, and saved nowhere."""
    if not isinstance(phrase, str) or not 8 <= len(phrase) <= 100 or not phrase.isprintable():
        raise ValueError("The words must be at least 8 characters")
    path = os.path.join(folder, "shell_key")
    new = path + ".new"
    for f in (new, new + ".pub"):
        if os.path.exists(f):
            os.unlink(f)
    # the words are typed into ssh-keygen like a person does it: never on the command line, where others could see them
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.execvpe("ssh-keygen", ["ssh-keygen", "-q", "-t", "ed25519", "-a", "64", "-C", "morphyos-terminal", "-f", new], {"PATH": "/usr/bin:/bin", "HOME": folder})
        finally:
            os._exit(127)
    seen, asked, end = b"", 0, time.time() + 40
    while time.time() < end:
        if select.select([fd], [], [], 1)[0]:
            try:
                d = os.read(fd, 1024)
            except OSError:
                break
            if not d:
                break
            seen += d
            if asked < 2 and seen.lower().count(b"passphrase") > asked and seen.rstrip().endswith(b":"):
                asked += 1
                time.sleep(.1)
                os.write(fd, phrase.encode() + b"\n")
    os.close(fd)
    _reap(pid)
    if not os.path.exists(new + ".pub") or subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", new], capture_output=True, timeout=30, stdin=subprocess.DEVNULL).returncode == 0:
        raise ValueError("The key could not be made")     # also when it turned out not to be locked
    os.replace(new + ".pub", path + ".pub")
    os.replace(new, path)
    return public(folder)


def public(folder):
    try:
        with open(os.path.join(folder, "shell_key.pub"), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def drop_key(folder):
    for f in ("shell_key", "shell_key.pub"):
        try:
            os.unlink(os.path.join(folder, f))
        except OSError:
            pass
