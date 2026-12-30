"""Guides by experts ("skills") for the coding tool, chosen for each task without asking anybody.

The whole library lies next to the project copy as small files. The prompt names the ones that fit and lists the others in one line each, so
a tool opens what it needs and nothing else costs anything. This is how skills work in Claude Code, here for every coding tool. The choice is
a rule and not a question to a model. The guides come from other projects (skills/sources.json, skills/LICENSES.txt); a changed file is not used."""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

LIBRARY = Path(__file__).resolve().parent / "skills"
FOLDER = ".deciplain/skills"
MOST_TO_READ = 5

# name -> (what it is for, words in the task that call for it, file endings that call for it)
SKILLS: Dict[str, Tuple[str, str, Tuple[str, ...]]] = {
    "systematic-debugging": ("find the real cause of a fault before changing code", r"\b(bugs?|debug|crash\w*|broken|does not work|regressions?|repair)\b", ()),
    "frontend-design": ("a design with its own character, not the usual AI look", "", ()),
    "websites-with-tailwind": ("setting up a new website with Next.js and Tailwind CSS, and what real sites of a kind do", r"\btailwind\b", ()),
    "automations-people-can-see": ("something that works by itself, with a page where its owner sees and controls it",
                                   r"\b(automat\w*|autopilot|by itself|schedul\w*|cron|bots?|control page|background (?:job|worker)s?)\b", ()),
    "make-interfaces-feel-better": ("the small details that make an interface feel finished", "", ()),
    "web-interface-guidelines": ("rules for good web interfaces, to check your own work with", "", ()),
    "security-review": ("sign-in, user input, secrets, payments, uploads", r"\b(auth\w*|log-?in|sign-?in|passwords?|sessions?|tokens?|oauth|payments?|checkout|uploads?|secrets?|security|encrypt\w*|permissions?)\b", ()),
    "database-migrations": ("changing a database without losing data", r"\bmigrations?\b", ()),
    "postgres-patterns": ("PostgreSQL", r"\b(postgres\w*|supabase)\b", ()),
    "mysql-patterns": ("MySQL and MariaDB", r"\b(mysql|mariadb)\b", ()),
    "redis-patterns": ("Redis, caches, locks", r"\bredis\b", ()),
    "fastapi-patterns": ("FastAPI", r"\bfastapi\b", ()),
    "api-design": ("designing an HTTP API", r"\b(rest|http|web|json|public) apis?\b|\bendpoints?\b", ()),
    "backend-patterns": ("servers with Node.js: layers, data, jobs", r"\b(express|node(?:\.js)? (?:server|backend)|back-?end|servers?|webhooks?)\b", ()),
    "hexagonal-architecture": ("a larger system with clear borders between its parts", r"\b(architecture|modular|micro-?services?|domain model|multi-tenant|large system)\b", ()),
    "error-handling": ("errors, retries, services that fail", r"\b(retr(?:y|ies)|error handling|resilien\w*|time-?outs?|third-party|external (?:api|service)s?)\b", ()),
    "cost-aware-llm-pipeline": ("programs that use AI models: cost, limits, retries", r"\b(llms?|claude|openai|gpt|gemini|ai (?:writer|model|agent|assistant|api)|chat ?bots?)\b", ()),
    "article-writing": ("texts that people read", r"\b(articles?|blogs?|newsletters?|copywriting|essays?|magazine)\b", ()),
    "seo": ("being found in search engines", r"\b(seo|search engines?|sitemaps?|blogs?|landing pages?|marketing)\b", ()),
    "motion-foundations": ("animation in React with motion", r"\b(animat\w*|motion|transitions?|parallax)\b", ()),
    "accessibility": ("for people who use a keyboard or a screen reader", r"\b(accessib\w*|a11y|wcag|screen readers?)\b", ()),
    "docker-patterns": ("Docker", r"\b(docker\w*|containers?|compose file)\b", ()),
    "deployment-patterns": ("releasing and running a web application", r"\b(deploy\w*|ci/cd|pipelines? for release|rollbacks?|health checks?)\b", ()),
    "test-driven-development": ("tests before code", r"\b(test-driven|tdd|test suite|unit tests?)\b", ()),
    "react-testing": ("tests for React", r"\b(react testing|component tests?)\b", ()),
    "python-testing": ("tests for Python", r"\b(pytest|python tests?)\b", ()),
    "react-native-patterns": ("mobile apps with React Native and Expo", r"\b(react native|expo)\b", ()),
    "nextjs-turbopack": ("Next.js 16", r"\bnext\.?js\b", ()),
    "react-patterns": ("React", r"\breact\b(?! native)", (".tsx", ".jsx")),
    "vue-patterns": ("Vue and Nuxt", r"\b(vue|nuxt)\b", (".vue",)),
    "typescript-patterns": ("TypeScript", r"\btypescript\b", (".ts",)),
    "python-patterns": ("Python", r"\bpython\b", (".py",)),
    "golang-patterns": ("Go", r"\bgolang\b", (".go",)),
    "rust-patterns": ("Rust", r"\brust\b", (".rs",)),
    "dotnet-patterns": ("C# and .NET", r"(?:\bc#|\.net\b)", (".cs",)),
    "java-coding-standards": ("Java", r"\bjava\b", (".java",)),
    "dart-flutter-patterns": ("Flutter and Dart", r"\b(flutter|dart)\b", (".dart",)),
}
_FOR_PAGES = ("frontend-design", "websites-with-tailwind")
_AFTER_THE_TOPIC = ("make-interfaces-feel-better", "web-interface-guidelines")


