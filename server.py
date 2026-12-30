#!/usr/bin/env python3
"""MorphyOS - server.

Shows your homelab as a desktop in the browser. Python standard library only, runs as the user 'morphyos'.

  Program ............ /opt/morphyos
  Settings ........... /var/lib/morphyos   (passwords and tokens, readable only for this user)

It only reads. The web page can log in, look and log out: there is no address here that changes anything on your
machines or in the settings. Settings are made in the container with setup.sh.
"""
import argparse
import base64
import hashlib
import hmac
import http.cookies
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import sources as src

APP = os.path.dirname(os.path.abspath(__file__))
STATE = os.environ.get("MORPHYOS_STATE", "/var/lib/morphyos")
COOKIE = "morphyos"
SESSION = 30 * 86400
KEEP_DAYS, KEEP_MAX = 30, 1000             # history


def version():
    try:
        with open(os.path.join(APP, "VERSION"), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return "?"


# ---------------------------------------------------------------- files

_file_lock = threading.RLock()


def at(name):
    return os.path.join(STATE, name)


def read_json(name, default):
    try:
        with open(at(name), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, type(default)) else default
    except FileNotFoundError:
        return default
    except ValueError:                       # a damaged file must never stop the desktop (settings are the exception)
        if name == "config.json":
            raise
        return default


def write_json(name, data):
    """A new file that replaces the old one in one step: a power cut can't leave half a file."""
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=STATE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, at(name))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def config():
    return read_json("config.json", {})


def change_config(fn):
    with _file_lock:
        cfg = config()
        fn(cfg)
        write_json("config.json", cfg)


# ---------------------------------------------------------------- login

def hash_password(pw):
    salt, it = secrets.token_bytes(16), 600_000
    return f"pbkdf2_sha256${it}${salt.hex()}${hashlib.pbkdf2_hmac('sha256', pw.encode(), salt, it).hex()}"


def check_password(pw, stored):
    try:
        _, it, salt, digest = stored.split("$")
        return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(it)).hex(), digest)
    except (ValueError, AttributeError):
        return False


_fails, _fails_lock = {}, threading.Lock()


def login_attempt(ip):
    """Counted BEFORE the password is checked, so many guesses at once can't slip past. Five wrong = wait a minute."""
    now = time.time()
    with _fails_lock:
        for k in [k for k, v in _fails.items() if now - v[2] > 3600]:
            del _fails[k]
        n, until, _ = _fails.get(ip, (0, 0, 0))
        if until > now:
            return False
        _fails[ip] = (n + 1, now + 60 if n + 1 >= 5 else 0, now)
        return True


def login_ok(ip):
    with _fails_lock:
        _fails.pop(ip, None)


def _sid(token):
    return hashlib.sha256(token.encode()).hexdigest()


def session_new():
    """Only a fingerprint of each session is saved, so the file can't be used to log in."""
    token, now = secrets.token_urlsafe(32), time.time()
    with _file_lock:
        s = {k: v for k, v in read_json("sessions.json", {}).items() if v > now}
        s[_sid(token)] = int(now + SESSION)
        write_json("sessions.json", dict(sorted(s.items(), key=lambda x: -x[1])[:50]))
    return token


def session_ok(token):
    return bool(token) and read_json("sessions.json", {}).get(_sid(token), 0) > time.time()


def session_end(token):
    with _file_lock:
        s = read_json("sessions.json", {})
        if s.pop(_sid(token), None):
            write_json("sessions.json", s)


# ---------------------------------------------------------------- what a machine is, from its name
# name, how it is shown, picture, two colours, what it does, its own web page (tried first, only shown when it answers)

KNOWN = [
    (r"plex", "Plex", "play", "#f0a93b", "#b3620c", "Films and series", ("http", 32400, "/web")),
    (r"jellyfin", "Jellyfin", "play", "#8f6fe8", "#3f58c9", "Films and series", ("http", 8096, "/")),
    (r"immich", "Immich", "photo", "#e069b4", "#8a2c86", "Photos", ("http", 2283, "/")),
    (r"pi-?hole", "Pi-hole", "shield", "#ef6461", "#a02b3c", "Blocks ads on the network", ("http", 80, "/admin/")),
    (r"adguard", "AdGuard Home", "shield", "#5cbf7f", "#22713f", "Blocks ads on the network", ("http", 80, "/")),
    (r"swizzin|seedbox|torrent", "", "down", "#43b39a", "#17695f", "Downloads", ("https", 443, "/")),
    (r"wire-?guard|wg-?easy", "WireGuard", "key", "#d3596f", "#7c2440", "VPN home", None),
    (r"vpn|torguard|proton", "", "route", "#5b8def", "#2a479e", "VPN gateway", None),
    (r"(over|jelly)?seerr", "", "heart", "#8d7bf0", "#4b36a8", "Wish list for films", ("http", 5055, "/")),
    (r"docker|portainer", "", "box", "#4aa8e0", "#1b5c93", "Small helpers", ("https", 9443, "/")),
    (r"pbs|proxmox-?\s?backup|backup", "", "disk", "#ef8a4b", "#a5461a", "Keeps the backups", ("https", 8007, "/")),
    (r"ups|nut", "", "bolt", "#69b56b", "#2c6a3a", "Looks after the power", ("http", 8080, "/")),
    (r"home-?\s?assistant|hass", "Home Assistant", "grid", "#46b6e8", "#1a6da6", "Smart home", ("http", 8123, "/")),
    (r"morphy-?os", "MorphyOS", "term", "#3fae9a", "#173a5e", "This desktop", None),
    (r"dashboard", "", "grid", "#6f86a8", "#364a69", "Dashboard", ("http", 80, "/")),
    (r"heimdall", "", "grid", "#7f8aa0", "#444d60", "Start page", ("http", 7990, "/")),
    (r"nextcloud", "", "box", "#4b8fe0", "#1c4f9a", "Files", ("https", 443, "/")),
    (r"unifi", "UniFi", "route", "#4a90e2", "#1d4f91", "Network", ("https", 8443, "/")),
    (r"win(dows)?-?\s?\d*", "", "grid", "#4ba3e8", "#1f5ea8", "Windows", None),
]
KNOWN = [(re.compile(r"(^|[^a-z])(" + k[0] + r")([^a-z]|$)", re.I), *k[1:]) for k in KNOWN]
SPARE = [("#7c8cf0", "#3d469f"), ("#4fb3bf", "#1f646e"), ("#c08bdc", "#6a3a86"), ("#d99a5b", "#80501f"), ("#7fae6a", "#3d6530")]


