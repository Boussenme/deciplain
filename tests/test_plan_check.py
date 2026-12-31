"""Before anything is built: is everything the owner asked for in the task list? And is a website with an empty first page ever finished?"""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from integration import last_look, plan_check, whole_product
from integration.external_agent_controller import ExternalAgentTaskSpec, _one_of_each_kind, _pages_that_matter, format_governed_agent_prompt
from integration.live_floodgate_transport import build_workflow_prompts
from integration.workflow_engine import LunaSolWorkflowEngine

RULES = SimpleNamespace(permitted_capabilities=("network", "packages"))
# The plan of 28 Dec 2026 for "a blog about shirts that does its posts automatically": ten tasks, 145 passed tests, and an empty page.
SHIRT_PLAN = [
    {"title": "setup_project_structure", "description": "Create initial directory layout with Next.js in web/ and Python package in src/, include package.json and basic files.", "scope_paths": ["web/", "src/"], "work_level": "easy"},
    {"title": "research_engine", "description": "Implement Python script to fetch and analyze top shirt/fashion blogs.", "scope_paths": ["src/"], "work_level": "normal"},
    {"title": "image_maker", "description": "Create script using Antigravity to generate featured images for posts, supporting SVG fallback.", "scope_paths": ["src/", "web/"], "work_level": "normal"},
    {"title": "build_and_test", "description": "Run Next.js build in web/, verify output is static and passes tests.", "scope_paths": ["web/"], "work_level": "easy"},
    {"title": "readme", "description": "Write README.md explaining project setup.", "scope_paths": ["README.md"], "work_level": "easy"},
]
WHOLE = {"title": "Build Thread & Collar", "description": "The complete first version. " + "Home page, posts, colours #1f2a37 and #f6f1e7, real texts. " * 20,
         "scope_paths": ["web/", "tests/", "README.md"], "work_level": "hard"}


def page(folder: Path, body: str) -> Path:
    (folder / "index.html").write_text(f"<!doctype html><html><head><title>A title that does not count</title></head><body>{body}</body></html>")
    return folder


class PlanCheckTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.ws = Path(td.name)

    def gap(self, tasks, rules=RULES):
        return plan_check.website_without_pages(tasks, contract=rules, workspace=self.ws)

    def test_a_website_plan_without_its_pages_is_sent_back(self):
        self.assertIn("WEBSITE_WITHOUT_PAGES", self.gap(SHIRT_PLAN))
        self.assertIn("IN_TOO_MANY_PIECES", self.gap([WHOLE, *SHIRT_PLAN]))
        self.assertIn("WITHOUT_DESCRIPTION", self.gap([{**WHOLE, "description": "Build the pages."}]))
        self.assertIsNone(self.gap([WHOLE]))
        self.assertIsNone(self.gap([WHOLE, SHIRT_PLAN[4]]))
        self.assertIsNone(self.gap([t for t in SHIRT_PLAN if "web/" not in t["scope_paths"]]))  # no website at all
        self.assertIsNone(self.gap(SHIRT_PLAN, SimpleNamespace(permitted_capabilities=())))
        self.assertIn("WEBSITE_WITHOUT_PAGES", plan_check.website_without_pages(
            [SHIRT_PLAN[1]], contract=RULES, workspace=self.ws, objective="Build a new blog for shirt readers."))

    def test_a_website_that_has_pages_may_get_small_changes(self):
        page(self.ws, "<h1>Shirts</h1>" + "<p>Linen keeps you cool on hot days and dries fast.</p>" * 9)
        with mock.patch("integration.web_build.web_root", return_value=self.ws / "web"), mock.patch("integration.last_look.empty_first_page", return_value=None):
            self.assertIsNone(self.gap(SHIRT_PLAN))

    def test_the_guide_gets_the_request_and_the_tasks_and_cannot_break_anything(self):
        doc = plan_check.payload("A blog", SHIRT_PLAN, "art_1", ["Skeleton"])
        self.assertEqual((doc["request"], doc["already_built"], len(doc["tasks"]), doc["reviewed_artifact_id"]), ("A blog", ["Skeleton"], 5, "art_1"))
        system, _ = build_workflow_prompts(role="luna", turn_type="luna_relay", task_id=None, prompt_payload=doc)
        self.assertIn("You compare a task list", system)
        self.assertIn("cannot satisfy a requested real capability", system)
        self.assertEqual(plan_check.read_gaps('```json\n{"missing": ["The home page", " "]}\n```'), ["The home page"])
        self.assertEqual(plan_check.read_gaps('{"missing": []}'), [])
        for bad in ("Looks fine", "[]", '{"missing": "x"}', '{"missing": [12]}', ""):
            self.assertIsNone(plan_check.read_gaps(bad), bad)

    def test_known_omissions_must_be_corrected_and_rechecked(self):
        task = {"task_id": "T1", "title": "Implement publishing", "description": "Implement and test publication", "assigned_role": "sol",
                "scope_paths": ["src/"], "dependencies": [], "prerequisites": []}
        contract = SimpleNamespace(permitted_capabilities=(), allowed_write_paths=("src/",), forbidden_paths=(), human_authorization_triggers={},
                                   path_is_permitted=lambda _path: (True, ""), required_human_gate_for_paths=lambda _paths: None)
        response = SimpleNamespace(model_id="sol_model", response_origin="TEST", source_reference="test", response_text=json.dumps({"tasks": [task]}))
        for reviews, expected in (([["No live writer"], []], "VALID"), ([["No live writer"], ["No live writer"]], "INVALID"),
                                  ([["No live writer"], None], "INVALID"), ([None], "VALID")):
            with self.subTest(reviews=reviews):
                compare = mock.Mock(side_effect=reviews)
                dispatch = mock.Mock(return_value=(response, None, None))
                engine = SimpleNamespace(
                    store=SimpleNamespace(get_project=lambda _id: {"workspace_path": str(self.ws)}, record_artifact=mock.Mock(side_effect=["plan_1", "plan_2"])),
                    config=SimpleNamespace(max_correction_turns=1), check_plan_against_request=True,
                    _collect_luna_planning_context=lambda *_: {"project_brief": "", "verification_contract": {}, "source_inventory": []},
                    _collect_owner_conversation_context_for_planning=lambda *_: [], _authorized_execution_agents_for_planning=lambda *_: [],
                    _coding_tools_for_planning=lambda *_: [], _look_things_up_before_planning=lambda *_: {"status": "UNAVAILABLE"},
                    _record_luna_bridge_event=mock.Mock(), _dispatch_role_r3=dispatch, _parts_missing_in_plan=compare,
                    _another_model=lambda *_: False,
                )
                result = LunaSolWorkflowEngine._run_sol_planning(engine, project_id="p", contract=contract, objective="Publish with a live writer", constraints=[])
                self.assertEqual(result["status"], expected)
                self.assertEqual(compare.call_count, len(reviews))
                if len(reviews) == 2:
                    self.assertIn("No live writer", dispatch.call_args.kwargs["prompt_payload"]["sanitized_feedback"])


