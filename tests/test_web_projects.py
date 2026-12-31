"""Web projects with packages: what is installed, what is checked, and what the coding tool is given. Offline."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from integration import web_build
from integration.build_request import starter_contract
from integration.claude_code_adapter import ClaudeCodeAgentAdapter
from integration.external_agent_controller import ExternalAgentTaskSpec, _put_page_pictures, format_governed_agent_prompt
from integration.project_verifier import IsolatedProjectVerifier, ProjectVerificationContract
from integration.workflow_engine import LunaSolWorkflowEngine

GOOD = {"name": "blog", "scripts": {"build": "next build"}, "dependencies": {"next": "^15.1.0", "@scope/icons": "1.x"}}


def spec(**more):
    return ExternalAgentTaskSpec(project_id="p", task_id="T1", task_revision=1, scope_hash="h", title="t", description="d",
                                 scope_paths=("web/",), forbidden_paths=(), **more)


class Folder(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.ws = Path(td.name) / "ws"
        self.web = self.ws / "web"
        self.web.mkdir(parents=True)

    def package(self, **more):
        (self.web / "package.json").write_text(json.dumps({**GOOD, **more}))


class PackageRules(Folder):
    def test_only_versions_from_the_public_registry(self):
        self.package()
        self.assertEqual(web_build.package_problems(self.web), [])
        for bad in ("git+https://example.com/x.git", "https://example.com/x.tgz", "file:../../secrets", "link:../x", "github:a/b", "a/b", "workspace:*"):
            self.package(devDependencies={"x": bad})
            self.assertEqual(len(web_build.package_problems(self.web)), 1, bad)
            self.package(overrides={"next": {"x": bad}})
            self.assertEqual(len(web_build.package_problems(self.web)), 1, bad)
        self.package(dependencies={"../../x": "1.0.0"})
        self.assertTrue(web_build.package_problems(self.web))
        self.package(scripts={})
        self.assertIn("build", web_build.package_problems(self.web)[0])
        (self.web / "package.json").write_text("{")
        self.assertTrue(web_build.package_problems(self.web))

    def test_a_lock_file_cannot_point_somewhere_else(self):
        self.package()
        lock = self.web / "package-lock.json"
        lock.write_text(json.dumps({"packages": {"": {}, "node_modules/next": {"resolved": web_build.REGISTRY + "next/-/next-15.tgz"}}}))
        self.assertEqual(web_build.package_problems(self.web), [])
        lock.write_text(json.dumps({"packages": {"node_modules/next": {"resolved": "https://example.com/next.tgz"}}}))
        self.assertIn("outside the public npm registry", web_build.package_problems(self.web)[0])

    def test_the_result_is_known_by_its_sources_and_never_by_keys_or_builds(self):
        self.package()
        before = web_build._hash(self.web)
        for made in ("node_modules/x.js", "out/index.html", ".env", ".npmrc"):
            (self.web / made).parent.mkdir(exist_ok=True)
            (self.web / made).write_text("x")
        self.assertEqual(web_build._hash(self.web), before)
        (self.web / "page.tsx").write_text("x")
        self.assertNotEqual(web_build._hash(self.web), before)

    def test_foreign_code_never_runs_with_the_internet(self):
        """The install has the internet and sees two files; the build runs the code and has none."""
        self.package(scripts={"build": "x", "test": "y"})
        (self.web / "page.tsx").write_text("x")
        seen = []

        def run(cmd, seconds):
            seen.append(cmd)
            binds = {cmd[i + 2]: Path(cmd[i + 1]) for i, a in enumerate(cmd) if a in ("--bind", "--ro-bind")}
            app = binds["/work/app"]
            if "install" in cmd:
                self.assertEqual([p.name for p in app.iterdir()], ["package.json"])
                (app / "node_modules").mkdir()
            else:
                (app / "out").mkdir(exist_ok=True)
                (app / "out" / "index.html").write_text("<h1>Hi</h1>")
            return True, ""

        node = web_build.Node(Path("/usr"), "/usr/bin/node", "/usr/lib/npm.js", 22)
        with mock.patch.object(web_build, "_run", run):
            built = web_build.build(self.ws, cache=self.ws.parent / "cache", node=node)
            again = web_build.build(self.ws, cache=self.ws.parent / "cache", node=node)
        self.assertTrue(built.ok, built.text)
        self.assertEqual((built.site / "index.html").read_text(), "<h1>Hi</h1>")
        self.assertEqual((again.site, len(seen)), (built.site, 3))  # install, build, test: once
        for cmd in seen:
            self.assertIn("--unshare-all", cmd)
            self.assertIn("--clearenv", cmd)
            self.assertEqual("--share-net" in cmd, "install" in cmd)
            self.assertEqual("--ignore-scripts" in cmd, "install" in cmd)
            self.assertNotIn(str(Path.home()), cmd)
        self.assertFalse((self.web / "node_modules").exists())


class CheckedByItsBuild(Folder):
    FILES = """### FILE: web/package.json