SHORT = {"pve", "pbs", "ups", "nas", "vpn", "dns", "nut", "tv"}


def tidy(name):
    """plex -> Plex, pve-ups -> PVE-UPS. A name with capitals or dots is shown as it is."""
    if not name.islower() or "." in name:
        return name
    parts = [p.upper() if len(p) <= 3 and p in SHORT or len(name) <= 3 else p for p in name.split("-")]
    return "-".join([parts[0][:1].upper() + parts[0][1:]] + parts[1:])


def look(name, gid):
    for rx, nice, g, a, b, desc, web in KNOWN:
        if rx.search(name.replace("_", "-")):
            exact = nice and re.sub(r"[^a-z]", "", name.lower()) == re.sub(r"[^a-z]", "", nice.lower())
            return {"name": nice if exact else tidy(name),
                    "g": g, "a": a, "b": b, "desc": desc}, web
    a, b = SPARE[int(gid) % len(SPARE)]
    return {"name": tidy(name), "g": "box", "a": a, "b": b, "desc": ""}, None


def port_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------- the readings, each at its own pace

now_ = lambda: int(time.time())
R = {"node": None, "guests": [], "err": "", "at": 0, "ips": {}, "web": {}, "storage": [], "disks": [], "next": None, "log": {}, "pvepbs": [],
     "ups": None, "nas": [], "pbs": None, "cpu": {}, "plex": None, "seen": 0}
_pbs_state = {}
_lock = threading.RLock()


def pve_ready(cfg):
    return all(cfg.get(k) for k in ("pve_url", "pve_token_id", "pve_token_secret", "pve_fingerprint"))


def do_pve(cfg):
    if not pve_ready(cfg):
        return
    try:
        node, guests = src.pve_machines(cfg)
    except src.PveError as exc:
        with _lock:
            R["err"] = str(exc)
        return
    with _lock:
        for g in guests:
            R["cpu"].setdefault(g["id"], deque(maxlen=60)).append(round(g["cpu"], 1))
        for k in set(R["cpu"]) - {g["id"] for g in guests}:
            del R["cpu"][k]
        R.update(node=node, guests=guests, err="", at=now_())


def with_node(fn):
    def run(cfg):
        if R["node"] and not R["err"]:
            fn(cfg, R["node"]["name"])
    return run


@with_node
def do_ips(cfg, node):
    ips = src.pve_ips(cfg, node, list(R["guests"]))
    def web(g):
        w, ip = look(g["name"], g["id"])[1], (ips.get(str(g["id"])) or [None])[0]
        if not w or not ip or g["status"] != "running" or not port_open(ip, w[1]):
            return g["id"], None
        return g["id"], f"{w[0]}://{ip}{'' if (w[0], w[1]) in (('http', 80), ('https', 443)) else ':' + str(w[1])}{w[2]}"
    with ThreadPoolExecutor(max_workers=6) as pool:
        pages = dict(pool.map(web, list(R["guests"])))
    with _lock:
        R.update(ips=ips, web=pages)


def _part(name, fn):
    """A part the token may not read is left empty. The rest works without it."""
    try:
        val = fn()
    except src.PveError:
        return
    with _lock:
        R[name] = val


@with_node
def do_storage(cfg, node):
    _part("storage", lambda: src.pve_storage(cfg, node))


@with_node
def do_slow(cfg, node):
    _part("log", lambda: src.backup_log(cfg, node))
    _part("next", lambda: src.pve_next_backup(cfg))
    _part("pvepbs", lambda: src.pve_pbs(cfg))
    _part("disks", lambda: src.pve_disks(cfg, node))


def _snmp(read, c):
    try:
        return read(c["host"], int(c.get("port") or 161), c.get("community") or "public", c.get("ver") or "2c")
    except Exception as exc:                 # noqa: BLE001 - a strange answer from one box must never stop the others
        return {"ok": False, "error": str(exc)[:200] or exc.__class__.__name__}


def do_ups(cfg):
    c = cfg.get("ups")
    if not c:
        with _lock:
            R["ups"] = None
        return
    r = _snmp(src.ups_read, c)
    r["at"] = now_()
    with _lock:
        R["ups"] = r
        if r["ok"]:
            power_note(r)


def do_nas(cfg):
    boxes = cfg.get("nas") or []
    out = []
    for c in boxes:
        r, web = _snmp(src.nas_read, c), None
        if r["ok"]:                          # its own web page: the port from the setup, otherwise the usual ones
            web = next((f"{'http' if p in (80, 5000) else 'https'}://{c['host']}:{p}/" for p in ([c["web"]] if c.get("web") else [5001, 5000]) if port_open(c["host"], p)), None)
        out.append({**r, "name": c["name"], "always": bool(c.get("always")), "web": web})
    with _lock:
        R["nas"] = out


def do_pbs(cfg):
    c = cfg.get("pbs")
    if not c:
        with _lock:
            R["pbs"] = None
        return
    try:
        r = {**src.pbs_read(c, _pbs_state), "ip": src.ip_of(c["host"]), "host": c["host"]}
    except src.PbsError as exc:
        r = {"ok": False, "why": exc.why, "error": str(exc)}
    with _lock:
        R["pbs"] = r


_plex_at = {"t": 0}


