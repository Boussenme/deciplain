"""Checks both macOS sandboxes with the Python inside a built Deciplain.app. Used by CI after the app was built.

    Deciplain.app/Contents/Resources/python/bin/python3 -I -B -X utf8 packaging/macos/sandbox_test.py [--report FILE]

The other macOS checks run on the CI machine's own Python, so they cannot see a difference between that Python and the
one users get. This one stops unless it runs inside the app, on the app's own code:
  1. runs_inside_the_app;
  2. language_adds_no_variable: Python accepts the language the sandbox sets, so it adds no LC_CTYPE by itself, and
     text that is not English arrives unchanged;
  3. model_code_isolated and 4. coding_agents_isolated: Deciplain's own probes find nothing they can reach.
It also records (INFO, never a failure) which languages this Mac accepts and what the earlier setting C.UTF-8 does.
No model, agent or key is used."""
import argparse
import json
import locale
import platform
import sys
import tempfile
from pathlib import Path

RESULTS = []
_SEEN = r"""
import json, locale, os, sys
try: accepted = bool(locale.setlocale(locale.LC_CTYPE, ""))
except locale.Error: accepted = False
print(json.dumps({"env": sorted(os.environ), "lang": os.environ.get("LANG"), "accepted": accepted,
                  "files": sys.getfilesystemencoding(), "output": sys.stdout.encoding, "text": "caf\u00e9 \u6708"},
                 ensure_ascii=False))
"""


def check(name, fn, *, info=False):
    try:
        ok, detail = fn()
        status = "INFO" if info else "PASS" if ok else "FAIL"
    except Exception as exc:  # report, never stop
        status, detail = "INFO" if info else "FAIL", f"{type(exc).__name__}: {exc}"[:400]
    RESULTS.append({"check": name, "status": status, "detail": detail})
    print(f"{status} {name}: {detail}", flush=True)


def accepts(name):
    try:
        locale.setlocale(locale.LC_CTYPE, name)
        return True
    except locale.Error:
        return False
    finally:
        locale.setlocale(locale.LC_CTYPE, "C")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--report", default="macos_app_sandbox.json")
    a = ap.parse_args()
    from backend.platform_support import agent_sandbox, sandbox_macos

    def seen(env=None):
        with tempfile.TemporaryDirectory() as td:
            res = sandbox_macos.run([(td, "/work", False)], ["python3", "-I", "-c", _SEEN], 60, env=env)
        if res["returncode"] != 0:
            raise RuntimeError(f"exit {res['returncode']}: {res['stderr'][-300:]}")
        return json.loads(res["stdout"])

    def inside():
        resources = Path(sys.base_prefix).resolve().parent
        code = Path(sandbox_macos.__file__).resolve()
        ok = (resources.name == "Resources" and resources.parent.parent.suffix == ".app"
              and code.is_relative_to(resources / "app"))
        return ok, {"python": platform.python_version(), "python_in_app": resources.parent.parent.suffix == ".app",
                    "code_in_app": code.is_relative_to(resources / "app")}

    def language():
        s = seen()
        ok = ("LC_CTYPE" not in s["env"] and s["accepted"] and s["files"] == s["output"].lower() == "utf-8"
              and s["text"] == "caf\u00e9 \u6708")
        return ok, s

    def problems(found):
        return not found, found or "nothing reachable"

    def isolated():
        with tempfile.TemporaryDirectory() as td:
            return problems(sandbox_macos.isolation_problems(Path(td)))

    check("runs_inside_the_app", inside)
    check("language_adds_no_variable", language)
    check("model_code_isolated", isolated)
    check("coding_agents_isolated", lambda: problems(agent_sandbox.agent_isolation_problems()))
    check("languages_accepted", lambda: (True, {n: accepts(n) for n in ("en_US.UTF-8", "C.UTF-8", "UTF-8")}), info=True)
    check("earlier_setting", lambda: (True, {k: v for k, v in seen({"LANG": "C.UTF-8"}).items() if k != "text"}), info=True)
    passed = all(r["status"] != "FAIL" for r in RESULTS)
    Path(a.report).write_text(json.dumps({"tool": "deciplain-macos-app-sandbox", "macos": platform.mac_ver()[0],
                                          "machine": platform.machine(), "passed": passed, "results": RESULTS},
                                         indent=2), encoding="utf-8")
    print("Sandbox test " + ("PASSED" if passed else "FAILED"))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
