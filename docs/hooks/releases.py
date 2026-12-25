"""MkDocs hook: fills the download table from GitHub Releases when the site is built.

The page "All files and checks" contains the marker <!-- RELEASE-DOWNLOADS -->. At build time it is replaced with the files of the
newest published release (prereleases included, drafts never), each linked directly to GitHub Releases. The website
hosts no files of its own. Without network access, or before the first release, the page links to the Releases page.

Environment: GITHUB_REPOSITORY (owner/name, set by GitHub Actions; otherwise taken from repo_url in mkdocs.yml) and,
optionally, GITHUB_TOKEN for a higher API rate limit.
"""
from __future__ import annotations

import datetime
import json
import logging
import os
import re
import urllib.request

log = logging.getLogger("mkdocs.hooks.releases")
MARKER = "<!-- RELEASE-DOWNLOADS -->"

# (pattern on the asset name, platform label, how it is offered)
KINDS = (
    (re.compile(r"windows-x64.*setup\.exe$"), "Windows 10 and 11 (64-bit)", "installer"),
    (re.compile(r"macos-arm64.*\.dmg$"), "macOS on Apple Silicon (M1 and later)", "disk image"),
    (re.compile(r"macos-x86_64.*\.dmg$"), "macOS on Intel", "disk image"),
    (re.compile(r"^deciplain-[^/]+\.tar\.gz$"), "Linux (x86-64)", "archive with installer script"),
)

_cache: dict = {}


def _repo(config) -> str:
    env = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if env:
        return env
    m = re.search(r"github\.com/([^/]+/[^/]+?)/?$", config.get("repo_url") or "")
    return m.group(1) if m else ""


def _latest_release(repo: str):
    if repo in _cache:
        return _cache[repo]
    rel = None
    if repo and "OWNER/" not in repo:
        req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases?per_page=20",
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "deciplain-docs"})
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                releases = json.load(r)
            rel = next((x for x in releases if not x.get("draft")), None)
        except Exception as exc:  # offline or rate-limited: the page falls back to a link
            log.info("release list unavailable (%s); the download page links to GitHub Releases", exc)
    _cache[repo] = rel
    return rel


def _size(n: int) -> str:
    return f"{n / 1048576:.0f} MB" if n >= 1048576 else f"{max(1, n // 1024)} KB"


def _table(repo: str, rel) -> str:
    releases_url = f"https://github.com/{repo}/releases" if repo else "https://github.com"
    if not rel:
        return (f"!!! info \"Downloads\"\n    The release files are published on "
                f"[GitHub Releases]({releases_url}). This page lists them once the first release is out.\n")
    tag, name = rel["tag_name"], rel.get("name") or rel["tag_name"]
    pre = rel.get("prerelease")
    rows, sums = [], None
    for a in rel.get("assets", []):
        if a["name"] == "SHA256SUMS.txt":
            sums = a["browser_download_url"]
            continue
        for pat, label, form in KINDS:
            if pat.search(a["name"]):
                status = "Experimental" if "experimental" in a["name"] else ("Prerelease" if pre else "Stable")
                rows.append((label, f"[{a['name']}]({a['browser_download_url']})", form, _size(a["size"]), status))
    out = [f"**{name}** (`{tag}`){' is an early version' if pre else ''}, published "
           f"{rel.get('published_at', '')[:10]}. [Release notes]({rel['html_url']})", ""]
    if rows:
        out += ["| Platform | Download | Type | Size | Status |", "|---|---|---|---|---|"]
        out += [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} |" for r in rows]
    if sums:
        out += ["", f"The codes of all files in one list, for experts: [SHA256SUMS.txt]({sums})."]
    out += ["", f"Older versions: [all releases]({releases_url})."]
    return "\n".join(out) + "\n"


def _summary(rel) -> dict:
    """What the home page shows about the newest release: its number, date, page and the file for each system."""
    if not rel:
        return {}
    files = {}
    for a in rel.get("assets", []):
        for key, (pat, _, _) in zip(("windows", "mac_arm", "mac_intel", "linux"), KINDS):
            if pat.search(a["name"]):
                files[key] = {"url": a["browser_download_url"], "size": _size(a["size"]),
                              "sha256": (a.get("digest") or "").removeprefix("sha256:")}
    day = rel.get("published_at", "")[:10]
    try:
        d = datetime.date.fromisoformat(day)
        day = f"{d.day} {d:%B %Y}"
    except ValueError:
        day = ""
    return {"version": rel["tag_name"].removeprefix("v"), "date": day, "url": rel["html_url"], "files": files}


def on_config(config, **kwargs):
    config.extra["dp_release"] = _summary(_latest_release(_repo(config)))
    return config


def _real_version(markdown: str, version: str) -> str:
    """Puts the newest version into file names and download links, so that commands can be copied as they are. Without a
    known release the text keeps <version>, and links to a file go to the Releases page instead. Folder names such as
    versions/<version>/ stay as written."""
    if not re.fullmatch(r"[0-9A-Za-z.\-]+", version or ""):
        return re.sub(r"\]\((https://github\.com/[^/\s)]+/[^/\s)]+/releases)/download/v<version>/[^)\s]+\)", r"](\1)", markdown)
    return re.sub(r"(eciplain-|/download/v|\*\*Deciplain )<version>", lambda m: m.group(1) + version, markdown)


def _file_codes(markdown: str, repo: str, release: dict) -> str:
    """Writes each file's SHA-256 code, as GitHub publishes it, where the page says <!-- FILE-CODE system -->, so that a
    reader can compare it without another download. Without a known code the page names SHA256SUMS.txt."""
    def put(m):
        pad, code = m.group(1), (release.get("files", {}).get(m.group(2)) or {}).get("sha256", "")
        if re.fullmatch(r"[0-9a-f]{64}", code):
            lines = ["The answer must show this code:", "", "```text", code, "```"]
        else:
            lines = [f"Compare the code with the one for your file in `SHA256SUMS.txt` on "
                     f"[GitHub Releases](https://github.com/{repo}/releases)."]
        return "\n".join(pad + line if line else "" for line in lines)
    return re.sub(r"^([ ]*)<!-- FILE-CODE (\w+) -->$", put, markdown, flags=re.M)


def on_page_markdown(markdown, page, config, files, **kwargs):
    release = config.extra.get("dp_release") or {}
    markdown = _file_codes(_real_version(markdown, release.get("version", "")), _repo(config), release)
    if MARKER not in markdown:
        return markdown
    repo = _repo(config)
    return markdown.replace(MARKER, _table(repo, _latest_release(repo)))