def do_plex(cfg):
    """Who is watching. Only asked while somebody has the desktop open."""
    host = cfg.get("plex")
    if not host:
        with _lock:
            R["plex"] = None
        return
    if time.time() - R["seen"] > 30 or time.time() - _plex_at["t"] < 12:
        return
    try:
        now = src.plex_ask(host, at("plex_key"), at("plex_known"))
    except OSError:
        now = None                           # unknown is never shown as "nobody is watching"
    _plex_at["t"] = time.time()
    with _lock:
        R["plex"] = {"host": host, "now": now}


# ---------------------------------------------------------------- watts per hour, the last day

_power = {"rows": None}


def power_rows():
    if _power["rows"] is None:
        _power["rows"] = [r for r in read_json("power.json", []) if isinstance(r, dict) and "h" in r]
    return _power["rows"]


def power_note(r):
    rows, h = power_rows(), now_() // 3600
    if not rows or rows[-1]["h"] != h:
        rows.append({"h": h, "sum": 0, "n": 0, "cut": False})
        del rows[:-25]
        write_json("power.json", rows)
    if isinstance(r.get("watts"), int):
        rows[-1]["sum"] += r["watts"]
        rows[-1]["n"] += 1
    rows[-1]["cut"] = rows[-1]["cut"] or r["onBattery"]


# ---------------------------------------------------------------- what is wrong right now

def last_backup(gid):
    """The newest backup of a machine: from the backup server when Proxmox saves to it, otherwise from Proxmox's own log."""
    best, p = (R["log"].get(str(gid)) or {}).get("last") or 0, R["pbs"]
    if p and p.get("ok"):
        for s in R["pvepbs"]:
            if s["host"] in (p["host"], p["ip"]) or (p["ip"] and src.ip_of(s["host"]) == p["ip"]):
                best = max(best, ((p["guests"].get(s["store"]) or {}).get(s["ns"]) or {}).get(str(gid)) or 0)
    return best or None


_full = set()


def _is_full(key, used, total, at_=90):
    """A little slack, so it doesn't come and go around the limit."""
    pct = 100 * used / total if total else 0
    (_full.add if pct >= at_ or (key in _full and pct >= at_ - 3) else _full.discard)(key)
    return key in _full


def faults(cfg):
    """[(key, source, level, text, text when it is fine again, note, save in history)] and the sources that don't answer."""
    out, dead = [], set()
    if pve_ready(cfg):
        if R["err"]:
            dead.add("pve")
            out.append(("pve", "me", "bad", "Proxmox does not answer", "Proxmox answers again", R["err"], True))
        elif R["node"]:
            boot = R["node"]["uptime"] < 480
            for g in R["guests"]:
                n = look(g["name"], g["id"])[0]["name"]
                if g["status"] == "running":
                    continue
                if g["lock"] and "backup" in g["lock"]:
                    out.append((f"vm:{g['id']}", "pve", "warn", f"{n} is being backed up", "", "", False))
                elif g["onboot"]:
                    out.append((f"vm:{g['id']}", "pve", "warn" if boot else "bad", f"{n} is starting" if boot else f"{n} is down",
                                f"{n} is up again", "", not boot))
            for s in R["storage"]:
                if _is_full("sto:" + s["name"], s["used"], s["total"]):
                    out.append(("sto:" + s["name"], "pve", "warn", f"{s['name']} is almost full", f"{s['name']} has space again", "", True))
            for d in R["disks"]:
                if d["health"].upper() not in ("PASSED", "OK", "UNKNOWN"):
                    out.append(("disk:" + d["name"], "pve", "bad", f"A disk in Proxmox is failing: {d['name']}", f"{d['name']} is fine again", d["health"], True))
            for g in R["guests"]:
                f = (R["log"].get(str(g["id"])) or {}).get("fail")
                if f and f["at"] > (last_backup(g["id"]) or 0):
                    n = look(g["name"], g["id"])[0]["name"]
                    out.append((f"bk:{g['id']}", "pve", "warn", f"The backup of {n} failed", f"{n} has a new backup", f["msg"], True))
    u = R["ups"]
    if u and not u["ok"]:
        dead.add("ups")
        out.append(("ups", "me", "warn", "The UPS does not answer", "The UPS answers again", u["error"], True))
    elif u and u["onBattery"]:
        low = u["battery"] in ("low", "depleted")
        out.append(("cut", "ups", "bad" if low else "warn", "The battery is almost empty" if low else "Power cut, running on battery", "Power is back", "", True))
    for b in R["nas"]:
        k = "nas:" + b["name"]
        if not b["ok"]:
            dead.add(k)
            if b["always"]:
                out.append((k, "me", "bad", f"{b['name']} does not answer", f"{b['name']} answers again", b["error"], True))
            continue
        for what, bad in [(d["name"], d["status"]) for d in b["disks"] if d["status"] in ("crashed", "system partition failed")] + \
                         [(p["name"], p["status"]) for p in b["pools"] if p["status"] in ("degraded", "crashed")]:
            out.append((f"{k}:{what}", k, "bad", f"{b['name']}: {what} is {bad}", f"{b['name']}: {what} is fine again", "", True))
        if "failed" in (b["status"], b["power"], b["fans"]):
            out.append((k + ":hw", k, "bad", f"{b['name']} reports a hardware fault", f"{b['name']} is fine again", "", True))
        used, total = nas_space(b)
        if _is_full(k, used, total, 92):
            out.append((k + ":full", k, "warn", f"{b['name']} is almost full", f"{b['name']} has space again", "", True))
    p = R["pbs"]
    if p and not p["ok"]:
        dead.add("pbs")
        out.append(("pbs", "me", "warn", "The backup server does not answer" if p["why"] == "down" else "The backup server needs a look",
                    "The backup server answers again", p["error"], True))
    elif p:
        for s in p["stores"]:
            if s.get("bad"):
                out.append((f"pbs:bad:{s['name']}", "pbs", "bad", f"{s['bad']} damaged backup{'s' if s['bad'] != 1 else ''} in {s['name']}", f"No damaged backups in {s['name']}", "", True))
            if s.get("error"):
                out.append((f"pbs:err:{s['name']}", "pbs", "bad", f"The backup store {s['name']} can't be read", f"{s['name']} can be read again", s["error"], True))
            elif _is_full("pbs:" + s["name"], s["used"], s["total"]):
                out.append((f"pbs:full:{s['name']}", "pbs", "warn", f"The backup store {s['name']} is almost full", f"{s['name']} has space again", "", True))
        for f in p["fails"]:
            out.append(("pbs:job:" + f["text"], "pbs", "warn", f["text"], f["text"].replace(" failed", "") + " works again", f["msg"], True))
    return out, dead


