#!/usr/bin/env python3
"""MorphyOS - server.

Shows your homelab as a desktop in the browser. Python standard library only, runs as the user 'morphyos'.

  Program ............ /opt/morphyos
  Settings ........... /var/lib/morphyos   (passwords and tokens, readable only for this user)

It reads from Proxmox, the backup server, the UPS and the NAS, and can't change anything there. A machine can only be
updated or restarted from here when you have set it up for that yourself (updates.py). After a login, the web page can
change MorphyOS' own settings, open a terminal to a machine (shell.py) and show the screen of a virtual machine
(screen.py). There, the machine itself asks who you are. Connections, terminals and screens also ask for the password
again, and a token or a community can be written, but never read back.
"""
import argparse
import base64
import contextlib
import functools
import gzip
import hashlib
import hmac
import http.client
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
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import backup
import phone
import screen
import shell
import sources as src
import twofa
from updates import SCRIPT_V, Trouble, Updates

APP = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(APP, "web")               # everything the browser gets
STATE = os.environ.get("MORPHYOS_STATE", "/var/lib/morphyos")
COOKIE = "morphyos"
DEVICE = "morphyos_device"                    # a device that skips the code of two-factor login, but not the password
SESSION = 30 * 86400
KEEP_DAYS, KEEP_MAX = 30, 1000             # history


def version():
    for folder in (APP, os.path.dirname(APP)):           # installed, or straight from a copy of the repository
        with contextlib.suppress(OSError), open(os.path.join(folder, "VERSION"), encoding="utf-8") as fh:
            return fh.read().strip()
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


_still = {"on": False}                       # a backup was just restored: nothing from before may be written on top of it


def write_json(name, data):
    """A new file that replaces the old one in one step: a power cut can't leave half a file."""
    if _still["on"]:
        return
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


def told(text, ip, what=""):
    """A line in the history about somebody at the door."""
    if _h["events"] is not None:
        with _lock:
            note("pr" if "wrong" in text else "up", "warn" if "wrong" in text else "", text, "From " + ip + (f", {what}" if what else ""))
    if text != "Logged in to MorphyOS":
        TEL.tell("login", "🔐 " + text, "" if "not you" in text else "Was it not you? Change your password in MorphyOS", 4)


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


def session_new(who=None, mark=""):
    """Only a fingerprint of each session is saved, so the file can't be used to log in."""
    token, now = secrets.token_urlsafe(32), time.time()
    with _file_lock:
        s = {k: v for k, v in read_json("sessions.json", {}).items() if v > now}
        s[_sid(token)] = int(now + SESSION)
        write_json("sessions.json", dict(sorted(s.items(), key=lambda x: -x[1])[:50]))
        if who:
            _devices().pop(_sid(token), None)
            device_seen(token, who, mark)
    return token


# Where you are logged in: which kind of device, its address, and when it was used last. It is kept beside the logins
# and not in them, so that the version before this one can still read those.

_dev = {"list": None, "saved": 0}


def _devices():
    if _dev["list"] is None:
        _dev["list"] = {k: v for k, v in read_json("devices.json", {}).items() if isinstance(v, dict)}
    return _dev["list"]


