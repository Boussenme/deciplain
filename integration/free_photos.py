"""Pictures for a new website, there before the coding tool starts, so that it sees them and chooses.

The plan names what they show: "Photos: shirt collar (pale blue oxford shirt on a wooden hanger); tailor (hands cutting cloth on a table)". When the owner has
Antigravity or Codex, their own picture tools make them from the words in brackets, all in one style. What is still missing is looked for in three public
collections that need no key, only among photos that are free for everybody (CC0 or public domain); only the short words before the brackets leave
the computer for that. All go into web/public/photos/ with a list that says how each one came to be. Without an answer the site is built without them."""

from __future__ import annotations

import html
import json
import re
import shutil
import tempfile
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from integration import web_build

FOLDER = "web/public/photos"
MADE = "made with AI for this project"
LIST = "photos.json"
HOSTS = ("api.openverse.org", "cdn.stocksnap.io", "wordpress.org", "pd.w.org", "commons.wikimedia.org", "upload.wikimedia.org")
MOST_PHRASES, EACH, MOST_BYTES, SMALLEST_WIDTH = 18, 4, 4_000_000, 900
_NOT_USABLE = (OSError, ValueError, KeyError, TypeError, AttributeError)  # no answer, or not the answer that was expected
_STYLE = re.compile(r"(?im)^[\s*#-]*photo style[*\s]*:[*\s]*(.+)$")
_LINE = re.compile(r"(?im)^[\s*#-]*photos?[*\s]*:[*\s]*(.+)$")


def entries(description: str) -> List[Tuple[str, str]]:
    """What the pictures of a plan show: (words to search for, how it is to look), from its line "Photos: a (…); b (…)"."""
    out: Dict[str, str] = {}
    for line in _LINE.findall(description or ""):
        for part in re.split(r"[;|]", line):
            short, _, brief = part.partition("(")
            words = re.sub(r"\s+", " ", re.sub(r"[^\w' -]", " ", short)).strip().lower()
            if 3 <= len(words) <= 60 and 1 <= len(words.split()) <= 7:
                out.setdefault(words, re.sub(r"\s+", " ", brief).strip(" ).")[:800])
    return list(out.items())[:MOST_PHRASES]


def phrases(description: str) -> List[str]:
    return [words for words, _brief in entries(description)]


def style(description: str) -> str:
    m = _STYLE.search(description or "")
    return re.sub(r"\s+", " ", m.group(1)).strip()[:300] if m else ""