def nas_space(b):
    vols = b.get("volumes") or [p for p in b["pools"] if str(p["name"]).lower().startswith("volume")] or b["pools"]
    vols = [v for v in vols if isinstance(v.get("total"), int) and isinstance(v.get("free"), int)]
    total = sum(v["total"] for v in vols)
    return total - sum(v["free"] for v in vols), total


# ---------------------------------------------------------------- history: a fault that comes, and that it is fine again

SURE = 40                                    # seconds a fault must last before it is written down (a power cut: at once)
_h = {"events": None, "watch": None}


def dur(s):
    s = int(max(0, s))
    return f"{s} s" if s < 60 else f"{s // 60} min" if s < 5400 else f"{round(s / 3600)} hours" if s < 172800 else f"{s // 86400} days"


def note(kind, colour, text, extra="", when=None):
    ev = _h["events"]
    ev.append({"t": int(when or now_()), "k": kind, "c": colour, "x": text[:160], "n": str(extra)[:300]})
    ev.sort(key=lambda e: e["t"])
    old = now_() - KEEP_DAYS * 86400
    _h["events"] = [e for e in ev if e["t"] > old][-KEEP_MAX:]
    write_json("history.json", _h["events"])


def watch(cfg):
    with _lock:
        if _h["events"] is None:
            _h["events"] = [e for e in read_json("history.json", []) if isinstance(e, dict) and "t" in e]
            _h["watch"] = {"open": {}, "boot": {}, **read_json("watch.json", {})}
            if not _h["events"]:
                note("up", "", "MorphyOS started keeping an eye on things")
        w, now = _h["watch"], now_()
        before = json.dumps(w, sort_keys=True)
        found, dead = faults(cfg)
        opened, on = w["open"], {str(g["id"]): g["status"] == "running" for g in R["guests"]}
        for key, source, level, text, fine, extra, save in found:
            o = opened.setdefault(key, {"since": now, "said": False})
            if o.get("text") != text:        # e.g. "being backed up" has become "down": start the clock again
                if not o["said"]:
                    o["since"] = now
                o["text"] = text
            o.update(src=source, fine=fine, down=text.endswith("is down"))
            if save and not o["said"] and now - o["since"] >= (0 if key == "cut" else SURE):
                o["said"] = True
                note("pr", level, text, extra, o["since"])
        live = {f[0] for f in found}
        for key in [k for k in opened if k not in live]:
            o = opened[key]
            if o["src"] in dead:
                continue                     # nobody can tell right now: it is not fine just because we can't see it
            del opened[key]
            if o["said"] and o["fine"] and (not key.startswith("vm:") or on.get(key[3:])):
                note("pr", "", o["fine"], ("Down for " if key[:3] == "vm:" else "It lasted ") + dur(now - o["since"]))
                w["boot"].pop(key[3:], None) if key[:3] == "vm:" else None
        if R["node"] and not R["err"]:
            boots, up = w["boot"], R["at"]
            host = up - R["node"]["uptime"]
            fresh = R["node"]["uptime"] < 900
            if "host" in boots and host - boots["host"] > 120:
                note("up", "", "Proxmox was restarted", when=host)
            boots["host"] = host
            for g in R["guests"]:
                k = str(g["id"])
                if g["lock"]:
                    boots.pop(k, None)       # a backup may stop and start it: that is no restart worth telling
                elif g["status"] == "running" and g["uptime"]:
                    b = up - g["uptime"]
                    if k in boots and b - boots[k] > 120 and not fresh:
                        note("up", "", look(g["name"], k)[0]["name"] + " was restarted", when=b)
                    if k not in boots or abs(b - boots[k]) > 120:
                        boots[k] = b
            for k in [k for k in boots if k != "host" and k not in on]:
                del boots[k]
        if json.dumps(w, sort_keys=True) != before:
            write_json("watch.json", w)
        return [{"lvl": f[2], "x": f[3], "n": f[5]} for f in found]


# ---------------------------------------------------------------- everything the page shows, made once per round

GB = 1024 ** 3
_page = {"body": b"{}", "at": 0}


