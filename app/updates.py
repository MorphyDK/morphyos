"""MorphyOS - updating machines. The only part that can change something on them, and only on the machines where you
have run update.sh yourself. MorphyOS' key there can run one script that knows nine words: hello, check, count, run,
reboot, selfupdate, tidy, remove and removeall. There is no way to send it anything else.

The heart of it comes from MorphyDK's Homelab Dashboard.
"""
import os
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

SCRIPT_V = 4
IPV4 = re.compile(r"\d{1,3}(\.\d{1,3}){3}")


class Trouble(Exception):
    pass


class Progress:
    """Turns what apt prints into a percentage and a few words."""

    def __init__(self):
        self.total, self.got, self.unpacked, self.setup, self.hits, self.pct, self.phase = None, 0, 0, 0, 0, 1, "Connecting"
        self.pkg, self.pkgs = "", []

    def feed(self, line):
        if line.startswith(("Hit:", "Get:", "Ign:")) and self.total is None:
            self.hits += 1
            self.phase, self.pct = "Getting the package lists", min(14, 3 + self.hits * 2)
        elif line.startswith("Calculating upgrade"):
            self.phase, self.pct = "Finding out what is new", max(self.pct, 18)
        elif m := re.match(r"(\d+) upgraded, (\d+) newly installed", line):
            first = self.total is None       # a machine with Plex downloads first and installs afterwards: two summaries
            self.total = int(m.group(1)) + int(m.group(2))
            self.phase, self.pct = ("Finishing", 99) if not self.total else ("Downloading", 20) if first else (self.phase, max(self.pct, 55))
        elif not self.total:
            return False
        elif line.startswith("Get:"):
            self.got += 1
            self.phase, self.pct = "Downloading", max(self.pct, 20 + 35 * min(1, self.got / self.total))
        elif line.startswith("Unpacking "):
            self.unpacked += 1
            self.pkg = line.split()[1].split(":")[0]
            self.phase, self.pct = "Installing", max(self.pct, 55 + 20 * min(1, self.unpacked / self.total))
        elif line.startswith("Setting up "):
            self.setup += 1
            self.pkg = line.split()[2].split(":")[0]
            if self.pkg not in self.pkgs:
                self.pkgs.append(self.pkg)
            self.phase, self.pct = "Installing", max(self.pct, min(99, 75 + 24 * min(1, self.setup / self.total)))
        elif line.startswith("Processing triggers"):
            self.phase = "Finishing"
        else:
            return False
        return True


