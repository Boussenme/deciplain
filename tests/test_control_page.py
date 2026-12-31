import http.client
import json
import socket
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from backend import control_page
from integration import web_build

PROGRAM = """
import http from "node:http"; import fs from "node:fs"; import dns from "node:dns/promises";
http.createServer(async (q, r) => {
  const look = async (n) => { try { return (await dns.lookup(n)).address; } catch { return "no"; } };
  const get = async (u) => { try { return (await fetch(u, { signal: AbortSignal.timeout(5000) })).status; } catch { return "no"; } };
  const net = [await look("site.test"), await look("router.test"), await get("https://router.test/"), await get("http://127.0.0.1:" + OTHER + "/")];
  let b = ""; for await (const c of q) b += c;
  if (q.method === "POST") fs.writeFileSync("content.txt", b);
  r.setHeader("content-type", "application/json"); r.end(JSON.stringify({ net, url: q.url, home: fs.existsSync(process.env.OWNER), up: fs.existsSync("../secret.txt") }));
}).listen(process.env.CONTROL_SOCKET);
"""


class ControlPageTests(unittest.TestCase):
    def project(self, td, script="node control/server.mjs", text=PROGRAM, other=1):
        ws = Path(td) / "p"
        (ws / "web/control").mkdir(parents=True)
        (ws / "secret.txt").write_text("x")
        (ws / "web/package.json").write_text(json.dumps({"scripts": {"control": script}}))
        (ws / "web/control/server.mjs").write_text(text.replace("process.env.OWNER", json.dumps(td)).replace("OTHER", str(other)))
        return ws

    def test_only_a_plain_node_program_of_the_project_is_started(self):
        for script, ok in (("node control/server.mjs", True), ("node control/server.mjs; rm -rf /", False), ("node ../x.mjs", False), ("node /etc/x.mjs", False),
                           ("bash x.sh", False), ("node missing.mjs", False), ("", False)):
            with tempfile.TemporaryDirectory() as td:
                self.assertEqual(control_page.program(self.project(td, script)) is not None, ok, script)

    def check_page_isolation(self, public_dns):
        real, homes = socket.getaddrinfo, {"site.test": "93.184.215.14", "router.test": "192.168.1.1"}

        def names(host, *more, **also):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (homes[host], 443))] if host in homes else real(host, *more, **also)

        with tempfile.TemporaryDirectory() as td, socket.create_server(("127.0.0.1", 0)) as mine, mock.patch.object(socket, "getaddrinfo", names):
            ws = self.project(td, other=mine.getsockname()[1])
            url = control_page.show("k", ws)["url"]
            try:
                self.assertEqual(control_page.show("k", ws)["url"], url)
                at = url.split("/")[2]

                def ask(method="GET", **headers):
                    c = http.client.HTTPConnection("127.0.0.1", int(at.split(":")[1]), timeout=20)
                    c.request(method, "/api/state?x=1", body="new" if method == "POST" else None, headers={"Host": at, **{k.replace("_", "-"): v for k, v in headers.items()}})
                    r = c.getresponse()
                    return r.status, r.read(), r.getheader("Content-Security-Policy")

                status, body, rules = ask()
                self.assertEqual((status, json.loads(body)), (200, {"net": [public_dns, "no", "no", "no"], "url": "/api/state?x=1", "home": False, "up": False}))
                self.assertIn("connect-src 'self'", rules)
                self.assertEqual(ask(Host="evil.example")[0], 403)
                self.assertEqual(ask("POST")[0], 403)
                self.assertEqual(ask("POST", Origin="http://localhost:1")[0], 403)
                self.assertEqual(ask(Sec_Fetch_Site="cross-site")[0], 403)
                self.assertFalse((ws / "web/content.txt").exists())
                self.assertEqual(ask("POST", Origin=f"http://{at}")[0], 200)
                self.assertEqual((ws / "web/content.txt").read_text(), "new")
            finally:
                self.assertEqual(control_page.stop_all(), ["k"])

    @unittest.skipUnless(web_build.find_node() and web_build.find_node().major >= 24, "needs Node.js 24 or newer and bubblewrap for internet access")
    def test_it_has_the_internet_but_nothing_of_this_computer_and_answers_only_its_own_page(self):
        self.check_page_isolation("93.184.215.14")

    @unittest.skipUnless(web_build.find_node(), "needs Node.js and bubblewrap")
    def test_older_node_has_no_internet_and_remains_isolated(self):
        node = web_build.find_node()
        # Use the installed binary while exercising the fail-closed path for older Node versions.
        with mock.patch.object(web_build, "find_node", return_value=replace(node, major=min(23, node.major))):
            self.check_page_isolation("no")

    @unittest.skipUnless(web_build.find_node(), "needs Node.js and bubblewrap")
    def test_a_program_that_breaks_says_why(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIn("no such thing", control_page.show("k", self.project(td, text='throw new Error("no such thing")'))["problem"])
            self.assertEqual(control_page.show("k", Path(td) / "nothing"), {})


if __name__ == "__main__":
    unittest.main()