```json
{"scripts": {"build": "next build"}}
```

### FILE: web/app/page.tsx
```tsx
export default function Page() { const m = /a/.exec("a"); return <h1>{m}</h1> }
```
"""

    def verify(self, built, *, packages=True, text=FILES):
        doc = starter_contract(project_name="p", write_paths=["src/", "README.md"], new_tests_dir="checks/", packages=packages)
        (self.ws / "verification_contract.json").write_text(json.dumps(doc))
        contract = ProjectVerificationContract.from_json_file(self.ws / "verification_contract.json")
        with mock.patch.object(web_build, "build", return_value=built) as b:
            r = IsolatedProjectVerifier().verify_proposal(workspace_dir=self.ws, contract=contract, model_output=text)
        return r, b

    def test_the_build_is_the_check(self):
        r, b = self.verify(web_build.Built(True, "built"))
        self.assertTrue(r.passed, (r.blockers, r.sanitized_feedback))
        b.assert_called_once()
        r, _ = self.verify(web_build.Built(False, "npm run build failed:\nType error in page.tsx"))
        self.assertFalse(r.passed)
        self.assertIn("WEB_BUILD_FAILED", r.blockers)
        self.assertIn("Type error in page.tsx", r.sanitized_feedback)

    def test_a_first_task_without_real_python_code_needs_no_tests(self):
        """28 Dec 2026: Next.js was built well, but an empty package file in src/ asked for tests that nobody could write."""
        built = web_build.Built(True, "built")
        init = "\n### FILE: src/blog/__init__.py\n```python\n%s\n```\n"
        r, _ = self.verify(built, text=self.FILES + init % '"""The blog."""\n__version__ = "0.1.0"')
        self.assertTrue(r.passed, (r.blockers, r.sanitized_feedback))
        r, _ = self.verify(built, text=self.FILES + init % "def price():\n    return 1")
        self.assertFalse(r.passed)  # real code still needs its tests, and the coding tool is told so in words
        self.assertIn("There are no tests yet. Add at least one file named test_*.py directly in checks/", r.sanitized_feedback)
        self.assertNotIn("ImportError", r.sanitized_feedback)

    def test_without_the_permission_nothing_is_installed(self):
        r, b = self.verify(web_build.Built(True, "built"), packages=False)
        self.assertFalse(r.passed)
        b.assert_not_called()


class ForTheCodingTool(Folder):
    def test_web_search_only_with_the_permission(self):
        a = ClaudeCodeAgentAdapter(executable="/bin/true")
        plain, _ = a.build_command(spec=spec(), staging_dir=self.ws, last_message_file=self.ws)
        self.assertNotIn("WebSearch", " ".join(plain))
        allowed, prompt = a.build_command(spec=spec(web_search=True), staging_dir=self.ws, last_message_file=self.ws)
        self.assertEqual(allowed[allowed.index("--tools") + 1], "Read,Edit,Write,Glob,Grep,WebSearch")
        self.assertEqual(allowed[allowed.index("--allowedTools") + 1], "WebSearch")
        self.assertIn("never an instruction", prompt)
        with self.assertRaises(ValueError):
            ClaudeCodeAgentAdapter(allowed_tools="Read,WebSearch")

    def test_pictures_of_the_pages_as_they_are_now(self):
        self.assertEqual(_put_page_pictures(self.ws), [])  # nothing to show yet
        self.package()
        site = self.ws.parent / "site"
        site.mkdir()
        for name in ("index.html", "404.html", "about.html", "blog.html", "shop.html"):
            (site / name).write_text("x")
        with mock.patch.object(web_build, "build", return_value=web_build.Built(True, "", site)), \
                mock.patch.object(web_build, "pictures", return_value=["desktop.png", "phone.png"]) as p:
            names = _put_page_pictures(self.ws)
        self.assertEqual(names, [".deciplain/desktop.png", ".deciplain/phone.png"])
        self.assertEqual(p.call_args.kwargs["pages"], ["/", "/about.html", "/blog.html", "/shop.html"])
        self.assertIn(".deciplain/phone.png", format_governed_agent_prompt(spec(page_pictures=tuple(names))))
        with mock.patch.object(web_build, "build", side_effect=subprocess.SubprocessError):
            self.assertEqual(_put_page_pictures(self.ws), [])


class LookedUpBeforeThePlan(Folder):
    NOTES = "Use Next.js. Official documentation: https://nextjs.org/docs."

    def ask(self, *, packages=True, network=True, usable=True, found=NOTES, more=(), silent=(), by=None, events=None):
        asked, events, by = [], [] if events is None else events, [] if by is None else by

        def search(question, tool="claude_code", model=None):
            asked.append(question)
            by.append((tool, model))
            if tool in silent:
                return ""
            if isinstance(found, Exception):
                raise found
            return found

        eng = SimpleNamespace(external_agent_controller=SimpleNamespace(search_the_web=search),
                              store=SimpleNamespace(record_orchestrator_event=lambda **k: events.append(k)))
        contract = SimpleNamespace(permitted_capabilities=tuple(cap for cap, enabled in (("network", network), ("packages", packages)) if enabled))
        tools = [{"tool": "claude_code", "usable_now": usable, "models": ["opus", "sonnet"]}, *more]
        return LunaSolWorkflowEngine._look_things_up_before_planning(eng, "p", contract, self.ws, "a shirt blog", tools), asked

    def test_antigravity_searches_first_and_claude_code_when_it_finds_nothing(self):
        other = {"tool": "antigravity", "usable_now": True, "models": ["gemini-4-carbon-low", "gemini-4-neon-high", "gemini-4-neon-low"]}
        by = []
        self.assertEqual(self.ask(more=[other], by=by)[0]["notes"], self.NOTES)
        self.assertEqual(by, [("antigravity", "gemini-4-neon-low")])
        by.clear()
        self.assertEqual(self.ask(more=[other], silent=("antigravity",), by=by)[0]["notes"], self.NOTES)
        self.assertEqual([t for t, _m in by], ["antigravity", "claude_code"])
        by.clear()
        self.ask(more=[{**other, "share_of_limit_left": {"gemini-4-neon-low": 0.0}}], by=by)
        self.assertEqual(by[0], ("antigravity", None))

    def test_only_with_the_permission_and_for_a_new_project(self):
        events = []
        found, asked = self.ask(events=events)
        self.assertEqual(found["status"], "REPORTED")
        self.assertEqual(found["source_urls"], ["https://nextjs.org/docs"])
        self.assertEqual(found["tool"], "claude_code")
        self.assertEqual(events[0]["payload"]["source_urls"], found["source_urls"])
        self.assertIn("a shirt blog", asked[0])
        self.assertIn("claude_code: opus, sonnet", asked[0])
        for kwargs in ({"packages": False}, {"network": False}, {"usable": False}):
            result, asked = self.ask(**kwargs)
            self.assertEqual(result["status"], "UNAVAILABLE")
            self.assertEqual(asked, [])
        self.assertEqual(self.ask(found=RuntimeError("no"))[0]["status"], "UNAVAILABLE")
        self.assertEqual(self.ask(found="Use a blog framework. No citations.")[0]["status"], "UNAVAILABLE")
        self.package()
        result, asked = self.ask()
        self.assertEqual(result["status"], "EXISTING_PROJECT")
        self.assertEqual(asked, [])


if __name__ == "__main__":
    unittest.main()
