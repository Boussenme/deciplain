"""The "Build this" button, honest "free" prices, public role names and what the coding-tools step can say. Offline."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from integration.deciplain_home import contract_path
from integration.build_request import APPROVE_BUILD_ACTION, inspect_folder, starter_contract
from integration.live_floodgate_transport import build_workflow_prompts
from integration.project_verifier import ProjectVerificationContract
from integration.provider_adapters import OpenAIChatAdapter
from integration.role_names import with_public_names
from integration.runtime_config import _model_extras
from integration.work_backlog import WorkBacklog
from integration.workflow_engine import validate_sol_plan
from test_phase4f_option_a_simplification import _get_step_up, _make_offline_client

API = "/api/orchestrator/projects/shop"


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class BuildButtonTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.ws = Path(td.name) / "shop"
        self.ws.mkdir()
        self.client, self.rt, self.store, _dir, self.headers = _make_offline_client(
            Path(td.name), self.ws, project_id="shop", read_only_workspace=True
        )

    def setup_info(self):
        r = self.client.get(f"{API}/build-setup", headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def allow_changes(self, **extra):
        step = _get_step_up(self.client, self.headers, "configure_workspace_access", "shop")
        return self.client.post(f"{API}/workspace-access", headers=self.headers, json={
            "read_only_workspace": False, "create_default_contract": True, "allowed_write_paths": ["src/"], "step_up": step, **extra})

    def build(self, text, *, confirmed_text=None):
        step = _get_step_up(self.client, self.headers, APPROVE_BUILD_ACTION, f"shop:{_sha(confirmed_text or text)}")
        return self.client.post(f"{API}/build-requests", headers=self.headers, json={"text": text, "step_up": step})

    def test_setup_of_an_empty_folder_reads_and_changes_nothing(self):
        info = self.setup_info()
        self.assertTrue(info["folder"]["folder_empty"] and info["read_only_workspace"])
        self.assertIsNone(info["contract"])
        self.assertEqual(info["permission"]["mode"], "GRANT")
        self.assertIn("oneshot", info["permission"]["actions"])
        self.assertEqual(list(self.ws.iterdir()), [])
        self.assertTrue(self.rt.registry.resolve_project("shop").read_only_workspace)

    def test_architect_tests_get_their_own_folder_and_the_owner_s_tests_stay_protected(self):
        self.assertEqual(self.allow_changes(architect_writes_tests=True).status_code, 200)
        c = ProjectVerificationContract.from_json_file(contract_path(self.ws))
        self.assertEqual(list(c.allowed_write_paths), ["src/", "tests/"])
        self.assertEqual([list(x) for x in c.test_commands], [["python3", "-m", "unittest", "discover", "-s", "tests", "-v"]])
        self.assertEqual(list(self.ws.iterdir()), [])  # the rules are in Deciplain's own place, not in the project
        self.assertFalse(c.path_is_permitted("verification_contract.json")[0])
        self.assertTrue(any("tests/" in x for x in c.acceptance_criteria))
        (self.ws / "tests").mkdir()  # a folder with that name that is there already is the owner's
        self.assertEqual(inspect_folder(self.ws)["new_tests_dir"], "checks/")
        c = starter_contract(project_name="p", write_paths=["src/"], new_tests_dir="checks/")
        self.assertIn("tests/", c["forbidden_paths"])

    def test_a_folder_with_tests_keeps_being_checked_with_them(self):
        (self.ws / "tests").mkdir()
        (self.ws / "tests" / "test_a.py").write_text("", encoding="utf-8")
        r = self.allow_changes(architect_writes_tests=True)
        self.assertEqual(r.status_code, 400)
        self.assertIn("OWNER_TESTS_EXIST", r.text)
        self.assertFalse(contract_path(self.ws).exists())
        self.assertTrue(self.rt.registry.resolve_project("shop").read_only_workspace)

    def test_a_build_needs_a_confirmation_of_exactly_this_text(self):
        r = self.client.post(f"{API}/build-requests", headers=self.headers, json={"text": "Make a page"})
        self.assertEqual(r.status_code, 403, r.text)
        self.assertEqual(self.build("Delete everything", confirmed_text="Make a page").status_code, 403)
        self.assertNotIn("Delete", self.store.get_project("shop")["objective"])
        self.assertEqual(self.build("   ").status_code, 400)

    def test_first_build_is_the_objective_and_later_ones_are_queued_once(self):
        r = self.build("Make a page")
        self.assertEqual((r.status_code, r.json()["recorded_as"]), (200, "objective"), r.text)
        self.assertEqual(self.store.get_project("shop")["objective"], "Make a page")
        self.assertEqual(WorkBacklog(self.store).list("shop"), [])
        with mock.patch.object(type(self.store), "list_tasks", return_value=[{"task_id": "T1"}]):
            first, again = self.build("Add a search box").json(), self.build("Add a search box").json()
        self.assertEqual((first["recorded_as"], again["recorded_as"]), ("queued", "already_queued"))
        items = WorkBacklog(self.store).list("shop")
        self.assertEqual([(i["title"], i["source"], i["approval"]["provenance"]) for i in items],
                         [("Add a search box", "chat", "OWNER_BUILD_BUTTON")])

    def test_folder_inspection_suggests_code_folders_only(self):
        for rel in ("app/main.py", "node_modules/x/i.js", ".git/config", "tests/test_a.py", "notes/a.txt", "run.py", "checks/old.txt"):
            p = self.ws / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x", encoding="utf-8")
        info = inspect_folder(self.ws)
        self.assertEqual(info["suggested_write_paths"], ["app/", "run.py"])
        self.assertEqual(info["new_tests_dir"], "deciplain_checks/")
        self.assertTrue(info["has_python_tests"] and not info["folder_empty"])


class PlanTextTests(unittest.TestCase):
    TASK = {"task_id": "T1", "title": "t", "description": "d", "assigned_role": "sol", "dependencies": [], "scope_paths": ["src/a.py"]}

    def setUp(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "verification_contract.json"
            p.write_text(json.dumps({"project_name": "p", "allowed_write_paths": ["src/"], "forbidden_paths": ["tests/"],
                                     "acceptance_criteria": ["ok"], "test_commands": [["python3", "-m", "unittest"]]}), encoding="utf-8")
            self.CONTRACT = ProjectVerificationContract.from_json_file(p)

    def check(self, doc, wrap="{}"):
        return validate_sol_plan(wrap.replace("{}", json.dumps(doc)), self.CONTRACT)

    def test_words_around_the_plan_do_not_matter_but_its_rules_do(self):
        around = "Here is the plan:\n```json\n{}\n```\nGood luck!"
        self.assertTrue(self.check({"tasks": [self.TASK]})[0])
        self.assertTrue(self.check({"tasks": [self.TASK]}, around)[0])
        self.assertFalse(self.check({"tasks": [{**self.TASK, "scope_paths": ["tests/a.py"]}]}, around)[0])
        self.assertFalse(self.check({"tasks": [self.TASK], "auto_approve_human_gates": True}, around)[0])
        self.assertIn("PLAN_JSON_INVALID", validate_sol_plan("First write it, then test it.", self.CONTRACT)[2][0])


class FreePriceTests(unittest.TestCase):
    def test_a_price_per_request_is_not_free(self):
        doc = {"data": [{"id": "music", "pricing": {"prompt": "0", "completion": "0", "request": "0.1"}},
                        {"id": "chat:free", "pricing": {"prompt": "0", "completion": "0", "request": "0"}}]}
        music, chat = OpenAIChatAdapter().parse_models(doc)
        self.assertEqual(music.pricing["per_request"], "0.1")
        self.assertNotIn("per_request", chat.pricing)
        cost = lambda m, **k: _model_extras({"model_id": m.model_id, "pricing": m.pricing, **k}, {})["cost_class"]
        self.assertEqual((cost(music), cost(chat)), ("paid", "free"))
        self.assertEqual(cost(music, cost_class="free"), "paid")

    def test_the_provider_s_price_beats_a_free_label_but_not_a_free_provider(self):
        listed = {"input_per_mtok": "2", "output_per_mtok": "8", "source": "provider_listed"}
        self.assertEqual(_model_extras({"model_id": "m", "cost_class": "free", "pricing": listed}, {})["cost_class"], "paid")
        self.assertEqual(_model_extras({"model_id": "m", "pricing": listed}, {"billing": "none"})["cost_class"], "free")
        self.assertEqual(_model_extras({"model_id": "m", "cost_class": "free"}, {})["cost_class"], "free")


class NameTests(unittest.TestCase):
    def test_handoff_notes_use_the_public_names(self):
        self.assertEqual(with_public_names("Sol should design it; Luna (Guide) asks. The Architect (Sol) solves solar tasks."),
                         "Architect should design it; Guide asks. The Architect solves solar tasks.")

    def test_the_architect_points_to_the_button_in_chat_only(self):
        ask = lambda role, turn: build_workflow_prompts(role=role, turn_type=turn, task_id=None, prompt_payload={"owner_message": "x"})[0]
        self.assertIn("Build this", ask("sol", "conversation"))
        self.assertNotIn("Build this", ask("sol", "plan"))


if __name__ == "__main__":
    unittest.main()