def _name(words: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", words).strip("-")


def _exact_lettering(words: str, brief: str) -> bool:
    """A stock photo cannot be assumed to have the requested print or lettering."""
    return bool(re.search(r"\b(slogan|lettering|inscription|printed words|reads|reading|text on|text reading)\b", f"{words} {brief}", re.I))


def _valid_asset(folder: Path, row: Mapping[str, Any]) -> bool:
    name = str(row.get("file") or "")
    if not re.fullmatch(r"[a-z0-9-]+\.(?:jpg|png|webp)", name):
        return False
    path = folder / name
    try:
        if path.is_symlink() or not path.is_file() or not 12 <= path.stat().st_size <= MOST_BYTES:
            return False
        with path.open("rb") as image:
            return _kind(image.read(16)) == path.suffix[1:]
    except OSError:
        return False


def _matches(row: Mapping[str, Any], words: str, brief: str) -> bool:
    if row.get("for") != words:
        return False
    if _exact_lettering(words, brief):
        return row.get("license") == MADE and row.get("brief", row.get("title")) == brief
    return not row.get("brief") or row["brief"] == brief


def delivery(project: Path, description: str) -> List[Dict[str, Any]]:
    """Files that are present for each requested subject; their suitability still needs visual review."""
    rows = of(project)
    return [{"subject": words, "brief": brief, "files": list(dict.fromkeys(r["file"] for r in rows if _matches(r, words, brief)))}
            for words, brief in entries(description)]


class _SameHosts(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        _allowed(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _allowed(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in HOSTS:
        raise ValueError("NOT_A_PHOTO_SOURCE")


def fetch(url: str) -> bytes:
    _allowed(url)
    request = urllib.request.Request(url, headers={"User-Agent": "photo-search/1.0", "Accept": "application/json, image/jpeg, image/png"})
    with urllib.request.build_opener(_SameHosts).open(request, timeout=25) as r:
        raw = r.read(MOST_BYTES + 1)
    if len(raw) > MOST_BYTES:
        raise ValueError("TOO_LARGE")
    return raw


def _kind(raw: bytes) -> Optional[str]:
    return ("jpg" if raw[:3] == b"\xff\xd8\xff" else "png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "webp" if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
            else None)


_SMALL = frozenset("a an the in on of at with and or for from to by close up close-up view detail photo".split())


def _fits(row: Dict[str, Any], words: Sequence[str]) -> int:
    """How many of the words the photo's own description has: a dog's collar is no shirt collar."""
    return sum(bool(re.search(rf"\b{re.escape(w.rstrip('s'))}", row["words"])) for w in words)


def _plain(text: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", html.unescape(str(text or "")))).strip()


def _from_openverse(phrases_: Sequence[str], get: Callable[[str], bytes]) -> List[Dict[str, Any]]:
    """StockSnap, the most professional ones. Without a key only ten searches a day, so one question asks for everything."""
    out: List[Dict[str, Any]] = []
    for page in (1, 2, 3):
        q = urllib.parse.urlencode({"q": "|".join(f"({p})" for p in phrases_), "source": "stocksnap", "license": "cc0,pdm", "page_size": 20, "page": page,
                                    "mature": "false"})
        try:
            rows = json.loads(get(f"https://api.openverse.org/v1/images/?{q}")).get("results") or []
            out += [{"urls": [str(r["url"])], "title": _plain(r.get("title")), "by": _plain(r.get("creator")), "page": str(r.get("foreign_landing_url") or ""),
                     "words": " ".join([str(r.get("title")), *(str(t.get("name")) for t in r.get("tags") or ())]).lower()}
                    for r in rows if str(r.get("license")) in ("cc0", "pdm") and int(r.get("width") or 0) >= SMALLEST_WIDTH]
        except _NOT_USABLE:
            break
        if len(rows) < 20:
            break
    return out


def _from_wordpress(asked: str, get: Callable[[str], bytes]) -> List[Dict[str, Any]]:
    """The WordPress photo collection: every photo is CC0 and was looked at by a person."""
    q = urllib.parse.urlencode({"search": asked, "per_page": 12, "orderby": "relevance", "_embed": "wp:featuredmedia,author"})
    out = []
    for r in json.loads(get(f"https://wordpress.org/photos/wp-json/wp/v2/photos?{q}")):
        inside = r.get("_embedded") or {}
        sizes = (((inside.get("wp:featuredmedia") or [{}])[0].get("media_details") or {}).get("sizes") or {}).values()
        urls = [str(z["source_url"]) for z in sorted(sizes, key=lambda z: -int(z.get("width") or 0)) if SMALLEST_WIDTH <= int(z.get("width") or 0) <= 1600]
        text = _plain((r.get("content") or {}).get("rendered"))
        out.append({"urls": urls, "title": text, "by": _plain((inside.get("author") or [{}])[0].get("name")), "page": str(r.get("link") or ""),
                    "words": " ".join(text.lower().split()[:14])})  # what stands far back in the sentence is only in the background
    return out


def _from_commons(asked: str, get: Callable[[str], bytes]) -> List[Dict[str, Any]]:
    """Wikimedia Commons, only what is free without conditions."""
    q = urllib.parse.urlencode({"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 12, "prop": "imageinfo",
                                "gsrsearch": f"filetype:bitmap haslicense:unrestricted {asked}", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1536})
    out = []
    for r in ((json.loads(get(f"https://commons.wikimedia.org/w/api.php?{q}")).get("query") or {}).get("pages") or {}).values():
        info = (r.get("imageinfo") or [{}])[0]
        meta = {k: _plain((v or {}).get("value")) for k, v in (info.get("extmetadata") or {}).items()}
        if int(info.get("width") or 0) >= 1200 and info.get("mime") == "image/jpeg" and meta.get("License", "").lower() in ("cc0", "pd", "pdm"):
            title = re.sub(r"^File:|\.\w+$", "", str(r.get("title")))
            out.append({"urls": [str(info.get("thumburl"))], "title": title, "by": meta.get("Artist", ""), "page": str(info.get("descriptionurl") or ""),
                        "words": f"{title} {meta.get('ImageDescription', '')}".lower()})
    return out


def _find(phrase: str, best: Sequence[Dict[str, Any]], get: Callable[[str], bytes]) -> List[Dict[str, Any]]:
    """What fits the phrase: from `best` first, then from the two collections that answer as often as they are asked."""
    words = [w for w in phrase.split() if w not in _SMALL] or phrase.split()
    need = len(words) if len(words) < 3 else len(words) - 1
    rows = [r for r in best if _fits(r, words) >= need]
    for search in (_from_wordpress, _from_commons):
        for asked in dict.fromkeys((" ".join(words), " ".join(words[-2:]))):
            if len(rows) > EACH:
                return rows
            try:
                rows += [r for r in search(asked, get) if r["urls"] and _fits(r, words) >= need]
            except _NOT_USABLE:
                break  # this source does not answer now
    return rows


Maker = Callable[[Mapping[str, str], str], Mapping[str, bytes]]  # ({name: how it is to look}, style) -> {name: picture}


def bring(project: Path, description: str, *, get: Callable[[str], bytes] = fetch, make: Optional[Mapping[str, Maker]] = None,
          permit: Optional[Callable[[str], bool]] = None) -> int:
    """Puts the pictures a plan asks for into the project. The number of new ones; 0 also when nobody answers. `make`: the owner's picture
    tools by name; the next one makes what the one before did not."""
    wanted, folder = phrases(description), Path(project) / FOLDER
    if not wanted or any(p.is_symlink() for p in (folder, folder.parent, folder.parent.parent)):
        return 0
    if permit is not None and not (permit(FOLDER) and permit(f"{FOLDER}/{LIST}")):
        return 0
    try:
        if (folder / LIST).is_symlink():
            return 0
        have = json.loads((folder / LIST).read_text(encoding="utf-8"))
        assert isinstance(have, list) and all(isinstance(r, dict) for r in have)
    except FileNotFoundError:
        if folder.exists():
            return 0  # the owner's own photos
        have = []
    except (OSError, ValueError, AssertionError):
        return 0
    valid = [r for r in have if _valid_asset(folder, r)]
    known = {r.get("from") for r in valid}
    wanted_entries = dict(entries(description))
    asked = {words for words, brief in wanted_entries.items() if any(_matches(row, words, brief) for row in valid)}

    def load(row: Dict[str, Any]) -> Optional[bytes]:
        for url in row["urls"][:2]:
            try:
                raw = get(url)
            except (OSError, ValueError):
                continue
            if _kind(raw):
                return raw
        return None

    todo, new, got = [p for p in wanted if p not in asked], [], []
    for by, maker in (make or {}).items():
        briefs = {_name(w): brief or w for w, brief in entries(description) if w in todo}
        if not briefs:
            break
        try:
            made = {n: raw for n, raw in maker(briefs, style(description)).items()
                    if n in briefs and isinstance(raw, bytes) and 12 <= len(raw) <= 12_000_000 and _kind(raw)}
        except Exception:  # noqa: BLE001 - the next tool or the free collections are asked instead
            made = {}
        got += [(f"{_name(w)}.{_kind(made[_name(w)])}", made[_name(w)], {"for": w, "brief": wanted_entries[w], "title": briefs[_name(w)][:200], "by": by, "license": MADE, "from": ""})
                for w in todo if _name(w) in made]
        todo = [w for w in todo if _name(w) not in made]
    # Complete the remaining subjects independently of the size of the old library.
    # For a precise text-bearing image, stock results would be misleading substitutes.
    todo = [words for words in todo if not _exact_lettering(words, wanted_entries[words])]
    best = _from_openverse(todo, get) if todo else []
    with ThreadPoolExecutor(6) as pool:
        chosen: Dict[str, List[Dict[str, Any]]] = {}
        for phrase, rows in zip(todo, pool.map(lambda p: _find(p, best, get), todo)):
            chosen[phrase] = []
            for row in rows:
                if row["page"] not in known and len(chosen[phrase]) < EACH + 1:
                    known.add(row["page"])
                    chosen[phrase].append(row)
        others: List[Dict[str, Any]] = []
        for phrase, rows in chosen.items():  # then the other professional ones about the same thing: a shirt, if not a white one
            for row in best:
                if len(rows) < EACH + 1 and row["page"] not in known and _fits(row, phrase.split()[-1:]):
                    known.add(row["page"])
                    rows.append(row)
                    others.append(row)
        loads = {phrase: [pool.submit(load, row) for row in rows] for phrase, rows in chosen.items()}
    for phrase, rows in chosen.items():
        for n, (row, raw) in enumerate([(r, b.result()) for r, b in zip(rows, loads[phrase]) if b.result()][:EACH], 1):
            name = _name(row["title"].lower())[:40].strip("-") if any(row is o for o in others) else ""  # by what it is, not by what was looked for
            got.append((f"{name or _name(phrase)}-{n if not name else len(got) + 1}.{_kind(raw)}", raw, {"for": phrase, "title": row["title"][:120], "by": row["by"][:80],
                                                                  "license": "CC0 / public domain", "from": row["page"][:300]}))
    small = web_build.smaller_pictures({name: raw for name, raw, _about in got})
    for name, raw, about in got:
        if name in small:
            name, raw = f"{name.rpartition('.')[0]}.webp", small[name]
        if len(raw) > MOST_BYTES:
            continue
        folder.mkdir(parents=True, exist_ok=True)
        stem, suffix = name.rsplit(".", 1)
        number = 1
        while (folder / name).exists() or (folder / name).is_symlink():
            number += 1
            name = f"{stem}-{number}.{suffix}"
        if permit is not None and not permit(f"{FOLDER}/{name}"):
            continue
        with (folder / name).open("xb") as image:
            image.write(raw)
        new.append({"file": name, **about})
    if new:
        # A previously deleted file may have been recreated with a new source.
        new_names = {row["file"] for row in new}
        have = [row for row in have if row.get("file") not in new_names]
        with tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8", delete=False) as manifest:
            manifest.write(json.dumps([*have, *new], ensure_ascii=False, indent=1) + "\n")
        Path(manifest.name).replace(folder / LIST)
    return len(new)


def of(project: Path) -> List[Dict[str, Any]]:
    """The photos Deciplain brought that are still there."""
    folder = Path(project) / FOLDER
    try:
        if any(p.is_symlink() for p in (folder, folder.parent, folder.parent.parent, folder / LIST)):
            return []
        rows = json.loads((folder / LIST).read_text(encoding="utf-8"))
        return [r for r in rows if isinstance(r, dict) and _valid_asset(folder, r)]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def sheets(project: Path, into: Path) -> List[str]:
    """All photos small on a few pictures, with their names, so that looking at them costs little."""
    rows = of(project)
    if not rows:
        return []
    with tempfile.TemporaryDirectory(prefix="sheet_") as td:
        site, made = Path(td) / "site", []
        site.mkdir()
        for n, part in enumerate([rows[i:i + 16] for i in range(0, len(rows), 16)], 1):
            for r in part:
                shutil.copyfile(Path(project) / FOLDER / r["file"], site / r["file"])
            (site / f"{n}.html").write_text(
                "<meta charset=utf-8><style>body{margin:12px;display:grid;grid-template-columns:repeat(4,1fr);gap:12px;font:13px sans-serif}"
                "img{width:100%;height:230px;object-fit:contain;background:#eee}p{margin:2px 0}</style>"
                + "".join(f'<div><img src="{r["file"]}"><p>{r["file"]}</p></div>' for r in part), encoding="utf-8")
            made.append(f"/{n}.html")
        names = web_build.pictures(site, into, pages=made, sizes=(("photos", 1280, 1080),))
    return names


def tidy(project: Path) -> int:
    """At the end: photos no page uses are taken away. Never one of the owner's, and none while a program of the project reads the list."""
    from integration.whole_product import broken_places

    root, folder, rows = web_build.web_root(project), Path(project) / FOLDER, of(project)
    if root is None or not rows:
        return 0
    text = []
    for rel, p in web_build._sources(root):
        if p.suffix.lower() in (".jpg", ".png", ".webp", ".woff2") or p == folder / LIST:
            continue
        try:
            text.append(p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            return 0
    all_text = "\n".join(text)
    if LIST in all_text or not any(r["file"] in all_text for r in rows):
        return 0
    unused = [r for r in rows if r["file"] not in all_text]
    if not unused:
        return 0
    before = web_build.build(project)
    if before.site is None:
        return 0
    earlier, kept = set(broken_places(before.site)), {r["file"]: (folder / r["file"]).read_bytes() for r in unused}
    old_list = (folder / LIST).read_bytes()
    for name in kept:
        (folder / name).unlink()
    left = [r for r in rows if r not in unused]
    (folder / LIST).write_text(json.dumps(left, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    after = web_build.build(project)
    if after.site is None or set(broken_places(after.site)) - earlier:  # a page did need one
        for name, raw in kept.items():
            (folder / name).write_bytes(raw)
        (folder / LIST).write_bytes(old_list)
        return 0
    return len(kept)