class Updates:
    def __init__(self, folder, read, write, config, change, note, changed):
        """folder: where keys are kept. read/write: small files. note: a line in the history. changed: something new to show."""
        self.folder, self.read, self.write, self.config, self.change, self.note, self.changed = folder, read, write, config, change, note, changed
        self.lock = threading.RLock()
        self.busy = threading.Lock()         # one check at a time
        self.wait = None                     # what is waiting: {id: {n, s, reboot, at}}
        self.job = {"n": 0, "running": False, "order": [], "g": {}, "lines": []}
        self.halt = lambda: ""               # a reason not to start on the next machine, e.g. a power cut
        self.sad = set()                     # ids where the newer script could not be fetched the last time
        self.calm = {}                       # id -> until when a restart of our own is no fault

    # ---- the key
    def key(self):
        k = os.path.join(self.folder, "update_key")
        if not os.path.exists(k):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "morphyos-update", "-f", k], check=True, timeout=30)
        return k

    def ssh(self, gid, ip, word, first=False):
        test = os.environ.get("MORPHYOS_UPDATE_CMD")      # tests only
        if test:
            return [test, str(gid), word]
        known = os.path.join(self.folder, "machines")
        os.makedirs(known, mode=0o700, exist_ok=True)
        return ["ssh", "-F", "/dev/null", "-i", self.key(), "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", f"UserKnownHostsFile={os.path.join(known, str(int(gid)))}",
                "-o", f"StrictHostKeyChecking={'accept-new' if first else 'yes'}", "-o", "ConnectTimeout=5", "-o", "LogLevel=ERROR",
                "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=10", f"root@{ip}", word]

    def say(self, gid, ip, word, timeout, first=False):
        try:
            return subprocess.run(self.ssh(gid, ip, word, first), capture_output=True, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
        except (subprocess.TimeoutExpired, OSError):
            return None

    # ---- which machines
    def ready(self):
        return self.config().get("updates") or {}

    def greet(self, gid, ip):
        """Is the line run on this machine? Remembers the machine if it is."""
        if not IPV4.fullmatch(str(ip or "")):
            return "Its address is not known"
        known = os.path.join(self.folder, "machines", str(int(gid)))
        if os.path.exists(known):
            os.unlink(known)                 # setting it up again on purpose: remember it again
        p = self.say(gid, ip, "hello", 12, first=True)
        m = re.match(r"morphyos-update (\d+)", p.stdout if p else "")
        if not m:
            return "Not set up yet"
        def yes(c):
            c.setdefault("updates", {})[str(int(gid))] = {"ip": ip, "v": int(m.group(1))}
            (c.get("updates_off") or {}).pop(str(int(gid)), None)
        self.change(yes)
        return ""

    def find(self, machines):
        """machines: [(id, ip)]. Asks all of them that are not ready yet."""
        have, off = self.ready(), self.config().get("updates_off") or {}
        todo = [(g, ip) for g, ip in machines if str(g) not in off and (str(g) not in have or have[str(g)]["ip"] != ip)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            new = [g for (g, _), why in zip(todo, pool.map(lambda x: self.greet(*x), todo)) if not why]
        if new:
            threading.Thread(target=self.check, kwargs={"only": {str(g) for g in new}}, daemon=True).start()
        return new

    def forget(self, gid):
        """No more updates from here. The machine itself is not touched, and it stays off until somebody turns it on again."""
        gid = str(int(gid))

        def no(c):
            e = (c.get("updates") or {}).pop(gid, None)
            if e:
                c.setdefault("updates_off", {})[gid] = e["ip"]
        self.change(no)
        with self.lock:
            self.waiting().pop(gid, None)
            self.write("updates.json", self.waiting())
        for f in [os.path.join(self.folder, "machines", gid)]:
            if os.path.exists(f):
                os.unlink(f)

    def clean(self, gid, name, everything=False):
        """Takes MorphyOS' script and key away from the machine, and then forgets it. everything: the terminal key too."""
        gid = str(int(gid))
        e = self.ready().get(gid)
        if not e:
            raise Trouble("This machine is not set up for updates")
        if self.job["running"] and self.job["g"].get(gid, {}).get("state") in ("running", "waiting"):
            raise Trouble("It is being updated. Wait until it is done")
        word = "removeall" if everything else "remove"
        p = self.say(gid, e["ip"], word, 25)
        if p and p.returncode == 2:          # an older script there does not know the word yet
            self.say(gid, e["ip"], "selfupdate", 90)
            p = self.say(gid, e["ip"], word, 25)
        if p and "@@BUSY" in p.stdout:
            raise Trouble(f"{name} is being updated right now. Try again in a moment")
        if not p or "@@REMOVED" not in p.stdout:
            raise Trouble(f"{name} did not answer, so nothing was cleaned up there")
        self.forget(gid)
        self.change(lambda c: (c.get("updates_off") or {}).pop(gid, None))      # clean: the line starts it again
        self.note("up", "", f"MorphyOS cleaned up on {name}", "Updates from here are stopped" + (", and the terminal key is gone" if everything else ""))

    # ---- what is waiting
    def waiting(self):
        if self.wait is None:
            self.wait = {k: v for k, v in self.read("updates.json", {}).items() if isinstance(v, dict)}
        return self.wait

    def check(self, only=None, quick=False, on=None):
        """How many updates are waiting? Installs nothing. on: ids that are running (None = not known)."""
        if not (self.busy.acquire(timeout=240) if only else self.busy.acquire(blocking=False)):    # one machine asked for: wait for its turn
            return False
        try:
            todo = {g: e for g, e in self.ready().items() if (only is None or g in only) and (on is None or g in on)}
            def one(item):
                g, e = item
                self.renew(g, e)
                p = self.say(g, e["ip"], "count" if quick else "check", 180)
                if p and "@@BUSY" in p.stdout:      # it is being updated right now: ask again later
                    return g, self.waiting().get(g)
                m = re.search(r"@@PENDING (\d+) (\d+)", p.stdout if p else "")
                x = re.search(r"@@EXTRA (\d+)([^\n]*)", p.stdout if p else "")
                return g, {"n": int(m.group(1)), "s": int(m.group(2)), "reboot": "@@REBOOT" in p.stdout, "x": x.group(2).split() if x else [], "xn": int(x.group(1)) if x else 0, "at": int(time.time())} if m else None
            with ThreadPoolExecutor(max_workers=6) as pool:
                found = dict(pool.map(one, todo.items()))
            with self.lock:
                w = self.waiting()
                for g, r in found.items():
                    if r:
                        w[g] = r
                    elif g in w:
                        w[g]["lost"] = True   # it did not answer this time: keep the number, but say so
                for g in [g for g in w if g not in self.ready()]:
                    del w[g]
                self.write("updates.json", w)
        finally:
            self.busy.release()
        self.changed()
        return True

    def renew(self, gid, e):
        """A machine with an older script is asked to fetch the new one from GitHub. True when it has the newest."""
        if e.get("v", 0) < SCRIPT_V:
            self.say(gid, e["ip"], "selfupdate", 90)
            self.greet_again(gid, e["ip"])
        ok = self.ready().get(gid, {}).get("v", 0) >= SCRIPT_V
        (self.sad.discard if ok else self.sad.add)(gid)
        return ok

    def scripts(self, on=None):
        """The newest script on all machines that are running, at the same time. It also happens by itself, see check()."""
        if self.job["running"]:
            raise Trouble("An update is running. Try again when it is done")
        if not self.busy.acquire(timeout=60):
            raise Trouble("MorphyOS is looking for updates right now. Try again in a moment")
        try:
            todo = [(g, e) for g, e in self.ready().items() if e.get("v", 0) < SCRIPT_V and (on is None or g in on)]
            with ThreadPoolExecutor(max_workers=8) as pool:
                res = list(pool.map(lambda x: self.renew(*x), todo))
        finally:
            self.busy.release()
        return {"done": sum(res), "failed": [g for (g, _), ok in zip(todo, res) if not ok]}

    def greet_again(self, gid, ip):
        p = self.say(gid, ip, "hello", 12)
        if p and (m := re.match(r"morphyos-update (\d+)", p.stdout)):
            self.change(lambda c: (c.get("updates") or {}).get(gid, {}).update(v=int(m.group(1))))

    # ---- updating
    def start(self, plan):
        """plan: [(id, name, reason to skip it or "")]. One machine at a time, so a bad update can be stopped in time."""
        if no := self.halt():
            raise Trouble(no)
        have = self.ready()
        with self.lock:
            if self.job["running"]:
                raise Trouble("An update is already running")
            g = {str(i): {"id": i, "name": n, "state": "skipped" if why else "waiting", "why": why, "pct": 0} for i, n, why in plan}
            self.job = {"n": self.job["n"] + 1, "running": True, "stop": False, "t0": time.time(), "t1": 0, "order": list(g), "g": g, "lines": []}
        threading.Thread(target=self._run, args=(self.job, have), daemon=True).start()

    def stop(self):
        """The machine that is being updated is finished first: it must never be left halfway."""
        with self.lock:
            self.job["stop"] = True

    def _run(self, job, have):
        try:
            for gid in job["order"]:
                g = job["g"][gid]
                if g["state"] != "waiting":
                    continue
                if job["stop"]:
                    g.update(state="skipped", why="Stopped by you")
                    continue
                if no := self.halt():
                    g.update(state="skipped", why=no)
                    continue
                self._one(job, gid, g, have[gid]["ip"])
        except Exception as exc:             # noqa: BLE001 - whatever happens, the job must end
            job["lines"].append(f"ERROR: {exc!r}")
        finally:
            for g in job["g"].values():
                if g["state"] in ("waiting", "running"):
                    g.update(state="failed", why="It was interrupted")
            job["running"], job["t1"] = False, time.time()
            self._tell(job)
            done = {g for g, x in job["g"].items() if x["state"] == "ok"}
            self.changed()
            if done:
                time.sleep(2)
                self.check(only=done)

    def _one(self, job, gid, g, ip):
        prog, why, busy, seen = Progress(), "", False, 0
        g.update(state="running", pct=1, phase=prog.phase, t0=time.time())
        job["lines"].append(f"=== {g['name']} ({ip})")
        self.changed()
        try:
            p = subprocess.Popen(self.ssh(gid, ip, "run"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, bufsize=1, errors="replace")
            for raw in p.stdout:
                line = raw.rstrip("\n")
                if line == "@@REBOOT":
                    g["reboot"] = True
                elif line == "@@BUSY":
                    busy = True
                elif line.startswith("@@PLEXHELD"):
                    g["held"] = True
                    job["lines"].append("Somebody is watching Plex: Plex itself keeps its version this time")
                elif not line.startswith("@@"):
                    job["lines"].append(line[:400])
                    del job["lines"][:-6000]
                    if prog.feed(line):
                        g.update(pct=round(prog.pct), phase=prog.phase, pkg=prog.pkg)
                        if time.time() - seen > 1:
                            seen = time.time()
                            self.changed()
            rc = p.wait()
            why = "It is already being updated" if busy else "" if rc == 0 else "It did not answer" if rc == 255 else f"The update failed (code {rc}). See the details"
        except OSError as exc:
            why = str(exc)
        g.update(state="failed" if why else "ok", why=why, pct=100, count=0 if why else prog.total or 0, pkgs=prog.pkgs[:300], pkg="", sec=int(time.time() - g["t0"]))
        with self.lock:
            if not why:
                self.waiting()[gid] = {"n": 0, "s": 0, "reboot": bool(g.get("reboot")), "at": int(time.time())}
                self.write("updates.json", self.waiting())
        if why:
            job["lines"].append("ERROR: " + why)
        self.changed()

    def _tell(self, job):
        good = [g for g in job["g"].values() if g["state"] == "ok" and g["count"]]
        size = lambda g: f"{g['count']} package{'s' if g['count'] != 1 else ''}"
        if len(good) == 1:
            self.note("up", "", f"{good[0]['name']} updated", size(good[0]))
        elif good:
            self.note("up", "", f"{len(good)} machines updated", ", ".join(f"{g['name']} ({size(g)})" for g in good))
        for g in job["g"].values():
            if g["state"] == "failed":
                self.note("pr", "bad", f"{g['name']} was not updated", g["why"])

    # ---- old kernels and libraries that nothing needs any more
    def tidy(self, gid, name, seen):
        """Only what you have seen on the list and said yes to: the list is read again first."""
        gid = str(int(gid))
        e = self.ready().get(gid)
        if not e:
            raise Trouble("This machine is not set up for it yet")
        if self.job["running"]:
            raise Trouble("An update is running. Wait until it is done")
        self.check(only={gid}, quick=True)
        now = self.waiting().get(gid) or {}
        if now.get("reboot"):
            raise Trouble(f"Restart {name} first. Then the old kernel is no longer in use")
        if not now.get("xn"):
            raise Trouble("There is nothing left to clean up")
        if sorted(now["x"]) != sorted(str(x) for x in seen):
            self.changed()
            raise Trouble("The list has changed. Look at it again first")
        p = self.say(gid, e["ip"], "tidy", 900)
        if p and "@@BUSY" in p.stdout:
            raise Trouble(f"{name} is busy. Try again in a moment")
        if not p or "@@TIDY" not in p.stdout:
            last = [x for x in ((p.stdout + p.stderr).splitlines() if p else []) if x.strip()]
            raise Trouble(f"It did not work: {last[-1][:200]}" if last else f"{name} did not answer")
        n = now["xn"]
        self.note("up", "", f"{name} was cleaned up", f"{n} old package{'s' if n != 1 else ''} removed")
        self.check(only={gid}, quick=True)

    # ---- restarting
    def reboot(self, gid, name):
        gid = str(int(gid))
        e = self.ready().get(gid)
        if not e:
            raise Trouble("This machine is not set up for it yet")
        if self.job["running"] and self.job["g"].get(gid, {}).get("state") in ("running", "waiting"):
            raise Trouble("It is being updated. Wait until it is done")
        self.calm[gid] = time.time() + 300
        p = self.say(gid, e["ip"], "reboot", 25)
        if not p or "@@REBOOTING" not in p.stdout:
            self.calm.pop(gid, None)
            raise Trouble(f"{name} did not answer")
        self.note("up", "", f"{name} was restarted by you")
        def later():
            for _ in range(20):
                time.sleep(20)
                r = self.waiting().get(gid, {}).get("at", 0)
                self.check(only={gid}, quick=True)
                if self.waiting().get(gid, {}).get("at", 0) > r:
                    return
        threading.Thread(target=later, daemon=True).start()

    # ---- for the page
    def view(self, gid):
        gid = str(gid)
        if gid not in self.ready():
            return {"ready": False, "off": (self.config().get("updates_off") or {}).get(gid) or ""}
        w = self.waiting().get(gid)
        return {"ready": True, "script": self.ready()[gid].get("v", 0), "sad": gid in self.sad, "ups": w["n"] if w else None, "sec": w["s"] if w else 0, "again": bool(w and w["reboot"]), "lost": bool(w and w.get("lost")),
                "old": (w or {}).get("x") or [], "oldn": (w or {}).get("xn") or 0}

    def job_view(self):
        j = self.job
        return {"n": j["n"], "running": j["running"], "sec": int((j.get("t1") or time.time()) - j.get("t0", time.time())), "stop": bool(j.get("stop")), "g": [{k: g.get(k) for k in ("id", "name", "state", "why", "pct", "phase", "count", "held", "pkg", "pkgs", "sec", "reboot")} for g in (j["g"][i] for i in j["order"])]} if j["n"] else None