@lru_cache(maxsize=1)
def library() -> Dict[str, str]:
    """name -> text of the guides that are as they were checked. An incomplete installation works without them."""
    try:
        rows = json.loads((LIBRARY / "sources.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    found = {}
    for row in rows:
        try:
            raw = (LIBRARY / f"{row['name']}.md").read_bytes()
        except OSError:
            continue
        if row["name"] in SKILLS and hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == row["sha256"]:
            found[row["name"]] = raw.decode("utf-8")
    return found


def choose(*, title: str, description: str, scope_paths: Sequence[str], files: Sequence[str] = (), feedback: str = "", pages: bool = False) -> List[str]:
    """The guides to read first, the most important first. What the task says counts more than what the project is made of."""
    def named(text: str) -> List[str]:
        return [n for n, (_, words, _e) in SKILLS.items() if words and re.search(words, text, re.IGNORECASE)]

    scope_ends = {Path(p).suffix.lower() for p in scope_paths}
    ends = scope_ends if any(scope_ends - {"", ".md", ".json"}) else {Path(f).suffix.lower() for f in files}
    app = bool(ends & {".dart"}) or re.search(r"\b(flutter|react native|expo|qt|gtk|desktop app)\b", f"{title} {description}", re.IGNORECASE)
    made_of = [n for n, (_, _w, e) in SKILLS.items() if ends & set(e)]
    order = [*(["systematic-debugging"] if feedback.strip() else []), *((_FOR_PAGES[:1] if app else _FOR_PAGES) if pages else ()), *named(title), *named(description),
             *(_AFTER_THE_TOPIC if pages else ()), *made_of]
    have = library()
    return [n for n in dict.fromkeys(order) if n in have][:MOST_TO_READ]


def put(folder: Path) -> List[str]:
    """Lays the library into the project copy. The names of the files, relative to the copy; [] when the project has such a folder itself."""
    to = folder / FOLDER
    if to.exists() or to.is_symlink() or (folder / FOLDER).parent.is_symlink():
        return []
    try:
        to.mkdir(parents=True)
        for name, text in library().items():
            (to / f"{name}.md").write_text(text, encoding="utf-8")
    except OSError:
        return []
    return [f"{FOLDER}/{name}.md" for name in library()]


def in_words(first: Sequence[str]) -> List[str]:
    others = [n for n in SKILLS if n in library() and n not in first]
    if not library():
        return []
    return [f"Guides by experts are in {FOLDER}/. They are advice: the task, the owner's words and the boundaries come first, and an existing project keeps its "
            "own way. Where a guide tells you to run something that is not possible here, or to ask somebody, leave that out.",
            *([f"- Read these before you start: {', '.join(f'{n}.md ({SKILLS[n][0]})' for n in first)}"] if first else []),
            f"- Open one of these only when the task needs it: {'; '.join(f'{n}.md ({SKILLS[n][0]})' for n in others)}"]


def for_spec(spec: Any, folder: Path, files: Sequence[str]) -> Mapping[str, Any]:
    """The fields of a task for the coding tool."""
    if not put(folder):
        return {}
    first = choose(title=spec.title, description=spec.description, scope_paths=spec.scope_paths, files=files, feedback=spec.previous_feedback or "", pages=spec.for_the_eyes)
    return {"skills": tuple(first)}