def build(cfg):
    wrong = watch(cfg)
    with _lock:
        now, node = now_(), R["node"]
        guests = []
        for g in R["guests"]:
            on = g["status"] == "running"
            guests.append({"id": g["id"], **look(g["name"], g["id"])[0], "type": "LXC" if g["type"] == "lxc" else "VM",
                           "ip": (R["ips"].get(str(g["id"])) or [""])[0], "on": on, "cpu": round(g["cpu"], 1) if on else 0,
                           "mem": round(g["mem"] / GB, 3) if on else 0, "max": round(g["maxmem"] / GB, 3),
                           "disk": round(g["disk"] / GB, 1) if g["type"] == "lxc" and g["disk"] else None, "dmax": round(g["maxdisk"] / GB),
                           "up": g["uptime"], "keep": g["onboot"], "busy": bool(g["lock"]), "bk": last_backup(g["id"]),
                           "h": list(R["cpu"].get(g["id"]) or []), "web": R["web"].get(g["id"]) if on else None})
        local = [s for s in R["storage"] if not s["shared"]]
        p, u, bk = R["pbs"], R["ups"], None
        if p and p.get("ok"):
            st = [s for s in p["stores"] if not s.get("error")]
            bk = {"checked": True, "ok": sum(s.get("ok", 0) for s in st), "bad": sum(s.get("bad", 0) for s in st), "none": sum(s.get("none", 0) for s in st),
                  "stores": [{k: s[k] for k in ("name", "used", "total")} for s in st]}
        elif node and any(g["bk"] for g in guests):
            bk = {"checked": False, "stores": []}
        if bk:
            bk["next"] = R["next"]
        rows = {r["h"]: r for r in power_rows()}
        h = now // 3600
        data = {"version": version(), "now": now, "setup": pve_ready(cfg), "host": node["name"] if node else "", "err": R["err"],
                "pve": node and {"cpu": round(node["cpu"], 1), "mem": round(node["mem"], 1), "up": node["uptime"], "ver": (node["version"] or [""])[0],
                                 "disk": round(100 * sum(s["used"] for s in local) / (sum(s["total"] for s in local) or 1), 1) if local else None},
                "guests": guests, "wrong": wrong, "bk": bk, "events": list(reversed(_h["events"][-200:])),
                "storage": [{k: s[k] for k in ("name", "type", "used", "total")} for s in R["storage"]],
                "ups": u and ({"ok": False, "error": u["error"]} if not u["ok"] else
                              {"ok": True, "pct": u["charge"], "min": u["minutes"], "load": u["load"], "w": u["watts"],
                               "bat": u["onBattery"], "hours": [[round(rows[x]["sum"] / rows[x]["n"]) if x in rows and rows[x]["n"] else None, bool(x in rows and rows[x]["cut"])]
                                                                for x in range(h - 23, h + 1)]}),
                "plex": plex_view(cfg),
                "nas": [{"name": b["name"], "ok": False, "always": b["always"], "error": b["error"]} if not b["ok"] else
                        {"name": b["name"], "ok": True, "model": b["model"], "temp": b["temp"], "generic": bool(b.get("generic")),
                         "used": nas_space(b)[0], "total": nas_space(b)[1], "web": b.get("web"),
                         "disks": [[d["name"], d["status"], d["model"][:40], d["temp"] if isinstance(d["temp"], int) else 0] for d in b["disks"]]} for b in R["nas"]]}
        _page.update(body=json.dumps(data, ensure_ascii=False).encode(), at=now)


def plex_view(cfg):
    """What is playing, on the machine that Plex runs on."""
    if not cfg.get("plex"):
        return None
    ip = src.ip_of(cfg["plex"])
    gid = next((g["id"] for g in R["guests"] if ip in (R["ips"].get(str(g["id"])) or [])), None) or \
        next((g["id"] for g in R["guests"] if "plex" in g["name"].lower()), None)
    fresh = R["plex"] and time.time() - _plex_at["t"] < 90      # an old answer is never shown as what happens now
    return {"id": gid, "now": R["plex"]["now"] if fresh else None, "wait": not fresh} if gid else None


def every(sec, fn, first=0):
    def loop():
        time.sleep(first)
        while True:
            start = time.time()
            try:
                fn(config())
            except Exception as exc:         # noqa: BLE001 - one part that fails must never stop the others
                print(f"{fn.__name__}: {exc!r}", file=sys.stderr, flush=True)
            time.sleep(max(1, sec - (time.time() - start)))
    threading.Thread(target=loop, daemon=True).start()


def start_readings():
    for sec, fn, first in ((10, do_pve, 0), (10, do_ups, 0), (60, do_nas, 0), (60, do_pbs, 0), (5, build, 1),
                           (90, do_ips, 3), (60, do_storage, 3), (300, do_slow, 3), (3, do_plex, 2)):
        every(sec, fn, first)


# ---------------------------------------------------------------- the certificate
#
# MorphyOS makes its own small certificate authority and a certificate for itself, so your password is never sent
# in the clear. The authority can only vouch for private addresses (10.x, 172.16-31.x, 192.168.x) and this
# machine's own names: even if it was stolen, nobody could use it to pretend to be your bank.

TLS = {"ctx": None, "error": ""}


def tls(name):
    return os.path.join(STATE, "tls", name)


def openssl(*args):
    r = subprocess.run(["openssl", *args], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError((r.stderr or "openssl failed").strip().splitlines()[-1][:300])
    return r.stdout


def my_names():
    out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=5).stdout.split()
    ips = sorted({i for i in out if re.fullmatch(r"(10|172\.(1[6-9]|2\d|3[01])|192\.168)(\.\d{1,3}){2,3}", i)})
    host = socket.gethostname().split(".")[0].lower()
    ok = re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", host)
    return ips, [host, f"{host}.local", f"{host}.lan", f"{host}.home.arpa"] if ok else []


