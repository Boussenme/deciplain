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
    " NEW WEBSITES AND APPS WITH PAGES are built as one whole, not in small pieces: the first task builds the COMPLETE first version in web/, "
    "with every page, the finished design, real example content, and also what works behind it (data, links, and automatic jobs unless they are a second task, see below), so that it can be "
    "opened and used when that task is done. Give it work_level 'design' and the scope_paths web/, tests/ and README.md. The coding tool that gets it is an excellent designer and "
    "developer, better at this than you: it sees real sites, builds, tests and looks at its pages until they are good. Your description of 300 to 700 words is the order of a client, not "
    "a construction plan. Say WHAT it is for and what must be true in the end: the idea in one sentence and a name, if the owner gave none; who visits, what they want, and how they should "
    "feel; what a visitor and the owner can do; which content has to be there (its subjects, not its wording); what runs automatically and where its results appear; what is honest and "
    "what is forbidden; everything the owner said about it, also their taste, in their words; and by what one can see that it is good. Be ambitious: a visitor must not be able to tell it from "
    "the well-known sites of its kind. Do NOT decide how it looks or is made: no colours, no fonts, no layout, no list of sections, no sizes, no components, no file names, no steps, unless the owner asked for "
    "exactly that. The designer decides them and is judged by them. End the description with two lines of their own. \"Compare with: \" and the addresses of six well-designed real sites of the same kind, "
    "the best first. The coding tool sees the first three that open as pictures; very large ones often do not open for programs, so name smaller specialists too. \"Photos: \" and 10 to 16 pictures separated by semicolons, each as one or two plain English words that name "
    "the thing, then in brackets how it is to look: what exactly is seen, from where, on what, in which light (\"shirt collar (close view of a pale blue oxford button-down on "
    "a wooden hanger, soft window light)\"). Deciplain has them made or finds free ones before the coding tool starts, the first of your list first, because there may not be room for all: the large one for "
    "the first page, then one for each article or product, and some details. Where good sites of this kind show people with the thing (clothes that are worn, a table with guests), a third of the pictures do so too, the large first one among them: invented adults, never a real or named person, and each a different one, so say their age, hair and skin in the brackets. "
    "Let places, distances and light differ, as in a magazine with a budget. A third line \"Photo style: \" says in a few words what they share. The site says openly where its pictures are made with AI. What works by itself (a writer, a collector, a schedule) gets a control page for the owner, as the task's guide describes it: on and off, "
    "run now, live steps, results, approve or reject; a command alone is not enough. Its package script is always called \"control\", because Deciplain opens it with a "
    f"button; do not describe how it is started. When 'coding_tools' has both claude_code and antigravity usable now, what works by itself is not part of the first task but a second "
    "one for antigravity, with a full description of its own, work_level 'hard', the first task as its dependency and the scope_paths web/control/, web/lib/, web/content/, web/package.json, tests/ and README.md: "
    "the first task then makes the pages and the example content, and its description says exactly in which files and fields the results are kept, because the second one writes "
    "them. The second tool begins at the same time, before it can see the pages. So put one paragraph \"Shared files:\" with the same words into both descriptions: the folder, how a file "
    "is named, one format (never \"JSON or Markdown\"), every field with its type, and one short example. This is about how data is stored, not about how anything looks. "
    f"Plan at most {MAX_TASKS_OF_A_NEW_SITE} tasks in all, the others only for "
    "separate things that cannot be part of the first. Checks, corrections and polish need no tasks: Deciplain does them afterwards."
)

BUILDER_NOTE = (
    "This task makes something people look at, and you are its designer. The description says what it is for; how it looks and how it is made is your decision, unless the owner "
    "asked for something certain. Use your full ability, as if your name stood under it:\n"
    "- Before any code: look at the real sites and the pictures, and decide on one idea for this site that a visitor will remember, with its own type, colours, layout and motion. Drop the first "
    "idea that anybody would have. Then carry it through every page.\n"
    "- Work as long as it gets better: build it, run it, look at it beside the real sites, name what is weaker, change it, look again. Change also what already works, when something better is possible.\n"
    "- The look is written with Tailwind CSS 4, unless the owner wants something else.\n"
    "- Finished means: real content everywhere, no button without a function, no link to nowhere, good on a phone and on a computer, readable for everybody.\n"
    "- Only these are fixed: the site loads nothing from other servers; invented things are never shown as real (no invented reviews, prices or tests, and a person in a made picture is never an "
    "author, customer or tester); a picture that looks cheap beside the others stays out."
)

JUDGE_NOTE = (
    "Judge it like a demanding client who pays for professional work and knows the best sites of this kind, not like a colleague: friendly words help nobody. Give points "
    "from 1 to 10 (4 = works, but looks like a template or an exercise; 6 = decent, forgettable; 8 = could stand beside the well-known sites without looking cheaper; 9 = "
    "better than most of them): \"design\" (one coherent, fitting look, rich pictures), \"originality\" (own decisions instead of the usual pattern), \"craft\" (spacing, type, "
    "phone version, states), \"function\" (everything asked for is there and really works in the code). When a value is below 8, \"missing\" names what has to change to get "
    "there, concretely: which page, which part, what instead. Add to the JSON: \"scores\": {\"design\": 0, \"originality\": 0, \"craft\": 0, \"function\": 0}. The coding tool "
    "cannot make photos: when a point needs new ones, add \"pictures\": [\"<one to three plain words> (<how the picture is to look, in the style of the good ones>)\"], at most 8, with "
    "names that no file in web/public/photos has yet; people in them are invented adults, each a different one (say age, hair and skin); "
    "they are there before the repair starts."
)


def points(answer: Mapping[str, Any]) -> Optional[float]:
    """The weighted points of a judge's answer; None when it gave none that can be read."""
    scores = answer.get("scores")
    if not isinstance(scores, Mapping):
        return None
    try:
        values = {k: float(scores[k]) for k in WEIGHTS}
    except (KeyError, TypeError, ValueError):
        return None
    if any(not 0 <= v <= 10 for v in values.values()):
        return None
    return round(sum(values[k] * w for k, w in WEIGHTS.items()), 1)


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
                "colours, fonts, example content, what a visitor can do, what runs automatically, and by what one sees that it is good")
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
