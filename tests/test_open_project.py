""" "Open my project": the pages of a project in the owner's browser, from a small server that reads one folder and runs nothing."""
import http.client
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from backend import open_project
from backend.platform_support import desktop
from integration import web_build


class Words(unittest.TestCase):
    def test_a_short_wish_to_see_the_result(self):
        for text in ("open it", "can you open it please?", "Open my project", "ok open the website", "show me the website please", "please open it in my browser",
                     "hi, can you open my blog so i can see it", "can i see it?", "open it for me", "great, show me the result!", "i want to see it"):
            self.assertTrue(open_project.asks_to_open(text), text)
        for text in ("open a shop section", "open it and make it blue", "open the menu on click", "how do i open it?", "don't open it", "show the price on the page",
                     "can you open it in a new tab when somebody clicks", "why does it not open?", "show me the plan", "make it open", "hi", "",
                     "i want to see the website in french"):
            self.assertFalse(open_project.asks_to_open(text), text)


class Pages(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.addCleanup(open_project.stop_all)
        self.ws = Path(td.name).resolve() / "ws"
        self.site = self.ws / "site"
        (self.site / "posts").mkdir(parents=True)
        (self.site / "index.html").write_text("start")
        (self.site / "about.html").write_text("about")
        (self.site / "style.css").write_text("css")
        (self.site / "posts" / "one.html").write_text("one")
        (self.site / ".hidden").write_text("hidden")
        (self.ws / "secret.txt").write_text("secret")

    def get(self, url, path="/", host=None, method="GET"):
        port = int(url.rstrip("/").rsplit(":", 1)[1])
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        self.addCleanup(c.close)
        c.request(method, path, headers={"Host": host or f"localhost:{port}"})
        r = c.getresponse()
        return r.status, r.read().decode(), r

    def test_pages_styles_and_clean_addresses(self):
        url = open_project.show("p", self.ws)["url"]
        self.assertTrue(url.startswith("http://localhost:"))
        for path, words in (("/", "start"), ("/about", "about"), ("/about.html?x=1", "about"), ("/style.css", "css"), ("/posts/one", "one")):
            self.assertEqual(self.get(url, path)[:2], (200, words), path)
        self.assertIn("connect-src 'self' https:", self.get(url)[2].getheader("Content-Security-Policy"))

    def test_nothing_else_can_be_read(self):
        url = open_project.show("p", self.ws)["url"]
        if os.name == "posix":
            (self.site / "link.txt").symlink_to(self.ws / "secret.txt")
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "//secret.txt", "/.hidden", "/link.txt", "/posts/", "/none", "/%00", "/..\\secret.txt"):
            status, body, _ = self.get(url, path)
            self.assertEqual(status, 404, path)
            self.assertNotEqual(body, "secret", path)
        self.assertEqual(self.get(url, host="evil.example")[0], 403)
        self.assertEqual(self.get(url, method="POST")[0], 501)
        (self.site / "404.html").write_text("own page")
        self.assertEqual(self.get(url, "/none")[:2], (404, "own page"))

    def test_a_project_keeps_its_address_and_shows_the_newest_result(self):
        url = open_project.show("p", self.ws)["url"]
        newer = self.ws / "newer"
        newer.mkdir()
        (newer / "index.html").write_text("newer")
        self.assertEqual(open_project.serve("p", newer), url)
        self.assertEqual(self.get(url)[1], "newer")
        self.assertNotEqual(open_project.serve("q", self.site), url)

    def test_a_web_project_is_built_first(self):
        (self.ws / "web").mkdir()
        (self.ws / "web" / "package.json").write_text("{}")
        with mock.patch.object(web_build, "build", return_value=web_build.Built(True, "", self.site)) as b:
            self.assertIn("url", open_project.show("p", self.ws))
        b.assert_called_once()
        (self.site / "index.html").unlink()
        with mock.patch.object(web_build, "build", return_value=web_build.Built(False, "Type error")):
            self.assertEqual(open_project.show("p", self.ws), {"problem": "Type error"})

    def test_a_project_without_pages(self):
        (self.site / "index.html").unlink()
        self.assertFalse(open_project.has_pages(self.ws))
        self.assertEqual(open_project.show("p", self.ws), {})

    def test_only_an_own_page_is_opened_in_the_browser(self):
        started = []
        with mock.patch.object(desktop, "desktop_session_available", return_value=True), mock.patch.object(desktop, "host_platform", return_value=desktop.LINUX), \
                mock.patch.object(desktop.shutil, "which", return_value="/usr/bin/xdg-open"), mock.patch.dict(os.environ, {"LUNA_SOL_SUPPRESS_DESKTOP_DIALOG": "0"}):
            start = lambda argv, **k: started.append(argv)
            self.assertTrue(desktop.open_page("http://localhost:41000/", launcher=start))
            for bad in ("https://example.com/", "file:///etc/passwd", "http://127.0.0.1:1/"):
                self.assertFalse(desktop.open_page(bad, launcher=start))
        self.assertEqual(started, [["/usr/bin/xdg-open", "http://localhost:41000/"]])


if __name__ == "__main__":
    unittest.main()