def tls_make():
    """Makes what is missing. A new certificate when it soon runs out or the address has changed. True = something new."""
    os.makedirs(tls(""), mode=0o700, exist_ok=True)
    ips, names = my_names()
    if not ips:
        if os.path.exists(tls("server.crt")):
            return False                     # right after a restart the address may not be there yet
        raise RuntimeError("No private IP address found on this machine")
    work = tempfile.mkdtemp(dir=tls(""), prefix=".new-")
    w = lambda n: os.path.join(work, n)
    try:
        if not (os.path.exists(tls("ca.crt")) and os.path.exists(tls("ca.key"))):
            may = ["IP:10.0.0.0/255.0.0.0", "IP:172.16.0.0/255.240.0.0", "IP:192.168.0.0/255.255.0.0"] + [f"DNS:{n}" for n in names]
            with open(w("ca.cnf"), "w", encoding="utf-8") as fh:
                fh.write("[req]\ndistinguished_name=dn\nprompt=no\nx509_extensions=v3\n[dn]\nCN=MorphyOS\nO=MorphyOS on your own network\n"
                         "[v3]\nbasicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n"
                         "nameConstraints=critical," + ",".join("permitted;" + x for x in may) + "\n")
            openssl("req", "-x509", "-new", "-nodes", "-newkey", "rsa:2048", "-sha256", "-days", "3650",
                    "-keyout", w("ca.key"), "-out", w("ca.crt"), "-config", w("ca.cnf"))
            for f in ("ca.key", "ca.crt"):
                os.chmod(w(f), 0o600)
                os.replace(w(f), tls(f))
            if os.path.exists(tls("server.crt")):
                os.unlink(tls("server.crt"))
        allowed = set(re.findall(r"DNS:([A-Za-z0-9.-]+)", openssl("x509", "-in", tls("ca.crt"), "-noout", "-text")))
        want = {"ips": ips, "names": [n for n in names if n in allowed]}
        if read_json("tls/server.json", {}) == want and os.path.exists(tls("server.crt")) and os.path.exists(tls("server.key")) and \
                subprocess.run(["openssl", "x509", "-in", tls("server.crt"), "-noout", "-checkend", str(30 * 86400)], capture_output=True, timeout=30).returncode == 0:
            return False
        with open(w("s.cnf"), "w", encoding="utf-8") as fh:
            fh.write("[v3]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n"
                     "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\nsubjectAltName=" +
                     ",".join([f"IP:{i}" for i in ips] + [f"DNS:{n}" for n in want["names"]]) + "\n")
        openssl("req", "-new", "-nodes", "-newkey", "rsa:2048", "-sha256", "-subj", f"/CN={ips[0]}", "-keyout", w("server.key"), "-out", w("s.csr"))
        openssl("x509", "-req", "-in", w("s.csr"), "-CA", tls("ca.crt"), "-CAkey", tls("ca.key"), "-set_serial", "0x" + secrets.token_hex(16),
                "-days", "397", "-sha256", "-extfile", w("s.cnf"), "-extensions", "v3", "-out", w("server.crt"))
        openssl("verify", "-CAfile", tls("ca.crt"), w("server.crt"))
        for f in ("server.key", "server.crt"):
            os.chmod(w(f), 0o600)
            os.replace(w(f), tls(f))
        write_json("tls/server.json", want)
        return True
    finally:
        shutil.rmtree(work, ignore_errors=True)


def tls_daily(_cfg):
    if TLS["ctx"] and tls_make():
        TLS["ctx"].load_cert_chain(tls("server.crt"), tls("server.key"))


# ---------------------------------------------------------------- web

FILES = {"/wallpapers/aurora.jpg": "image/jpeg", "/wallpapers/dusk.jpg": "image/jpeg", "/wallpapers/moon.jpg": "image/jpeg",
         "/fonts/onest.woff2": "font/woff2", "/fonts/onest-ext.woff2": "font/woff2", "/fonts/jetbrains-mono.woff2": "font/woff2",
         "/icon.png": "image/png", "/pictures/cpu.webp": "image/webp", "/pictures/ram.webp": "image/webp",
         "/pictures/bolt.webp": "image/webp", "/pictures/house.webp": "image/webp",
         "/pictures/house-dark.webp": "image/webp", "/pictures/server.webp": "image/webp", "/pictures/satellite.webp": "image/webp", "/pictures/safe.webp": "image/webp", "/wallpapers/drives/hdd.webp": "image/webp", "/wallpapers/drives/nvme.webp": "image/webp"}
MANIFEST = json.dumps({"name": "MorphyOS", "short_name": "MorphyOS", "start_url": "/", "display": "standalone", "background_color": "#07101f",
                       "theme_color": "#07101f", "icons": [{"src": "/icon.png", "sizes": "512x512", "type": "image/png"}]}).encode()
_html = {}


def desktop():
    """The page, with a fingerprint of its own script: a browser runs that script and nothing else."""
    path = os.path.join(APP, "index.html")
    stamp = os.stat(path).st_mtime_ns
    if _html.get("stamp") != stamp:
        with open(path, encoding="utf-8") as fh:
            page = fh.read().replace('<html lang="en">', '<html lang="en" data-live="1">', 1)
        page = re.sub(r"<title>.*?</title>\n<meta name=\"claude:search\"[^>]*>", '<title>MorphyOS</title>\n<link rel="manifest" href="manifest.json">\n<link rel="icon" href="icon.png">\n'
                      '<link rel="apple-touch-icon" href="icon.png">\n<meta name="apple-mobile-web-app-title" content="MorphyOS">\n<meta name="theme-color" content="#07101f">', page, count=1)
        sha = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'" for s in re.findall(r"<script>(.*?)</script>", page, re.S))
        _html.update(stamp=stamp, page=page.encode(), csp=f"default-src 'none'; script-src {sha}; style-src 'self' 'unsafe-inline'; img-src 'self'; font-src 'self'; "
                     "connect-src 'self'; manifest-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
    return _html["page"], _html["csp"]


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass                                 # a device that doesn't trust the certificate yet hangs up: normal noise


class Base(BaseHTTPRequestHandler):
    timeout = 60
    server_version, sys_version = "MorphyOS", ""
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def send(self, body, kind="application/json; charset=utf-8", code=200, csp="default-src 'none'; frame-ancestors 'none'", keep="no-store", extra=()):
        self.send_response(code)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", keep), ("Content-Security-Policy", csp),
                     ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), *extra):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, obj, code=200, extra=()):
        self.send(json.dumps(obj, ensure_ascii=False).encode(), code=code, extra=extra)

    def do_HEAD(self):
        self.do_GET()


