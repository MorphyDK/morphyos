"""Does the page itself work, in a real browser, on a computer and on a phone?"""
import os
import unittest

from playwright.sync_api import sync_playwright

import home
from home import HTTP, HTTPS, PASSWORD, PVE, SECRET, Visitor, until

SIZES = {"computer": (1440, 900), "phone": (390, 844)}
PICTURES = os.environ.get("PICTURES", "")


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = home.Home()
        me = Visitor()
        me.login()
        me.sure().post("connect/pve", {"address": f"127.0.0.1:{PVE}", "token": "root@pam!morphyos", "secret": SECRET})
        me.post("seen")                      # no window with news in the way
        until(lambda: me.get("/api/state")[1]["guests"])
        cls.play = sync_playwright().start()
        cls.browser = cls.play.chromium.launch(args=["--no-proxy-server"])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.play.stop()
        cls.home.close()

    def visit(self, size):
        w, h = SIZES[size]
        tab = self.browser.new_context(viewport={"width": w, "height": h}, ignore_https_errors=True).new_page()
        tab.set_default_timeout(10000)
        self.errors = []
        tab.on("pageerror", lambda e: self.errors.append(str(e)))
        tab.goto(f"https://127.0.0.1:{HTTPS}/")
        tab.fill("#lPw input", PASSWORD)
        tab.keyboard.press("Enter")
        tab.wait_for_selector("#icons .ic")
        tab.wait_for_timeout(1500)
        return tab

    def windows(self, size):
        tab = self.visit(size)
        if PICTURES:
            tab.screenshot(path=os.path.join(PICTURES, f"desktop-{size}.png"))
        self.assertGreaterEqual(tab.locator("#icons .ic").count(), 4)
        self.assertEqual(tab.locator("#icons b b").count(), 0, "a name was read as code")
        for name in ("Connections", "Settings", "Menu bar and boxes", "Name and password", "Messages on your phone", "Where you are logged in", "Backup of MorphyOS", "Updates for your machines", "Getting started"):
            tab.click("#tMenu")
            tab.locator("#menu button").filter(has_text=name).first.click()
            if name == "Connections":
                tab.locator("#menu .su").filter(has_text="All connections").click()
            tab.wait_for_selector(".win.act .wb")
            tab.wait_for_timeout(400)
            self.assertTrue(tab.inner_text(".win.act .wb").strip(), name)
            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), SIZES[size][0], f"{name} is too wide")
            tab.locator(".win.act .home" if size == "phone" else ".win.act [aria-label=Close]").click()
        tab.click("[data-box=proxmox] .ring")
        tab.wait_for_selector(".win.act .pts")
        self.assertIn("local", tab.inner_text(".win.act .wb"))
        self.assertIn("landscape.js?" + open(os.path.join(home.HERE, "..", "VERSION"), encoding="utf-8").read().strip(), tab.evaluate("[...document.scripts].map(s=>s.src).join()"), "an old landscape could be kept after an update")
        self.assertTrue(tab.evaluate("typeof Landscape=='object'&&Landscape.scene({now:Date.parse('2027-01-01T12:00Z'),lat:56,lon:10}).day==1&&Landscape.scene({now:Date.parse('2027-01-01T23:00Z'),lat:56,lon:10}).night==1"), "the landscape does not know day from night")
        self.assertEqual(self.errors, [])

    def test_1_computer(self):
        """Log in and open every window on a computer"""
        self.windows("computer")

    def test_2_phone(self):
        """Log in and open every window on a phone"""
        self.windows("phone")

    def test_4_welcome(self):
        """The guide for the certificate shows the steps for your own device, and tells when it works"""
        for agent, part in (("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", "mac"), ("Mozilla/5.0 (Windows NT 10.0; Win64)", "win"), ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7)", "ios"), ("Mozilla/5.0 (Linux; Android 16)", "and")):
            tab = self.browser.new_context(user_agent=agent, viewport={"width": 390, "height": 844}).new_page()
            tab.goto(f"http://127.0.0.1:{HTTP}/")
            tab.wait_for_function("document.querySelector('#msg').textContent.includes('yet')")
            self.assertEqual(tab.evaluate("[...document.querySelectorAll('[data-p]:not([hidden])')].map(e=>e.dataset.p).join()"), part)
            self.assertLessEqual(tab.evaluate("document.documentElement.scrollWidth"), 390)
            if PICTURES:
                tab.screenshot(path=os.path.join(PICTURES, f"guide-{part}.png"), full_page=True)
        read = self.browser.new_context(ignore_https_errors=True).new_page()
        read.goto(f"https://127.0.0.1:{HTTPS}/guide")
        read.wait_for_timeout(1500)
        self.assertIn("This is the guide", read.inner_text("#msg"))
        self.assertTrue(read.url.endswith("/guide"))
        tab.route("**/ping", lambda r: r.fulfill(status=200, body="{}"))
        tab.wait_for_selector("#ok:not([hidden])")

    def test_3_preview(self):
        """The preview with made-up data opens without errors"""
        errors = []
        tab = self.browser.new_page()
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.goto("file://" + os.path.abspath(os.path.join(home.HERE, "..", "app", "web", "index.html")))
        tab.wait_for_timeout(2500)
        self.assertEqual(errors, [])
