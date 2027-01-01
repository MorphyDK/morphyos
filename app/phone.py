"""MorphyOS - messages on your phone, through the free app ntfy.

Off until you turn it on. MorphyOS only sends, and nothing can be sent back to it.

  * The topic is a long random name that works like a password: who knows it can read the messages.
  * A message holds the name of what is wrong and the address of MorphyOS. Never a password, a key or an error text.
  * When the internet is gone, messages wait for up to a day, and then tell when it happened.
"""
import datetime
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
import zoneinfo

SERVER = "https://ntfy.sh"
KINDS = ("down", "power", "backup", "disk", "login", "updates")
WAIT = 60                                    # seconds something must be wrong before the phone hears about it (a power cut: at once)
LOUD = ("power", "login")                    # these come through a pause, and with sound at night
FILE = "phone.json"
MUTE = re.compile(r"vm:\d{1,9}|svc:[0-9a-f]{1,16}|nas:[^\x00-\x1f:]{1,60}")


class Refused(OSError):
    """ntfy read this message and said no. Sending the same again will not help."""


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):          # a message must never be sent on to another address
        return None


_net = urllib.request.build_opener(_Stay)
_send_lock = threading.Lock()


def server_ok(text):
    u = str(text or "").strip().rstrip("/") or SERVER
    if "://" not in u:
        u = "https://" + u
    return u if re.fullmatch(r"https?://[A-Za-z0-9.\-]{1,253}(:\d{1,5})?", u) else ""


def settings(cfg):
    """What is saved, with everything that looks wrong left out (it may come from a backup)."""
    p = cfg.get("phone") if isinstance(cfg.get("phone"), dict) else {}
    text = lambda k, rule, other: p[k] if isinstance(p.get(k), str) and re.fullmatch(rule, p[k]) else other
    lst = lambda k, d: p[k] if isinstance(p.get(k), list) else d
    topic, hour = text("topic", r"[A-Za-z0-9_-]{16,64}", ""), r"([01]\d|2[0-3]):[0-5]\d"
    return {"on": p.get("on") is True and bool(topic), "topic": topic, "server": server_ok(p.get("server")) or SERVER,
            "kinds": [k for k in KINDS if k in lst("kinds", KINDS)], "mute": [m for m in lst("mute", []) if isinstance(m, str) and MUTE.fullmatch(m)][:500],
            "quiet": p.get("quiet") is True, "from": text("from", hour, "22:00"), "to": text("to", hour, "07:00"),
            "tz": text("tz", r"[A-Za-z][A-Za-z0-9_+\-/]{0,60}", ""),
            "pause": p["pause"] if type(p.get("pause")) is int else 0}


def new_topic():
    return "morphyos-" + "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(24))


def clock(p, t=None):
    """Your own time: a container often runs on the time of London."""
    try:
        return datetime.datetime.fromtimestamp(t or time.time(), zoneinfo.ZoneInfo(p["tz"]) if p["tz"] else None)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        return datetime.datetime.fromtimestamp(t or time.time())


def night(p, t=None):
    now, a, b = clock(p, t).strftime("%H:%M"), p["from"], p["to"]
    return p["quiet"] and a != b and (a <= now < b if a < b else now >= a or now < b)


def kind_of(key):
    k = key.split(":")
    if key == "cut" or key == "ups":
        return "power"
    if k[0] in ("bk", "pbs"):
        return "backup"
    return "disk" if k[0] in ("sto", "disk") or k[0] == "nas" and len(k) > 2 else "down"


def muted(p, key):
    k = key.split(":")
    return f"{'vm' if k[0] in ('bk', 'app') else k[0]}:{k[1]}" in p["mute"] if len(k) > 1 else False


def wants(p, key):
    """Should this fault be told now? False: not now, but maybe later. None: never, you don't want to hear about it."""
    if not p["on"] or kind_of(key) not in p["kinds"] or muted(p, key):
        return None
    return p["pause"] < time.time() or kind_of(key) in LOUD


def post(p, title, text, prio, click=""):
    body = {"topic": p["topic"], "title": title[:120], "message": text[:900] or "MorphyOS", "priority": prio, **({"click": click} if click else {})}
    req = urllib.request.Request(p["server"] + "/", data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "User-Agent": "MorphyOS"})
    try:
        with _net.open(req, timeout=10) as r:
            r.read(2000)
    except urllib.error.HTTPError as exc:
        text = {401: "The server wants a login, and MorphyOS can't do that", 403: "The server does not allow this topic", 404: "That does not look like an ntfy server",
                429: "Too many messages today. They go out later"}.get(exc.code, f"The server answered {exc.code}")
        raise (Refused if exc.code in (400, 413, 422) else OSError)(text) from None
    except (OSError, ValueError):
        raise OSError("No answer. Is the internet gone?") from None