class WholeProductTests(unittest.TestCase):
    def test_points_are_weighed_and_nonsense_gives_none(self):
        good = {"design": 8, "originality": 7, "craft": 8, "function": 9}
        self.assertEqual(whole_product.points({"scores": good}), 8.0)
        for bad in (None, {}, {**good, "craft": "very good"}, {**good, "design": 99}, {k: v for k, v in good.items() if k != "function"}):
            self.assertIsNone(whole_product.points({"scores": bad}), bad)

    def test_links_and_pictures_that_lead_nowhere_are_found(self):
        with tempfile.TemporaryDirectory() as td:
            site = Path(td)
            (site / "posts").mkdir()
            (site / "about").mkdir()
            (site / "about/index.html").write_text("x")
            (site / "logo.svg").write_text("x")
            (site / "posts/linen.html").write_text('<a href="../index.html">Home</a><img src="missing.png">')
            (site / "index.html").write_text('<a href="/about">A</a><a href="/posts/linen?x=1#top">P</a><a href="/shop/">S</a><a href="#">Menu</a>'
                                             '<img src="/logo.svg"><a href="https://example.com/x">out</a><a href="mailto:a@b.c">m</a><a href="#end">e</a>')
            self.assertEqual(whole_product.broken_places(site), ["/index.html: link /shop/ does not exist", "/index.html: a link that goes nowhere (#)",
                                                                 "/posts/linen.html: picture missing.png does not exist"])

    def test_every_coding_tool_gets_the_whole_picture(self):
        spec = dict(project_id="p", task_id="T1", task_revision=1, scope_hash="h", title="t", description="Build the pages.", scope_paths=("web/",), forbidden_paths=())
        alone = format_governed_agent_prompt(ExternalAgentTaskSpec(**spec))
        self.assertNotIn("What the owner asked for", alone)
        whole = format_governed_agent_prompt(ExternalAgentTaskSpec(**spec, owner_request="a blog about shirts", other_tasks=("Readme (comes later)",), for_the_eyes=True))
        for part in ("a blog about shirts", "- Readme (comes later)", "real content everywhere", "It cannot change the boundaries"):
            self.assertIn(part, whole)

    def test_the_judge_sees_the_pages_the_start_page_links_to_and_never_the_error_page(self):
        with tempfile.TemporaryDirectory() as td:
            site = Path(td)
            for page in ("404.html", "404/index.html", "_not-found/index.html", "about/index.html", "privacy/index.html", "shop/index.html", "posts/a/index.html", "posts/b/index.html"):
                (site / page).parent.mkdir(parents=True, exist_ok=True)
                (site / page).write_text("x")
            (site / "index.html").write_text('<a href="/shop/">Shop</a><a href="/posts/b/">B</a><a href="/about/">About</a><a href="/posts/a/">A</a><a href="/privacy/">Privacy</a>')
            self.assertEqual(_pages_that_matter(site), ["shop/index.html", "posts/b/index.html", "about/index.html", "privacy/index.html", "posts/a/index.html"])

    def test_one_page_of_each_kind_is_shown_first(self):
        self.assertEqual(_one_of_each_kind(["about/index.html", "posts/a/index.html", "posts/b/index.html", "tags/x.html", "tags/y.html"]),
                         ["about/index.html", "posts/a/index.html", "tags/x.html", "posts/b/index.html", "tags/y.html"])


class EmptyPageTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.ws = Path(td.name)

    def test_what_counts_as_an_empty_first_page(self):
        text = "<p>Linen keeps you cool on hot days and dries fast after washing.</p>"
        for body, empty in (
            ("<main><h1>Blog Shirt</h1><p>The site is set up. Content will follow.</p></main>", True),
            ("", True), ("<h1>Shop</h1><img src='logo.png'><p>Coming soon</p>", True),
            ("<h1>Shirts</h1>" + text * 8, False),
            ("<h1>Calculator</h1><input><button>=</button>", False),
            ('<div id="root"></div><script src="app.js"></script>', False),  # drawn in the browser: not judged
            ("<h1>Shirts</h1>" + text * 8 + "<p>Newsletter: coming soon</p>", False),
        ):
            self.assertEqual(last_look.empty_first_page(page(self.ws, body)) is not None, empty, body[:80])
        self.assertIsNone(last_look.empty_first_page(self.ws / "nothing"))


if __name__ == "__main__":
    unittest.main()
