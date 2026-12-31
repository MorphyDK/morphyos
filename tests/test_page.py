"""Does the page itself work, in a real browser, on a computer and on a phone?"""
import os
import unittest

from playwright.sync_api import sync_playwright

import home
from home import HTTPS, PASSWORD, PVE, SECRET, Visitor, until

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
        self.assertEqual(self.errors, [])

    def test_1_computer(self):
        """Log in and open every window on a computer"""
        self.windows("computer")

    def test_2_phone(self):
        """Log in and open every window on a phone"""
        self.windows("phone")

    def test_3_preview(self):
        """The preview with made-up data opens without errors"""
        errors = []
        tab = self.browser.new_page()
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.goto("file://" + os.path.abspath(os.path.join(home.HERE, "..", "app", "web", "index.html")))
        tab.wait_for_timeout(2500)
        self.assertEqual(errors, [])
