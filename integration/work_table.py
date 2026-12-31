"""What lies beside the project copy while a coding tool works, in .deciplain/ : guides, pictures of the pages, photos to choose from, real sites
to compare with, and a window to its own pages.

The tool also gets a workshop (integration/workshop.py): it can run commands on a copy of the project, and look at the pages it has made.

Everything here is taken away before the changes are read, so it can never become part of a project. A project with a .deciplain folder of
its own is left as it is, without these helps."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Sequence, Tuple

from integration import example_sites, free_photos, plan_check, skill_library, web_build, workshop
from integration.whole_product import broken_places

FOLDER = ".deciplain"
EXAMPLES = f"{FOLDER}/examples/"
# A build takes minutes, and pictures are large. The last one: a short cut of the internet is waited out for minutes, in the middle of the work.
CLAUDE_SETTINGS = json.dumps({"env": {"MCP_TOOL_TIMEOUT": "1600000", "MAX_MCP_OUTPUT_TOKENS": "60000", "CLAUDE_CODE_MAX_RETRIES": "15"}})


def is_free(folder: Path) -> bool:
    return not os.path.lexists(folder / FOLDER)


def lay_out(folder: Path, spec: Any, *, web: bool, room: bool, page_pictures: Callable[[Path], List[str]], files: Sequence[str]) -> Dict[str, Any]:
    """Puts everything there. The fields of the task for the coding tool. `web`: the project may have packages, pictures and the internet.
    `room`: this tool can use the workshop."""
    def each(under: str, make: Callable[[], List[str]]) -> Tuple[str, ...]:
        try:
            return tuple(under + name for name in make())
        except Exception:  # noqa: BLE001 - a help, never a condition
            return ()

    out: Dict[str, Any] = {"workshop": True} if room else {}
    if web:
        out["own_pages"] = room and plan_check.makes_pages({"scope_paths": spec.scope_paths, "work_level": "design"}) and web_build.find_node() is not None and web_build.find_browser() is not None
        out["page_pictures"] = each("", lambda: page_pictures(folder))
        if spec.for_the_eyes:
            table = folder / FOLDER
            out["photo_sheets"] = each(f"{FOLDER}/photos/", lambda: free_photos.sheets(folder, table / "photos"))
            out["example_pictures"] = each(EXAMPLES, lambda: example_sites.pictures(spec.compare_with, table / "examples"))
            out["photo_delivery"] = tuple(
                f"{row['subject']}: " + (", ".join(row["files"]) if row["files"] else "no matching file delivered")
                for row in free_photos.delivery(folder, spec.description)
            )
    out.update(skill_library.for_spec(spec, folder, files))
    return out


def in_words(spec: Any) -> List[str]:
    lines = []
    if spec.example_pictures:
        lines.append(f"- Well-known real sites of this kind, as pictures: {', '.join(spec.example_pictures)}. Look at them before you design. Learn what makes them work: how large "
                     "the pictures are, how much is on the first screen, type sizes, spacing, how sections differ. Yours must be able to stand beside them. Copy no "
                     "text, logo or layout.")
    if spec.photo_sheets:
        lines.append(f"- Pictures for this site are in {free_photos.FOLDER}/ (on the site: /photos/NAME). Overviews with all names: {', '.join(spec.photo_sheets)}. Look at the "
                     "overviews, use the good ones large, and leave out every picture that does not fit what stands beside it. Write their names in full in the code. "
                     f"{free_photos.LIST} there says what each one shows and how it was made: name the makers of photos on a credits page, and say there openly when pictures "
                     "are made with AI. A made picture shows an example, never a certain product that is for sale.")
    if spec.photo_delivery:
        lines.append(f"- Requested asset delivery in {free_photos.FOLDER}/: {'; '.join(spec.photo_delivery)}. These are available candidates, "
                     "not evidence that their subjects or wording are correct. Inspect the actual pictures before using them. If a required picture is absent or "
                     "wrong, state which one is missing in your result; never claim an unrelated or blank picture satisfies the request.")
    if spec.workshop:
        lines.append("- You have a workshop of your own: the tool `run` executes a command on this project (build, tests, scripts, starting it and trying it out). It is a closed room without "
                     f"internet; packages you write into package.json are installed by themselves. Work there as you would in your own terminal, for as long as it helps: you have {workshop.WORK_MINUTES} "
                     "minutes in all. Never end with something you have not run.")
    if spec.own_pages:
        lines.append("- The tool `look` shows your own pages on a computer and on a phone. Use it early, look at the pictures like a strict designer beside the best real sites, improve what "
                     "looks weak, empty, cheap or usual, and look again, as often as the work needs. Look at every kind of page. Pictures cost the owner's limit: ask for the pages you have "
                     "changed. Never end with a version you have not seen.")
    return lines


def look_at(folder: Path) -> Callable[[Sequence[str], str], Tuple[str, List[str]]]:
    """For the tool `look`: builds the project and takes pictures of the pages it names. What there is to say, and the files of the pictures."""
    count = iter(range(1, 10_000))

    def look(wanted: Sequence[str], device: str) -> Tuple[str, List[str]]:
        built = web_build.build(folder)
        if not built.ok:
            return f"The site was not built. Repair this and look again:\n{built.text}", []
        if built.site is None:
            return built.text, []
        pages = [p for p in dict.fromkeys(w.strip() for w in wanted) if re.fullmatch(r"/[\w./~-]*", p) and ".." not in p] or ["/"]
        missing = [p for p in pages if not any((built.site / q).is_file() for q in (p.strip("/"), f"{p.strip('/')}/index.html".lstrip("/"), f"{p.strip('/')}.html"))]
        pages = [p for p in pages if p not in missing]
        into = folder / FOLDER / f"view-{next(count)}"
        sizes = [s for s in web_build.PICTURE_SIZES if device not in ("computer", "phone") or s[0] == {"computer": "desktop"}.get(device, device)]
        names = web_build.pictures(built.site, into, pages=pages, sizes=sizes) if pages else []
        broken = broken_places(built.site)
        return "\n".join([
            "The site was built and its tests passed.",
            *([f"Pictures of {', '.join(pages)}, in this order{', each on a computer and then on a phone' if len(sizes) > 1 else ''}."] if names else ["There are no pictures this time."]),
            *([f"These addresses do not exist: {', '.join(missing)}."] if missing else []),
            *([f"Repair these: {'; '.join(broken)}"] if broken else [])]), [f"{FOLDER}/{into.name}/{n}" for n in names]
    return look


def put_away(folder: Path) -> None:
    shutil.rmtree(folder / FOLDER, ignore_errors=True)
