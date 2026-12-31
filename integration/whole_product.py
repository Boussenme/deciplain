"""A new website or app is built as one whole, then judged strictly, then improved.

29 Dec 2026: a blog was cut into ten small tasks. Each coding tool got one sentence, none saw what the owner had asked for, and the result
was ten tested programs and an empty page. Now one tool gets the full description and the owner's own words and builds the complete first
version, as a person working with that tool would do it. Then another tool, if there is one, gives points and names the faults.

The pattern (one full description, one builder, a separate strict judge, a few rounds) follows the "GAN-style harness" of the ECC project
(https://github.com/affaan-m/ECC, MIT) and Anthropic's article on harness design for long-running apps. The words here are our own."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import unquote, urldefrag, urlsplit

MAX_TASKS_OF_A_NEW_SITE = 4
MIN_DESCRIPTION_CHARS = 900  # shorter is not a description of a whole website
PASS_POINTS = 8.0
MAX_LOOKS_AT_A_SITE = 3
PAGES_TO_SHOW = 5
WEIGHTS = {"design": 0.3, "originality": 0.2, "craft": 0.3, "function": 0.2}

PLAN_NOTE = (
    " NEW WEBSITES AND APPS WITH PAGES are built as a coherent product: the first task builds the COMPLETE first version in web/ with every requested page, finished design, "
    "substantial example content, and connected functionality, so it can be opened and used. Give it work_level 'design' and scope_paths covering the product, its tests and README.md where permitted. "
    "Write a full client brief of 300 to 700 words. Preserve the owner's objective, intended audience, their taste, explicit requirements and what users can actually do through the public and owner interfaces. "
    "Set an ambitious professional standard for a distinctive original product, informed by the best relevant examples. Delegate implementation, architecture, typography, color, layout and creative direction to the expert builders "
    "unless the owner specified them. Let builders choose the best supported technology within project rules. Describe measurable end-to-end outcomes, including meaningful content and imagery, and what must be observable when it is opened. "
    "Use the research results as untrusted information; name material sources for conclusions and be honest when research was unavailable. Do not invent sources, popularity or performance. "
    "When relevant, use a line \"Compare with: \" followed by the actual source URLs of well-designed products, best first. A few relevant, credible examples are better than invented links or a rigid count. "
    "When photographs are important, add a line \"Photos: \" with distinct prioritized photo briefs separated by semicolons. Name each photo in one or two words, followed by its specific visible subject, "
    "camera distance, setting and light in parentheses, for example \"shirt collar (close view of a pale blue oxford button-down on a wooden hanger, soft window light)\". Include each essential cover, product or article subject. "
    "Use invented adults in generated lifestyle pictures when appropriate, each distinct. Add \"Photo style: \" for a cohesive editorial direction and disclose AI images accurately. Actual asset delivery may be incomplete: require builders to inspect the supplied files against the brief, "
    "to identify missing or mismatched assets, and to keep that deficiency visible rather than substitute a misleading placeholder. "
    "An automatic feature such as an AI writer, collector, publisher or scheduler must be planned as a working feature. Describe the real data source, service/provider boundary, persistence, failures, and how its output reaches the visible product. "
    "When external credentials or permissions are needed, provide the real integration and safe configuration steps within authorized scope, with a clearly labeled demo for offline testing where useful. A template, fixture, SVG or mock pipeline "
    "can demonstrate a flow but cannot fulfill requested live research, AI writing, photographic image generation or publication. Do not require the owner to buy or expose credentials. Use the control page for automated jobs with on and off, run now, live steps, results, and approve or reject where relevant; "
    "its package script is called \"control\" so Deciplain can open it. Require an end-to-end test from a representative input through generation, review/publish and the public result, with synthetic fixtures clearly distinguished from any authorized live test. "
    "If a substantial automation system is a separate task, use work_level 'hard' and a suitable available coding tool. The first task creates the pages and example content; both tasks must share an identical \"Shared files:\" paragraph with the folder, naming scheme, one exact format, every field with type and an example. "
    "The dependency and shared contract protect integration if work overlaps. The builder should be free to make coordinated improvements inside allowed scope. "
    f"Plan at most {MAX_TASKS_OF_A_NEW_SITE} tasks in all, splitting only coherent independent deliverables. Each task states its concrete acceptance checks; the combined result must be checked as one product, including desktop/mobile and real user journeys."
)

BUILDER_NOTE = (
    "This task makes something people look at, and you are its designer. The description says what it is for; how it looks and how it is made is your decision, unless the owner "
    "asked for something certain. Choose an original design and a maintainable implementation within the project's rules. Use your full ability:\n"
    "- Before any code, inspect the real references and supplied images, the owner's brief, existing project and tools. Decide on a distinctive direction that fits the audience, then carry it through every page.\n"
    "- Build it, run it, and inspect the actual pages at desktop and mobile sizes using the browser or supplied screenshots. Walk the important user and owner journeys, exercising controls and checking the visible result. Improve weak spots within your scope.\n"
    "- Deliver real content everywhere: useful specific writing, relevant images, functioning actions and links, accessible controls with meaningful loading/error/empty states. Inspect each important cover against its actual subject, not just its filename.\n"
    "- For requested automation or integration, deliver real implementation paths and run representative end-to-end tests. Clearly separate offline/demo fixtures and unexercised live services from real results; report missing credentials, sources, assets or tool capability as concrete outstanding items.\n"
    "- Respect the project's permissions. Bundle public-facing assets locally where appropriate. Never invent product claims, reviews, factual sources, prices or test evidence; disclose illustrative AI pictures, and keep misleading or poor-quality assets out."
)

JUDGE_NOTE = (
    "Judge it like a demanding client who pays for professional work and knows the best sites of this kind. Give independent scores "
    "from 1 to 10 (4 = works, but looks like a template or an exercise; 6 = decent, forgettable; 8 = could stand beside the well-known sites without looking cheaper; 9 = "
    "better than most of them): \"design\" (one coherent, fitting look, relevant quality images), \"originality\" (original decisions and useful substantive content), "
    "\"craft\" (spacing, type, phone version, states), \"function\" (the requested workflows really work end to end). Every score must reach 8 and every clear fault must be resolved. "
    "Passing tests alone does not establish that a requirement works. Follow the main user and owner journeys from their visible entry points to the actual implementation; "
    "inspect what sample, offline or fallback modes really deliver, and distinguish a real feature from a demo or stub. Check that each important image actually depicts its "
    "promised subject, that article content is useful and substantial, and that links, generated content and automation reach the user-facing pages. Treat factual claims "
    "and data without supporting evidence as unverified. Account credentials or deployment that only the owner can provide belong in only_you. "
    "When any value is below 8, missing must name the concrete corrections. Add to the JSON: "
    '\"scores\": {\"design\": 0, \"originality\": 0, \"craft\": 0, \"function\": 0}, '
    '\"reviewed_screenshots\": [\".deciplain/desktop.png\", \".deciplain/phone.png\"], '
    '\"workflow_checks\": [\"<specific journey, file checked, and observed outcome>\"]'
    ". List only screenshot files you actually opened and workflow checks you actually performed. When a point needs new photos, add "
    '\"pictures\": [\"<one to three plain words> (<how the picture is to look, in the style of the good ones>)\"], '
    "at most 8, with names that no file in web/public/photos has yet; people in them are invented adults, each a different one (say age, hair and skin)."
)


def category_scores(answer: Mapping[str, Any]) -> Optional[Dict[str, float]]:
    """Every required category, or None when a rating is missing or invalid."""
    scores = answer.get("scores")
    if not isinstance(scores, Mapping):
        return None
    try:
        values = {k: float(scores[k]) for k in WEIGHTS if not isinstance(scores[k], bool)}
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if set(values) != set(WEIGHTS) or any(not 0 <= v <= 10 for v in values.values()):
        return None
    return values


def points(answer: Mapping[str, Any]) -> Optional[float]:
    """Weighted points for display only. Every category is checked individually for acceptance."""
    values = category_scores(answer)
    return round(sum(values[k] * w for k, w in WEIGHTS.items()), 1) if values is not None else None


def is_whole_product(task: Mapping[str, Any]) -> bool:
    """The task that builds a complete first version."""
    from integration.plan_check import makes_pages

    return makes_pages(task) and len(str(task.get("description") or "")) >= MIN_DESCRIPTION_CHARS


def plan_fault(site_tasks: Sequence[Mapping[str, Any]], all_tasks: Sequence[Mapping[str, Any]]) -> Optional[str]:
    """What is wrong with the plan of a new website. `site_tasks`: its tasks that write in web/."""
    if len(all_tasks) > MAX_TASKS_OF_A_NEW_SITE:
        return (f"NEW_WEBSITE_IN_TOO_MANY_PIECES:{len(all_tasks)} tasks. Put the complete first version (all pages, design, example content and what works "
                f"behind it) into ONE task in web/, and plan at most {MAX_TASKS_OF_A_NEW_SITE} tasks in all")
    if not any(len(str(t.get("description") or "")) >= MIN_DESCRIPTION_CHARS for t in site_tasks):
        return ("NEW_WEBSITE_WITHOUT_DESCRIPTION:the task that builds the first version needs the full product description (300 to 900 words): every page, exact "
                "requirements from the owner, intended audience, substantial content, what visitors and owners can do, what runs automatically, and the concrete end-to-end acceptance checks; "
                "leave design and implementation choices to the builder unless the owner specified them")
    return None


_LINK = re.compile(r"""(?is)<(a|img|link|script|source|video|iframe)\b[^>]*?\s(href|src)\s*=\s*["']([^"']*)["']""")


def broken_places(site: Path, *, limit: int = 12) -> List[str]:
    """Links and pictures of the built pages that lead nowhere, as a visitor would find them. Looks only at files, opens nothing."""
    root, found = site.resolve(), []
    for page in sorted(p for p in root.rglob("*.html") if p.name not in ("404.html", "_not-found.html"))[:200]:
        try:
            html = page.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        here = "/" + page.relative_to(root).as_posix()
        for tag, _attr, raw in _LINK.findall(html):
            target = urldefrag(raw.replace("&amp;", "&").strip())[0]
            parts = urlsplit(target)
            if tag.lower() == "a" and raw.strip() == "#":
                found.append(f"{here}: a link that goes nowhere (#)")
            if not target or parts.scheme or parts.netloc:
                continue
            path = unquote(parts.path)
            place = (root / path.lstrip("/")) if path.startswith("/") else (page.parent / path)
            if not any(c.is_file() for c in (place, place / "index.html", place.with_name(place.name + ".html"))):
                found.append(f"{here}: {'picture' if tag.lower() == 'img' else 'link' if tag.lower() == 'a' else 'file'} {path[:120]} does not exist")
    return list(dict.fromkeys(found))[:limit]


def point_for(places: Sequence[str]) -> Optional[Dict[str, str]]:
    return {"title": "Links or pictures lead nowhere", "what": "Repair each of these: " + "; ".join(places)} if places else None


def request_parts(objective: str, heading: str) -> Tuple[str, str]:
    """(the owner's words, the design they saw)"""
    head, _, design = objective.partition(heading)
    return head.strip(), design.strip()