def kind_of_device(agent):
    a = str(agent or "")
    where = next((n for w, n in (("iPhone", "an iPhone"), ("iPad", "an iPad"), ("Android", "an Android phone" if "Mobile" in a else "an Android tablet"), ("Windows", "Windows"),
                                 ("Macintosh", "a Mac"), ("CrOS", "a Chromebook"), ("Linux", "Linux")) if w in a), "")
    what = next((n for w, n in (("Edg", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari")) if w in a), "")
    return f"{what or 'A browser'} on {where}" if where else what or "An unknown device"


def device_seen(token, who, mark="", app=None):
    """who: (address, what the browser calls itself). Written to the disk now and then, not at every look."""
    sid, now = _sid(token), now_()
    with _file_lock:
        lst = _devices()
        d = lst.get(sid)
        new = d is None or d.get("ip") != who[0] or mark or app is not None and d.get("app") != app
        if d is None:
            d = lst[sid] = {"at": min(now, read_json("sessions.json", {}).get(sid, now + SESSION) - SESSION)}
        d.update(ip=who[0], what=kind_of_device(who[1]), seen=now)
        if mark:
            d["mark"] = mark
        if app is not None:
            d["app"] = app
        if new or time.time() - _dev["saved"] > 600:
            live = read_json("sessions.json", {})
            for k in [k for k in lst if live.get(k, 0) < now]:
                del lst[k]
            _dev["saved"] = time.time()
            write_json("devices.json", lst)


def trusted_mark(t, cookie):
    """The name of the mark when this device skips the code of two-factor login, else nothing."""
    ok = t and twofa.trusted(t.get("dev"), cookie) and twofa.mark_id(cookie) not in (t.get("gone") or [])
    return twofa.mark_id(cookie) if ok else ""


def device_list(token):
    now, me = time.time(), _sid(token)
    with _file_lock:
        live, lst = read_json("sessions.json", {}), _devices()
        out = [{"id": k[:20], "me": k == me, **{n: lst.get(k, {}).get(n) for n in ("what", "ip", "seen", "app")}, "at": lst.get(k, {}).get("at") or until - SESSION,
                "trust": bool(lst.get(k, {}).get("mark"))} for k, until in live.items() if until > now]
    return sorted(out, key=lambda d: (not d["me"], -(d["seen"] or 0)))


def device_out(short, token):
    """Logs one device out. If it was trusted, it must also type a code from the app the next time."""
    if not isinstance(short, str) or not re.fullmatch(r"[0-9a-f]{20}", short):
        raise No("Unknown device")
    with _file_lock:
        live = read_json("sessions.json", {})
        sid = next((k for k in live if k.startswith(short) and k != _sid(token)), None)
        if not sid:
            raise No("That device is not logged in any more")
        del live[sid]
        write_json("sessions.json", live)
        d = _devices().pop(sid, {})
        write_json("devices.json", _devices())
        _sure.pop(sid, None)
        if not d.get("what"):                # not seen since it could be told apart: then no device is trusted any more, to be sure
            change_config(lambda c: c.get("totp") and c["totp"].update(dev=secrets.token_hex(32)))
        elif d.get("mark"):
            change_config(lambda c: c.get("totp") and c["totp"].update(gone=[*(c["totp"].get("gone") or []), d["mark"]][-200:]))
    return d.get("what") or "A device"


def session_ok(token):
    return bool(token) and read_json("sessions.json", {}).get(_sid(token), 0) > time.time()


_pending = {}                                # two-factor login that is being set up: the secret, until the first code is right
_sure = {}                                   # session -> until when the password has just been given


def sure(token):
    return _sure.get(_sid(token), 0) > time.time()


def make_sure(token):
    for k in [k for k, t in _sure.items() if t < time.time()]:
        _sure.pop(k, None)
    _sure[_sid(token)] = time.time() + 600


def owner(cfg):
    return cfg.get("name") or "Home"


def session_end(token):
    _sure.pop(_sid(token), None)
    with _file_lock:
        s = read_json("sessions.json", {})
        if s.pop(_sid(token), None):
            write_json("sessions.json", s)
        if _devices().pop(_sid(token), None):
            write_json("devices.json", _devices())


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


GLYPHS = {"play", "photo", "shield", "down", "key", "route", "heart", "grid", "bolt", "box", "disk", "term", "clock", "gear", "chat",
          "home", "globe", "cloud", "camera", "music", "book", "game", "wifi", "code", "mail"}
COLOURS = {"blue": ("#5b9df0", "#2450a5"), "teal": ("#43b39a", "#17695f"), "green": ("#69b56b", "#2c6a3a"), "gold": ("#f0a93b", "#b3620c"),
           "orange": ("#ef8a4b", "#a5461a"), "red": ("#ef6461", "#a02b3c"), "pink": ("#e069b4", "#8a2c86"), "purple": ("#8d7bf0", "#4b36a8"), "grey": ("#8fa1bd", "#46566f")}


# ---- real logos, from the collection dashboard-icons on GitHub. MorphyOS fetches each one once and keeps it,
# so your browser never asks anybody but MorphyOS. Without one, or with logos turned off, our own icons are used.

LOGO_FROM = "https://raw.githubusercontent.com/homarr-labs/dashboard-icons/main/"
LOGOS = [(re.compile(rx, re.I), name) for rx, name in (
    (r"morphy-?os|dashboard", ""), (r"plex", "plex"), (r"pi-?hole", "pi-hole"), (r"adguard", "adguard-home"), (r"overseerr", "overseerr"),
    (r"jellyseerr", "jellyseerr"), (r"seerr", "seerr"), (r"jellyfin", "jellyfin"), (r"immich", "immich"), (r"swizzin", "swizzin"), (r"heimdall", "heimdall"),
    (r"portainer", "portainer"), (r"docker", "docker-moby"), (r"backup|(^|[^a-z])pbs([^a-z]|$)", "proxmox-backup-server"), (r"(^|[^a-z])(ups|nut)([^a-z]|$)", "ups"),
    (r"home[ -]?assistant|hass", "home-assistant"), (r"nextcloud", "nextcloud"), (r"unifi", "unifi"), (r"nginx", "nginx-proxy-manager"),
    (r"proton", "proton-vpn"), (r"wire-?guard|^wg|vpn|torguard", "wireguard"), (r"^win(dows)?[ -]?11", "windows-11"), (r"^win", "microsoft-windows"),
    (r"proxmox|^pve$", "proxmox"), (r"synology|^(ds|rs)\d{3}", "synology"), (r"qnap", "qnap"), (r"truenas", "truenas"),
    (r"ubuntu", "ubuntu-linux"), (r"debian", "debian-linux"))]
LOGO_OK = re.compile(r"[a-z0-9][a-z0-9.-]{0,60}")
_logos = {"names": None, "bad": {}}
_logo_gate = threading.Semaphore(4)


def logo_names():
    if _logos["names"] is None:
        _logos["names"] = frozenset(n for n in read_json("logos.json", []) if isinstance(n, str))
    return _logos["names"]


def do_logos(cfg):
    """The list of names, once a week. Only so you can search in it."""
    if cfg.get("logos") is False or (logo_names() and time.time() - os.path.getmtime(at("logos.json")) < 7 * 86400):
        return
    with urllib.request.urlopen(LOGO_FROM + "tree.json", timeout=30) as fh:
        names = sorted({n[:-5] for n in json.loads(fh.read(5_000_000)).get("webp") or [] if n.endswith(".webp") and LOGO_OK.fullmatch(n[:-5])})
    if len(names) > 100:
        write_json("logos.json", names)
        _logos["names"] = frozenset(names)


def logo_for(name, own=""):
    """Which logo belongs to this name? own: what you have chosen yourself ("none" = our own icon)."""
    if own:
        return "" if own == "none" else own
    for rx, logo in LOGOS:
        if rx.search(name):
            return logo
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug if slug in logo_names() else ""


def logo_search(q):
    q = re.sub(r"[^a-z0-9]+", "-", str(q or "").lower()).strip("-")
    if len(q) < 2:
        return []
    return sorted((n for n in logo_names() if q in n), key=lambda n: (n != q, not n.startswith(q), len(n), n))[:24]


def logo_file(name):
    """The picture itself, or None. Only names from the list can be asked for, and only a real WebP picture is kept."""
    if not LOGO_OK.fullmatch(name) or name not in logo_names() and name not in {x[1] for x in LOGOS}:
        return None
    path = os.path.join(at("logos"), name + ".webp")
    with contextlib.suppress(OSError), open(path, "rb") as fh:
        return fh.read()
    if time.time() - _logos["bad"].get(name, 0) < 1800:
        return None
    try:
        with _logo_gate, urllib.request.urlopen(LOGO_FROM + "webp/" + name + ".webp", timeout=10) as fh:
            body = fh.read(1_000_001)
        if len(body) > 1_000_000 or body[:4] != b"RIFF" or body[8:12] != b"WEBP":
            raise ValueError("not a picture")
    except (OSError, ValueError):
        _logos["bad"][name] = time.time()
        return None
    with contextlib.suppress(OSError):
        os.makedirs(at("logos"), mode=0o700, exist_ok=True)
        if len(os.listdir(at("logos"))) < 1000:
            tmp = f"{path}.{threading.get_ident()}"
            with open(tmp, "wb") as fh:
                fh.write(body)
            os.replace(tmp, path)
    return body


def logo_choice(a):
    n = str(a.get("logo") or "")
    if n and n != "none" and n not in logo_names():
        raise No("Unknown logo")
    return n


def face(cfg, g):
    """How a machine is shown: a guess from its name, and what you have chosen yourself on top."""
    f = dict(look(g["name"], g["id"])[0])
    own = (cfg.get("machines") or {}).get(str(g["id"])) or {}
    if own.get("name"):
        f["name"] = own["name"]
    if own.get("g") in GLYPHS:
        f["g"] = own["g"]
    if own.get("color") in COLOURS:
        f["a"], f["b"] = COLOURS[own["color"]]
    f["logo"] = logo_for(g["name"], own.get("logo"))
    return f


def port_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------- the readings, each at its own pace

now_ = lambda: int(time.time())
R = {"node": None, "guests": [], "err": "", "at": 0, "ips": {}, "web": {}, "storage": [], "disks": [], "next": None, "log": {}, "pvepbs": [], "host": None,
     "ups": None, "nas": [], "pbs": None, "cpu": {}, "plex": None, "seen": 0, "svc": {}, "latest": "", "coming": [], "pihole": None, "rdp": set(), "sky": None, "deaf": set()}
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
    @functools.wraps(fn)
    def run(cfg):
        if R["node"] and not R["err"]:
            fn(cfg, R["node"]["name"])
    return run


@with_node
def do_ips(cfg, node):
    ips = src.pve_ips(cfg, node, list(R["guests"]))
    def web(g):
        w, ip = look(g["name"], g["id"])[1], (ips.get(str(g["id"])) or [None])[0]
        if not w or not ip or g["status"] != "running":
            return g["id"], None
        pi = cfg.get("pihole") or {}
        if ip == pi.get("host"):             # connected already, so its page is there, also when a firewall only lets us through to that port
            w = ("http" if pi.get("plain") else "https", pi["port"], "/admin/")
        elif not port_open(ip, w[1]):
            if w[1] != 80 or not port_open(ip, 443):
                return g["id"], None
            w = ("https", 443, w[2])
        return g["id"], f"{w[0]}://{ip}{'' if (w[0], w[1]) in (('http', 80), ('https', 443)) else ':' + str(w[1])}{w[2]}"
    with ThreadPoolExecutor(max_workers=6) as pool:
        pages = dict(pool.map(web, list(R["guests"])))
        rdp = {g["id"] for g, ok in pool.map(lambda g: (g, g["type"] != "lxc" and g["status"] == "running" and bool(ips.get(str(g["id"]))) and
                                                        port_open(ips[str(g["id"])][0], 3389)), list(R["guests"])) if ok}
    with _lock:
        R.update(ips=ips, web=pages, rdp=rdp)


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


@with_node
def do_host(cfg, node):
    _part("host", lambda: src.pve_updates(cfg, node))


def _snmp(read, c):
    try:
        return read(c["host"], int(c.get("port") or 161), c.get("community") or "public", c.get("ver") or "2c")
    except Exception as exc:                 # noqa: BLE001 - a strange answer from one box must never stop the others
        return {"ok": False, "error": str(exc)[:200] or exc.__class__.__name__}


_more = {"t": 0, "host": "", "x": {}}


def do_ups(cfg):
    c = cfg.get("ups")
    if not c:
        with _lock:
            R["ups"] = None
        return
    r = _snmp(src.ups_read, c)
    r["at"] = now_()
    if r["ok"]:
        if time.time() - _more["t"] > 60 or _more["host"] != c["host"]:
            x = _snmp(src.ups_more, c)
            x = x if "error" not in x else {}
            x["web"] = next((f"{k}://{c['host']}/" for k, p in (("https", 443), ("http", 80)) if port_open(c["host"], p)), "")
            _more.update(t=time.time(), host=c["host"], x=x)
        r["more"] = _more["x"]
    with _lock:
        R["ups"] = r
        if r["ok"]:
            power_note(r)


def do_services(cfg):
    """Does each service answer on its address? An open door is not enough: a program must say something."""
    def one(v):
        start = time.time()
        return v["id"], (int((time.time() - start) * 1000) if answers(v["url"]) else None)
    todo = cfg.get("services") or []
    with ThreadPoolExecutor(max_workers=8) as pool:
        res = dict(pool.map(one, todo))
    with _lock:
        R["svc"] = res


# A machine can run while the program in it has crashed. So MorphyOS also knocks on the web page of each machine, and waits
# for a real answer. Only pages that have answered MorphyOS before are watched: a firewall may let you through, but not MorphyOS.

def answers(url):
    """Does a program answer here? Any answer will do, also "log in first". A door that is open with nobody behind it will not."""
    host, port = url_host(url)
    kind = {"timeout": 8} if url.startswith("http:") else {"timeout": 8, "context": ssl._create_unverified_context()}      # only a knock: nothing is sent, and nothing in the answer is used
    con = (http.client.HTTPConnection if url.startswith("http:") else http.client.HTTPSConnection)(host, port, **kind)
    try:
        con.request("GET", re.sub(r"^https?://[^/?#]+", "", url).partition("#")[0] or "/", headers={"User-Agent": "MorphyOS"})
        return con.getresponse().status not in (502, 503, 504)
    except (http.client.RemoteDisconnected, ssl.SSLEOFError):
        return False
    except (http.client.HTTPException, ssl.SSLError):
        return True                          # it said something, only not in a way we know
    except OSError:
        return False
    finally:
        con.close()


def do_doors(cfg):
    if not R["node"] or R["err"]:
        return
    known, now, plex = read_json("doors.json", {}), now_(), cfg.get("plex")
    todo = {}
    for g in list(R["guests"]):
        k, ips = str(g["id"]), R["ips"].get(str(g["id"])) or []
        own = (cfg.get("machines") or {}).get(k) or {}
        if g["status"] != "running" or not ips or own.get("watch") is False:
            continue
        pages = [u for u in (R["web"].get(g["id"]), own.get("url")) if u and url_host(u)[0] in ips]
        old = known.get(k) if isinstance(known.get(k), dict) else {}
        if old.get("url") and url_host(old["url"])[0] in ips:
            pages.insert(0, old["url"])
        elif plex and plex in ips:           # Plex is connected, so it belongs here, also when it has not answered yet
            pages.insert(0, f"http://{plex}:32400/web")
            old = {"url": pages[0], "at": now}
        else:
            old = {}
        if pages:
            todo[k] = (list(dict.fromkeys(pages)), old)
    def one(item):
        k, (pages, old) = item
        return k, old, next((u for u in pages if answers(u)), None)
    deaf, new = set(), {k: v for k, v in known.items() if any(str(g["id"]) == k for g in R["guests"])}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for k, old, url in pool.map(one, todo.items()):
            if url:
                new[k] = {"url": url, "at": now if now - old.get("at", 0) > 3600 or url != old.get("url") else old["at"]}
            elif old.get("url"):
                if now - old["at"] > 7 * 86400:            # a week without an answer: it was taken away on purpose
                    new.pop(k, None)
                else:
                    new[k] = old
                    deaf.add(k)
    with _lock:
        R["deaf"] = deaf
    if new != known:
        write_json("doors.json", new)


def deaf(g):
    """It runs, but the program in it does not answer. Not while it starts, is updated or is backed up."""
    k, j = str(g["id"]), UP.job
    return (k in R["deaf"] and g["status"] == "running" and g["uptime"] > 180 and not g["lock"] and UP.calm.get(k, 0) < time.time() and
            not (j["running"] and j["g"].get(k, {}).get("state") == "running"))


REPO_VERSION = "https://raw.githubusercontent.com/MorphyDK/morphyos/main/VERSION"
REPO_CHANGES = ("https://raw.githubusercontent.com/MorphyDK/morphyos/main/app/changes.json", "https://raw.githubusercontent.com/MorphyDK/morphyos/main/changes.json")


def _ver(v):
    return [int(x) for x in v.split(".")] if re.fullmatch(r"\d+\.\d+\.\d+", str(v)) else [0]


def changes_ok(data):
    """Only plain text in the shape we know, whatever the file says."""
    out = []
    for e in data if isinstance(data, list) else []:
        if isinstance(e, dict) and _ver(e.get("v")) != [0]:
            out.append({"v": e["v"], "d": str(e.get("d") or "")[:10], "t": str(e.get("t") or "")[:80],
                        **{k: [str(x)[:240] for x in e.get(k) or [] if isinstance(x, str)][:12] for k in ("new", "fix")}})
    return sorted(out, key=lambda e: _ver(e["v"]), reverse=True)[:40]


def changes():
    try:
        with open(os.path.join(APP, "changes.json"), encoding="utf-8") as fh:
            return changes_ok(json.load(fh))
    except (OSError, ValueError):
        return []


def fresh(cfg):
    """The versions you have not been told about yet. Nothing for somebody who has just begun."""
    seen, now = cfg.get("seen"), version()
    if not pve_ready(cfg) or seen == now:
        return []
    mine = [e for e in changes() if _ver(e["v"]) <= _ver(now)]
    return [e["v"] for e in mine if _ver(e["v"]) > _ver(seen)] if seen else [e["v"] for e in mine[:2]]


_asked = {"t": 0}


def _github(url, most, now):
    """A small file from the repository. The usual address can be five minutes old, so when you ask yourself, the answer
    comes from GitHub's own door for programs. That one only allows 60 questions an hour, so it is not used otherwise."""
    if now:
        ask = urllib.request.Request(url.replace("https://raw.githubusercontent.com/MorphyDK/morphyos/main/", "https://api.github.com/repos/MorphyDK/morphyos/contents/"),
                                     headers={"Accept": "application/vnd.github.raw+json", "User-Agent": "MorphyOS"})
        with contextlib.suppress(OSError), urllib.request.urlopen(ask, timeout=10) as fh:
            return fh.read(most)
    with urllib.request.urlopen(url, timeout=15) as fh:
        return fh.read(most)


def do_latest(_cfg, now=False):
    """Is there a newer MorphyOS on GitHub? Nothing about you is sent."""
    v = _github(REPO_VERSION, 40, now).decode("ascii", "replace").strip()
    if re.fullmatch(r"\d+\.\d+\.\d+", v):
        R["latest"] = v
    if newer() and (R["coming"] or [{}])[0].get("v") != v:
        for url in REPO_CHANGES:
            with contextlib.suppress(OSError, ValueError):
                R["coming"] = [e for e in changes_ok(json.loads(_github(url, 200_000, now))) if _ver(version()) < _ver(e["v"]) <= _ver(v)]
                break


def newer():
    key = lambda v: [int(x) for x in v.split(".")] if re.fullmatch(r"\d+\.\d+\.\d+", v) else [0]
    return R["latest"] if key(R["latest"]) > key(version()) else ""


_nas_web = {}                                # address -> (when, web page, vendor)


def find_nas_web(c, vendor, now=False):
    """Its login page. Looked for again every hour, and every ten minutes as long as it isn't found."""
    key = (c["host"], c.get("web") or 0)
    t, url, who = _nas_web.get(key, (0, "", vendor))
    if now or time.time() - t > (3600 if url else 600) or url and not port_open(*url_host(url)):
        url, who = src.nas_web(c["host"], vendor, c.get("web") or 0)
        _nas_web[key] = (time.time(), url, who)
    return url, who


def set_nas_web(a):
    """You tell where the login page is: a port, or the whole address from your browser."""
    text = str(a.get("port") or "").strip()
    m = re.fullmatch(r"(?:https?://[A-Za-z0-9.\-]{1,253}:)?(\d{1,5})(?:/.*)?", text)
    port = int(m[1]) if m else 0
    box = next((b for b in config().get("nas") or [] if b["name"] == a.get("name")), None)
    if not box:
        raise No("Unknown NAS")
    if not 0 < port < 65536:
        raise No("Write the number after the last colon in its address, like 5001")
    url, who = src.nas_web(box["host"], next((b.get("vendor") for b in R["nas"] if b["name"] == box["name"]), "") or "", port)
    if not url:
        raise No(f"No web page answers on port {port}")

    def go(c):
        for b in c.get("nas") or []:
            if b["name"] == box["name"]:
                b["web"] = port
    change_config(go)
    _nas_web[(box["host"], port)] = (time.time(), url, who)
    with _lock:
        R["nas"] = [{**b, "web": url, "vendor": who} if b["name"] == box["name"] and b["ok"] else b for b in R["nas"]]


def do_nas(cfg):
    boxes = cfg.get("nas") or []
    out = []
    for c in boxes:
        r, web = _snmp(src.nas_read, c), None
        if r["ok"]:
            web, r["vendor"] = find_nas_web(c, r.get("vendor") or "")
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


_pi_state = {}


def pi_page(cfg):
    """Where the button leads. Your own computer may be let through on another port than MorphyOS, so an address you wrote on the machine wins."""
    c = cfg.get("pihole")
    if not c:
        return ""
    own = next((((cfg.get("machines") or {}).get(str(i)) or {}).get("url") for i, ips in R["ips"].items() if c["host"] in (ips or [])), None)
    port = "" if c["port"] == (80 if c.get("plain") else 443) else f":{c['port']}"
    return own or f"http{'' if c.get('plain') else 's'}://{c['host']}{port}/admin/"


def do_pihole(cfg):
    c = cfg.get("pihole")
    if not c:
        with _lock:
            R["pihole"] = None
        return
    try:
        try:
            r = src.pi_read(c, _pi_state)
        except src.PiError as exc:
            # Pi-hole makes itself a new certificate every 47 days, a little before the old one runs out. Only then is a new one believed.
            if exc.why != "cert" or not c.get("until") or time.time() < c["until"] - 10 * 86400:
                raise
            c = {**c, "fp": exc.fp, "until": exc.until}
            r = src.pi_read(c, _pi_state)
            change_config(lambda x: x["pihole"].update(fp=c["fp"], until=c["until"]) if x.get("pihole") else None)
    except src.PiError as exc:
        r = {"ok": False, "why": exc.why, "error": str(exc)}
    with _lock:
        R["pihole"] = r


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


def power_view(cfg):
    """How much it has used, in kWh. Hours that MorphyOS did not see are guessed from the others."""
    rows = [r for r in power_rows() if r.get("n")]
    avg = lambda hours: (lambda l: sum(l) / len(l) if l else None)([r["sum"] / r["n"] for r in rows if r["h"] > now_() // 3600 - hours])
    day, month, p, seen = avg(24), avg(24 * 30), cfg.get("kwh") or {}, len(rows)
    by = {r["h"]: r for r in rows}
    h = now_() // 3600
    return {"day": round(day * 24 / 1000, 1) if day else None, "month": round(month * 730 / 1000) if month and seen >= 12 else None, "seen": seen,
            "week": [round(by[x]["sum"] / by[x]["n"]) if x in by else None for x in range(h - 167, h + 1)], "h": h,
            "price": p.get("price"), "cur": p.get("cur") or ""}


def save_price(a):
    text = str(a.get("price") or "").strip().replace(",", ".")
    if not text:
        return change_config(lambda c: c.pop("kwh", None))
    if not re.fullmatch(r"\d{1,5}(\.\d{1,4})?", text):
        raise No("Write the price like 2.50")
    cur = clean_name(a.get("cur"), 6)
    return change_config(lambda c: c.update(kwh={"price": float(text), "cur": cur}))


def power_note(r):
    rows, h = power_rows(), now_() // 3600
    if not rows or rows[-1]["h"] != h:
        rows.append({"h": h, "sum": 0, "n": 0, "cut": False})
        del rows[:-24 * 62]                  # two months, to see what a month uses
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
                n = face(cfg, g)["name"]
                if g["status"] == "running":
                    if deaf(g):
                        out.append((f"app:{g['id']}", "pve", "bad", f"{n} does not answer", f"{n} answers again", "The machine runs, but the program in it does not answer", True))
                    continue
                if UP.calm.get(str(g["id"]), 0) > time.time():
                    out.append((f"vm:{g['id']}", "pve", "warn", f"{n} is restarting", "", "", False))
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
                    n = face(cfg, g)["name"]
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
    for v in cfg.get("services") or []:
        if v.get("watch") and v["id"] in R["svc"] and R["svc"][v["id"]] is None:
            out.append(("svc:" + v["id"], "me", "bad", f"{v['name']} does not answer", f"{v['name']} answers again", v["url"], True))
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

SETTLE = 90                                  # and right after a start, nothing is fine again before everything has been asked
_born = time.time()
SURE = 40                                    # seconds a fault must last before it is written down (a power cut: at once)
_h = {"events": None, "watch": None}


def dur(s):
    s = int(max(0, s))
    return f"{s} s" if s < 60 else f"{s // 60} min" if s < 5400 else f"{round(s / 3600)} hours" if s < 172800 else f"{s // 86400} days"


def note(kind, colour, text, extra="", when=None):
    with _lock:
        ev = _h["events"]
        if ev is None:
            return
        ev.append({"t": int(when or now_()), "k": kind, "c": colour, "x": text[:160], "n": plain(extra)[:300]})
        ev.sort(key=lambda e: e["t"])
        old = now_() - KEEP_DAYS * 86400
        _h["events"] = [e for e in ev if e["t"] > old][-KEEP_MAX:]
        write_json("history.json", _h["events"])


WORDS = {111: "It is there, but nobody opens. It may be starting", 113: "It can't be found on the network", 101: "MorphyOS has no network", 110: "No answer", 104: "It hung up", -2: "Its name can't be found", -3: "Its name can't be found"}


def plain(text):
    """What the computer says, in words for people: "[Errno 111] Connection refused" helps nobody."""
    return re.sub(r"\[Errno (-?\d+)\] [^\[\]:;.]*", lambda m: WORDS.get(int(m[1]), m[0].split("] ", 1)[1]), "" if text is None else str(text)).replace("timed out", "No answer")


def _changed():
    build(config())


def my_door():
    """Where a message leads when you tap it. It only works at home, or through your VPN."""
    ips, port = my_names()[0], config().get("https_port") or 443
    return f"https://{ips[0]}{'' if port == 443 else f':{port}'}/" if ips else ""


TEL = phone.Phone(read_json, write_json, config, my_door)
TEL.wake = lambda: kick("do_phone")


def do_phone(_cfg):
    """Tells once a day what can be updated, and sends what is waiting to be sent."""
    mark = {"The Proxmox host": R["host"]["n"]} if R["host"] else {}
    mark |= {g["name"]: g["ups"] for g in json.loads(_page["body"]).get("guests") or [] if type(g.get("ups")) is int}
    lines = [f"{k}: {n} update{'' if n == 1 else 's'}" for k, n in mark.items() if n]
    if newer():
        lines.append(f"MorphyOS {newer()}")
        mark["MorphyOS"] = int("".join(f"{x:03d}" for x in _ver(newer())))
    TEL.updates(lines, mark)
    TEL.send()


UP = Updates(STATE, read_json, write_json, config, change_config, lambda *a: note(*a) if _h["events"] is not None else None, _changed)


def running_ids():
    return {str(g["id"]) for g in R["guests"] if g["status"] == "running"} if R["node"] and not R["err"] else None


def do_updates(_cfg):
    """How many updates are waiting? Fresh package lists once an hour, a quick count in between."""
    if not UP.job["running"]:
        full = time.time() - _full_check["t"] > 3500
        if UP.check(quick=not full, on=running_ids()) and full:
            _full_check["t"] = time.time()


_full_check = {"t": 0}
UP.halt = lambda: "The power is out. Updates wait until it is back" if (R["ups"] or {}).get("onBattery") else ""


OFTEN = 4                                    # so many times in an hour the same thing may call you. Then it is quiet for a while


def often(w, key, now):
    """Something that stops and starts all the time must not fill your phone. How many times within the last hour, this one too?"""
    if key == "cut":
        return 1
    f = w.setdefault("often", {})
    for k in [k for k, t in f.items() if not t or now - t[-1] > 3600]:
        del f[k]
    f[key] = [t for t in f.get(key, []) if now - t < 3600][-20:] + [now]
    return len(f[key])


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
        tel, bad, good = phone.settings(cfg), [], []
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
            if save and now - o["since"] >= (0 if key == "cut" else phone.WAIT) and (not o.get("tel") or key == "cut" and level == "bad" and o["tel"] != text):
                want = phone.wants(tel, key)
                n = often(w, key, now) if want else 0
                if want and n <= OFTEN:
                    bad.append((phone.kind_of(key), text + (f", {n} times in an hour. Quiet about it for a while" if n == OFTEN else ""), level == "bad", o["since"]))
                if want is not False:        # None: you don't want to hear about it, so not when it is fine again either
                    o["tel"] = text if want and n < OFTEN else "-"
        live = {f[0] for f in found}
        for key in [k for k in opened if k not in live]:
            o = opened[key]
            if o["src"] in dead or o["said"] and time.time() - _born < SETTLE:
                continue                     # nobody can tell right now: it is not fine just because we can't see it
            del opened[key]
            if key[:4] == "app:" and key[4:] in on and not (on.get(key[4:]) and key[4:] not in R["deaf"]):
                continue                     # it was stopped, or is being updated: that is not the same as fine
            if o["said"] and o["fine"] and (not key.startswith("vm:") or on.get(key[3:])):
                note("pr", "", o["fine"], ("Down for " if key[:3] == "vm:" else "It lasted ") + dur(now - o["since"]))
                if o.get("tel") != "-" and phone.wants(tel, key) is not None and (o.get("tel") or often(w, key, now) < OFTEN):      # also when it was over before the phone was told: what is in the history, you hear about
                    good.append((phone.kind_of(key), o["fine"], ("Down for " if key[:3] == "vm:" else "It lasted ") + dur(now - o["since"])))
                w["boot"].pop(key[3:], None) if key[:3] == "vm:" else None
        if R["node"] and not R["err"]:
            boots, up = w["boot"], R["at"]
            host = up - R["node"]["uptime"]
            fresh = R["node"]["uptime"] < 900
            if "host" in boots and host - boots["host"] > 120:
                note("up", "", "Proxmox was restarted", when=host)
                TEL.tell("down", "Proxmox was restarted", "It is running again")
            boots["host"] = host
            for g in R["guests"]:
                k = str(g["id"])
                if g["lock"] or UP.calm.get(k, 0) > now:
                    boots.pop(k, None)       # a backup may stop and start it: that is no restart worth telling
                elif g["status"] == "running" and g["uptime"]:
                    b = up - g["uptime"]
                    if k in boots and b - boots[k] > 120 and not fresh:
                        note("up", "", face(cfg, g)["name"] + " was restarted", when=b)
                    if k not in boots or abs(b - boots[k]) > 120:
                        boots[k] = b
            for k in [k for k in boots if k != "host" and k[:4] != "nas:" and k not in on]:
                del boots[k]
        for b in R["nas"]:                   # a restart can be over before anybody would call it a fault, and you still want to know
            if b["ok"] and isinstance(b.get("uptime"), int) and b["always"]:
                k, start = "nas:" + b["name"], now - b["uptime"]
                old = w["boot"].get(k)
                if old is None or start - old > 120:
                    w["boot"][k] = start
                    if old is not None and b["uptime"] < 1800:
                        note("up", "", f"{b['name']} was restarted", when=start)
                        if not any(x[1] == f"{b['name']} answers again" for x in good) and k not in phone.settings(cfg)["mute"]:
                            TEL.tell("down", f"🔄 {b['name']} was restarted", "It is running again")
        TEL.faults(bad, good)
        if json.dumps(w, sort_keys=True) != before:
            write_json("watch.json", w)
        return [{"lvl": f[2], "x": f[3], "n": plain(f[5])} for f in found]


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
            guests.append({"id": g["id"], **face(cfg, g), "type": "LXC" if g["type"] == "lxc" else "VM",
                           "ip": (R["ips"].get(str(g["id"])) or [""])[0], "on": on, "cpu": round(g["cpu"], 1) if on else 0,
                           "mem": round(g["mem"] / GB, 3) if on else 0, "max": round(g["maxmem"] / GB, 3),
                           "disk": round(g["disk"] / GB, 1) if g["type"] == "lxc" and g["disk"] else None, "dmax": round(g["maxdisk"] / GB),
                           "up": g["uptime"], "deaf": deaf(g), "keep": g["onboot"], "busy": bool(g["lock"]), "bk": last_backup(g["id"]),
                           "h": list(R["cpu"].get(g["id"]) or []), **UP.view(g["id"]), "rdp": on and g["id"] in R["rdp"], "web": ((cfg.get("machines") or {}).get(str(g["id"])) or {}).get("url") or R["web"].get(g["id"]) if on else None})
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
        data = {"version": version(), "newer": newer(), "fresh": fresh(cfg), "name": owner(cfg), "now": now,
                "script": SCRIPT_V, "job": UP.job_view(), "layout": cfg.get("layout"), "hidden": (cfg.get("hidden") or []) + ([] if cfg.get("pihole_box") else ["box:pihole"]), "look": look_view(cfg), "logos": cfg.get("logos") is not False,
                "services": [{k: v.get(k) for k in ("id", "name", "g", "url")} | dict(zip("ab", COLOURS.get(v.get("color"), COLOURS["blue"]))) |
                             {"logo": logo_for(v["name"], v.get("logo")), "on": None if v["id"] not in R["svc"] else R["svc"][v["id"]] is not None} for v in cfg.get("services") or []],
                 "setup": pve_ready(cfg), "host": node["name"] if node else "", "pveurl": cfg.get("pve_url") or "", "screen": bool(cfg.get("screen")), "err": R["err"],
                "pve": node and {"apt": R["host"], "cpu": round(node["cpu"], 1), "mem": round(node["mem"], 1), "up": node["uptime"], "ver": (node["version"] or [""])[0],
                                 **{k: node.get(k) for k in ("used", "total", "model", "threads", "load", "kernel")}, "disks": R["disks"],
                                 "disk": round(100 * sum(s["used"] for s in local) / (sum(s["total"] for s in local) or 1), 1) if local else None},
                "guests": guests, "wrong": wrong, "bk": bk, "events": list(reversed(_h["events"][-200:])),
                "storage": [{k: s[k] for k in ("name", "type", "used", "total", "shared")} for s in R["storage"]],
                "ups": u and ({"ok": False, "error": u["error"]} if not u["ok"] else
                              {"ok": True, "pct": u["charge"], "min": u["minutes"], "load": u["load"], "w": u["watts"],
                               "bat": u["onBattery"], "volt": u.get("inVolt"), "temp": u.get("temp"), "health": u.get("battery"), "source": u.get("source"),
                               "name": u["model"] if u["maker"].lower() in u["model"].lower() else f"{u['maker']} {u['model']}".strip(), "more": u.get("more") or {}, "use": power_view(cfg), "hours": [[round(rows[x]["sum"] / rows[x]["n"]) if x in rows and rows[x]["n"] else None, bool(x in rows and rows[x]["cut"])]
                                                                for x in range(h - 23, h + 1)]}),
                "plex": plex_view(cfg),
                "sky": sky_view(cfg),
                "pihole": R["pihole"] and {**R["pihole"], "web": pi_page(cfg)},
                "bar": bar(cfg), "heard": cfg["heard"] if type(cfg.get("heard")) is int else 0,
                "nas": [{"name": b["name"], "ok": False, "always": b["always"], "error": b["error"], "logo": logo_for(b["name"])} if not b["ok"] else
                        {"name": b["name"], "ok": True, "model": b["model"], "logo": logo_for(b["model"] or "") or logo_for(b["name"]), "temp": b["temp"], "generic": bool(b.get("generic")),
                         "used": nas_space(b)[0], "total": nas_space(b)[1], "web": b.get("web"), "os": src.NAS_WEB[b["vendor"]][0] if b.get("vendor") in src.NAS_WEB else "",
                         "disks": [[d["name"], d["status"], d["model"][:40], d["temp"] if isinstance(d["temp"], int) else 0, d.get("busy")] for d in b["disks"]]} for b in R["nas"]]}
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


_wake = {}


def kick(*names):
    """Read again now, e.g. because a connection was just made."""
    for n in names or list(_wake):
        if n in _wake:
            _wake[n].set()


def every(sec, fn, first=0):
    wake = _wake.setdefault(fn.__name__, threading.Event())

    def loop():
        time.sleep(first)
        while True:
            start = time.time()
            try:
                fn(config())
            except Exception as exc:         # noqa: BLE001 - one part that fails must never stop the others
                print(f"{fn.__name__}: {exc!r}", file=sys.stderr, flush=True)
            wake.wait(max(1, sec - (time.time() - start)))
            wake.clear()
    threading.Thread(target=loop, daemon=True).start()


def start_readings():
    for sec, fn, first in ((10, do_pve, 0), (10, do_ups, 0), (30, do_nas, 0), (60, do_pbs, 0), (5, build, 1),
                           (90, do_ips, 3), (60, do_storage, 3), (300, do_slow, 3), (600, do_host, 6), (3, do_plex, 2), (30, do_pihole, 2), (30, do_services, 1), (20, do_doors, 8), (20, do_sky, 2), (3600, do_latest, 20), (21600, do_logos, 4), (600, do_updates, 25), (86400, do_old, 60), (60, do_phone, 5)):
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

FILES = {**{f"/wallpapers/{n}.jpg": "image/jpeg" for n in [f"land-{s}-{x}" for s in range(4) for x in ("night", "low", "day", "grey")] + ["live-small"]}, "/wallpapers/map.webp": "image/webp", "/lib/landscape.js": "text/javascript",
         "/wallpapers/aurora.jpg": "image/jpeg", "/wallpapers/dusk.jpg": "image/jpeg", "/wallpapers/moon.jpg": "image/jpeg",
         "/fonts/onest.woff2": "font/woff2", "/fonts/onest-ext.woff2": "font/woff2", "/fonts/jetbrains-mono.woff2": "font/woff2",
         "/icon.png": "image/png", "/lib/xterm.js": "text/javascript", "/lib/addon-fit.js": "text/javascript", "/lib/xterm.css": "text/css", "/lib/novnc.js": "text/javascript", "/pictures/cpu.webp": "image/webp", "/pictures/ram.webp": "image/webp",
         "/pictures/bolt.webp": "image/webp", "/pictures/house.webp": "image/webp",
         "/pictures/house-dark.webp": "image/webp", "/pictures/server.webp": "image/webp", "/pictures/satellite.webp": "image/webp", "/pictures/safe.webp": "image/webp", "/wallpapers/drives/hdd.webp": "image/webp", "/wallpapers/drives/hdd-base.webp": "image/webp", "/wallpapers/drives/hdd-arm.webp": "image/webp", "/wallpapers/drives/hdd-hub.webp": "image/webp", "/wallpapers/drives/nvme.webp": "image/webp"}
MANIFEST = json.dumps({"name": "MorphyOS", "short_name": "MorphyOS", "start_url": "/", "display": "standalone", "background_color": "#07101f",
                       "theme_color": "#07101f", "icons": [{"src": "/icon.png", "sizes": "512x512", "type": "image/png"}]}).encode()
_html = {}


def desktop():
    """The page, with a fingerprint of its own script: a browser runs that script and nothing else."""
    path = os.path.join(WEB, "index.html")
    stamp = os.stat(path).st_mtime_ns
    if _html.get("stamp") != stamp:
        with open(path, encoding="utf-8") as fh:
            page = fh.read().replace('<html lang="en">', '<html lang="en" data-live="1">', 1)
        page = re.sub(r"<title>.*?</title>\n<meta name=\"claude:search\"[^>]*>", '<title>MorphyOS</title>\n<link rel="manifest" href="manifest.json">\n<link rel="icon" href="icon.png">\n'
                      '<link rel="apple-touch-icon" href="icon.png">\n<meta name="apple-mobile-web-app-title" content="MorphyOS">\n<meta name="theme-color" content="#07101f">', page, count=1)
        sha = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'" for s in re.findall(r"<script>(.*?)</script>", page, re.S))
        _html.update(stamp=stamp, page=page.encode(), csp=f"default-src 'none'; script-src 'self' {sha}; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; font-src 'self'; "
                     "connect-src 'self' {WS}; manifest-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
    return _html["page"], _html["csp"]


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True
    most, each = 300, 100                    # connections at once: in all, and from one address. A desktop uses about six

    def __init__(self, *a):
        super().__init__(*a)
        self.now, self.gate = {}, threading.Lock()

    def process_request(self, request, client_address):
        ip = client_address[0]
        with self.gate:
            full = sum(self.now.values()) >= self.most or self.now.get(ip, 0) >= self.each
            if not full:
                self.now[ip] = self.now.get(ip, 0) + 1
        if full:
            return self.shutdown_request(request)
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self.gate:
                self.now[client_address[0]] -= 1
                if not self.now[client_address[0]]:
                    del self.now[client_address[0]]

    def handle_error(self, request, client_address):
        pass                                 # a device that doesn't trust the certificate yet hangs up: normal noise


_gz = {}


def squeezed(name, body):
    """The page and its programs are a third of the size on the way, which helps on a phone away from home."""
    sha = hashlib.sha256(body).digest()
    if _gz.get(name, (None,))[0] != sha:
        _gz[name] = (sha, gzip.compress(body, 6))
    return _gz[name][1]


class Base(BaseHTTPRequestHandler):
    timeout = 60
    server_version, sys_version = "MorphyOS", ""
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def send(self, body, kind="application/json; charset=utf-8", code=200, csp="default-src 'none'; frame-ancestors 'none'", keep="no-store", extra=(), small=None):
        """small: a name for something that is the same for everybody, and may be squeezed on the way. Never for anything of yours."""
        self.send_response(code)
        extra = [*extra, ("Cross-Origin-Opener-Policy", "same-origin"), ("Permissions-Policy", "camera=(), microphone=(), geolocation=()")]
        if not any(k == "Cross-Origin-Resource-Policy" for k, _ in extra):
            extra.append(("Cross-Origin-Resource-Policy", "same-origin"))
        if small:
            extra.append(("Vary", "Accept-Encoding"))
            if "gzip" in (self.headers.get("Accept-Encoding") or ""):
                body = squeezed(small, body)
                extra.append(("Content-Encoding", "gzip"))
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


class Guide(Base):
    """The guide for the certificate. The same on http, for a new device, and on https/guide, to read it again."""

    def guide(self, path):
        if path == "/morphyos.crt":
            try:
                with open(tls("ca.crt"), "rb") as fh:
                    return self.send(fh.read(), "application/x-x509-ca-cert", extra=[("Content-Disposition", 'attachment; filename="morphyos.crt"')])
            except OSError:
                return self.json({"error": "The certificate is not ready yet"}, 404)
        m = re.fullmatch(r"([A-Za-z0-9.\-]{1,253})(:\d{1,5})?", self.headers.get("Host", ""))
        name, port = m.group(1) if m else self.connection.getsockname()[0], int(config().get("https_port") or 443)
        url = f"https://{name}{'' if port == 443 else f':{port}'}/"
        with open(os.path.join(WEB, "welcome.html"), encoding="utf-8") as fh:
            page = fh.read()
        why = "" if TLS["ctx"] else "MorphyOS is still starting. " + TLS["error"]
        page = page.replace("{{URL}}", url).replace("{{WAIT}}", re.sub(r"[<>&\"]", "", why))
        sha = base64.b64encode(hashlib.sha256(re.search(r"<script>(.*?)</script>", page, re.S).group(1).encode()).digest()).decode()
        return self.send(page.encode(), "text/html; charset=utf-8",
                  csp=f"default-src 'none'; script-src 'sha256-{sha}'; style-src 'unsafe-inline'; connect-src {url}; frame-ancestors 'none'; base-uri 'none'")


class Web(Guide):
    """https: the desktop."""

    def setup(self):
        self.request.settimeout(60)
        self.request.do_handshake()          # here and not in the main loop: a slow visitor can't hold up the others
        super().setup()

    def token(self, name=COOKIE):
        try:
            c = http.cookies.SimpleCookie(self.headers.get("Cookie", "")).get(name)
        except http.cookies.CookieError:
            c = None
        return c.value if c else ""

    def who(self):
        return self.client_address[0], self.headers.get("User-Agent")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            page, csp = desktop()
            host = self.headers.get("Host", "")
            csp = csp.replace("{WS}", f"wss://{host}" if re.fullmatch(r"[A-Za-z0-9.\-]{1,253}(:\d{1,5})?", host) else "")
            return self.send(page, "text/html; charset=utf-8", csp=csp, keep="no-cache", small="/")
        if path in ("/guide", "/morphyos.crt"):              # nothing secret in them: they are on http too
            return self.guide(path)
        if path == "/ping":
            return self.send(b"ok", "text/plain", extra=[("Cross-Origin-Resource-Policy", "cross-origin")])
        if path == "/manifest.json":
            return self.send(MANIFEST, "application/manifest+json", keep="max-age=3600")
        if path in FILES:
            with open(WEB + path, "rb") as fh:
                return self.send(fh.read(), FILES[path], keep="max-age=604800", small=path if FILES[path].startswith("text/") else None)
        if path == "/wallpapers/own.jpg":    # your own picture may be private: only after the login, unless you have said otherwise
            v = look_view(config())
            if not v["own"] or not (session_ok(self.token()) or v["lock"] and v["paper"] == "own"):
                return self.json({"error": "Not found"}, 404)
            with open(at("wallpaper.jpg"), "rb") as fh:
                return self.send(fh.read(), "image/jpeg", keep="private, no-cache")
        if path.startswith("/logo/"):
            body = logo_file(path[6:].removesuffix(".webp")) if path.endswith(".webp") and session_ok(self.token()) and config().get("logos") is not False else None
            return self.send(body, "image/webp", keep="private, max-age=604800") if body else self.json({"error": "Not found"}, 404)
        if path == "/api/changes":
            if not session_ok(self.token()):
                return self.json({"error": "You need to log in"}, 401)
            return self.json({"list": changes(), "coming": R["coming"] if newer() else []})
        if path == "/api/logos":
            if not session_ok(self.token()):
                return self.json({"error": "You need to log in"}, 401)
            q = (urllib.parse.parse_qs(self.path.partition("?")[2]).get("q") or [""])[0][:60]
            return self.json({"names": logo_search(q), "auto": logo_for(q)})
        if path == "/api/hello":             # the only thing told before the login: whose desktop this is
            v = look_view(config())
            return self.json({"name": owner(config()), "wall": [v["own"], v["x"], v["y"]] if v["lock"] and v["paper"] == "own" else None})
        if path == "/api/setup":
            if not session_ok(self.token()):
                return self.json({"error": "You need to log in"}, 401)
            c = config()
            return self.json({"connections": connections(), "services": c.get("services") or [], "machines": c.get("machines") or {}, "name": c.get("name") or "",
                              "twofa": two_view(c), "sure": sure(self.token()), "undo": undo_at(), "colors": {k: list(v) for k, v in COLOURS.items()}})
        if path == "/api/shell":
            return self.terminal()
        if path == "/api/job":               # what apt says, for the curious
            if not session_ok(self.token()):
                return self.json({"error": "You need to log in"}, 401)
            return self.json({"lines": UP.job["lines"][-1500:]})
        if path == "/api/state":
            if not session_ok(self.token()):
                return self.json({"error": "You need to log in"}, 401)
            away, R["seen"] = time.time() - R["seen"] > 60, time.time()
            if away:                         # you are back: fresh weather, and who is watching
                kick("do_sky", "do_plex")
            device_seen(self.token(), self.who())
            return self.send(_page["body"])
        return self.json({"error": "Not found"}, 404)

    def do_POST(self):
        self.close_connection = True         # whatever is left of a refused request is never read as the next one
        size = self.headers.get("Content-Length") or "0"
        if self.path == "/api/wallpaper":    # the only thing that is not a small piece of text
            if self.headers.get("X-Requested-With") != "morphyos" or not re.fullmatch(r"\d{1,8}", size) or not session_ok(self.token()):
                return self.json({"error": "Rejected"}, 403)
            if int(size) > WALL_MOST:
                return self.json({"error": "The picture is too big"}, 413)
            body = self.rfile.read(int(size))
            try:
                if len(body) != int(size):
                    raise No("The picture did not arrive in one piece. Try again")
                save_wall(body)
            except No as exc:
                return self.json({"error": str(exc)}, 400)
            except OSError:
                return self.json({"error": "The picture could not be saved. Is the disk full?"}, 500)
            build(config())
            return self.json({"ok": True, "look": look_view(config())})
        if self.path in ("/api/restore/look", "/api/restore/go"):
            return self.restore(size)
        if self.headers.get("X-Requested-With") != "morphyos" or not re.fullmatch(r"\d{1,4}", size):
            return self.json({"error": "Rejected"}, 403)
        flags = "Path=/; HttpOnly; Secure; SameSite=Strict"
        if self.path == "/api/logout":
            session_end(self.token())
            return self.json({"ok": True}, extra=[("Set-Cookie", f"{COOKIE}=; Max-Age=0; {flags}")])
        try:
            body = json.loads(self.rfile.read(int(size)) or b"{}")
            assert isinstance(body, dict)
        except (ValueError, AssertionError):
            return self.json({"error": "Rejected"}, 400)
        if self.path == "/api/login":
            if self.password(body.get("password")):
                mark, t, had = [], config().get("totp"), self.token(DEVICE)
                known = trusted_mark(t, had)
                if t and not known:
                    if not body.get("code"):
                        return self.json({"error": "", "code": True}, 403)
                    if not self.second(body["code"]):
                        return None
                    if body.get("trust") is True:
                        val = twofa.trust(t["dev"])
                        known, mark = twofa.mark_id(val), [("Set-Cookie", f"{DEVICE}={val}; Max-Age={twofa.TRUST}; {flags}")]
                told("Logged in to MorphyOS", self.client_address[0], kind_of_device(self.headers.get("User-Agent")))
                self.json({"ok": True}, extra=[("Set-Cookie", f"{COOKIE}={session_new(self.who(), known)}; Max-Age={SESSION}; {flags}"), *mark])
            return None
        if not session_ok(self.token()):
            return self.json({"error": "You need to log in"}, 401)
        try:
            if self.path == "/api/backup":
                return self.save_backup(body)
            self.change(self.path.removeprefix("/api/"), body, flags)
        except (No, Trouble) as exc:
            self.json({"error": str(exc), **getattr(exc, "more", {})}, 400)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            print(f"{self.path}: {exc!r}", file=sys.stderr, flush=True)
            self.json({"error": "That did not work. Try again"}, 500)

    def save_backup(self, a):
        if not sure(self.token()):
            return self.json({"error": "Confirm with your password", "sure": False}, 403)
        try:
            with _file_lock:
                data = backup.collect(STATE, version(), my_names()[0])
            blob = backup.lock(data, a.get("password"))
        except ValueError as exc:
            raise No(str(exc)) from None
        self.send(blob, "application/octet-stream")

    def restore(self, size):
        """The file comes back: first only to look at it, and then for real."""
        if self.headers.get("X-Requested-With") != "morphyos" or not re.fullmatch(r"\d{1,8}", size) or not session_ok(self.token()):
            return self.json({"error": "Rejected"}, 403)
        if not sure(self.token()):
            return self.json({"error": "Confirm with your password", "sure": False}, 403)
        if int(size) > backup.MOST * 4 // 3 + 4096:
            return self.json({"error": "The file is too big to be a backup from MorphyOS"}, 413)
        try:
            a = json.loads(self.rfile.read(int(size)))
            data = backup.unlock(base64.b64decode(a["file"], validate=True), a.get("password"))
            if self.path == "/api/restore/look":
                return self.json({"ok": True, **backup.info(data, version(), my_names()[0], STATE)})
            do_restore(data, "MorphyOS was restored from a backup", True)
        except (No, ValueError, KeyError, TypeError) as exc:
            return self.json({"error": str(exc) if isinstance(exc, (No, ValueError)) and not isinstance(exc, json.JSONDecodeError) else "That is not a backup from MorphyOS"}, 400)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"restore: {exc!r}", file=sys.stderr, flush=True)
            return self.json({"error": "That did not work. Nothing was changed"}, 500)
        self.json({"ok": True})

    def terminal(self):
        """The browser and ssh are joined here. Asked for by this very page, by somebody logged in, with a fresh ticket."""
        h, tok = self.headers, self.token()
        key = h.get("Sec-WebSocket-Key") or ""
        t = shell.take((re.search(r"[?&]t=([A-Za-z0-9_\-]{20,60})(&|$)", self.path) or [None, ""])[1], _sid(tok))
        self.close_connection = True
        if h.get("Origin") != f"https://{h.get('Host')}" or (h.get("Upgrade") or "").lower() != "websocket" or not re.fullmatch(r"[A-Za-z0-9+/=]{16,40}", key) or not session_ok(tok) or not t:
            return self.json({"error": "Rejected"}, 403)
        pve = None
        if t.get("kind") == "screen":
            pve = t["pve"]
        self.send_response(101)
        for k, v in (("Upgrade", "websocket"), ("Connection", "Upgrade"), ("Sec-WebSocket-Accept", shell.accept(key))):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.flush()
        if pve:
            note("up", "", f"Screen opened: {t['name']}")
            return screen.join(self.connection, *pve, lambda: session_ok(tok))
        note("up", "", f"Terminal opened to {t['name']}", f"As {t['user']}")
        gid, done = str(t["id"]), threading.Event()

        def count():                         # you may update it by hand in there: keep the number on its icon right
            while gid in UP.ready():
                over = done.wait(30)
                UP.check(only={gid}, quick=True)
                if over:
                    return
        threading.Thread(target=count, daemon=True).start()
        try:
            shell.run(self.connection, STATE, t, lambda: session_ok(tok))
        finally:
            done.set()

    def password(self, pw):
        """Checks a password and answers itself when it is wrong."""
        ip, stored = self.client_address[0], config().get("password_hash")
        if not stored:
            self.json({"error": "No password yet. Type morphyos in the container"}, 403)
        elif not login_attempt(ip):
            self.json({"error": "Too many attempts. Wait a minute"}, 429)
        elif not isinstance(pw, str) or len(pw) > 200 or not check_password(pw, stored):
            time.sleep(.8)
            if _fails.get(ip, (0,))[0] == 5:     # told about once, not for every guess after that
                told("Five wrong passwords in a row", ip)
            self.json({"error": "Wrong password"}, 403)
        else:
            login_ok(ip)
            return True
        return False

    def second(self, code):
        """Checks a code from the app, or a backup code, and answers itself when it is wrong."""
        ip, n = self.client_address[0], twofa.may_try()
        if not n:
            self.json({"error": "Too many wrong codes. Wait 15 minutes", "code": True}, 429)
            return False
        how = []

        def go(c):
            if c.get("totp"):
                how.append(twofa.use(c["totp"], code))
        change_config(go)
        if how and how[0]:
            twofa.right()
            if how[0] == "backup":
                told(f"A backup code was used. {len(config()['totp']['codes'])} left", ip)
            return True
        time.sleep(.8)
        if n == 4:
            told("Right password, but wrong codes. Was it not you? Change your password", ip)
        self.json({"error": "That code is not right. Wait for the next one, and try again", "code": True}, 403)
        return False

    def devices(self, what, a, flags):
        """Where you are logged in."""
        ip, extra = self.client_address[0], []
        if what == "here":                   # a desktop on the Dock or the Home Screen calls itself the same as the browser
            if time.time() - _asked["t"] > 600:                  # somebody just opened the desktop: is there a newer version?
                _asked["t"] = time.time()
                kick("do_latest")
            device_seen(self.token(), self.who(), trusted_mark(config().get("totp"), self.token(DEVICE)), a.get("app") is True)
            return self.json({"ok": True})
        if what == "out":
            told("Logged out a device", ip, device_out(a.get("id"), self.token()) + " was logged out")
        elif what == "others":
            me = _sid(self.token())
            with _file_lock:
                live, mine = read_json("sessions.json", {}), _devices().get(me)
                write_json("sessions.json", {k: v for k, v in live.items() if k == me})
                _dev["list"] = {me: mine} if mine else {}
                for k in [k for k in _sure if k != me]:
                    _sure.pop(k, None)
                val = ""
                if config().get("totp"):     # a new key: no other device is trusted now, not even one that is not on the list
                    key = secrets.token_hex(32)
                    change_config(lambda c: (c["totp"].update(dev=key), c["totp"].pop("gone", None)))
                    if mine and mine.pop("mark", None):
                        val = twofa.trust(key)
                        mine["mark"] = twofa.mark_id(val)
                        extra = [("Set-Cookie", f"{DEVICE}={val}; Max-Age={twofa.TRUST}; {flags}")]
                write_json("devices.json", _dev["list"])
            told("Logged out everywhere else", ip)
        elif what != "list":
            raise No("Unknown")
        return self.json({"ok": True, "list": device_list(self.token())}, extra=extra)

    def two(self, what, a, flags):
        """Two-factor login: on, off and new backup codes. The password has just been given (see change)."""
        t, ip = config().get("totp"), self.client_address[0]
        if what == "2fa/new":
            if t:
                raise No("Two-factor login is already on")
            secret, show = twofa.new_secret(owner(config()))
            _pending.update(secret=secret, at=time.time(), sid=_sid(self.token()))
            return self.json({"ok": True, **show})
        if what == "2fa/on":
            p, code = dict(_pending), twofa.clean(a.get("code"))
            if t:
                raise No("Two-factor login is already on")
            if not p or time.time() - p["at"] > 900 or p["sid"] != _sid(self.token()):
                raise No("That took more than 15 minutes. Start again")
            if not re.fullmatch(r"[0-9]{6}", code):
                raise No("Type the 6 digits from the app")
            step = twofa.match(p["secret"], code)
            if step is None:
                far = twofa.match(p["secret"], code, 40)
                if far is not None:
                    raise No(f"The code is right, but the clocks differ by about {max(1, round(abs(far - time.time() // 30) / 2))} min. Check the time on your phone and on the Proxmox host")
                raise No("That code is not right. Wait for the next one, and try again")
            codes, saved = twofa.new_codes()
            change_config(lambda c: c.update(totp={"secret": p["secret"], "last": step, "since": now_(), "dev": secrets.token_hex(32), **saved}))
            _pending.clear()
            told("Two-factor login was turned on", ip)
        else:
            if not t:
                raise No("Two-factor login is not on")
            if not self.second(a.get("code")):
                return None
            if what == "2fa/codes":
                codes, saved = twofa.new_codes()
                change_config(lambda c: c["totp"].update(saved))
                return self.json({"ok": True, "codes": codes})
            if what != "2fa/off":
                raise No("Unknown")
            codes = None
            change_config(lambda c: c.pop("totp", None))
            told("Two-factor login was turned off", ip)
        write_json("sessions.json", {})          # everyone else must log in again
        new = session_new(self.who())
        make_sure(new)
        return self.json({"ok": True, "codes": codes}, extra=[("Set-Cookie", f"{COOKIE}={new}; Max-Age={SESSION}; {flags}")])

    def change(self, what, a, flags):
        """Everything you can change. What reaches further than the looks also asks for the password again."""
        part, _, kind = what.partition("/")
        if what == "sure":
            if self.password(a.get("password")):
                make_sure(self.token())
                self.json({"ok": True})
            return
        if (part in ("connect", "disconnect", "plexline", "2fa") or what in ("devices/out", "devices/others", "phone/on", "phone/topic", "phone/save") or part in ("shell", "screen") or what in ("restore/undo", "updates/line", "updates/find", "updates/add", "updates/forget", "updates/clean")) and not sure(self.token()):
            return self.json({"error": "Confirm with your password", "sure": False}, 403)
        if part == "connect" and kind in CONNECT:
            if not _connecting.acquire(blocking=False):
                raise No("Another connection is being tested. Wait a moment")
            try:
                msg = CONNECT[kind](a)
            finally:
                _connecting.release()
            kick()
            return self.json({"ok": True, "text": msg})
        if what == "disconnect":
            disconnect(str(a.get("what") or ""))
            kick()
            return self.json({"ok": True})
        if what == "plexline":
            return self.json({"line": plex_line(address(a.get("address"), 22)[0])})
        if part == "shell":
            return self.json({"ok": True, **shell_change(kind, a, _sid(self.token()))})
        if part == "devices":
            return self.devices(kind, a, flags)
        if part == "phone":
            return self.json({"ok": True, **phone_change(kind, a)})
        if part == "2fa":
            return self.two(what, a, flags)
        if what == "screen/ticket":
            return self.json({"ok": True, **screen_ticket(a, _sid(self.token()))})
        if part == "updates":
            return self.json({"ok": True, **(updates_change(kind, a) or {})})
        if what == "service":
            v = save_service(a)              # knock on the door right away, so the old answer is not shown with a new address
            on = answers(v["url"])
            with _lock:
                R["svc"] = {**R["svc"], v["id"]: 1 if on else None}
            _changed()
            return self.json({"ok": True, "on": on})
        elif what == "service/delete":
            change_config(lambda c: c.update(services=[v for v in c.get("services") or [] if v["id"] != a.get("id")]))
        elif what == "machine":
            save_machine(a)
        elif what == "look":
            save_look(a)
        elif what == "place/find":
            return self.json({"ok": True, "hits": place_find(a.get("q"))})
        elif what == "place/set":
            place_set(a)
            save_bar("weather", True)
            kick("do_sky")
        elif what == "place/off":
            change_config(lambda c: c.pop("place", None))
            R["sky"] = None
        elif what == "restore/undo":
            try:
                do_restore(read_json(backup.UNDO, {}), "The restore was undone", False)
                os.unlink(at(backup.UNDO))
            except ValueError as exc:
                raise No(str(exc)) from None
            return self.json({"ok": True})
        elif what == "wallpaper/delete":
            drop_wall()
        elif what == "logos":
            change_config(lambda c: c.update(logos=a.get("on") is True))
            kick("do_logos")
        elif what == "bar":
            save_bar(a.get("key"), a.get("on") is True)
        elif what == "power/price":
            save_price(a)
        elif what == "nas/web":
            set_nas_web(a)
        elif what == "seen":
            change_config(lambda c: c.update(seen=version()))
        elif what == "heard":
            if type(a.get("t")) is int and 0 < a["t"] < (now_() + 3600) * 1000:
                change_config(lambda c: c.update(heard=max(a["t"], c["heard"] if type(c.get("heard")) is int else 0)))
        elif what == "hide":
            save_hidden(a)
        elif what == "layout":
            save_layout(a)
        elif what == "name":
            name = clean_name(a.get("name"))
            if not name:
                raise No("Write a name")
            change_config(lambda c: c.update(name=name))
        elif what == "password":
            if not self.password(a.get("old")):
                return None
            set_password(a.get("new"))
            told("The password was changed", self.client_address[0])
            return self.json({"ok": True}, extra=[("Set-Cookie", f"{COOKIE}={session_new(self.who())}; Max-Age={SESSION}; {flags}")])
        elif what == "host/check":
            do_host(config())
            build(config())
        elif what == "latest":
            if time.time() - _asked["t"] > 20:
                _asked["t"] = time.time()
                try:
                    do_latest(None, now=True)
                except OSError:
                    raise No("GitHub does not answer right now") from None
        elif what == "update":
            ask_update()
        else:
            return self.json({"error": "Not found"}, 404)
        build(config())
        return self.json({"ok": True})


class Welcome(Guide):
    """Plain http: never a password here. It only helps you over to https the first time."""

    def do_GET(self):
        path = self.path.split("?")[0]
        return self.guide(path) if path in ("/", "/guide", "/morphyos.crt") else self.json({"error": "Not found"}, 404)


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


# ---------------------------------------------------------------- connecting things (used by the web page and by setup.sh)
# Everything is tried first. Only what works is saved. A token that can do more than read is refused.

class No(Exception):
    """What went wrong, in words for the person who is setting it up. more: extra news for the page."""
    def __init__(self, text, **more):
        super().__init__(text)
        self.more = more


_connecting = threading.Lock()


def address(text, port):
    m = re.fullmatch(r"(?:https?://)?([A-Za-z0-9.\-]{1,253})(?::(\d{1,5}))?(?:/.*)?", str(text or "").strip())
    if not m or not 0 < int(m.group(2) or port) < 65536:
        raise No("That does not look like an address. Write it like 192.168.1.10")
    return m.group(1), int(m.group(2) or port)


def token_ok(token):
    if not re.fullmatch(r"[^@\s!:=]{1,64}@[A-Za-z0-9_.\-]{1,32}![A-Za-z0-9_.\-]{1,64}", token):
        raise No("The token ID must look like this: root@pam!morphyos")


def secret_ok(secret):
    if not re.fullmatch(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", secret):
        raise No("The secret is not complete. It is 36 characters, like 1a2b3c4d-1111-2222-3333-444455556666")


def connect_pve(a):
    host, port = address(a.get("address"), 8006)
    token, secret = str(a.get("token") or "").strip(), str(a.get("secret") or "").strip()
    token_ok(token)
    secret_ok(secret)
    url = f"https://{host}:{port}"
    try:
        c = {"pve_url": url, "pve_token_id": token, "pve_token_secret": secret, "pve_fingerprint": src.fetch_fingerprint(url)}
        rights = {p for d in (src.pve_get(c, "/access/permissions") or {}).values() if isinstance(d, dict) for p in d}
        more = sorted(p for p in rights if not p.endswith(".Audit"))
        if more:
            raise No("This token can do more than read (" + ", ".join(more[:4]) + "). Give it only the role PVEAuditor, and keep Privilege Separation on")
        if not rights:
            raise No("The token works, but it can't see anything yet. Do step 2: role PVEAuditor on path /")
        node, guests = src.pve_machines(c)
    except src.PveError as exc:
        raise No(str(exc)) from None
    except (OSError, IndexError, KeyError) as exc:
        raise No(f"No answer from {url} ({exc})") from None
    forget("pve")
    change_config(lambda x: x.update(c, pve_node=node["name"]))
    return f"Connected to {node['name']}: {len(guests)} machine{'s' if len(guests) != 1 else ''}. The token can only read"


def connect_pbs(a):
    host, port = address(a.get("address"), 8007)
    token, secret = str(a.get("token") or "").strip(), str(a.get("secret") or "").strip()
    token_ok(token)
    secret_ok(secret)
    try:
        c = {"host": host, "port": port, "token": token, "secret": secret, "fp": src.fetch_fingerprint(f"https://{host}:{port}")}
        have = {p for d in (src.pbs_get(c, "/access/permissions") or {}).values() if isinstance(d, dict) for p in d}
        if "Datastore.Audit" not in have:
            raise No("The token works, but it has no access yet. Do step 2: role Audit on path /")
        more = sorted(p for p in have if not p.endswith(".Audit"))
        if more:
            raise No("This token can do more than read (" + ", ".join(more[:4]) + "). Give it only the role Audit")
        r = src.pbs_read(c, {})
    except src.PbsError as exc:
        raise No(str(exc)) from None
    except OSError as exc:
        raise No(f"No answer from {host}:{port} ({exc})") from None
    forget("pbs")
    change_config(lambda x: x.update(pbs=c))
    return f"Connected: {sum(s.get('ok', 0) for s in r['stores'])} verified backups in {len(r['stores'])} store{'s' if len(r['stores']) != 1 else ''}. The token can only read"


def connect_pihole(a):
    plain = a.get("plain") is True
    host, port = address(re.sub(r"(?i)^http://", "", str(a.get("address") or "").strip()), 80 if plain else 443)
    if plain and port == 443:
        port = 80
    if port == 80 and not plain:
        raise No("Port 80 has no encryption. Leave the port out to use the secure one, or tick the box to use it anyway", plain=True)
    pw = str(a.get("password") or "").strip()
    if len(pw) > 200 or not pw.isprintable():
        raise No("The app password does not look right. Copy it again")
    c, st = {"host": host, "port": port, "password": pw, **({"plain": True} if plain else {})}, {}
    try:
        try:                                 # only to see its certificate: nothing is sent
            if not plain:
                src.pi_call({**c, "fp": "?"}, "GET", "/auth")
        except src.PiError as exc:
            if exc.why != "cert":
                raise
            c.update(fp=exc.fp, until=exc.until)
        r = src.pi_read(c, st)
    except src.PiError as exc:
        if exc.why == "down" and not plain and port == 443 and src.pi_plain(host):
            raise No("Pi-hole is there, but its secure port 443 does not answer, only port 80. A firewall between your networks probably stops it. "
                     "The best way is to let MorphyOS through to port 443 on Pi-hole. Or tick the box and connect without encryption", plain=True) from None
        raise No(str(exc) + (". Pi-hole must be version 6 or newer, with its secure web page on" if exc.why == "down" else "")) from None
    forget("pihole")
    _pi_state.update(st)
    change_config(lambda x: x.update(pihole=c))
    with _lock:
        R["pihole"] = r
    if a.get("bar") is True:
        save_bar("pihole", True)
    return f"Connected: {r['total']:,} queries, {r['pct']}% blocked"


def _find_snmp(read, host, port, community):
    err = ""
    for ver in ("2c", "1"):
        try:
            return ver, read(host, port, community, ver)
        except (OSError, LookupError, ValueError, IndexError) as exc:
            err = exc
    raise No(f"No answer from {host}. Is SNMP turned on, and is the community right? ({err})")


def _community(a):
    c = str(a.get("community") or "public").strip()
    if not re.fullmatch(r"[\x21-\x7e]{1,64}", c):
        raise No("The community can only have ordinary letters, numbers and signs")
    return c


def connect_ups(a):
    host, port = address(a.get("address"), 161)
    com = _community(a)
    ver, r = _find_snmp(src.ups_read, host, port, com)
    if r["charge"] is None and r["minutes"] is None:
        raise No("It answers, but it does not look like a UPS")
    change_config(lambda x: x.update(ups={"host": host, "port": port, "community": com, "ver": ver}))
    return f"Connected: {r['maker']} {r['model']}, {r['charge']}% charged"


def clean_name(text, most=30):
    return re.sub(r"\s+", " ", re.sub(r"[^\w .+#()&'’-]", "", str(text or ""))).strip()[:most]


def connect_nas(a):
    host, port = address(a.get("address"), 161)
    name, com, web = clean_name(a.get("name")) or host, _community(a), str(a.get("web") or "").strip()
    ver, r = _find_snmp(src.nas_read, host, port, com)
    box = {"name": name, "host": host, "port": port, "community": com, "ver": ver, "always": a.get("always") in (True, "yes"),
           "web": int(web) if re.fullmatch(r"[1-9]\d{0,4}", web) and int(web) < 65536 else 0}
    change_config(lambda x: x.update(nas=([b for b in x.get("nas") or [] if b["name"] != name and (b["host"], b["port"]) != (host, port)] + [box])[-8:]))
    url, who = find_nas_web(box, r.get("vendor") or "", now=True)
    return f"Connected: {name}, {r['model']}" + (f". Found {src.NAS_WEB[who][0]} too" if url and who in src.NAS_WEB else "")


def plex_key():
    """Makes the key the first time, and gives the part that is no secret."""
    if not os.path.exists(at("plex_key")):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "morphyos-plex", "-f", at("plex_key")], check=True, timeout=30)
    with open(at("plex_key.pub"), encoding="utf-8") as fh:
        return fh.read().strip()


def plex_line(host):
    return my_line("plex.sh", plex_key(), host)


def connect_plex(a):
    host, _ = address(a.get("address"), 22)
    plex_key()
    if os.path.exists(at("plex_known")):
        os.unlink(at("plex_known"))          # connecting again on purpose: remember the machine again
    try:
        now = src.plex_ask(host, at("plex_key"), at("plex_known"), first=True)
    except OSError as exc:
        raise No(str(exc)) from None
    change_config(lambda c: c.update(plex=host))
    return f"Connected to Plex: {len(now)} watching now"


def connect_screen(a):
    """A second token, that can open screens and nothing else. The first one can still only read."""
    cfg = config()
    if not pve_ready(cfg):
        raise No("Connect your Proxmox Host first")
    c = {"token": str(a.get("token") or "").strip(), "secret": str(a.get("secret") or "").strip()}
    token_ok(c["token"])
    secret_ok(c["secret"])
    try:
        rights = {p for d in (screen.call(cfg, c, "GET", "/access/permissions") or {}).values() if isinstance(d, dict) for p in d}
    except screen.ScreenError as exc:
        raise No(str(exc)) from None
    more = sorted(rights - {"VM.Console"})
    if more:
        raise No("This token can do more than open screens (" + ", ".join(more[:4]) + "). Give it only the role MorphyScreen, and keep Privilege Separation on")
    if not rights:
        raise No("The token works, but it can't open anything yet. Do step 3: role MorphyScreen on path /vms")
    change_config(lambda x: x.update(screen=c))
    return "Screens are ready. The token can open screens, and nothing else"


def screen_ticket(a, sid):
    cfg = config()
    g = next((g for g in R["guests"] if str(g["id"]) == str(a.get("id"))), None)
    if not g or g["type"] == "lxc":
        raise No("Unknown machine")
    if g["status"] != "running":
        raise No("It is not running")
    if not cfg.get("screen") or not pve_ready(cfg):
        raise No("Set up Screens under Connections first")
    if screen.full():
        raise No("There are already 8 screens open. Close one first")
    try:
        door, pw = screen.ask(cfg, R["node"]["name"], g["id"])
        return {"ticket": shell.ticket(sid, {"kind": "screen", "id": g["id"], "name": face(cfg, g)["name"], "pve": screen.enter(cfg, door)}), "password": pw}
    except (screen.ScreenError, ValueError) as exc:
        raise No(str(exc)) from None


CONNECT = {"screen": connect_screen, "pve": connect_pve, "pbs": connect_pbs, "ups": connect_ups, "nas": connect_nas, "plex": connect_plex, "pihole": connect_pihole}


def forget(what):
    """Nothing old may be left on the desktop from something that is no longer connected."""
    with _lock:
        if what == "pve":
            src._conf_cache.clear()
            R["cpu"].clear()
            R.update(node=None, guests=[], err="", ips={}, web={}, rdp=set(), storage=[], disks=[], next=None, log={}, pvepbs=[], host=None)
        elif what == "pbs":
            _pbs_state.clear()
            R["pbs"] = None
        elif what == "pihole":
            _pi_state.clear()
            R["pihole"] = None
        elif what in ("ups", "plex"):
            R[what] = None
            _plex_at["t"] = 0


def disconnect(what):
    def go(c):
        if what == "pve":
            for k in ("pve_url", "pve_token_id", "pve_token_secret", "pve_fingerprint", "pve_node", "screen"):
                c.pop(k, None)
        elif what in ("pbs", "ups", "plex", "pihole", "screen"):
            c.pop(what, None)
        else:
            c["nas"] = [b for b in c.get("nas") or [] if b["name"] != what]
    old = config().get("pihole")
    if what == "pihole" and old and _pi_state.get("sid"):      # log out over there too
        with contextlib.suppress(src.PiError):
            src.pi_call(old, "DELETE", "/auth", _pi_state["sid"], timeout=4)
    change_config(go)
    forget(what)


def connections():
    """What is connected, for the web page. No secrets: they can be written, never read."""
    c = config()
    return {"screen": {"at": "Proxmox", "token": c["screen"]["token"]} if c.get("screen") else None, "pve": {"at": c["pve_url"].removeprefix("https://"), "token": c["pve_token_id"]} if pve_ready(c) else None,
            "pbs": {"at": f"{c['pbs']['host']}:{c['pbs']['port']}", "token": c["pbs"]["token"]} if c.get("pbs") else None,
            "pihole": {"at": c["pihole"]["host"] + (f":{c['pihole']['port']}" if c["pihole"]["port"] != 443 else ""), "plain": bool(c["pihole"].get("plain"))} if c.get("pihole") else None,
            "ups": {"at": c["ups"]["host"]} if c.get("ups") else None, "plex": {"at": c["plex"]} if c.get("plex") else None,
            "nas": [{"name": b["name"], "at": b["host"], "always": bool(b.get("always")), "web": b.get("web") or ""} for b in c.get("nas") or []]}


# ---------------------------------------------------------------- services and looks (your own choices)

def url_ok(text, empty=False):
    u = str(text or "").strip()
    if not u and empty:
        return ""
    if u and "://" not in u:
        u = "http://" + u
    if not re.fullmatch(r"https?://[A-Za-z0-9.\-]{1,253}(:\d{1,5})?([/?#][\x21-\x7e]{0,300})?", u) or re.search(r"[\"'<>\\`]", u) or not 0 < url_host(u)[1] < 65536:
        raise No("That does not look like a web address. Write it like http://192.168.1.20:8080")
    return u


def url_host(u):
    m = re.match(r"(https?)://([^/:?#]+)(?::(\d+))?", u)
    return m.group(2), int(m.group(3) or (443 if m.group(1) == "https" else 80))


def save_service(a):
    v = {"id": str(a.get("id") or ""), "name": clean_name(a.get("name")), "url": url_ok(a.get("url")), "watch": a.get("watch") is True,
         "g": a.get("g") if a.get("g") in GLYPHS else "globe", "color": a.get("color") if a.get("color") in COLOURS else "blue", "logo": logo_choice(a)}
    if not v["name"]:
        raise No("Give it a name")
    def go(c):
        lst = c.setdefault("services", [])
        for i, o in enumerate(lst):
            if o["id"] == v["id"]:
                lst[i] = v
                return
        if len(lst) >= 60:
            raise No("There is room for 60 services")
        v["id"] = secrets.token_hex(4)
        lst.append(v)
    change_config(go)
    return v


def restart_self():
    """Starts the program again in the same process, so nothing from before lives on in memory."""
    def go():
        time.sleep(1.2)                      # the answer must reach the browser first
        os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])
    threading.Thread(target=go, daemon=True).start()


def do_old(_cfg):
    """What "Undo the last restore" remembers holds your keys. After a month it is thrown away."""
    if 0 < undo_at() < time.time() - 30 * 86400:
        os.unlink(at(backup.UNDO))


def undo_at():
    try:
        return int(os.path.getmtime(at(backup.UNDO)))
    except OSError:
        return 0


def do_restore(data, line, undo):
    if UP.job["running"]:
        raise No("An update is running. Try again when it is done")
    with _file_lock, _lock:
        backup.restore(data, STATE, version(), my_names()[0], line, undo)
        _still["on"] = True
    restart_self()


def save_layout(a):
    """Where you have put your icons and boxes. Icons: column and row. Boxes: pixels. Below zero counts from the other side."""
    out = {}
    for part, most in (("icons", 200), ("boxes", 5000)):
        d = a.get(part)
        if not isinstance(d, dict) or len(d) > 400:
            raise No("That did not look right")
        for k, v in d.items():
            if not re.fullmatch(r"[^\x00-\x1f]{1,60}", str(k)) or not isinstance(v, list) or len(v) != 2 or not all(type(n) is int and -most <= n <= most for n in v):
                raise No("That did not look right")
        out[part] = d
    change_config(lambda c: c.update(layout=out) if any(out.values()) else c.pop("layout", None))


# ---- the weather over the desktop, from Open-Meteo: free, without an account, and only when you have chosen a town.
# The place is rounded to about 10 km, and nobody is asked while the desktop is closed.

SKY = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog", 51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
       61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow", 80: "Showers", 81: "Showers", 82: "Heavy showers",
       85: "Snow showers", 86: "Heavy snow showers", 95: "Thunder", 96: "Thunder and hail", 99: "Thunder and hail"}
_sky = {"t": 0, "at": None}


def _meteo(url, **q):
    with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(q), timeout=10) as fh:
        d = json.loads(fh.read(200_000))
    if not isinstance(d, dict):
        raise ValueError("a strange answer")
    return d


def _num(v, low, high, other=0.0):
    return min(high, max(low, float(v))) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else other


def place_find(q):
    q = str(q or "").strip()[:60]
    if len(q) < 2:
        raise No("Write the name of a town")
    try:
        d = _meteo("https://geocoding-api.open-meteo.com/v1/search", name=q, count=6, language="en", format="json")
        return [{"name": str(r["name"])[:60], "more": ", ".join(str(r[k])[:40] for k in ("admin1", "country") if r.get(k)), "lat": round(_num(r["latitude"], -90, 90), 1), "lon": round(_num(r["longitude"], -180, 180), 1)}
                for r in d.get("results") or [] if isinstance(r, dict) and r.get("name")][:6]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise No("The weather service did not answer. Is MorphyOS allowed to reach the internet?") from None


def place_set(a):
    name = re.sub(r"[\x00-\x1f]", "", str(a.get("name") or "")).strip()[:60]
    if not name or not all(type(a.get(k)) in (int, float) and abs(a[k]) <= m for k, m in (("lat", 90), ("lon", 180))):
        raise No("That did not look right")
    change_config(lambda c: c.update(place={"name": name, "lat": round(a["lat"], 1), "lon": round(a["lon"], 1)}))


def do_sky(cfg):
    p = cfg.get("place")
    if not p:
        R["sky"] = None
        return
    here = (p["lat"], p["lon"])
    if _sky["at"] != here:
        _sky.update(t=0, at=here)
        R["sky"] = None
    if time.time() - R["seen"] > 30 or time.time() - _sky["t"] < 900:
        return
    _sky["t"] = time.time() - 720            # no answer: once more in three minutes
    c = _meteo("https://api.open-meteo.com/v1/forecast", latitude=here[0], longitude=here[1], wind_speed_unit="ms", timezone="auto", forecast_days=7,
               current="temperature_2m,apparent_temperature,is_day,weather_code,cloud_cover,wind_speed_10m", hourly="temperature_2m,weather_code,precipitation_probability,is_day",
               daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max,sunrise,sunset")
    c, more = c.get("current") or {}, forecast(c)
    code = int(_num(c.get("weather_code"), 0, 99))
    wet = {51: .15, 53: .25, 55: .35, 56: .2, 57: .35, 61: .35, 63: .6, 65: 1, 66: .4, 67: .8, 80: .4, 81: .65, 82: 1, 95: .7, 96: .9, 99: 1}.get(code, 0)
    white = {71: .4, 73: .7, 75: 1, 77: .4, 85: .5, 86: 1}.get(code, 0)
    cloud = _num(c.get("cloud_cover"), 0, 100, 40) / 100
    R["sky"] = {"at": here, "t": time.time(), **more, "code": code, "night": 0 if c.get("is_day", 1) else 1, "feels": round(_num(c.get("apparent_temperature"), -90, 60)) if isinstance(c.get("apparent_temperature"), (int, float)) else None, "cloud": round(max(cloud, .85 if wet or white else 0), 2), "rain": wet, "snow": white, "fog": .75 if code in (45, 48) else 0, "thunder": code >= 95,
                "wind": round(_num(c.get("wind_speed_10m"), 0, 60), 1), "temp": round(_num(c.get("temperature_2m"), -60, 60, 9)), "says": SKY.get(code, "") + (f", {round(c['temperature_2m'])}°" if isinstance(c.get("temperature_2m"), (int, float)) else "")}
    _sky["t"] = time.time()


def forecast(d):
    """The next 24 hours and seven days, as short lists. Anything that looks strange is left out."""
    def table(name, *cols):
        t = d.get(name) if isinstance(d.get(name), dict) else {}
        return list(zip(*(t.get(k) if isinstance(t.get(k), list) else [] for k in ("time", *cols))))
    n = lambda v, low, high, other=0: round(_num(v, low, high, other), 1)
    clock = lambda v: v[11:16] if isinstance(v, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d", v) else ""
    now = str((d.get("current") or {}).get("time") or "")[:13]
    hours = [[clock(t), n(a, -90, 60), int(n(b, 0, 99)), int(n(c, 0, 100)), 0 if e else 1] for t, a, b, c, e in table("hourly", "temperature_2m", "weather_code", "precipitation_probability", "is_day") if clock(t) and t[:13] >= now][:24]
    days = [[t, int(n(a, 0, 99)), n(b, -90, 60), n(c, -90, 60), n(e, 0, 999), n(f, 0, 90), clock(g), clock(h)]
            for t, a, b, c, e, f, g, h in table("daily", "weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_sum", "wind_speed_10m_max", "sunrise", "sunset")
            if isinstance(t, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", t)][:7]
    return {"hours": hours, "days": days}


def sky_view(cfg):
    p, w = cfg.get("place"), R["sky"]
    if not p:
        return None
    here = (p["lat"], p["lon"])
    return {"place": p["name"], "lat": here[0], "lon": here[1], **({k: v for k, v in w.items() if k not in ("at", "t")} if w and w["at"] == here and time.time() - w["t"] < 7200 else {})}


WALL_MOST = 6_000_000


def look_view(cfg):
    """How the desktop looks, the same on all your devices."""
    v = cfg.get("look") or {}
    try:
        own = int(os.path.getmtime(at("wallpaper.jpg")))
    except OSError:
        own = 0
    p = v.get("paper") or ""
    return {"paper": p if p != "own" or own else "", "glass": {True: "clear", "clear": "clear", "frost": "frost"}.get(v.get("glass"), ""), "own": own, "x": v.get("x", 50), "y": v.get("y", 50), "lock": v.get("lock") is True, "sky": v.get("sky") is not False}


def save_look(a):
    new = {}
    if "paper" in a:
        if a["paper"] not in ("live", "aurora", "dusk", "moon", "own"):
            raise No("Unknown wallpaper")
        new["paper"] = a["paper"]
    if "lock" in a:
        new["lock"] = a["lock"] is True
    if "sky" in a:
        new["sky"] = a["sky"] is True
    if "glass" in a:
        new["glass"] = a["glass"] if a["glass"] in ("clear", "frost") else ""
    for k in ("x", "y"):
        if k in a:
            if type(a[k]) is not int or not 0 <= a[k] <= 100:
                raise No("That did not look right")
            new[k] = a[k]
    change_config(lambda c: c.setdefault("look", {}).update(new))


def save_wall(body):
    """Your own picture. The browser has made it the right size already, and nothing but the picture itself is in it."""
    if not body.startswith(b"\xff\xd8\xff") or not body.endswith(b"\xff\xd9"):
        raise No("That is not a picture MorphyOS can use")
    tmp = at("wallpaper.new")
    with open(tmp, "wb") as fh:
        fh.write(body)
    os.replace(tmp, at("wallpaper.jpg"))
    save_look({"paper": "own", "x": 50, "y": 50})


def drop_wall():
    with contextlib.suppress(FileNotFoundError):
        os.unlink(at("wallpaper.jpg"))
    change_config(lambda c: c.setdefault("look", {}).update(paper="live", lock=False))


BAR = ("proxmox", "power", "backup", "pihole", "plex", "storage", "weather")


def bar(cfg):
    """What you have chosen to see in the bar at the top."""
    b = cfg.get("bar")
    return [k for k in BAR if k in b] if isinstance(b, list) else ["power"]


def save_bar(k, on):
    if k not in BAR:
        raise No("Unknown item")
    change_config(lambda c: c.update(bar=[x for x in BAR if (on if x == k else x in bar(c))]))


def save_hidden(a):
    """An icon or a box that you don't want on the desktop. MorphyOS still keeps an eye on it."""
    k = str(a.get("key") or "")
    if not re.fullmatch(r"(machine:\d{1,9}|nas:[^\x00-\x1f]{1,60}|box:(proxmox|power|backup|pihole|plex|storage))", k):
        raise No("Unknown icon")
    def go(c):
        if k == "box:pihole":                # this one is only there when you ask for it
            c["pihole_box"] = a.get("hide") is not True
            return
        lst = [x for x in c.get("hidden") or [] if x != k] + ([k] if a.get("hide") is True else [])
        c["hidden"] = lst[-400:]
    change_config(go)


def save_machine(a):
    gid = str(a.get("id") or "")
    if not re.fullmatch(r"\d{1,9}", gid):
        raise No("Unknown machine")
    own = {"name": clean_name(a.get("name")), "g": a.get("g") if a.get("g") in GLYPHS else "", "color": a.get("color") if a.get("color") in COLOURS else "", "url": url_ok(a.get("url"), True), "logo": logo_choice(a)}
    own = {k: x for k, x in own.items() if x}
    if a.get("watch") is False:
        own["watch"] = False
    def go(c):
        m = c.setdefault("machines", {})
        m.pop(gid, None)
        if own:
            m[gid] = own
    change_config(go)


def two_view(c):
    t = c.get("totp")
    return {"since": t["since"], "left": len(t.get("codes") or [])} if t else None


def set_password(pw):
    if not isinstance(pw, str) or not 10 <= len(pw) <= 200:
        raise No("The password must be at least 10 characters")
    def go(c):
        c.update(password_hash=hash_password(pw))
        if c.get("totp"):
            c["totp"].pop("gone", None)
            c["totp"]["dev"] = secrets.token_hex(32)     # and devices that skipped the code must type it again
    change_config(go)
    write_json("sessions.json", {})          # everyone must log in again


def my_line(script, key, towards):
    """The line to paste on another machine. It must know which address MorphyOS comes from."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:      # sends nothing: only asks which way it would go
            sock.connect((towards, 22))
            me = sock.getsockname()[0]
    except OSError:
        raise No(f"{towards} was not found") from None
    return f'bash -c "$(curl -fsSL https://raw.githubusercontent.com/MorphyDK/morphyos/main/machines/{script})" _ {me} \'{key}\''


def shell_change(what, a, sid):
    cfg = config()
    try:
        if what == "ticket":
            g = next((g for g in R["guests"] if str(g["id"]) == str(a.get("id"))), None)
            if not g:
                raise No("Unknown machine")
            ip = (R["ips"].get(str(g["id"])) or [None])[0] or (UP.ready().get(str(g["id"])) or {}).get("ip")
            user = str(a.get("user") or "root")
            if g["status"] != "running":
                raise No("It is not running")
            if not ip:
                raise No("Proxmox does not know its address. For a VM: install the QEMU guest agent")
            if not shell.USER.fullmatch(user):
                raise No("That user name does not look right")
            return {"ticket": shell.ticket(sid, {"id": g["id"], "name": face(cfg, g)["name"], "ip": ip, "user": user}), "ip": ip, "key": bool(shell.public(STATE))}
        if what == "key":
            shell.make_key(STATE, a.get("words"))
        elif what == "drop":
            shell.drop_key(STATE)
            old = read_json(backup.UNDO, {})     # it must not live on in what "Undo the last restore" remembers
            if any(k in (old.get("files") or {}) for k in ("shell_key", "shell_key.pub")):
                old["files"] = {k: v for k, v in old["files"].items() if not k.startswith("shell_key")}
                write_json(backup.UNDO, old)
        elif what == "forget" and re.fullmatch(r"\d{1,9}", str(a.get("id"))):      # a machine that was made again has a new fingerprint
            f = os.path.join(STATE, "machines", f"{a['id']}.shell")
            if os.path.exists(f):
                os.unlink(f)
        if what in ("key", "line"):
            pub = shell.public(STATE)
            near = next((ip[0] for ip in R["ips"].values() if ip), None) or address(cfg.get("pve_url") or "192.168.0.1", 8006)[0]
            return {"line": my_line("shell.sh", pub, near) if pub else ""}
    except ValueError as exc:
        raise No(str(exc)) from None
    return {}


_tested = {"t": 0}


def phone_change(what, a):
    """Messages on your phone. The topic is only shown after your password: with it, anyone can read the messages."""
    if what == "view":
        return TEL.view()
    p = phone.settings(config())
    save = lambda **v: change_config(lambda c: c.update(phone={**p, **v}))
    if what == "on":
        save(on=True, topic=p["topic"] or phone.new_topic(), tz=str(a.get("tz") or "")[:60])
    elif what == "topic":
        if a.get("new") is True:
            save(topic=phone.new_topic())
    elif what == "save":
        new = {k: a[k] for k in ("on", "kinds", "mute", "quiet", "from", "to", "tz") if k in a}
        if "server" in a:
            new["server"] = phone.server_ok(a["server"])
            if not new["server"]:
                raise No("Write the address like https://ntfy.sh")
        save(**new)
    elif what == "pause":
        n = a.get("minutes")
        if type(n) is not int or not 0 <= n <= 2880:
            raise No("Choose how long")
        save(pause=now_() + n * 60 if n else 0)
    elif what == "test":
        if time.time() - _tested["t"] < 5:
            raise No("Wait a few seconds")
        if not p["on"]:
            raise No("Turn it on first")
        _tested["t"] = time.time()
        try:
            TEL.test()
        except OSError as exc:
            raise No(str(exc)) from None
    else:
        raise No("Unknown")
    return {**TEL.view(), **({"topic": phone.settings(config())["topic"]} if what in ("on", "topic") else {})}


def updates_change(what, a):
    cfg, names = config(), {}
    for g in R["guests"]:
        names[str(g["id"])] = (g, face(cfg, g)["name"])
    if what == "line":
        with open(UP.key() + ".pub", encoding="utf-8") as fh:
            pub = fh.read().strip()
        near = next((ip[0] for ip in R["ips"].values() if ip), None) or address(cfg.get("pve_url") or "192.168.0.1", 8006)[0]
        line, key = my_line("update.sh", pub, near), shell.public(STATE)
        return {"line": line + " && " + my_line("shell.sh", key, near) if key else line, "both": bool(key)}
    if what == "find":
        new = UP.find([(g["id"], (R["ips"].get(i) or [None])[0]) for i, (g, _) in names.items() if g["status"] == "running" and R["ips"].get(i)])
        build(config())
        return {"new": [names[str(i)][1] for i in new]}
    if what == "scripts":
        r = UP.scripts(running_ids())
        build(config())
        return {"done": r["done"], "failed": [names[i][1] for i in r["failed"] if i in names]}
    if what in ("run", "all"):
        ids = [str(i) for i in a.get("ids") or []] if what == "run" else [i for i in names if (UP.view(i).get("ups") or 0) > 0]
        ids = [i for i in dict.fromkeys(ids) if i in names and i in UP.ready()][:200]
        if not ids:
            raise No("Everything is up to date" if what == "all" else "This machine is not set up for updates yet")
        me = set(my_names()[0])              # MorphyOS' own machine is taken last
        ids.sort(key=lambda i: bool(me & set(R["ips"].get(i) or [])))
        UP.start([(int(i), names[i][1], "" if names[i][0]["status"] == "running" else "It is not running") for i in ids])
    elif what == "stop":
        UP.stop()
    elif what == "check":
        if UP.job["running"] or UP.busy.locked():
            raise No("It is already looking")
        kick("do_host")
        threading.Thread(target=UP.check, kwargs={"on": running_ids()}, daemon=True).start()
    elif what in ("add", "forget", "clean", "reboot", "tidy"):
        i = str(a.get("id") or "")
        if i not in names and not (what == "forget" and i in UP.ready()):
            raise No("Unknown machine")
        if what == "forget":
            UP.forget(i)
        elif what == "tidy":
            UP.tidy(i, names[i][1], a.get("seen") if isinstance(a.get("seen"), list) else [])
        elif what == "clean":
            UP.clean(i, names[i][1], a.get("all") is True)
        elif what == "reboot":
            UP.reboot(i, names[i][1])
        else:
            why = UP.greet(i, address(a.get("address"), 22)[0])
            if why:
                raise No(why + ". Paste the line on the machine first")
            threading.Thread(target=UP.check, kwargs={"only": {i}}, daemon=True).start()
    else:
        raise No("Not found")
    build(config())
    return None


def ask_update():
    """Only leaves a note. The update itself is done by a separate part of the system, always from the same place on GitHub."""
    if not os.path.exists("/etc/systemd/system/morphyos-update.path"):
        raise No("Type morphyos in the container once and choose 1. After that you can update from here")
    write_json("update-request", {})


# ---------------------------------------------------------------- used by setup.sh (answers come in on stdin, never on the command line)

def ask_lines(n):
    return [sys.stdin.readline().strip() for _ in range(n)]


def cli_connect(what, *names):
    print(CONNECT[what](dict(zip(names, ask_lines(len(names))))))


def cli_password():
    set_password(sys.stdin.readline().rstrip("\n"))
    print("Password saved")


def cli_two_off():
    """The way back in when the phone and the backup codes are gone. Only from the container itself."""
    if not config().get("totp"):
        return print("Two-factor login is not on")
    change_config(lambda c: c.pop("totp", None))
    write_json("sessions.json", {})
    print("Two-factor login is off. Log in with your password")


def cli_name():
    name = clean_name(ask_lines(1)[0])
    if name:
        change_config(lambda c: c.update(name=name))


def cli_show():
    """What is set up. Never prints a password or a secret."""
    c = config()
    yes, no = "\033[1;32m✓\033[0m", "\033[2m-\033[0m"
    line = lambda ok, a, b: print(f"   {yes if ok else no} {a:<15}{b}")
    line(c.get("password_hash"), "Password", "saved" if c.get("password_hash") else "not set")
    line(c.get("totp"), "Two-factor", "on" if c.get("totp") else "off (turn it on under Name and password)")
    line(pve_ready(c), "Proxmox", f"{c['pve_url']}  ({c['pve_token_id']})" if pve_ready(c) else "not connected")
    line(c.get("pbs"), "Backup server", f"{c['pbs']['host']}:{c['pbs']['port']}" if c.get("pbs") else "not connected (optional)")
    line(c.get("ups"), "UPS", c["ups"]["host"] if c.get("ups") else "not connected (optional)")
    line(c.get("pihole"), "Pi-hole", c["pihole"]["host"] if c.get("pihole") else "not connected (optional)")
    line(c.get("plex"), "Plex", c.get("plex") or "not connected (optional)")
    for b in c.get("nas") or []:
        line(True, "NAS", f"{b['name']}  {b['host']}{'' if b.get('always') else '  (may be switched off)'}")
    if not c.get("nas"):
        line(False, "NAS", "not connected (optional)")


def main():
    ap = argparse.ArgumentParser(description="MorphyOS")
    for name in ("password", "name", "pve", "pbs", "ups", "nas", "plex", "plex_key", "show", "two_off"):
        ap.add_argument("--" + name.replace("_", "-"), action="store_true")
    ap.add_argument("--remove", metavar="NAME")
    ap.add_argument("--ports", nargs=2, type=int, metavar=("HTTP", "HTTPS"))
    ap.add_argument("--bind", default="0.0.0.0")
    a = ap.parse_args()
    os.umask(0o077)
    if a.remove:
        return disconnect(a.remove)
    if a.ports:
        return change_config(lambda c: c.update(http_port=a.ports[0], https_port=a.ports[1]))
    try:
        for name, args in {"pve": ("address", "token", "secret"), "pbs": ("address", "token", "secret"), "ups": ("address", "community"),
                           "nas": ("address", "name", "community", "always", "web"), "plex": ("address",)}.items():
            if getattr(a, name):
                return cli_connect(name, *args)
        for name in ("password", "name", "show", "two_off"):
            if getattr(a, name):
                return globals()["cli_" + name]()
        if a.plex_key:
            return print(plex_key())
    except No as exc:
        sys.exit(str(exc))
    c = config()
    serve(a.bind, c.get("http_port", 80), c.get("https_port") or 443)


if __name__ == "__main__":
    main()
