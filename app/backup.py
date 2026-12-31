"""MorphyOS - a backup of MorphyOS itself, in one locked file.

Everything that makes this desktop yours: connections, icons, looks, history, your own picture, the keys for your
machines and the certificate your devices trust. So the file is always locked with a password you choose:
scrypt makes the keys, AES-256 (the program openssl) locks it, and an HMAC over the whole file means that a wrong
password or one changed byte is noticed before anything is read.

  * Only the names below are ever written, whatever a file claims to hold.
  * Everything is checked first. What was there before is kept, so a restore can be undone.
  * Not in it: the program (it comes from GitHub), the password to MorphyOS, and which ports it uses.

The method comes from MorphyDK's Homelab Dashboard.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import tempfile
import time
import zlib

MAGIC = b"MORPHYOS-BACKUP-1\n"
FILES = ("config.json", "history.json", "power.json", "wallpaper.jpg", "update_key", "update_key.pub", "plex_key", "plex_key.pub", "plex_known",
         "shell_key", "shell_key.pub", "tls/ca.crt", "tls/ca.key")
MACHINE = re.compile(r"machines/\d{1,9}(\.shell)?")
UNDO = "before-restore.json"
MOST = 16 * 1024 * 1024                      # the locked file
KEEP = ("password_hash", "totp", "http_port", "https_port")       # belongs to this MorphyOS, not to the file


def names(folder):
    try:
        more = [f"machines/{f}" for f in sorted(os.listdir(os.path.join(folder, "machines")))]
    except OSError:
        more = []
    return [*FILES, *(m for m in more if MACHINE.fullmatch(m))]


def collect(folder, version, ips):
    files = {}
    for n in names(folder):
        try:
            with open(os.path.join(folder, n), "rb") as fh:
                files[n] = base64.b64encode(fh.read()).decode()
        except OSError:
            pass
    cfg = json.loads(base64.b64decode(files["config.json"])) if "config.json" in files else {}
    for k in KEEP:
        cfg.pop(k, None)                     # not even the scrambled form of your password is in the file
    files["config.json"] = base64.b64encode(json.dumps(cfg, ensure_ascii=False).encode()).decode()
    return {"made": int(time.time()), "version": version, "ips": ips, "files": files}


def _openssl(data, key, unlock=False):
    r = subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "10000", "-md", "sha256", "-pass", "env:MOS_KEY", "-d" if unlock else "-salt"],
                       input=data, capture_output=True, timeout=60, env={"PATH": "/usr/bin:/bin", "MOS_KEY": key.hex()})
    if r.returncode:
        raise ValueError("The backup could not be " + ("opened" if unlock else "locked"))
    return r.stdout


def _keys(pw, salt):
    k = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=64)
    return k[:32], k[32:]


def lock(data, pw):
    if not isinstance(pw, str) or not 10 <= len(pw) <= 200:
        raise ValueError("The password for the backup must be at least 10 characters")
    salt = secrets.token_bytes(16)
    a, b = _keys(pw, salt)
    body = MAGIC + salt + _openssl(zlib.compress(json.dumps(data).encode(), 6), a)
    return body + hmac.new(b, body, "sha256").digest()


def unlock(blob, pw):
    if blob.startswith(b"HOMELAB-DASHBOARD-BACKUP"):
        raise ValueError("That file is from the Homelab Dashboard. It can't be used in MorphyOS")
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 80:
        raise ValueError("That is not a backup from MorphyOS")
    body, tag = blob[:-32], blob[-32:]
    salt = body[len(MAGIC):len(MAGIC) + 16]
    a, b = _keys(str(pw or "")[:200], salt)
    if not hmac.compare_digest(hmac.new(b, body, "sha256").digest(), tag):
        raise ValueError("Wrong password for the backup, or the file is damaged")
    d = zlib.decompressobj()
    raw = d.decompress(_openssl(body[len(MAGIC) + 16:], a, True), 4 * MOST)
    if d.unconsumed_tail:
        raise ValueError("The backup is too big")
    return json.loads(raw)


def _v(v):
    return [int(x) for x in str(v).split(".")] if re.fullmatch(r"\d+\.\d+\.\d+", str(v)) else [0]


def check(p, version):
    """Looks through every part without changing anything. Returns {name: bytes} and the settings."""
    bad = ValueError("The backup is not complete")
    if not isinstance(p, dict) or not isinstance(p.get("files"), dict):
        raise bad
    if _v(p.get("version")) > _v(version):
        raise ValueError(f"The backup is from a newer MorphyOS ({p.get('version')}). Update this one first")
    try:
        files = {n: base64.b64decode(v, validate=True) for n, v in p["files"].items() if n in FILES or MACHINE.fullmatch(n)}
        cfg = json.loads(files["config.json"])
        for n, kind in (("history.json", list), ("power.json", (list, dict))):
            if n in files and not isinstance(json.loads(files[n]), kind):
                del files[n]
    except (KeyError, ValueError, TypeError):
        raise bad from None
    if not isinstance(cfg, dict) or any(not isinstance(cfg.get(k) or {}, dict) for k in ("updates", "machines", "look", "ups", "pbs", "pihole", "screen", "phone", "kwh")) or \
            any(not isinstance(cfg.get(k) or [], list) for k in ("nas", "services", "hidden")):
        raise bad
    ip = r"\d{1,3}(\.\d{1,3}){3}"
    if any(not re.fullmatch(r"\d{1,9}", k) or not isinstance(e, dict) or not re.fullmatch(ip, str(e.get("ip"))) for k, e in (cfg.get("updates") or {}).items()) or \
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", str(cfg.get("plex") or "x")):
        raise bad
    if any(not isinstance(s, dict) or not re.match(r"https?://", str(s.get("url"))) for s in cfg.get("services") or []) or \
            any(not isinstance(m, dict) or not re.match(r"https?://", str(m.get("url") or "http://")) for m in (cfg.get("machines") or {}).values()):
        raise bad
    for k in ("update_key", "plex_key", "shell_key"):
        if (k in files) != (k + ".pub" in files) or k in files and not files[k].startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----"):
            raise ValueError("One of the keys in the backup is damaged")
    if ("tls/ca.crt" in files) != ("tls/ca.key" in files):
        raise bad
    if "wallpaper.jpg" in files and not files["wallpaper.jpg"].startswith(b"\xff\xd8\xff"):
        del files["wallpaper.jpg"]
    return files, cfg


def info(p, version, ips, folder):
    files, c = check(p, version)
    try:
        with open(os.path.join(folder, "tls/ca.crt"), "rb") as fh:
            cert = fh.read()
    except OSError:
        cert = b""
    return {"made": p.get("made"), "version": p.get("version"), "ip": (p.get("ips") or [""])[0],
            "moved": bool(p.get("ips") and ips and not set(p["ips"]) & set(ips) and (c.get("updates") or c.get("plex") or "shell_key" in files)),
            "cert": files.get("tls/ca.crt", cert) != cert, "machines": len(c.get("updates") or {}), "services": len(c.get("services") or []),
            "has": [n for n, on in (("Proxmox", c.get("pve_url")), ("Backup server", c.get("pbs")), ("Pi-hole", c.get("pihole")), ("UPS", c.get("ups")),
                                    ("NAS", c.get("nas")), ("Plex", c.get("plex")), ("your picture", "wallpaper.jpg" in files), ("terminal key", "shell_key" in files)) if on]}


def _write(folder, name, data):
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        os.path.exists(tmp) and os.unlink(tmp)
        raise


def restore(p, folder, version, ips, line, undo=True):
    """line: what to write in the history. Nothing is changed when something is wrong with the file."""
    files, cfg = check(p, version)
    before = collect(folder, version, ips)
    with open(os.path.join(folder, "config.json"), encoding="utf-8") as fh:
        now = json.load(fh)
    for k in KEEP:
        cfg.pop(k, None)
        if k in now:
            cfg[k] = now[k]
    files["config.json"] = json.dumps(cfg, ensure_ascii=False, indent=1).encode()
    both = {}                                # nothing that happened is lost: both histories, and a line about this
    for h in (files.get("history.json"), base64.b64decode(before["files"].get("history.json", ""))):
        for e in json.loads(h) if h else []:
            if isinstance(e, dict) and isinstance(e.get("t"), int):
                both[(e["t"], str(e.get("x")))] = e
    old = time.time() - 30 * 86400
    files["history.json"] = json.dumps(sorted((e for e in [*both.values(), {"t": int(time.time()), "k": "up", "c": "", "x": line, "n": ""}] if e["t"] > old),
                                              key=lambda e: e["t"])[-1000:], ensure_ascii=False).encode()
    if undo:
        _write(folder, UNDO, json.dumps(before).encode())
    done = []

    def back():
        for n in done:
            if n in before["files"]:
                _write(folder, n, base64.b64decode(before["files"][n]) if n != "config.json" else json.dumps(now, ensure_ascii=False, indent=1).encode())
    try:
        for n, data in files.items():
            done.append(n)
            _write(folder, n, data)
        for n in before["files"]:            # e.g. a picture that was not there when the backup was made
            if n not in files and not n.startswith("tls/"):
                done.append(n)
                os.unlink(os.path.join(folder, n))
    except OSError as exc:
        back()
        raise ValueError(f"The files could not be written ({exc.strerror or exc}). Nothing was changed") from None
    if "tls/ca.crt" in files and files["tls/ca.crt"] != base64.b64decode(before["files"].get("tls/ca.crt", "")):
        for n in ("server.crt", "server.key", "server.json"):            # made again from the other certificate when MorphyOS starts
            f = os.path.join(folder, "tls", n)
            os.path.exists(f) and os.unlink(f)