class Web(Base):
    """https: the desktop."""

    def setup(self):
        self.request.settimeout(60)
        self.request.do_handshake()          # here and not in the main loop: a slow visitor can't hold up the others
        super().setup()

    def token(self):
        try:
            c = http.cookies.SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except http.cookies.CookieError:
            c = None
        return c.value if c else ""

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            page, csp = desktop()
            return self.send(page, "text/html; charset=utf-8", csp=csp, keep="no-cache")
        if path == "/ping":
            return self.send(b"ok", "text/plain", extra=[("Cross-Origin-Resource-Policy", "cross-origin")])
        if path == "/manifest.json":
            return self.send(MANIFEST, "application/manifest+json", keep="max-age=3600")
        if path in FILES:
            with open(APP + path, "rb") as fh:
                return self.send(fh.read(), FILES[path], keep="max-age=604800")
        if path == "/api/state":
            if not session_ok(self.token()):
                return self.json({"error": "You need to log in"}, 401)
            R["seen"] = time.time()
            return self.send(_page["body"])
        return self.json({"error": "Not found"}, 404)

    def do_POST(self):
        self.close_connection = True         # whatever is left of a refused request is never read as the next one
        size = self.headers.get("Content-Length") or "0"
        if self.headers.get("X-Requested-With") != "morphyos" or not re.fullmatch(r"\d{1,4}", size):
            return self.json({"error": "Rejected"}, 403)
        flags = "Path=/; HttpOnly; Secure; SameSite=Strict"
        if self.path == "/api/logout":
            session_end(self.token())
            return self.json({"ok": True}, extra=[("Set-Cookie", f"{COOKIE}=; Max-Age=0; {flags}")])
        if self.path != "/api/login":
            return self.json({"error": "Not found"}, 404)
        try:
            pw = json.loads(self.rfile.read(int(size)))["password"]
        except (ValueError, KeyError, TypeError):
            return self.json({"error": "Rejected"}, 400)
        ip, stored = self.client_address[0], config().get("password_hash")
        if not stored:
            return self.json({"error": "No password yet. Run setup.sh in the container"}, 403)
        if not login_attempt(ip):
            return self.json({"error": "Too many attempts. Wait a minute"}, 429)
        if not isinstance(pw, str) or not check_password(pw, stored):
            time.sleep(.8)
            return self.json({"error": "Wrong password"}, 403)
        login_ok(ip)
        self.json({"ok": True}, extra=[("Set-Cookie", f"{COOKIE}={session_new()}; Max-Age={SESSION}; {flags}")])


class Welcome(Base):
    """Plain http: never a password here. It only helps you over to https the first time."""

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/morphyos.crt":
            try:
                with open(tls("ca.crt"), "rb") as fh:
                    return self.send(fh.read(), "application/x-x509-ca-cert", extra=[("Content-Disposition", 'attachment; filename="morphyos.crt"')])
            except OSError:
                return self.json({"error": "The certificate is not ready yet"}, 404)
        if path != "/":
            return self.json({"error": "Not found"}, 404)
        m = re.fullmatch(r"([A-Za-z0-9.\-]{1,253})(:\d{1,5})?", self.headers.get("Host", ""))
        name, port = m.group(1) if m else self.connection.getsockname()[0], int(config().get("https_port") or 443)
        url = f"https://{name}{'' if port == 443 else f':{port}'}/"
        with open(os.path.join(APP, "welcome.html"), encoding="utf-8") as fh:
            page = fh.read()
        why = "" if TLS["ctx"] else "MorphyOS is still starting. " + TLS["error"]
        page = page.replace("{{URL}}", url).replace("{{WAIT}}", re.sub(r"[<>&\"]", "", why))
        sha = base64.b64encode(hashlib.sha256(re.search(r"<script>(.*?)</script>", page, re.S).group(1).encode()).digest()).decode()
        self.send(page.encode(), "text/html; charset=utf-8",
                  csp=f"default-src 'none'; script-src 'sha256-{sha}'; style-src 'unsafe-inline'; connect-src {url}; frame-ancestors 'none'; base-uri 'none'")


def serve(bind, http_port, https_port):
    start_readings()
    if http_port:
        threading.Thread(target=Server((bind, http_port), Welcome).serve_forever, daemon=True).start()
    while True:
        try:
            tls_make()
            break
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:   # e.g. no address yet right after a restart
            TLS["error"] = str(exc)
            print(f"Certificate: {exc}. Trying again in 10 seconds", file=sys.stderr, flush=True)
            time.sleep(10)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(tls("server.crt"), tls("server.key"))
    srv = Server((bind, https_port), Web)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True, do_handshake_on_connect=False)
    TLS["ctx"] = ctx
    every(86400, tls_daily, 3600)
    print(f"MorphyOS {version()} is ready on https port {https_port}", flush=True)
    srv.serve_forever()


# ---------------------------------------------------------------- used by setup.sh (answers come in on stdin, never on the command line)

def ask_lines(n):
    return [sys.stdin.readline().strip() for _ in range(n)]


def cli_password():
    pw = sys.stdin.readline().rstrip("\n")
    if len(pw) < 10:
        sys.exit("The password must be at least 10 characters")
    change_config(lambda c: c.update(password_hash=hash_password(pw)))
    write_json("sessions.json", {})          # everyone must log in again
    print("Password saved")


def address(text, port):
    m = re.fullmatch(r"(?:https?://)?([A-Za-z0-9.\-]{1,253})(?::(\d{1,5}))?/?.*", text)
    if not m:
        sys.exit("That does not look like an address, e.g. 192.168.1.10")
    return m.group(1), int(m.group(2) or port)


def cli_pve():
    where, token, secret = ask_lines(3)
    host, port = address(where, 8006)
    if not re.fullmatch(r"[^@\s!]+@[^@\s!]+![A-Za-z0-9_\-.]+", token):
        sys.exit("The token ID must look like this: root@pam!morphyos")
    if not re.fullmatch(r"[0-9a-fA-F\-]{36}", secret):
        sys.exit("The secret must be 36 characters, like 1a2b3c4d-....")
    url = f"https://{host}:{port}"
    try:
        c = {"pve_url": url, "pve_token_id": token, "pve_token_secret": secret, "pve_fingerprint": src.fetch_fingerprint(url)}
        node, guests = src.pve_machines(c)
        rights = {p for d in (src.pve_get(c, "/access/permissions") or {}).values() if isinstance(d, dict) for p in d}
    except src.PveError as exc:
        sys.exit(str(exc))
    except (OSError, IndexError, KeyError) as exc:
        sys.exit(f"No answer from {url} ({exc})")
    more = sorted(p for p in rights if not p.endswith((".Audit", ".GuestAgent.Audit")))
    if more:
        sys.exit("This token can do more than read (" + ", ".join(more[:4]) + ").\nGive it only the role PVEAuditor, and keep Privilege Separation on")
    if not guests:
        sys.exit("The token works, but it can't see any machines yet. Do step 2: role PVEAuditor on path /")
    change_config(lambda x: x.update(c, pve_node=node["name"]))
    print(f"Connected to {node['name']}: {len(guests)} machines. The token can only read")


