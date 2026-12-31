"""MorphyOS - where the numbers come from.

Everything in this file only READS: GET against Proxmox and Proxmox Backup Server, and SNMP GET against a UPS
and a NAS, and one question to Plex: what is playing. There is no code here that can start, stop, change or delete anything.

Most of it comes from MorphyDK's Homelab Dashboard. Python standard library only.
"""
import calendar
import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import subprocess
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

TIMEOUT = 8


def ip_of(host):
    try:
        return socket.gethostbyname(host)
    except OSError:
        return None


# ---------------------------------------------------------------- SNMP: a tiny reader (GET and GETNEXT only)

def _ber_len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b

def _tlv(tag, body):
    return bytes([tag]) + _ber_len(len(body)) + body

def _ber_int(v):
    return _tlv(0x02, v.to_bytes(max(1, (v.bit_length() + 8) // 8), "big", signed=True))

def _ber_oid(oid):
    parts = [int(x) for x in oid.split(".")]
    out = bytearray([parts[0] * 40 + parts[1]])
    for p in parts[2:]:
        chunk = [p & 0x7F]
        p >>= 7
        while p:
            chunk.append(0x80 | (p & 0x7F))
            p >>= 7
        out += bytes(reversed(chunk))
    return _tlv(0x06, bytes(out))

def _ber_read(buf, i):
    tag = buf[i]
    n = buf[i + 1]
    i += 2
    if n & 0x80:
        k = n & 0x7F
        n = int.from_bytes(buf[i:i + k], "big")
        i += k
    return tag, buf[i:i + n], i + n

def _oid_str(b):
    parts = [b[0] // 40, b[0] % 40]
    v = 0
    for x in b[1:]:
        v = (v << 7) | (x & 0x7F)
        if not x & 0x80:
            parts.append(v)
            v = 0
    return ".".join(map(str, parts))

def snmp_get(host, port, community, version, oids, timeout=2.0, retries=1, _pdu=0xA0, _list=False):
    """Returns {oid: value}. Values: int, str, or None (missing). Raises OSError on no answer.
    Only GET and GETNEXT (reading) are ever sent - there is no SET in this code."""
    ver = 0 if version == "1" else 1
    reqid = int.from_bytes(os.urandom(3), "big")
    binds = b"".join(_tlv(0x30, _ber_oid(o) + b"\x05\x00") for o in oids)
    pdu = _tlv(_pdu, _ber_int(reqid) + _ber_int(0) + _ber_int(0) + _tlv(0x30, binds))
    msg = _tlv(0x30, _ber_int(ver) + _tlv(0x04, community.encode()) + pdu)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.connect((host, port))
        for _ in range(retries + 1):
            sock.send(msg)
            try:
                while True:
                    data = sock.recv(65535)
                    _, body, _ = _ber_read(data, 0)
                    _, _, i = _ber_read(body, 0)           # version
                    _, _, i = _ber_read(body, i)           # community
                    tag, pdu_b, _ = _ber_read(body, i)
                    _, rid, j = _ber_read(pdu_b, 0)
                    if int.from_bytes(rid, "big", signed=True) != reqid:
                        continue                           # an old answer: wait for ours
                    _, est, j = _ber_read(pdu_b, j)
                    _, _, j = _ber_read(pdu_b, j)          # error index
                    err = int.from_bytes(est, "big")
                    if err:
                        raise LookupError(err)
                    _, vbl, _ = _ber_read(pdu_b, j)
                    out, k = [], 0
                    while k < len(vbl):
                        _, vb, k = _ber_read(vbl, k)
                        _, ob, m = _ber_read(vb, 0)
                        vt, vv, _ = _ber_read(vb, m)
                        if vt == 0x02:
                            val = int.from_bytes(vv, "big", signed=True) if vv else 0
                        elif vt in (0x41, 0x42, 0x43, 0x46):
                            val = int.from_bytes(vv, "big") if vv else 0
                        elif vt == 0x04:
                            val = vv.decode("utf-8", "replace").strip("\x00 ").strip()
                        else:
                            val = None                     # NULL / noSuchObject / noSuchInstance / endOfMibView
                        out.append((_oid_str(ob), val, vt))
                    return out if _list else {o: v for o, v, _ in out}
            except socket.timeout:
                continue
    raise OSError("no answer (check IP, community and that SNMP is on)")

def snmp_walk(host, port, community, version, base, limit=400):
    """Reads a whole SNMP table with GETNEXT. Returns [(oid, value)] under `base`."""
    out, oid = [], base
    while len(out) < limit:
        try:
            got = snmp_get(host, port, community, version, [oid], _pdu=0xA1, _list=True)
        except LookupError:                                # v1: noSuchName = end of the MIB
            break
        if not got:
            break
        nxt, val, vt = got[0]
        if vt == 0x82 or not nxt.startswith(base + "."):
            break
        out.append((nxt, val))
        oid = nxt
    return out


# ---------------------------------------------------------------- UPS (standard UPS-MIB)

_UPS_BASE = "1.3.6.1.2.1.33.1."
UPS_OIDS = {
    "maker": _UPS_BASE + "1.1.0", "model": _UPS_BASE + "1.2.0",
    "batStatus": _UPS_BASE + "2.1.0", "secOnBat": _UPS_BASE + "2.2.0",
    "minutes": _UPS_BASE + "2.3.0", "charge": _UPS_BASE + "2.4.0", "temp": _UPS_BASE + "2.7.0",
    "inVolt": _UPS_BASE + "3.3.1.3.1", "source": _UPS_BASE + "4.1.0",
    "load": _UPS_BASE + "4.4.1.5.1", "watts": _UPS_BASE + "4.4.1.4.1", "alarms": _UPS_BASE + "6.1.0",
}


def ups_read(host, port, community, version):
    oids = list(UPS_OIDS.values())
    try:
        raw = snmp_get(host, port, community, version, oids)
    except LookupError:
        raw = {}                                           # SNMP v1: one missing OID fails all; ask one by one
        for o in oids:
            try:
                raw.update(snmp_get(host, port, community, version, [o], retries=0))
            except (LookupError, OSError):
                raw[o] = None
    v = {k: raw.get(o) for k, o in UPS_OIDS.items()}
    src = v["source"]
    on_bat = src == 5 or bool(v["secOnBat"])
    return {
        "ok": True, "maker": v["maker"] or "", "model": v["model"] or "",
        "charge": v["charge"], "minutes": v["minutes"], "load": v["load"], "watts": v["watts"],
        "inVolt": v["inVolt"], "temp": v["temp"], "alarms": v["alarms"] or 0,
        "battery": {1: "unknown", 2: "normal", 3: "low", 4: "depleted"}.get(v["batStatus"], "unknown"),
        "source": {3: "mains", 4: "bypass", 5: "battery", 6: "boost", 7: "buck"}.get(src, "mains" if not on_bat else "battery"),
        "onBattery": on_bat, "secOnBattery": v["secOnBat"] or 0,
    }


_XUPS = "1.3.6.1.4.1.534.1."                                 # Eaton's own part
MORE_OIDS = {"minVolt": _UPS_BASE + "2.5.0", "outVolt": _UPS_BASE + "4.4.1.2.1", "outAmp": _UPS_BASE + "4.4.1.3.1", "inHz": _UPS_BASE + "3.3.1.2.1",
             "va": _UPS_BASE + "9.5.0", "max": _UPS_BASE + "9.6.0", "test": _UPS_BASE + "7.3.0", "soft": _UPS_BASE + "1.3.0",
             "abm": _XUPS + "2.5.0", "replaced": _XUPS + "2.6.0", "failed": _XUPS + "2.7.0", "aged": _XUPS + "2.9.0", "room": _XUPS + "6.1.0", "etest": _XUPS + "8.2.0"}


def ups_more(host, port, community, version):
    """What only changes slowly: the battery, the power from the wall, and what the UPS can deliver. What it doesn't know is left out."""
    v = {}
    for part in (list(MORE_OIDS.items())[:8], list(MORE_OIDS.items())[8:]):
        try:
            raw = snmp_get(host, port, community, version, [o for _, o in part])
        except LookupError:                                 # SNMP v1 refuses them all when one is missing
            raw = {}
            for _, o in part:
                try:
                    raw.update(snmp_get(host, port, community, version, [o], retries=0))
                except (LookupError, OSError):
                    pass
        except OSError:
            continue
        v.update({k: raw.get(o) for k, o in part})
    num = lambda k, by=1, top=10 ** 6: round(v[k] / by, 1) if isinstance(v.get(k), int) and 0 < v[k] < top else None
    test = {1: "passed", 2: "warning", 3: "failed"}.get(v.get("test")) or {2: "passed", 3: "failed"}.get(v.get("etest"))
    out = {"batVolt": num("minVolt", 10), "outVolt": num("outVolt"), "outAmp": num("outAmp", 10), "hz": num("inHz", 10), "va": num("va"), "max": num("max"),
           "test": test, "soft": str(v.get("soft") or "").strip()[:40], "replaced": str(v.get("replaced") or "").strip()[:20], "room": num("room", 1, 90),
           "state": {1: "Charging", 2: "In use", 3: "Fully charged", 4: "Resting", 7: "Being tested", 8: "Needs a check"}.get(v.get("abm")),
           "worn": v.get("failed") == 1 or v.get("aged") == 1}
    return {k: x for k, x in out.items() if x not in (None, "", False)}


# ---------------------------------------------------------------- NAS (Synology in full, others the standard part)

_SYN = "1.3.6.1.4.1.6574."
SYN_OIDS = {"status": _SYN + "1.1.0", "temp": _SYN + "1.2.0", "power": _SYN + "1.3.0",
            "fan": _SYN + "1.4.1.0", "cpuFan": _SYN + "1.4.2.0", "model": _SYN + "1.5.1.0",
            "dsm": _SYN + "1.5.3.0", "upgrade": _SYN + "1.5.4.0"}
DISK_STATUS = {1: "normal", 2: "initialized", 3: "not initialized", 4: "system partition failed", 5: "crashed"}
RAID_STATUS = {1: "normal", 2: "repairing", 3: "migrating", 4: "expanding", 5: "deleting", 6: "creating",
               7: "raid syncing", 8: "raid parity checking", 9: "raid assembling", 10: "canceling",
               11: "degraded", 12: "crashed", 13: "data scrubbing", 14: "raid deploying", 15: "raid undeploying",
               16: "raid mount cache", 17: "raid unmount cache", 18: "raid expanding unfinished SHR",
               19: "raid convert SHR to pool", 20: "raid migrate SHR1 to SHR2", 21: "raid unknown status"}
_HR = "1.3.6.1.2.1.25.2.3.1"
SKIP_MOUNTS = ("/boot", "/dev", "/proc", "/sys", "/run", "/tmp", "/var", "/etc", "/usr", "/snap", "/mnt/.ix", "/.")


def _table(rows, base):
    """[(oid, val)] -> {index: {column: val}}"""
    t = {}
    for oid, val in rows:
        rest = oid[len(base) + 1:].split(".")
        if len(rest) >= 2:
            t.setdefault(rest[1], {})[int(rest[0])] = val
    return t



def disk_key(name):
    """'Disk 3', 'sata3' and 'sdc' are the same disk. So are 'Cache device 1' and 'nvme0n1'."""
    n = name.lower()
    m = re.fullmatch(r"nvme(\d+)n1", n)
    if m:
        return "m", int(m[1]) + 1
    m = re.fullmatch(r"sd([a-z])", n)
    if m:
        return "d", ord(m[1]) - 96
    m = re.search(r"(\d+)$", n)
    return ("m" if re.search(r"cache|m\.2|nvme", n) else "d", int(m[1])) if m else None


def disk_load(host, port, community, version):
    """How busy each disk was in the last minute, in percent (SYNOLOGY-STORAGEIO-MIB)."""
    base = _SYN + "101.1.1"
    names = {o.rsplit(".", 1)[1]: v for o, v in snmp_walk(host, port, community, version, base + ".2", limit=40)}
    load = {o.rsplit(".", 1)[1]: v for o, v in snmp_walk(host, port, community, version, base + ".9", limit=40)} if names else {}
    return {disk_key(str(names[i])): v for i, v in load.items() if i in names and isinstance(v, int) and 0 <= v <= 100}


def syno_read(host, port, community, version):
    raw = {}
    try:
        raw = snmp_get(host, port, community, version, list(SYN_OIDS.values()))
    except LookupError:                                     # v1: one missing OID fails all; ask one by one
        for o in SYN_OIDS.values():
            try:
                raw.update(snmp_get(host, port, community, version, [o], retries=0))
            except (LookupError, OSError):
                raw[o] = None
    v = {k: raw.get(o) for k, o in SYN_OIDS.items()}
    if v["status"] is None and v["model"] is None:
        raise OSError("this does not look like a Synology (no Synology SNMP data)")
    dbase, rbase = _SYN + "2.1.1", _SYN + "3.1.1"
    disks = _table(snmp_walk(host, port, community, version, dbase), dbase)
    raids = _table(snmp_walk(host, port, community, version, rbase), rbase)
    busy = {}
    try:
        busy = disk_load(host, port, community, version)
    except (OSError, LookupError, ValueError):              # only for show: never a reason to lose the rest
        pass
    return {
        "ok": True, "vendor": "Synology", "model": v["model"] or "Synology", "dsm": v["dsm"] or "", "temp": v["temp"],
        "status": "normal" if v["status"] == 1 else "failed" if v["status"] == 2 else "unknown",
        "power": "normal" if v["power"] in (1, None) else "failed",
        "fans": "normal" if all(x in (1, None) for x in (v["fan"], v["cpuFan"])) else "failed",
        "upgrade": v["upgrade"] == 1,
        "disks": [{"name": str(c.get(2) or f"Disk {i}"), "model": str(c.get(3) or "").strip(),
                   "status": DISK_STATUS.get(c.get(5), "unknown"), "temp": c.get(6),
                   "busy": busy.get(disk_key(str(c.get(2) or f"Disk {i}")))}
                  for i, c in sorted(disks.items(), key=lambda x: int(x[0]))][:24],
        "pools": [{"name": str(c.get(2) or f"Pool {i}"), "status": RAID_STATUS.get(c.get(3), "unknown"),
                   "free": c.get(4), "total": c.get(5)}
                  for i, c in sorted(raids.items(), key=lambda x: int(x[0]))][:12],
    }

def nas_vendor(descr):
    d = (descr or "").lower()
    for key, name in (("synology", "Synology"), ("qnap", "QNAP"), ("truenas", "TrueNAS"), ("freenas", "TrueNAS"),
                      ("unraid", "Unraid"), ("asustor", "ASUSTOR"), ("openmediavault", "OpenMediaVault"),
                      ("terramaster", "TerraMaster"), ("ugreen", "UGREEN"), ("freebsd", "FreeBSD"), ("linux", "Linux")):
        if key in d:
            return name
    return "NAS"

def generic_nas_read(host, port, community, version):
    sysv = snmp_get(host, port, community, version, ["1.3.6.1.2.1.1.1.0", "1.3.6.1.2.1.1.3.0", "1.3.6.1.2.1.1.5.0"])
    descr, ticks, sname = sysv.get("1.3.6.1.2.1.1.1.0"), sysv.get("1.3.6.1.2.1.1.3.0"), sysv.get("1.3.6.1.2.1.1.5.0")
    if descr is None and ticks is None:
        raise OSError("no standard SNMP data from this machine")
    cols = {}
    for c in (3, 4, 5, 6):                                  # descr, allocation units, size, used
        for oid, val in snmp_walk(host, port, community, version, f"{_HR}.{c}", limit=300):
            cols.setdefault(oid.rsplit(".", 1)[-1], {})[c] = val
    vols = []
    for row in cols.values():
        name, unit, size, used = row.get(3), row.get(4), row.get(5), row.get(6)
        if not isinstance(name, str) or not name.startswith("/") or not all(isinstance(x, int) for x in (unit, size, used)):
            continue
        if name == "/" or name.startswith(SKIP_MOUNTS):
            continue
        total, usedb = size * unit, used * unit
        if total < 20 * 1024 ** 3:                         # skip small system partitions
            continue
        vols.append({"name": name, "total": total, "free": max(0, total - usedb)})
    vols.sort(key=lambda v: v["name"])
    top = [v for v in vols if not any(v["name"].startswith(o["name"].rstrip("/") + "/") for o in vols if o is not v)]
    top.sort(key=lambda v: -v["total"])
    os_txt = re.sub(r"\s+", " ", str(descr or "")).strip()
    return {"ok": True, "generic": True, "vendor": nas_vendor(os_txt), "model": str(sname or "")[:60] or nas_vendor(os_txt),
            "os": os_txt[:120], "uptime": int(ticks // 100) if isinstance(ticks, int) else None,
            "status": "unknown", "power": "unknown", "fans": "unknown", "temp": None, "upgrade": False,
            "disks": [], "pools": [], "volumes": top[:6]}

def nas_read(host, port, community, version):
    """A NAS card: the full Synology reading when it is a Synology, otherwise the standard reading."""
    try:
        return syno_read(host, port, community, version)
    except OSError as exc:
        if "does not look like a Synology" not in str(exc):
            raise
    return generic_nas_read(host, port, community, version)


# The web page of the NAS: which system it is, and where to log in. Only its own address is asked.

NAS_WEB = {                                                 # vendor: (what they call the system, ports with https, ports without, words on the page)
    "Synology": ("DSM", (5001,), (5000,), ("synology", "diskstation")),
    "QNAP": ("QTS", (443, 5001), (8080,), ("qnap", "quts", "/cgi-bin/qts")),
    "ASUSTOR": ("ADM", (8001,), (8000,), ("asustor",)),
    "UGREEN": ("UGOS", (9443,), (9999,), ("ugreen", "ugos")),
    "TerraMaster": ("TOS", (5443,), (8181,), ("terramaster",)),
    "TrueNAS": ("TrueNAS", (443,), (80,), ("truenas", "freenas")),
    "Unraid": ("Unraid", (443,), (80,), ("unraid",)),
    "OpenMediaVault": ("OpenMediaVault", (443,), (80,), ("openmediavault",)),
}


def web_words(host, port, tls, path="/"):
    """The first page a web server shows, in small letters. None when there is no web server."""
    try:
        for _ in range(3):
            c = http.client.HTTPSConnection(host, port, timeout=4, context=ssl._create_unverified_context()) if tls else http.client.HTTPConnection(host, port, timeout=4)
            try:
                c.request("GET", path, headers={"User-Agent": "MorphyOS"})
                r = c.getresponse()
                body, to = r.read(80_000), r.headers.get("Location") or ""
            finally:
                c.close()
            u = urllib.parse.urlsplit(to)
            if r.status in (301, 302, 303, 307, 308) and u.path and u.scheme in ("", "https" if tls else "http") and (not u.netloc or u.hostname == host and (u.port or (443 if tls else 80)) == port):
                path = urllib.parse.quote(u.path if u.path.startswith("/") else "/" + u.path, safe="/%:@-._~!$&'()*+,;=")
                continue
            break
        return " ".join((body.decode("utf-8", "replace"), str(r.headers.get("Server") or ""), to)).lower() if r.status < 500 else None
    except (OSError, http.client.HTTPException, ValueError):
        return None


def nas_says(host):
    """Ports of the login page, as the NAS tells its neighbours: [(port, secure)]. Many change the usual port, and this is
    how the programs from the brand find it too: first Bonjour (a Synology tells its port there), then UPnP."""
    out = []
    ask = b"\0\1\0\0\0\1\0\0\0\0\0\0" + b"".join(bytes([len(x)]) + x for x in (b"_http", b"_tcp", b"local")) + b"\0\0\x0c\0\1"
    find = f'M-SEARCH * HTTP/1.1\r\nHOST: {host}:1900\r\nMAN: "ssdp:discover"\r\nMX: 1\r\nST: upnp:rootdevice\r\n\r\n'.encode()
    for port, data in ((5353, ask), (1900, find)):
        got = b""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1.5)
            try:
                s.connect((host, port))                     # only answers from this address are heard
                s.send(data)
                for _ in range(4):
                    got += s.recv(9000) + b"\n"
            except OSError:
                pass
        if port == 5353:
            out += [(int(p), bool(sec)) for sec, p in re.findall(rb"(secure_)?admin_port=(\d{1,5})", got)]
        else:
            for tls, p, path in re.findall(rb"(?i)location:\s*http(s?)://" + re.escape(host.encode()) + rb":(\d{1,5})(/[\x21-\x7e]*)", got)[:2]:
                text = web_words(host, int(p), bool(tls), path.decode())
                out += [(int(x[1]), bool(x[0])) for x in re.findall(r"<presentationurl>\s*http(s?)://" + re.escape(host) + r":(\d{1,5})", text or "")]
    return sorted({(p, t) for p, t in out if 0 < p < 65536}, key=lambda x: not x[1])


def nas_web(host, vendor, own=0):
    """(address, vendor) of its login page. The secure one first. vendor is what SNMP said, and may be too vague."""
    def who(text):
        return next((v for v, w in NAS_WEB.items() if any(x in text for x in w[3])), "")
    known = vendor if vendor in NAS_WEB else ""
    if own:
        tries = [(own, True), (own, False)]
    elif known:
        tries = [(p, True) for p in NAS_WEB[known][1]] + [(p, False) for p in NAS_WEB[known][2]]
    else:                                                   # every brand has its own ports. The ordinary ones come last
        special = [(p, t) for w in NAS_WEB.values() for t, l in ((True, w[1]), (False, w[2])) for p in l if p not in (443, 80)]
        tries = sorted(set(special), key=lambda x: not x[1]) + [(443, True), (80, False)]
    said = [] if own else nas_says(host)
    for port, tls in dict.fromkeys(said + tries):
        text = web_words(host, port, tls)
        if text is None:
            continue
        found = known or who(text)
        if found or own or (port, tls) in said or port in (443, 80):
            return f"http{'s' if tls else ''}://{host}{'' if port == (443 if tls else 80) else f':{port}'}/", found or vendor
    return "", vendor


# ---------------------------------------------------------------- Proxmox


class PveError(Exception):
    pass

def fetch_fingerprint(url, timeout=6):
    u = urllib.parse.urlsplit(url)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((u.hostname, u.port or 8006), timeout=timeout) as raw:
        with ctx.wrap_socket(raw, server_hostname=u.hostname) as s:
            der = s.getpeercert(binary_form=True)
    return ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())

def pve_get(cfg, path, timeout=8):
    """GET against the Proxmox API. The certificate must match the stored fingerprint, otherwise the token is never sent."""
    u = urllib.parse.urlsplit(cfg["pve_url"])
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(u.hostname, u.port or 8006, context=ctx, timeout=timeout)
    try:
        conn.connect()
        der = conn.sock.getpeercert(binary_form=True)
        fp = ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())
        if fp != cfg.get("pve_fingerprint"):
            raise PveError("The Proxmox certificate has changed. If you replaced it yourself, connect the Proxmox Host again in Connections.")
        conn.request("GET", "/api2/json" + path,
                     headers={"Authorization": f"PVEAPIToken={cfg['pve_token_id']}={cfg['pve_token_secret']}"})
        r = conn.getresponse()
        body = r.read()
        if r.status == 401:
            raise PveError("Proxmox rejected the API token (wrong ID or secret)")
        if r.status == 403:
            raise PveError("The API token lacks permissions. Give it the PVEAuditor role on path /")
        if r.status >= 400:
            raise PveError(f"Proxmox answered with error {r.status}")
        return json.loads(body)["data"]
    except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
        raise PveError(f"Cannot reach Proxmox: {exc}") from None
    finally:
        conn.close()


KERNEL = re.compile(r"(?:proxmox|pve)-kernel-(\d+\.\d+\.\d+-\d+-pve)(?:-signed)?")


def pve_updates(cfg, node):
    """What waits for the Proxmox host itself. Only reads the list that Proxmox makes once a day: nothing is installed
    from here, ever. Older Proxmox does not show it to a token that can only read. Then it is left out."""
    names = sorted({str(r.get("Package") or "") for r in pve_get(cfg, f"/nodes/{node}/apt/update", timeout=20) or []} - {""})
    out = {"n": len(names), "names": names[:200], "kernel": any(re.match(r"(proxmox|pve)-kernel", x) for x in names), "again": False}
    try:                                     # a newer kernel installed than the one that runs? Then it waits for a restart
        st = pve_get(cfg, f"/nodes/{node}/status")
        run = str((st.get("current-kernel") or {}).get("release") or "")
        if not run and (m := re.search(r"\d+\.\d+\.\d+-\d+-pve", str(st.get("kversion", "")))):
            run = m[0]
        have = [m[1] for v in pve_get(cfg, f"/nodes/{node}/apt/versions", timeout=20) or []
                if v.get("CurrentState", "Installed") == "Installed" and (m := KERNEL.fullmatch(str(v.get("Package") or "")))]

        def key(k):
            return [int(x) for x in re.findall(r"\d+", k)]
        out["again"] = bool(run and have) and max(map(key, have)) > key(run)
    except PveError:
        pass
    return out


_conf_cache = {}  # (kind, id) -> (tid, conf)


def guest_conf(cfg, node, kind, vmid):
    hit = _conf_cache.get((kind, vmid))
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    try:
        conf = pve_get(cfg, f"/nodes/{node}/{kind}/{vmid}/config")
    except PveError:
        conf = hit[1] if hit else {}
    _conf_cache[(kind, vmid)] = (time.time(), conf)
    return conf

def agent_on(conf):
    a = str(conf.get("agent", ""))
    return a.startswith("1") or "enabled=1" in a


IPV4 = re.compile(r"^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$")
SKIP_IFACES = ("lo", "docker", "br-", "veth", "virbr", "tailscale", "wg")


def _guest_ips(cfg, node, g):
    key = str(g["id"])
    if g["status"] != "running":
        return key, []
    try:
        if g["type"] == "lxc":
            ifs = pve_get(cfg, f"/nodes/{node}/lxc/{g['id']}/interfaces", timeout=6)
            ips = [str(i.get("inet", "")).split("/")[0] for i in ifs if not str(i.get("name", "")).startswith(SKIP_IFACES)]
        elif g.get("agent"):
            data = pve_get(cfg, f"/nodes/{node}/qemu/{g['id']}/agent/network-get-interfaces", timeout=6)
            ips = [a.get("ip-address", "") for i in data.get("result", [])
                   if not str(i.get("name", "")).startswith(SKIP_IFACES)
                   for a in i.get("ip-addresses") or [] if a.get("ip-address-type") == "ipv4"]
        else:
            ips = []
    except PveError:
        ips = []
    # a machine tells its own address, so it is not believed blindly: it can't say that it is the Proxmox host
    host = ip_of(urllib.parse.urlsplit(cfg["pve_url"]).hostname)
    return key, [ip for ip in ips if IPV4.match(ip) and not ip.startswith(("127.", "0.", "169.254.")) and int(ip.split(".")[0]) < 224 and ip != host]


# ---------------------------------------------------------------- Proxmox Backup Server


class PbsError(Exception):
    """why: down (no answer), auth, perm, cert (fingerprint differs), setup (no token yet), api"""
    def __init__(self, why, text, fp=None):
        super().__init__(text)
        self.why, self.fp = why, fp

def pbs_get(c, path, timeout=20):
    """GET against the PBS API. The certificate must match the pinned one, otherwise the secret is never sent."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(c["host"], int(c["port"]), context=ctx, timeout=timeout)
    try:
        conn.connect()
        fp = ":".join(f"{b:02X}" for b in hashlib.sha256(conn.sock.getpeercert(binary_form=True)).digest())
        if fp != c.get("fp"):
            raise PbsError("cert", "The certificate of the backup server has changed. If you renewed it yourself, "
                                   "connect the Proxmox Backup Server again in Connections", fp)
        conn.request("GET", "/api2/json" + path, headers={"Authorization": f"PBSAPIToken={c['token']}:{c['secret']}"})
        r = conn.getresponse()
        body = r.read(64 * 1024 * 1024)
        if r.status == 401:
            raise PbsError("auth", "The backup server says no: wrong token name or secret, or the token has been deleted")
        if r.status == 403:
            raise PbsError("perm", "The token may not read this. Give it the role Audit on path /")
        if r.status >= 400:
            raise PbsError("api", f"The backup server answered with error {r.status}")
        return json.loads(body).get("data")
    except ssl.SSLError as exc:
        raise PbsError("down", f"No secure connection to {c['host']}:{c['port']} ({exc.reason or exc}). Is it the right port? PBS uses 8007") from None
    except (OSError, http.client.HTTPException) as exc:
        raise PbsError("down", f"No answer from {c['host']}:{c['port']} ({exc})") from None
    except (ValueError, AttributeError):
        raise PbsError("api", "That does not look like a Proxmox Backup Server") from None
    finally:
        conn.close()


# ---- Pi-hole 6 and newer

class PiError(Exception):
    """why: down, auth, cert (the certificate differs: fp and until belong to the new one), api"""
    def __init__(self, why, text, fp=None, until=0):
        super().__init__(text)
        self.why, self.fp, self.until = why, fp, until


def cert_until(der):
    """When does a certificate run out? Reads the two dates that stand next to each other in it. 0 = not known."""
    m = re.search(rb"(?:\x17\x0d\d{12}Z|\x18\x0f\d{14}Z)(\x17\x0d(\d{12})Z|\x18\x0f(\d{14})Z)", der)
    if not m:
        return 0
    d = m.group(3) or (b"20" if m.group(2) < b"50" else b"19") + m.group(2)
    return calendar.timegm(time.strptime(d.decode(), "%Y%m%d%H%M%S"))


def pi_call(c, method, path, sid=None, body=None, timeout=8):
    """One question to Pi-hole. The certificate must be the remembered one, otherwise the password is never sent.
    plain: without encryption, only when the person has chosen it."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPConnection(c["host"], int(c["port"]), timeout=timeout) if c.get("plain") else http.client.HTTPSConnection(c["host"], int(c["port"]), context=ctx, timeout=timeout)
    try:
        conn.connect()
        der = b"" if c.get("plain") else conn.sock.getpeercert(binary_form=True)
        fp = ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())
        if not c.get("plain") and fp != c.get("fp"):
            raise PiError("cert", "The certificate of Pi-hole has changed. If you did that yourself, connect Pi-hole again in Connections", fp, cert_until(der))
        conn.request(method, "/api" + path, json.dumps(body) if body is not None else None,
                     {"Accept": "application/json", **({"Content-Type": "application/json"} if body is not None else {}), **({"X-FTL-SID": sid} if sid else {})})
        r = conn.getresponse()
        raw = r.read(2 * 1024 * 1024)
        if r.status == 204:
            return {}
        if r.status == 401:
            raise PiError("auth", "Pi-hole says no: the app password is wrong, or a new one has been made")
        if r.status == 429:
            raise PiError("busy", "Pi-hole has too many logins right now. Wait a few minutes")
        if r.status == 400 and path == "/auth":
            raise PiError("auth", "Pi-hole wants a code from your phone. Use an app password instead, it needs no code")
        if r.status == 404:
            raise PiError("api", "This does not look like Pi-hole 6 or newer. Older versions can't be connected")
        if r.status >= 400:
            raise PiError("api", f"Pi-hole answered with error {r.status}")
        return json.loads(raw)
    except ssl.SSLError as exc:
        raise PiError("down", f"No secure connection to {c['host']}:{c['port']} ({exc.reason or exc})") from None
    except (OSError, http.client.HTTPException) as exc:
        raise PiError("down", f"No answer from {c['host']}:{c['port']} ({exc})") from None
    except ValueError:
        raise PiError("api", "That does not look like Pi-hole 6 or newer") from None
    finally:
        conn.close()


def pi_plain(host, port=80):
    """Is there a Pi-hole without encryption? Nothing secret is sent."""
    try:
        pi_call({"host": host, "port": port, "plain": True}, "GET", "/auth", timeout=4)
        return True
    except PiError as exc:
        return exc.why == "auth"             # it answers, and wants a password: that is Pi-hole


def pi_login(c):
    s = pi_call(c, "POST", "/auth", body={"password": c.get("password") or ""}).get("session") or {}
    if not s.get("valid"):
        raise PiError("auth", "Pi-hole says no: the app password is wrong")
    return s.get("sid")                      # empty when Pi-hole has no password at all


def pi_read(c, st):
    """The numbers of the last 24 hours. st keeps one login alive, so Pi-hole is not filled up with new ones."""
    for again in (True, False):
        if "sid" not in st:
            st["sid"] = pi_login(c)
        try:
            s = pi_call(c, "GET", "/stats/summary", st["sid"])
            b = pi_call(c, "GET", "/dns/blocking", st["sid"])
            break
        except PiError as exc:
            st.pop("sid", None)
            if exc.why != "auth" or not again:
                raise
    q, g, k = s.get("queries") or {}, s.get("gravity") or {}, s.get("clients") or {}
    if "total" not in q:
        raise PiError("api", "That does not look like Pi-hole 6 or newer")
    return {"ok": True, "total": int(q["total"]), "blocked": int(q.get("blocked") or 0), "pct": round(float(q.get("percent_blocked") or 0), 1),
            "clients": int(k.get("active") or 0), "lists": int(g.get("domains_being_blocked") or 0), "upd": int(g.get("last_update") or 0),
            "on": b.get("blocking") == "enabled"}


_PBS_JOBS = {"verificationjob": "Verify job", "verify": "Verify", "syncjob": "Sync job", "sync": "Sync", "prunejob": "Prune job",
             "prune": "Prune", "garbage_collection": "Cleanup", "backup": "Backup", "tape-backup": "Tape backup",
             "tape-backup-job": "Tape backup"}


def _pbs_state_bad(state):
    s = str(state or "")
    return bool(s) and s not in ("OK", "unknown") and not s.startswith("WARNINGS") and "abort" not in s.lower()

def pbs_failed_jobs(tasks):
    """Jobs whose LATEST run failed. A backup that failed and then succeeded is not a problem any more."""
    latest = {}
    for t in tasks if isinstance(tasks, list) else []:
        if not isinstance(t, dict) or not t.get("endtime") or t.get("worker_type") not in _PBS_JOBS or not t.get("status"):
            continue
        k = (t["worker_type"], str(t.get("worker_id") or ""))
        if k not in latest or t["endtime"] > latest[k]["endtime"]:
            latest[k] = t
    out = []
    for (typ, wid), t in sorted(latest.items(), key=lambda x: -x[1]["endtime"]):
        if _pbs_state_bad(t["status"]):
            m = re.search(r"\b(vm|ct|host)/([A-Za-z0-9_.\-]+)", wid) if typ == "backup" else None
            what = f"Backup of {m.group(1).upper() if m.group(1) != 'host' else 'host'} {m.group(2)}" if m else _PBS_JOBS[typ]
            store = "" if m else wid.split(":", 1)[0]
            text = f"{what} failed" + (f" ({store})" if store else "")
            if not any(o["text"] == text for o in out):
                out.append({"text": text, "type": typ, "at": int(t["endtime"]), "msg": str(t["status"])[:200]})
    return out[:12]

def _pbs_snaps(c, store):
    """Counts the verify results of every backup in a datastore, namespaces included."""
    q = urllib.parse.quote
    spaces = [""]
    try:
        spaces = [str(n.get("ns") or "") for n in pbs_get(c, f"/admin/datastore/{q(store, safe='')}/namespace") or []][:50] or [""]
    except PbsError as exc:
        if exc.why in ("down", "cert", "auth"):
            raise
    r = {"ok": 0, "bad": 0, "none": 0, "badList": [], "guests": {}}      # guests: namespace -> machine id -> newest backup
    for ns in spaces:
        rows = pbs_get(c, f"/admin/datastore/{q(store, safe='')}/snapshots" + (f"?ns={q(ns, safe='')}" if ns else ""), timeout=90) or []
        for s in rows:
            if s.get("backup-type") in ("ct", "vm") and s.get("size") is not None:     # no size yet = still being written
                g = r["guests"].setdefault(ns, {})
                g[str(s.get("backup-id"))] = max(g.get(str(s.get("backup-id")), 0), int(s.get("backup-time") or 0))
            v = (s.get("verification") or {}).get("state")
            r["ok" if v == "ok" else "bad" if v == "failed" else "none"] += 1
            if v == "failed" and len(r["badList"]) < 10:
                r["badList"].append({"id": f'{s.get("backup-type")}/{s.get("backup-id")}'[:60], "at": int(s.get("backup-time") or 0)})
    return r


def pbs_read(c, st):
    """Space, verified backups and failed jobs. st keeps the slow parts between readings."""
    now = time.time()
    usage = [u for u in pbs_get(c, "/status/datastore-usage") or [] if isinstance(u, dict)]
    if not usage:                            # an empty list is also what a token WITHOUT access gets: never call that healthy
        raise PbsError("perm", "The token can't see any datastore. Give it the role Audit on path / in the backup server")
    if now - st.get("tasksAt", 0) >= 300:
        try:
            st["tasks"] = pbs_get(c, f"/nodes/localhost/tasks?limit=2000&since={int(now) - 7 * 86400}", timeout=60) or []
        except PbsError as exc:
            if exc.why in ("down", "cert", "auth"):
                raise
            st["tasks"] = []                 # the token may not read the job list: the rest still works
        st["tasksAt"] = now
    done = max((int(t["endtime"]) for t in st["tasks"] if isinstance(t, dict) and t.get("endtime")
                and t.get("worker_type") in ("backup", "verificationjob", "verify", "prunejob")), default=0)
    stores, snaps = [], st.setdefault("snaps", {})
    for u in sorted(usage, key=lambda x: str(x.get("store"))):
        name = str(u.get("store"))[:60]
        if u.get("error"):
            stores.append({"name": name, "error": str(u["error"])[:200]})
            continue
        sn = snaps.get(name)
        # count again every 6 hours, or when something has run since the last count (at most every 10 minutes)
        if not sn or now - sn["at"] > 6 * 3600 or (done > sn["at"] and now - sn["at"] > 600):
            try:
                sn = snaps[name] = {**_pbs_snaps(c, name), "at": now}
            except PbsError as exc:
                if not sn and exc.why in ("down", "cert", "auth"):
                    raise
        stores.append({"name": name, "used": u.get("used") or 0, "total": u.get("total") or 0,
                       **({k: sn[k] for k in ("ok", "bad", "none")} if sn else {})})
    return {"ok": True, "stores": stores[:12], "fails": pbs_failed_jobs(st["tasks"]),
            "guests": {n: snaps[n]["guests"] for n in snaps}}


# ---------------------------------------------------------------- backups, as Proxmox itself remembers them (its task logs)

_RE_START = re.compile(r"Starting Backup of VM (\d+)")
_RE_DONE = re.compile(r"Finished Backup of VM (\d+)")
_RE_FAIL = re.compile(r"ERROR: Backup of VM (\d+) failed - (.*)")
_logs = {}


def backup_log(cfg, node):
    """{machine id: {last, fail}} from the last backup runs."""
    q = urllib.parse.quote
    tasks = pve_get(cfg, f"/nodes/{node}/tasks?typefilter=vzdump&limit=40&source=archive", timeout=15) or []
    tasks = sorted((t for t in tasks if t.get("endtime")), key=lambda t: t["endtime"])      # oldest first
    out = {}
    for t in tasks:
        end, log = int(t["endtime"]), _logs.get(t["upid"])
        if log is None:                      # a finished task never changes, so its log is read once
            try:
                log = [str(x.get("t", "")) for x in pve_get(cfg, f"/nodes/{node}/tasks/{q(t['upid'], safe='')}/log?limit=5000", timeout=15) or []]
            except PveError:
                continue
            _logs[t["upid"]] = log
        started, seen = [], set()
        for line in log:
            if m := _RE_START.search(line):
                started.append(m.group(1))
            if m := _RE_DONE.search(line):
                out[m.group(1)] = {"last": end}
                seen.add(m.group(1))
            if m := _RE_FAIL.search(line):
                out.setdefault(m.group(1), {})["fail"] = {"at": end, "msg": m.group(2).strip()[:300]}
                seen.add(m.group(1))
        if t.get("status") not in ("OK", None) and not str(t.get("status")).startswith("WARNINGS"):
            for gid in started:              # it stopped in the middle, without the usual error line
                if gid not in seen:
                    out.setdefault(gid, {})["fail"] = {"at": end, "msg": str(t.get("status"))[:300]}
    keep = {t["upid"] for t in tasks}
    for u in [u for u in _logs if u not in keep]:
        del _logs[u]
    return out


def pve_machines(cfg):
    """The host and its machines."""
    nodes = pve_get(cfg, "/nodes")
    node = cfg.get("pve_node") or (nodes[0]["node"] if nodes else "pve")
    ns = pve_get(cfg, f"/nodes/{node}/status")
    res = [r for r in pve_get(cfg, "/cluster/resources?type=vm") if r.get("node") == node and not r.get("template")]
    kind = lambda r: "lxc" if r["type"] == "lxc" else "qemu"
    with ThreadPoolExecutor(max_workers=6) as pool:
        confs = list(pool.map(lambda r: guest_conf(cfg, node, kind(r), r["vmid"]), res))
    guests = [{"id": r["vmid"], "name": str(r.get("name") or r["vmid"]), "type": kind(r), "status": r.get("status", "unknown"),
               "cpu": (r.get("cpu") or 0) * 100, "mem": r.get("mem") or 0, "maxmem": r.get("maxmem") or 0,
               "disk": r.get("disk") or 0, "maxdisk": r.get("maxdisk") or 0, "uptime": r.get("uptime") or 0,
               "agent": agent_on(c), "onboot": str(c.get("onboot", "0")) == "1", "lock": r.get("lock")} for r, c in zip(res, confs)]
    mem = ns.get("memory") or {}
    return {"name": node, "cpu": (ns.get("cpu") or 0) * 100, "mem": 100 * (mem.get("used") or 0) / (mem.get("total") or 1),
            "uptime": ns.get("uptime") or 0, "version": str(ns.get("pveversion") or "").split("/")[1:2],
            "used": mem.get("used") or 0, "total": mem.get("total") or 0, "model": re.sub(r"\((R|TM)\)", "", str((ns.get("cpuinfo") or {}).get("model") or ""))[:60],
            "threads": (ns.get("cpuinfo") or {}).get("cpus") or 0, "load": str((ns.get("loadavg") or [""])[0])[:8],
            "kernel": str((ns.get("current-kernel") or {}).get("release") or "")[:40]}, sorted(guests, key=lambda g: g["id"])


def pve_ips(cfg, node, guests):
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(pool.map(lambda g: _guest_ips(cfg, node, g), guests))


def pve_storage(cfg, node):
    return [{"name": str(r.get("storage")), "type": r.get("type"), "shared": bool(r.get("shared")) or r.get("type") == "pbs",
             "used": r.get("used") or 0, "total": r["total"]}
            for r in pve_get(cfg, f"/nodes/{node}/storage", timeout=15) or [] if r.get("active") and r.get("total")]


def pve_disks(cfg, node):
    return [{"name": str(r.get("model") or r.get("devpath") or "Disk")[:60], "health": str(r.get("health") or "UNKNOWN"),
             "type": str(r.get("type") or "")[:10], "size": r.get("size") if isinstance(r.get("size"), int) else 0,
             "left": r["wearout"] if isinstance(r.get("wearout"), int) and 0 <= r["wearout"] <= 100 else None}
            for r in pve_get(cfg, f"/nodes/{node}/disks/list", timeout=30) or []]


def pve_next_backup(cfg):
    runs = [j.get("next-run") for j in pve_get(cfg, "/cluster/backup") or [] if str(j.get("enabled", 1)) != "0"]
    return min((int(r) for r in runs if r), default=None)


def pve_pbs(cfg):
    """Which backup server, datastore and namespace Proxmox saves to."""
    return [{"host": str(s["server"]), "store": str(s["datastore"]), "ns": str(s.get("namespace") or "")}
            for s in pve_get(cfg, "/storage?type=pbs") or [] if s.get("server") and s.get("datastore") and not s.get("disable")]


# ---------------------------------------------------------------- Plex: who is watching
# MorphyOS has a key that can only run one small script on the Plex machine (plex.sh). Whatever is asked for, the
# script answers with what is playing. Plex's own token never leaves that machine.


def _num(v):
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def plex_now(xml):
    """What is playing, from Plex's /status/sessions. Only the fields below are kept."""
    if not xml or "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        return []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    out = []
    for el in list(root)[:20]:
        title, show = el.get("title") or "?", el.get("grandparentTitle")
        if el.get("type") == "episode" and show:
            s, n = el.get("parentIndex"), el.get("index")
            code = f"S{_num(s):02d}E{_num(n):02d} " if s and n else ""
            title = f"{show}, {code}{title}"
        elif show:
            title = f"{show}, {title}"
        elif el.get("year"):
            title = f"{title} ({el.get('year')})"
        user, player, tc = el.find("User"), el.find("Player"), el.find("TranscodeSession")
        dur, off = _num(el.get("duration")), _num(el.get("viewOffset"))
        how, ses = "Direct", el.find("Session")
        # Plex says itself whether it sends the stream out of the house
        away = ses.get("location") == "wan" if ses is not None and ses.get("location") else player is not None and player.get("local") == "0"
        if tc is not None and "transcode" in (tc.get("videoDecision"), tc.get("audioDecision")):
            how = "Converted"
            if tc.get("videoDecision") == "transcode" and (tc.get("transcodeHwEncoding") or tc.get("transcodeHwFullPipeline") == "1"):
                how = "Converted by the graphics chip"
        out.append({"title": title[:200], "user": ((user.get("title") if user is not None else "") or "")[:80],
                    "player": ((player.get("title") or player.get("product") if player is not None else "") or "")[:80],
                    "remote": away,
                    "paused": player is not None and player.get("state") == "paused", "how": how,
                    "pct": round(min(100, off / dur * 100), 1) if dur else None,
                    "left": max(0, (dur - off) // 1000) if dur else None})
    return out


def plex_ask(host, key, known, first=False):
    """The list of what is playing. [] = nobody. Raises OSError with a readable reason."""
    cmd = ["ssh", "-F", "/dev/null", "-i", key, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", f"UserKnownHostsFile={known}",
           "-o", f"StrictHostKeyChecking={'accept-new' if first else 'yes'}", "-o", "ConnectTimeout=6", "-o", "LogLevel=ERROR", f"root@{host}", "playing"]
    if os.environ.get("MORPHYOS_PLEX_CMD"):      # tests only
        cmd = [os.environ["MORPHYOS_PLEX_CMD"]]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=30, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise OSError(f"{host} does not answer") from None
    if not p.stdout.startswith("MORPHYOS-PLEX 1\n"):
        why = (p.stderr.strip().splitlines() or [""])[-1][:200]
        raise OSError("The key was refused. Did you run the line on the Plex machine?" if "ermission denied" in why else why or f"Unexpected answer from {host}")
    kind, _, xml = p.stdout[16:].partition("\n")
    if kind == "STOPPED":
        return []
    if kind != "PLAYING" or "<MediaContainer" not in xml:
        raise OSError("Plex does not answer on its own machine")
    return plex_now(xml)
