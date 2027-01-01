"""Does MorphyOS do what it should, and refuse what it must?"""
import json
import os
import sys
import time
import unittest

import home
from home import HTTPS, NTFY, PASSWORD, PVE, SECRET, Ntfy, Plex, Proxmox, Visitor, every_change, until

sys.path.insert(0, os.path.join(home.HERE, "..", "app"))
import backup  # noqa: E402
import twofa  # noqa: E402

THEIRS = ("connect/pve", "connect/screen", "disconnect", "plexline", "shell/ticket", "shell/key", "screen/ticket", "updates/line", "updates/add",
          "2fa/new", "2fa/on", "2fa/off", "2fa/codes", "phone/on", "phone/topic", "phone/save", "devices/out", "devices/others", "restore/undo")


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = home.Home()
        cls.me = Visitor()

    @classmethod
    def tearDownClass(cls):
        cls.home.close()

    def test_01_login(self):
        """You can log in with your password, and not with another one"""
        self.assertEqual(Visitor().post("login", {"password": "wrong-password"})[0], 403)
        self.assertEqual(self.me.login()[0], 200)
        cookie = self.me.last.headers["Set-Cookie"]
        for word in ("HttpOnly", "Secure", "SameSite=Strict"):
            self.assertIn(word, cookie)
        self.assertEqual(self.me.get("/api/state")[0], 200)

    def test_02_strangers(self):
        """A stranger can see nothing and change nothing"""
        who = Visitor()
        for path in ("/api/state", "/api/setup", "/api/job", "/wallpapers/own.jpg", "/config.json", "/../server.py", "/lib/../../server.py", "/..%2fserver.py"):
            self.assertIn(who.get(path)[0], (401, 403, 404), path)
        self.assertGreater(len(every_change()), 30)
        for what in {*every_change(), *THEIRS, "devices/list", "phone/view", "phone/test", "phone/pause"}:
            self.assertIn(who.post(what)[0], (401, 403), what)

    def test_03_other_pages(self):
        """Another web page can't use your login behind your back"""
        for what in {*every_change(), *THEIRS}:
            self.assertEqual(self.me.post(what, header=False)[0], 403, what)

    def test_03b_squeezed(self):
        """The page is sent small, and what is yours is never squeezed or kept by others"""
        import gzip
        import http.client
        import ssl
        for path, small in (("/", True), ("/lib/landscape.js", True), ("/wallpapers/map.webp", False), ("/api/hello", False)):
            con = http.client.HTTPSConnection("127.0.0.1", HTTPS, context=ssl._create_unverified_context(), timeout=10)
            con.request("GET", path, headers={"Accept-Encoding": "gzip"})
            r = con.getresponse()
            body = r.read()
            self.assertEqual((r.status, r.getheader("Content-Encoding") == "gzip"), (200, small), path)
            self.assertEqual(r.getheader("Cross-Origin-Resource-Policy"), "same-origin")
            if small:
                self.assertGreater(len(gzip.decompress(body)), len(body) * 2)
            con.close()

    def test_04_password_again(self):
        """Important things ask for the password again"""
        for what in THEIRS:
            code, answer = self.me.post(what)
            self.assertEqual((code, answer.get("sure")), (403, False), what)

    def test_05_proxmox(self):
        """Proxmox can be connected, but a token that can do too much is refused"""
        self.me.sure()
        token = {"address": f"127.0.0.1:{PVE}", "token": "root@pam!morphyos", "secret": SECRET}
        Proxmox.rights = {"VM.PowerMgmt": 1}
        self.assertEqual(self.me.post("connect/pve", token)[0], 400)
        Proxmox.rights = {}
        code, answer = self.me.post("connect/pve", token)
        self.assertEqual(code, 200, answer)
        names = until(lambda: [g["name"] for g in self.me.get("/api/state")[1]["guests"]])
        self.assertIn("plex", [n.lower() for n in names])
        self.assertEqual(len(names), 4)

    def test_06_secrets(self):
        """Secrets can be written, but never read back"""
        for path in ("/api/state", "/api/setup"):
            text = json.dumps(self.me.get(path)[1])
            self.assertNotIn(SECRET, text)
            self.assertNotIn("pbkdf2", text)

    def test_07_messages(self):
        """A machine that stops comes in the history and on your phone, and so does that it is back"""
        self.me.sure()
        code, answer = self.me.post("phone/on", {"tz": "Europe/Copenhagen"})
        self.assertEqual(code, 200)
        self.assertRegex(answer["topic"], r"^morphyos-[a-z0-9]{24}$")
        self.assertEqual(self.me.post("phone/save", {"server": f"http://127.0.0.1:{NTFY}"})[0], 200)
        self.assertNotIn(answer["topic"], json.dumps([self.me.post("phone/view")[1], self.me.get("/api/state")[1]]))
        titles = lambda: " ".join(m["title"].lower() for m in Ntfy.got)
        Proxmox.stopped = {102}
        self.assertTrue(until(lambda: "web is down" in titles()), titles())
        Proxmox.stopped = set()
        self.assertTrue(until(lambda: "web is up again" in titles()), titles())
        history = " ".join(e["x"].lower() for e in self.me.get("/api/state")[1]["events"])
        self.assertIn("web is down", history)
        self.assertIn("web is up again", history)

    def test_07b_crashed(self):
        """A program that crashes while its machine runs on comes on your phone too, and not while the machine is off"""
        titles, plex = (lambda: " | ".join(m["title"] for m in Ntfy.got)), lambda: next(g for g in self.me.get("/api/state")[1]["guests"] if g["id"] == 101)
        self.assertEqual(self.me.post("machine", {"id": "101", "url": "http://10.9.9.101:32400/web", "watch": True})[0], 200)
        doors = os.path.join(self.home.state, "doors.json")
        self.assertTrue(until(lambda: os.path.exists(doors) and "32400" in open(doors, encoding="utf-8").read()), "the page was never seen")
        Plex.alive = False
        try:
            self.assertTrue(until(lambda: "Plex does not answer" in titles()), titles())
            self.assertTrue(plex()["deaf"] and plex()["on"])
        finally:
            Plex.alive = True
        self.assertTrue(until(lambda: "Plex answers again" in titles()), titles())
        self.assertEqual(self.me.post("machine", {"id": "101", "url": "http://10.9.9.101:32400/web", "watch": False})[0], 200)
        Plex.alive = False
        try:
            time.sleep(5)
            self.assertFalse(plex()["deaf"])
        finally:
            Plex.alive = True
            self.me.post("machine", {"id": "101"})

    def test_07c_short(self):
        """Something that is over before your phone was told is told anyway, once"""
        import server
        said, now, fault = [], [1000000], [("vm:9", "pve", "bad", "Web is down", "Web is up again", "", True)]
        names = ("faults", "write_json", "read_json", "now_", "config")
        keep, history, guests = {n: getattr(server, n) for n in names}, dict(server._h), server.R["guests"]
        cfg = {"phone": {"on": True, "topic": "morphyos-aaaaaaaaaaaaaaaaaaaaaaaa"}}
        server.write_json, server.read_json, server.now_, server.config = lambda *a: None, lambda n, d: d, lambda: now[0], lambda: cfg
        server._h["events"], server.R["guests"], born, server._born = None, [{"id": 9, "status": "running"}], server._born, 0
        tell, server.TEL.tell = server.TEL.tell, lambda *a, **k: said.append(a[1:3])
        try:
            server.faults = lambda _: (fault, set())
            server.watch(cfg)
            now[0] += 45
            server.watch(cfg)
            self.assertEqual(said, [])
            now[0] += 5
            server.faults = lambda _: ([], set())
            server.watch(cfg)
            server.watch(cfg)
            self.assertEqual([x[0] for x in said], ["✅ Web is up again"])
        finally:
            for n, v in keep.items():
                setattr(server, n, v)
            server.TEL.tell, server._born, server.R["guests"] = tell, born, guests
            server._h.update(history)

    def test_08_proxmox_gone(self):
        """When Proxmox does not answer, MorphyOS says so and does not blame the machines"""
        Proxmox.answers = False
        wrong = lambda: [w["x"] for w in self.me.get("/api/state")[1]["wrong"]]
        try:
            self.assertTrue(until(lambda: "Proxmox does not answer" in wrong()), wrong())
            self.assertFalse([w for w in wrong() if w.endswith("is down")])
        finally:
            Proxmox.answers = True
        self.assertTrue(until(lambda: not wrong()), wrong())

    def test_09_odd_input(self):
        """Strange input is refused, and nothing breaks"""
        self.me.sure()
        for url in ("javascript:alert(1)", "http://a\"onx=1", "file:///etc/passwd", "http://x<y"):
            self.assertEqual(self.me.post("service", {"name": "x", "url": url})[0], 400, url)
        for bad in ("../../etc", "1;id", -1, None, [], {}, "9" * 50, "101 -oProxyCommand=x"):
            for what in ("shell/ticket", "screen/ticket", "updates/add", "machine"):
                self.assertEqual(self.me.post(what, {"id": bad, "address": "$(id)", "user": "-x"})[0], 400, (what, bad))
        self.assertEqual(self.me.get("/api/state")[0], 200)

    def test_10_two_factor(self):
        """Two-factor login: the code is needed, works once, and a backup code gets you in"""
        self.me.sure()
        key = self.me.post("2fa/new")[1]["secret"].replace(" ", "")
        step = lambda: int(time.time() // 30)
        first = step()
        code, answer = self.me.post("2fa/on", {"code": twofa.code_at(key, first)})
        self.assertEqual(code, 200, answer)
        self.assertEqual(len(answer["codes"]), 10)
        Server.codes = answer["codes"]
        who = Visitor()
        code, said = who.login()
        self.assertEqual((code, said.get("code")), (403, True))
        self.assertEqual(who.login(code=twofa.code_at(key, first))[0], 403, "a code that was used")
        self.assertEqual(who.login(code=answer["codes"][0])[0], 200)
        self.assertEqual(Visitor().login(code=answer["codes"][0])[0], 403, "a backup code that was used")
        phone = Visitor()
        self.assertEqual(phone.login(code=answer["codes"][1], trust=True)[0], 200)
        phone.post("logout")
        self.assertEqual(phone.login()[0], 200, "a trusted device")
        self.assertEqual(self.me.get("/api/state")[0], 200)

    def test_11_devices(self):
        """You can see your devices, and a lost phone is really out when you log it out"""
        self.me.sure()
        codes = self.me.post("2fa/codes", {"code": self.codes[2]})[1]["codes"]
        lost, other = Visitor("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) Version/26.0 Mobile/15E148 Safari/604.1"), Visitor("Mozilla/5.0 (Windows NT 10.0) Chrome/140.0 Edg/140.0")
        Server.codes = codes
        for i, v in enumerate((lost, other)):
            self.assertEqual(v.login(code=codes[i], trust=True)[0], 200)
            v.get("/api/state")
        every = self.me.post("devices/list")[1]["list"]
        self.assertTrue(all(d["trust"] for d in every if d["what"] in ("Safari on an iPhone", "Edge on Windows")))
        lst, mine = {d["what"]: d for d in every}, [d["id"] for d in every if d["me"]]
        self.assertIn("Safari on an iPhone", lst)
        self.assertIn("Edge on Windows", lst)
        self.assertEqual(len(mine), 1)
        self.assertEqual(self.me.post("devices/out", {"id": lst["Safari on an iPhone"]["id"]})[0], 200)
        self.assertEqual(lost.get("/api/state")[0], 401)
        self.assertEqual(other.get("/api/state")[0], 200)
        self.assertTrue(lost.login()[1].get("code"), "a lost phone must not be trusted any more")
        self.assertEqual(self.me.post("devices/out", {"id": mine[0]})[0], 400, "not yourself")
        self.assertEqual(self.me.post("devices/others")[0], 200)
        self.assertEqual((other.get("/api/state")[0], self.me.get("/api/state")[0]), (401, 200))
        self.assertTrue(other.login()[1].get("code"))

    def test_11b_trusted_before(self):
        """A device you trusted before is shown as trusted, and loses it when you log it out"""
        self.me.sure()
        phone = Visitor("Mozilla/5.0 (iPhone) Safari/604.1")
        self.assertEqual(phone.login(code=self.codes[2], trust=True)[0], 200)
        self.home.stop()
        os.unlink(os.path.join(self.home.state, "devices.json"))             # as it was before the list was invented
        self.home.start()
        self.me.sure()
        row = lambda: next((d for d in self.me.post("devices/list")[1]["list"] if not d["me"]), None)
        self.assertFalse(row()["trust"])
        phone.post("devices/here", {"app": True})
        self.assertTrue(row()["trust"] and row()["app"])
        self.assertEqual(self.me.post("devices/out", {"id": row()["id"]})[0], 200)
        self.assertTrue(phone.login()[1].get("code"))

    def test_12_way_back(self):
        """Lost your phone? You can turn two-factor login off from the container"""
        self.assertEqual(self.home.run("--two-off")[0], 0)
        self.assertEqual(self.me.get("/api/state")[0], 401)
        self.assertEqual(self.me.login()[0], 200)

    def test_13_restart(self):
        """After a restart you are still logged in, and nothing is forgotten"""
        before = len(until(lambda: self.me.get("/api/state")[1].get("events")))
        self.home.stop()
        self.home.start()
        self.assertTrue(until(lambda: self.me.get("/api/state")[1].get("guests"), 30))
        self.assertGreaterEqual(len(self.me.get("/api/state")[1]["events"]), before)

    def test_14_guessing(self):
        """Five wrong passwords lock the door for a while"""
        for _ in range(5):
            Visitor().post("login", {"password": "guess-guess-guess"})
        self.assertEqual(Visitor().login()[0], 429)
        self.assertEqual(self.me.get("/api/state")[0], 200)

    def test_99_no_errors(self):
        """Nothing went wrong inside while all this happened"""
        self.assertNotRegex(self.home.said(), r"Traceback|Error\(")


class Parts(unittest.TestCase):
    def test_codes(self):
        """The login codes are the ones every authenticator app makes"""
        key = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"                    # the example from the standard, RFC 6238
        self.assertEqual([twofa.code_at(key, t // 30) for t in (59, 1111111109, 2000000000)], ["287082", "081804", "279037"])

    def test_backup(self):
        """A backup opens with its password only, and one changed byte is noticed"""
        data = {"made": 1, "version": "0.1.0", "files": {}}
        blob = backup.lock(data, "a-long-password")
        self.assertEqual(backup.unlock(blob, "a-long-password"), data)
        for bad, pw in ((blob, "another-password"), (blob[:-1] + bytes([blob[-1] ^ 1]), "a-long-password")):
            with self.assertRaises(ValueError):
                backup.unlock(bad, pw)

    def test_nas_page(self):
        """The login page of a NAS is found, and so is which brand it is"""
        import sources
        said = {"text": "<title>Synology DiskStation</title>"}

        class Nas(home.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                self.send_response(302 if "to" in said and self.path == "/" else 200)
                if "to" in said:
                    self.send_header("Location", said["to"])
                self.end_headers()
                self.wfile.write(said["text"].encode())
        nas = home.Quiet(("127.0.0.1", 18009), Nas)
        home.threading.Thread(target=nas.serve_forever, daemon=True).start()
        try:
            here = "http://127.0.0.1:18009/"
            self.assertEqual(sources.nas_web("127.0.0.1", "Linux", 18009), (here, "Synology"))
            said.update(text="<title>UGREEN NAS</title>", to="/desktop/")
            self.assertEqual(sources.nas_web("127.0.0.1", "NAS", 18009), (here, "UGREEN"))
            said.update(text="nothing", to="http://192.0.2.1/elsewhere")
            self.assertEqual(sources.nas_web("127.0.0.1", "ASUSTOR", 18009), (here, "ASUSTOR"))
        finally:
            nas.shutdown()
            nas.server_close()
        with sources.socket.socket(sources.socket.AF_INET, sources.socket.SOCK_DGRAM) as s:
            try:
                s.bind(("127.0.0.1", 5353))
            except OSError:
                return                       # something else listens there already
            home.threading.Thread(target=lambda: s.sendto(b"..vendor=Synology.admin_port=60610.secure_admin_port=60611", s.recvfrom(900)[1]), daemon=True).start()
            self.assertEqual(sources.nas_says("127.0.0.1"), [(60611, True), (60610, False)])
        names = ("Disk 3", "Drive 3", "sata3", "sdc")
        self.assertEqual({sources.disk_key(n) for n in names}, {("d", 3)})
        self.assertEqual(sources.disk_key("Cache device 1"), sources.disk_key("nvme0n1"))

    def test_weather(self):
        """The weather is asked for only with a town and an open desktop, and a strange answer does no harm"""
        import server
        asked, answer = [], {"current": {"weather_code": 63, "cloud_cover": 20, "wind_speed_10m": 7.5, "temperature_2m": 3.6}}
        real, server._meteo = server._meteo, lambda url, **q: asked.append(q) or answer
        cfg = {"place": {"name": "Aarhus", "lat": 56.2, "lon": 10.2}}
        try:
            server.do_sky({})
            server.R["seen"] = 0
            server.do_sky(cfg)
            self.assertEqual(asked, [])
            self.assertEqual(server.sky_view(cfg), {"place": "Aarhus", "lat": 56.2, "lon": 10.2})
            server.R["seen"] = time.time()
            server.do_sky(cfg)
            server.do_sky(cfg)
            self.assertEqual(len(asked), 1)
            v = server.sky_view(cfg)
            self.assertEqual((v["says"], v["rain"], v["cloud"]), ("Rain, 4°", .6, .85))
            self.assertIsNone(server.sky_view({}))
            answer = {"current": {"time": "2027-01-01T22:45", "is_day": 0, "temperature_2m": -2.4, "apparent_temperature": -6}, "hourly": {"time": ["2027-01-01T21:00", "2027-01-01T22:00", "<b>", "2027-01-01T23:00"],
                      "temperature_2m": [1, -2.4, 0, None], "weather_code": [0, 71, 1, 3], "precipitation_probability": [0, 80, 0, 5], "is_day": [0, 0, 0, 0]},
                      "daily": {"time": ["2027-01-01", "x"], "weather_code": [71, 1], "temperature_2m_max": [1.2, 1], "temperature_2m_min": [-3, 1], "precipitation_sum": [2.5, 0], "wind_speed_10m_max": [8, 1],
                                "sunrise": ["2027-01-01T08:41", "x"], "sunset": ["<img>", "x"]}}
            server._sky["t"] = 0
            server.do_sky(cfg)
            v = server.sky_view(cfg)
            self.assertEqual(v["hours"], [["22:00", -2.4, 71, 80, 1], ["23:00", 0, 3, 5, 1]])
            self.assertEqual(v["days"], [["2027-01-01", 71, 1.2, -3, 2.5, 8, "08:41", ""]])
            self.assertEqual((v["night"], v["temp"], v["feels"]), (1, -2, -6))
            answer = {"hourly": [1], "daily": {"time": "no"}, "current": {"weather_code": "x", "cloud_cover": None, "temperature_2m": "<b>"}}
            server._sky["t"] = 0
            server.do_sky(cfg)
            self.assertEqual(server.sky_view(cfg)["says"], "Clear")
            for bad in ({}, {"name": "A", "lat": 91, "lon": 1}, {"name": "A", "lat": "1", "lon": 1}, {"name": "A", "lat": float("nan"), "lon": 1}, {"name": "", "lat": 1, "lon": 1}):
                with self.assertRaises(server.No):
                    server.place_set(bad)
        finally:
            server._meteo = real

    def test_nas_restart(self):
        """A quick restart of a NAS is told once, and not when MorphyOS itself starts"""
        import server
        said, box = [], {"ok": True, "name": "nas1", "always": True, "uptime": 90000}
        keep = server.TEL.tell, server.faults, server.write_json, server.read_json, server.R["nas"], dict(server._h)
        server.TEL.tell, server.faults, server.write_json, server.read_json = lambda *a, **k: said.append(a[1]), lambda cfg: ([], set()), lambda *a: None, lambda n, d: d
        server._h["events"], server.R["nas"] = None, [box]
        try:
            server.watch({})
            box["uptime"] = 90005
            server.watch({})
            self.assertEqual(said, [])
            box["uptime"] = 20
            server.watch({})
            server.watch({})
            self.assertEqual(said, ["🔄 nas1 was restarted"])
        finally:
            server.TEL.tell, server.faults, server.write_json, server.read_json, server.R["nas"] = keep[:5]
            server._h.update(keep[5])

    def test_words(self):
        """Faults are told in words for people, and something that stops all the time goes quiet"""
        import server
        self.assertEqual(server.plain("[Errno 111] Connection refused"), "It is there, but nobody opens. It may be starting")
        self.assertEqual(server.plain("Cannot reach Proxmox: [Errno 113] No route to host"), "Cannot reach Proxmox: It can't be found on the network")
        self.assertEqual((server.plain(None), server.plain("[Errno 5] Something else")), ("", "Something else"))
        w = {}
        self.assertEqual([server.often(w, "vm:1", t) for t in (0, 100, 200, 300, 400)], [1, 2, 3, 4, 5])
        self.assertEqual((server.often(w, "vm:2", 500), server.often(w, "cut", 500), server.often(w, "vm:1", 9000)), (1, 1, 1))

    def test_versions(self):
        """The version, the news and the script for the machines agree with each other"""
        root = os.path.join(home.HERE, "..")
        read = lambda *p: open(os.path.join(root, *p), encoding="utf-8").read()
        self.assertEqual(json.loads(read("app", "changes.json"))[0]["v"], read("VERSION").strip())
        import updates
        self.assertIn(f"morphyos-update {updates.SCRIPT_V}", read("machines", "update.sh"))


assert HTTPS and PASSWORD