def cli_pbs():
    where, token, secret = ask_lines(3)
    host, port = address(where, 8007)
    try:
        c = {"host": host, "port": port, "token": token, "secret": secret, "fp": src.fetch_fingerprint(f"https://{host}:{port}")}
        perms = src.pbs_get(c, "/access/permissions") or {}
        have = {p for d in perms.values() if isinstance(d, dict) for p in d}
        if "Datastore.Audit" not in have:
            sys.exit("The token works, but it has no access yet. Do step 2: role Audit on path /")
        more = sorted(p for p in have if not p.endswith(".Audit"))
        if more:
            sys.exit("This token can do more than read (" + ", ".join(more[:4]) + "). Give it only the role Audit")
        r = src.pbs_read(c, {})
    except src.PbsError as exc:
        sys.exit(str(exc))
    except OSError as exc:
        sys.exit(f"No answer from {host}:{port} ({exc})")
    change_config(lambda x: x.update(pbs=c))
    print(f"Connected: {sum(s.get('ok', 0) for s in r['stores'])} verified backups in {len(r['stores'])} store(s). The token can only read")


def _find_snmp(read, host, port, community):
    err = ""
    for ver in ("2c", "1"):
        try:
            return ver, read(host, port, community, ver)
        except (OSError, LookupError, ValueError, IndexError) as exc:
            err = exc
    sys.exit(f"No answer from {host} ({err})")


def cli_ups():
    where, community = ask_lines(2)
    host, port = address(where, 161)
    ver, r = _find_snmp(src.ups_read, host, port, community or "public")
    if r["charge"] is None and r["minutes"] is None:
        sys.exit("It answers, but it does not look like a UPS")
    change_config(lambda x: x.update(ups={"host": host, "port": port, "community": community or "public", "ver": ver}))
    print(f"Connected: {r['maker']} {r['model']}, {r['charge']}% charged")


def cli_nas():
    where, name, community, always, web = ask_lines(5)
    host, port = address(where, 161)
    ver, r = _find_snmp(src.nas_read, host, port, community or "public")
    name = re.sub(r"[^\w .+#()-]", "", name)[:30] or host
    box = {"name": name, "host": host, "port": port, "community": community or "public", "ver": ver, "always": always == "yes",
           "web": int(web) if re.fullmatch(r"[1-9]\d{0,4}", web) and int(web) < 65536 else 0}
    change_config(lambda x: x.update(nas=[b for b in x.get("nas") or [] if b["name"] != name and (b["host"], b["port"]) != (host, port)] + [box]))
    print(f"Connected: {name}, {r['model']}")


def cli_plex_key():
    """Makes the key the first time, and prints the part that is no secret."""
    if not os.path.exists(at("plex_key")):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "morphyos-plex", "-f", at("plex_key")], check=True, timeout=30)
    with open(at("plex_key.pub"), encoding="utf-8") as fh:
        print(fh.read().strip())


def cli_plex():
    host, _ = address(ask_lines(1)[0], 22)
    if os.path.exists(at("plex_known")):
        os.unlink(at("plex_known"))          # connecting again on purpose: remember the machine again
    try:
        now = src.plex_ask(host, at("plex_key"), at("plex_known"), first=True)
    except OSError as exc:
        sys.exit(str(exc))
    change_config(lambda c: c.update(plex=host))
    print(f"Connected to Plex: {len(now)} watching now")


def cli_remove(what):
    def go(c):
        if what in ("ups", "pbs", "plex"):
            c.pop(what, None)
        else:
            c["nas"] = [b for b in c.get("nas") or [] if b["name"] != what]
    change_config(go)
    print("Removed")


def cli_show():
    """What is set up. Never prints a password or a secret."""
    c = config()
    yes, no = "\033[1;32m✓\033[0m", "\033[2m-\033[0m"
    line = lambda ok, a, b: print(f"   {yes if ok else no} {a:<15}{b}")
    line(c.get("password_hash"), "Password", "saved" if c.get("password_hash") else "not set")
    line(pve_ready(c), "Proxmox", f"{c['pve_url']}  ({c['pve_token_id']})" if pve_ready(c) else "not connected")
    line(c.get("pbs"), "Backup server", f"{c['pbs']['host']}:{c['pbs']['port']}" if c.get("pbs") else "not connected (optional)")
    line(c.get("ups"), "UPS", c["ups"]["host"] if c.get("ups") else "not connected (optional)")
    line(c.get("plex"), "Plex", c.get("plex") or "not connected (optional)")
    for b in c.get("nas") or []:
        line(True, "NAS", f"{b['name']}  {b['host']}{'' if b.get('always') else '  (may be switched off)'}")
    if not c.get("nas"):
        line(False, "NAS", "not connected (optional)")


def main():
    ap = argparse.ArgumentParser(description="MorphyOS")
    for name in ("password", "pve", "pbs", "ups", "nas", "plex", "plex_key", "show"):
        ap.add_argument("--" + name.replace("_", "-"), action="store_true")
    ap.add_argument("--remove", metavar="NAME")
    ap.add_argument("--ports", nargs=2, type=int, metavar=("HTTP", "HTTPS"))
    ap.add_argument("--bind", default="0.0.0.0")
    a = ap.parse_args()
    os.umask(0o077)
    if a.remove:
        return cli_remove(a.remove)
    if a.ports:
        return change_config(lambda c: c.update(http_port=a.ports[0], https_port=a.ports[1]))
    for name in ("password", "pve", "pbs", "ups", "nas", "plex", "plex_key", "show"):
        if getattr(a, name):
            return globals()["cli_" + name]()
    c = config()
    serve(a.bind, c.get("http_port", 80), c.get("https_port") or 443)


if __name__ == "__main__":
    main()