class Phone:
    def __init__(self, read, write, config, click):
        self.read, self.write, self.config, self.click = read, write, config, click
        self.lock, self.box, self.wake = threading.Lock(), None, lambda: None

    def _box(self):                          # call it with the lock
        if self.box is None:
            b = self.read(FILE, {})
            self.box = {"wait": [m for m in b.get("wait") or [] if isinstance(m, dict)], "last": b.get("last"), "told": b.get("told") or {}, "error": ""}
        return self.box

    def _save(self):
        self.write(FILE, {k: self.box[k] for k in ("wait", "last", "told")})

    def tell(self, kind, title, text="", prio=3):
        """Puts a message in line. It is sent by send(), so nothing here ever waits for the internet."""
        p = settings(self.config())
        if not p["on"] or kind not in p["kinds"] or p["pause"] > time.time() and kind not in LOUD:
            return
        with self.lock:
            b = self._box()
            b["wait"] = [*b["wait"], {"t": int(time.time()), "k": kind, "x": title, "n": text, "p": prio}][-40:]
            self._save()
        self.wake()

    def faults(self, new, fine):
        """Everything from one look is one message: [(kind, text, serious, since)], [(kind, text, how long)]"""
        p = settings(self.config())
        for lst, end in ((new, "things need a look"), (fine, "things are fine again")):
            if not lst:
                continue
            kind = next((k for k, *_ in lst if k in LOUD), lst[0][0])
            icon = "✅" if lst is fine else "🔴" if any(x[2] for x in lst) else "⚠️"
            if len(lst) == 1:
                self.tell(kind, f"{icon} {lst[0][1]}", lst[0][2] if lst is fine else f"Since {clock(p, lst[0][3]).strftime('%H:%M')}", 3 if lst is fine else 4)
            else:
                self.tell(kind, f"{icon} {len(lst)} {end}", "\n".join(x[1] for x in lst[:12]) + (f"\nand {len(lst) - 12} more" if len(lst) > 12 else ""), 3 if lst is fine else 4)

    def updates(self, lines, mark):
        """Once a day after ten o'clock, and only when something new is waiting."""
        p = settings(self.config())
        if not p["on"] or "updates" not in p["kinds"] or p["pause"] > time.time():
            return
        now = clock(p)
        day = now.strftime("%Y-%m-%d")
        with self.lock:
            b = self._box()
            was = b["told"].get("mark") or {}
            old = {k: min(n, mark.get(k, n)) for k, n in was.items()}        # installed since then: the next ones are new again
            go = now.hour >= 10 and b["told"].get("day") != day and any(n > old.get(k, 0) for k, n in mark.items())
            if go or old != was:
                b["told"] = {"day": day if go else b["told"].get("day"), "mark": {**old, **mark} if go else old}
                self._save()
        if go:
            self.tell("updates", "Updates are waiting", "\n".join(lines[:12]), 2)

    def send(self, _cfg=None):
        """Sends what is in line, the oldest first. Stops at the first one that fails, and tries again later."""
        if not _send_lock.acquire(blocking=False):
            return
        try:
            while True:
                p = settings(self.config())
                with self.lock:
                    b = self._box()
                    keep = [m for m in b["wait"] if time.time() - m["t"] < 86400] if p["on"] else []
                    if keep != b["wait"]:
                        b["wait"] = keep
                        self._save()
                    if not keep:
                        b["error"] = ""
                        return
                    m = keep[0]
                late = f"It happened at {clock(p, m['t']).strftime('%H:%M')}" if time.time() - m["t"] > 180 else ""
                try:
                    post(p, m["x"], "\n".join(x for x in (m["n"], late) if x), min(m["p"], 2) if night(p) and m["k"] not in LOUD else m["p"], self.click())
                    error = ""
                except Refused as exc:
                    error = str(exc)
                except OSError as exc:
                    with self.lock:
                        b["error"] = str(exc)
                    return
                with self.lock:
                    b["wait"] = [x for x in b["wait"] if x is not m]
                    b["error"] = error
                    if not error:
                        b["last"] = {"t": int(time.time()), "x": m["x"]}
                    self._save()
        finally:
            _send_lock.release()

    def test(self):
        post(settings(self.config()), "👋 Hello from MorphyOS", "It works. This is how a message looks", 3, self.click())
        with self.lock:
            self._box().update(error="", last={"t": int(time.time()), "x": "The test"})
            self._save()

    def view(self):
        """For the page. The topic is not in it: that takes the password."""
        p = settings(self.config())
        with self.lock:
            b = self._box()
            return {k: v for k, v in p.items() if k != "topic"} | {"has": bool(p["topic"]), "last": b["last"], "error": b["error"], "wait": len(b["wait"]), "clock": clock(p).strftime("%H:%M")}
