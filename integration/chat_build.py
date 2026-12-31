"""One chat message is enough: the owner says what they want, and the work runs until it is finished.

The Guide passes a request for work on, the Architect designs it, and the work starts by itself. Three things have to agree
before anything starts, so that no model can start work on its own:
  1. the owner's own message asks for work. Fixed rules know the clear cases (`find_work_request`). People also write with
     mistakes, in other languages, or only say what is wrong. Such a message is a possible request (`possible_request`): never
     a question, a "not now", a no or a wish to look at something. It counts only when the models that read it say so with
     their marks: the Guide hands it over (or the owner wrote to the Architect) and the Architect names a place for the work,
  2. the Architect's answer says where it belongs (a hidden first line, `DECISION_*`),
  3. the project may be changed (backend/chat_build_start.py).
What only the owner can decide, the Architect may ask first (`DECISION_ASK`). The chat shows such questions as cards to click;
the answers are a message of the owner's and start the work (`answered_request`).
What may be changed stays in the workspace's verification contract, and what may run in the owner-signed project policy.

This module holds the rules without side effects, and the record of what a chat started and how far it is ("build run"). The
record lives in the metadata of the Architect's message, so it survives a restart of the app.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from integration.conversation_context import detect_explicit_owner_rejection, is_ordinary_greeting_or_smalltalk
from integration.executor_routing import EXECUTOR_NAMES, LEVEL_MODELS
from integration.project_store import ProjectStateStore, utc_now_iso
from integration.web_build import web_root
from integration.role_names import ARCHITECT, GUIDE, with_public_names
from integration.work_backlog import MAX_OBJECTIVE_CHARS, WorkBacklog

# ---------------------------------------------------------------- the owner's message

_FILLER_RE = re.compile(
    r"(?i)^(?:(?:hi+|hey+|hello+|ok(?:ay)?|yes|yeah|yep|sure|so|now|then|and|also|but|first|next|please|pls|plz|just|well|great|good|cool|"
    r"guide|architect|luna|sol|let'?s|let\s+us|go\s+ahead\s+and|try\s+to)\b[\s,:!.-]*)+"
)
_VERB = (
    r"(?:build|make|create|develop|code|implement|write|add|change|fix|repair|improve|update|remove|delete|replace|redesign|refactor|"
    r"rewrite|convert|design|set\s+up|setup|finish|complete|generate|program|translate|rename|turn|move|optimi[sz]e|automate|migrate|integrate|upgrade|"
    r"edit|adjust|put|creat|crate|craete|bulid|buid|biuld|buil|bild|devlope?|devel+ope?|develop+e?|desing|desgin|re-design|chang|chnage)"
)
_THING = (
    r"(?:web\s*sites?|websit|web\s*pages?|web\s*apps?|sites?|pages?|apps?|applications?|games?|tools?|programs?|scripts?|bots?|dashboards?|apis?|stores?|"
    r"shops?|trackers?|calculators?|features?|buttons?|menus?|forms?|tests?|servers?|librar(?:y|ies)|modules?|cli|landing|portfolio|"
    r"blogs?|software|platforms?|plug-?ins?|extensions?|chat\s*bots?)"
)
# "I want to know / see / test the app": that is not a wish to have one made.
_JUST_LOOK = (
    r"(?:know|understand|see|look|ask|learn|talk|speak|discuss|read|check|test|try|use|open|download|install|tell|show|say|think|explain|hear|find\s+out|"
    r"help|information|infos?|advice|ideas?|be\s+sure|buy|visit|delete|stop|wait|close|compare|review|analy[sz]e)"
)
_REQUEST_RES: Tuple[re.Pattern[str], ...] = (
    re.compile(rf"(?i)^{_VERB}\s+\S+"),
    re.compile(rf"(?i)\b(?:can|could|would|will)\s+(?:yo)?u\s+(?:please\s+|also\s+|just\s+|now\s+|help\s+me\s+(?:to\s+)?)*{_VERB}\b"),
    re.compile(rf"(?i)\b(?:i|we)(?:'d|\s+would)?\s+(?:want|need|like|wanna|love)\s+(?:(?:yo)?u\s+)?(?:to\s+)?(?:please\s+|also\s+|just\s+)*{_VERB}\b"),
    re.compile(rf"(?i)^(?:please\s+)?help\s+me\s+(?:to\s+)?{_VERB}\b"),
    re.compile(
        rf"(?i)\b(?:i|we)(?:'d\s+like|\s+would\s+like|\s+want|\s+need|\s+wanna)\s+(?!(?:(?:yo)?u\s+)?(?:to\s+)?{_JUST_LOOK}\b)(?:[\w'’&-]+\s+){{0,6}}?{_THING}\b"
    ),
    re.compile(rf"(?i)\b(?:can|could|would|will)\s+(?:yo)?u\s+(?:please\s+|also\s+|just\s+|now\s+)*do\s+(?:[\w'’&-]+\s+){{0,6}}?{_THING}\b"),
    re.compile(rf"(?i)^do\s+(?:me|us|for\s+me|a|an|one|my|our)\s+(?:[\w'’&-]+\s+){{0,6}}?{_THING}\b"),
    re.compile(rf"(?i)^(?:(?:start|begin)\s+(?:me\s+)?(?:with\s+)?(?:a\s+(?:new\s+)?|new\s+)|(?:a\s+)?new\s+)(?:project|{_THING})\b"),
)
_CAN_WE_RE = re.compile(rf"(?i)^(?:can|could)\s+we\s+(?:please\s+|also\s+|just\s+|now\s+)*{_VERB}\b")
_WANT_IT_RE = re.compile(
    r"(?i)\b(?:make|want|need|like)\s+(?:it|this|that|them|everything|all)\s+(?:to\s+)?(?:be\s+|look\s+|work\s+|feel\s+)?"
    r"(?:more|less|much|a\s+(?:bit|little)|look|work|good|nice|beautiful|simple|modern|professional|like|(?!over\b|after\b|later\b|never\b|ever\b|other\b)\w{3,}er)\b"
)
# "make a plan", "write a summary", "make sure": words are wanted, not work.
_WORDS_ONLY_RE = re.compile(
    r"(?i)\b(?:make|create|write|design|generate|develop|finish|complete|change|update|improve|rewrite|translate|do)\s+(?:me\s+|us\s+|for\s+me\s+)?(?:(?:a|an|the|some|your|this|that|my|our)\s+)?(?:[\w-]+\s+){0,3}?"
    r"(?:plan|proposal|summary|overview|explanation|review|comparison|recommendation|suggestions?|estimate|sense|sure|decision|list\s+of|roadmap|report\s+about)\b"
    rf"(?!\s+{_THING})"
)
_QUESTION_RE = re.compile(
    r"(?i)^(?:how|what|why|when|where|which|who|whose|is|are|was|were|does|do\s+(?:you|we|i)|did|has|have\s+(?:you|we)|should|"
    r"explain|describe|tell\s+me|show\s+me|summari[sz]e|compare|recap|can\s+(?:i|we|it|this)|could\s+(?:i|we|it|this))\b"
)
_NOT_NOW_RE = re.compile(
    rf"(?i)\b(?:don'?t|do\s+not|never|not|without|before\s+(?:you|we)|instead\s+of)\s+(?!(?:like|love|know|understand|care|work|works|working)\b)(?:\w+\s+){{0,3}}?(?:{_VERB}|building|making|changing|coding|start|do|touch)\b"
    r"|\b(?:only|just)\s+(?:a\s+|the\s+|give\s+me\s+(?:a\s+|the\s+)?)?(?:plan|explain|answer|discuss|talk|ideas?)\b|\bplan\s+only\b|\b(?:it|this|that)\s+(?:later|tomorrow)\b|\byour\s+own\s+analysis\b|\bnot\s+(?:now|yet)\b"
)
# A clear "go": on its own it means "do what we talked about".
_GO_RE = re.compile(
    r"(?i)\b(?:do\s+(?:it|this|that)|build\s+(?:it|this|that)|make\s+(?:it|this|that)|start\s+(?:it|now|building|the\s+work)|go\s+ahead|get\s+started|"
    r"proceed|let'?s\s+(?:go|do\s+it)|try\s+(?:it\s+)?again|retry|(?:continue|resume|finish|keep)\s+(?:with\s+)?(?:the\s+|your\s+|my\s+)?(?:work|working|job))\b"
    rf"|\b{_VERB}\s+(?:it|that|them|everything|all)\b(?=\s*(?:$|[.,!?;]|and\b|please\b|now\b|for\s+me\b))"
)
_YES_RE = re.compile(r"(?i)^\s*(?:yes|yeah|yep|yup|ok(?:ay)?|sure|go|start|perfect|agreed|i\s+agree|sounds\s+good|continue)(?:\s+(?:please|pls|thanks?))?\s*[!.]*\s*$")
# The owner leaves the choice to the Architect: a yes to a request they made before.
_YOU_CHOOSE_RE = re.compile(
    r"(?i)\b(?:you\s+(?:can\s+|should\s+|must\s+)?(?:decide|choose|pick)|up\s+to\s+you|surprise\s+me|your\s+choice|(?:decide|choose|pick)\s+for\s+me|"
    r"you\s+(?:must\s+|should\s+)?know\s+what\s+i\s+want|whatever\s+(?:you\s+think\s+)?is\s+best|(?:use|take|choose)\s+the\s+best)\b"
)
_GO_MAX_WORDS = 14
_LONG_GO_MAX_WORDS = 80  # "just do it, I don't know the details, ...": a message that begins with a go may explain more
_MAX_REQUEST_CHARS = 4_000
_MAX_OWNER_MESSAGES = 6


def _without_quotes(text: str) -> str:
    text = re.sub(r"```.*?(?:```|$)|~~~.*?(?:~~~|$)", " ", text, flags=re.DOTALL)
    return re.sub(r"(?m)^\s*>.*$", " ", text)


def asks_for_work(text: str) -> bool:
    """The message itself asks for something to be made or changed. Fixed rules: a question or a wish for words is not work."""
    clean = _without_quotes(text or "").strip()
    if not clean or detect_explicit_owner_rejection(clean)["detected"] or _NOT_NOW_RE.search(clean):
        return False
    sentences = re.split(r"[.!?;\n]+", clean)
    for clause in [*sentences, *(c for s in sentences for c in re.split(r",+|\s+(?:and|then)\s+", s))]:
        clause = _FILLER_RE.sub("", clause.strip()).strip()
        if clause and _CAN_WE_RE.match(clause) and not _WORDS_ONLY_RE.search(clause):
            return True
        if not clause or _QUESTION_RE.match(clause) or _WORDS_ONLY_RE.search(clause):
            continue
        if any(p.search(clause) for p in _REQUEST_RES) or re.match(r"(?i)(?:i|we)\b", clause) and _WANT_IT_RE.search(clause):
            return True
    return False


def _says_go(text: str) -> bool:
    clean = _without_quotes(text or "").strip()
    go = _GO_RE.search(clean)
    # "Can you build me a website? Make it look good": the request came first, so "make it" belongs to it.
    first = bool(_GO_RE.match(_FILLER_RE.sub("", clean)))
    return bool(
        go and not asks_for_work(clean[: go.start()]) and len(clean.split()) <= (_LONG_GO_MAX_WORDS if first else _GO_MAX_WORDS) and not _NOT_NOW_RE.search(clean)
        and not _QUESTION_RE.match(_FILLER_RE.sub("", clean)) and not detect_explicit_owner_rejection(clean)["detected"]
    )


def _leaves_the_choice(text: str) -> bool:
    clean = _without_quotes(text or "").strip()
    return bool(
        _YOU_CHOOSE_RE.search(clean) and len(clean.split()) <= _LONG_GO_MAX_WORDS and not _NOT_NOW_RE.search(clean)
        and not _QUESTION_RE.match(_FILLER_RE.sub("", clean)) and not detect_explicit_owner_rejection(clean)["detected"]
    )


_POSSIBLE_NOT_RE = re.compile(
    r"(?i)^(?:look|read|check|see|review|analy[sz]e|investigate|test|think|search|find|remember|thanks?|thank\s+you|open|run|stop|wait|pause|cancel|"
    r"i(?:'m|\s+am|\s+was|\s+did|\s+have\s+tested|\s+tested|\s+understand|\s+see|\s+know|\s+think|\s+like|\s+love|\s+will|'ll)|it'?s\s+(?:good|nice|ok|fine|great|perfect))\b"
)


def possible_request(text: str) -> Optional[Dict[str, str]]:
    """A message the fixed rules cannot place, but that may ask for work. The models that read it have to say so (see above)."""
    clean = _without_quotes(text or "").strip()
    first = _FILLER_RE.sub("", clean).strip()
    if len(first.split()) < 3 or "?" in clean or "؟" in clean or _YES_RE.match(clean) or is_ordinary_greeting_or_smalltalk(clean):
        return None
    if _QUESTION_RE.match(first) or _POSSIBLE_NOT_RE.match(first) or _NOT_NOW_RE.search(clean) or _WORDS_ONLY_RE.search(clean) \
            or detect_explicit_owner_rejection(clean)["detected"]:
        return None
    if re.search(rf"(?i)\b(?:(?:want|need|like|wanna)\s+(?:to\s+)?|(?:can|could|would|will)\s+(?:yo)?u\s+(?:please\s+)?){_JUST_LOOK}\b", clean):
        return None
    return {"kind": "possible", "text": clean[:_MAX_REQUEST_CHARS]}


def find_work_request(
    text: str, earlier: Sequence[Dict[str, Any]] = (), *, work_is_running: bool = False
) -> Optional[Dict[str, str]]:
    """What the owner asked to be built, in their own words, or None. `earlier`: this chat's messages before this one.

    kind "request": the message asks for work. "go": it says yes to earlier words. "reply": it answers the Architect's question. "answers": it answers question cards."""
    text = (text or "").strip()
    earlier = [m for m in earlier if not (m.get("metadata") or {}).get("superseded")]
    last = next((m for m in reversed(earlier) if m.get("sender_role") != "owner"), None)
    meta = (last or {}).get("metadata") or {}
    decided = (meta.get("architect_decision") or {}).get("kind")
    if _says_go(text):
        kind = "go"
    elif asks_for_work(text):
        return {"kind": "request", "text": text[:_MAX_REQUEST_CHARS]}
    elif _YES_RE.match(text) or _leaves_the_choice(text):
        kind = "yes"
    else:
        asked = decided == DECISION_ASK or (
            decided == DECISION_ANSWER and "work_request" in meta and (meta["work_request"] or {}).get("kind") != "possible")
        clean = _without_quotes(text).strip()
        if not asked or not clean or clean.endswith("?") or _QUESTION_RE.match(clean) or _NOT_NOW_RE.search(clean) \
                or detect_explicit_owner_rejection(clean)["detected"] or is_ordinary_greeting_or_smalltalk(clean) and len(clean) < 3:
            return None
        kind = "reply"
    if work_is_running and kind != "reply":
        return None  # "ok" or "do it" while the work runs: it is being done already
    started = any(RUN_KEY in (m.get("metadata") or {}) for m in earlier)
    if started and kind == "go" and _WANT_IT_RE.search(text):
        return {"kind": "request", "text": text[:_MAX_REQUEST_CHARS]}  # "make it more modern": a change to what was built
    # "do it" points back; "I don't like the colours, change them" says itself what is wanted.
    points_back = bool(_GO_RE.match(re.sub(r"(?i)^(?:can|could|would|will)\s+(?:yo)?u\s+(?:please\s+|just\s+)*", "", _FILLER_RE.sub("", text))))
    own_words = kind == "go" and not points_back and len(text.split()) > 5
    words: List[str] = []
    found, newest = False, 0
    for m in reversed(earlier):
        if m.get("sender_role") != "owner":
            if kind == "yes" and RUN_KEY in (m.get("metadata") or {}):
                break  # what was asked before this was started already; a bare "ok" is only a word of thanks
            if own_words and str(((m.get("metadata") or {}).get(RUN_KEY) or {}).get("status")) in (RUN_STARTED, RUN_FINISHED):
                break  # a change to what was built
            continue
        said = str(m.get("content_text") or "").strip()
        if not said or _YES_RE.match(said) or is_ordinary_greeting_or_smalltalk(said):
            continue
        if _says_go(said) or _leaves_the_choice(said) and not asks_for_work(said):
            if len(said.split()) > 4 and len(words) < _MAX_OWNER_MESSAGES:
                words.append(said)  # it may say more than "go", but the request itself came before it
            continue
        words.append(said)
        newest = newest or len(words)
        found = asks_for_work(said)
        if found or len(words) >= _MAX_OWNER_MESSAGES:
            break
    if not newest and (own_words or kind == "go" and _WANT_IT_RE.search(text)):
        return {"kind": "request", "text": text[:_MAX_REQUEST_CHARS]}  # it says itself what is wanted
    if not newest or (kind == "yes" and not found):
        return None
    if not found and kind == "go":
        words = words[:newest]  # no request to go back to: the last thing they talked about
    words.reverse()
    if kind == "reply" or not _GO_RE.fullmatch(text.strip(" .!")):
        words.append(text)
    # Question cards answered by typing instead of clicking: the Architect must not ask again.
    kind = KIND_ANSWERS if decided == DECISION_ASK else "go" if kind == "yes" else kind
    return {"kind": kind, "text": "\n".join(words)[-_MAX_REQUEST_CHARS:]}


# ---------------------------------------------------------------- hidden marks in the models' answers

HANDOVER_MARK = "[[ESCALATE_TO_SOL:"
DECISION_HERE = "here"
DECISION_NEW = "new"
DECISION_ANSWER = "answer"
DECISION_ASK = "ask"
_DECISION_MARKS = {"[[BUILD_HERE": DECISION_HERE, "[[BUILD_NEW": DECISION_NEW, "[[ANSWER": DECISION_ANSWER, "[[ASK": DECISION_ASK}
_QUESTION_MARK = "[[QUESTION"
_MARKS = (HANDOVER_MARK, *_DECISION_MARKS, _QUESTION_MARK)
_WRAP = r"[ \t]*[*_`]{0,3}"
_HANDOVER_RE = re.compile(r"\[\[\s*ESCALATE_TO_SOL\s*:\s*(.*?)\s*(?:\]\]|\Z)", re.DOTALL)
_DECISION_RE = re.compile(rf"{_WRAP}\[\[\s*(BUILD_HERE|BUILD_NEW|ANSWER|ASK)\s*:?\s*([^\]\n]*)\]\]{_WRAP}[ \t]*\n?")
# One question on one card: "[[QUESTION: text | choice = what it means | ...]]". An unfinished one ends at an empty line.
_ASKED_RE = re.compile(r"(?:^[ \t]*(?:[-*•]|\d+[.)])[ \t]+)?[*_`]{0,3}\[\[\s*QUESTION\s*\d*\s*:\s*(.*?)\s*(?:\]\][*_`]{0,3}[ \t]*\n?|\n\s*\n|(?=\[\[)|\Z)", re.DOTALL | re.MULTILINE)
_OTHER_CHOICE_RE = re.compile(r"(?i)^(?:other|others|something\s+else|anything\s+else|none\s+of\s+(?:these|them)|you\s+(?:choose|decide)|not\s+sure)\b.{0,30}$")
_MAX_HELD_CHARS = 400
_MAX_HELD_QUESTION_CHARS = 3_000
MAX_QUESTIONS = 4
_MAX_CHOICES = 5
_ASKS_INTRO = "Before I start, a few things only you can decide:"
_ASKED_ENOUGH = "Thank you, that is enough to start. I decide the rest."


def handover_brief(text: str) -> Optional[str]:
    """The Guide's note for the Architect, wherever it stands in the answer. None: the Guide answered itself."""
    m = _HANDOVER_RE.search(text or "")
    return None if m is None else m.group(1).strip()


def _short(text: str, limit: int) -> str:
    text = with_public_names(re.sub(r"\s+", " ", re.sub(r"[*_`]{2,}|`", "", text)).strip(" -–—•\t\"'"))
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _question(raw: str) -> Optional[Dict[str, Any]]:
    """One question with its choices. The first choice is the Architect's recommendation."""
    head, *rest = re.split(r"\s*\|\s*|\n+", raw.strip())
    text = _short(head, 240)
    choices: List[Dict[str, str]] = []
    for part in rest:
        part = re.sub(r"(?i)\s*\(?\brecommended\b\)?\s*", " ", re.sub(r"^\s*(?:[-*•]|\d+[.)]|[A-Ea-e][.)])\s+", "", part)).strip()
        label, _, hint = part.partition("=")
        if not hint:
            label, _, hint = re.sub(r"\s+[-–—]\s+", "\0", part, count=1).partition("\0")
        label, hint = _short(label, 90), _short(hint, 200)
        if label and not _OTHER_CHOICE_RE.match(label) and label not in [c["label"] for c in choices]:
            choices.append({"label": label, "hint": hint})
    return {"text": text, "choices": choices[:_MAX_CHOICES]} if text else None


def new_project_facts(web_packages: bool) -> str:
    """For the Architect: what a new project can use on this computer. Facts, no rules about how to build."""
    if not web_packages:
        return ("No packages: Python with its standard library, and HTML, CSS and JavaScript files that open directly in a browser. (Node.js was "
                "not found on this computer, so npm packages cannot be used.)")
    return ("It has the internet. Any npm web project with any packages from the public registry (Next.js, React, Tailwind, animation, icons, ...), "
            "in web/: Deciplain installs and builds it itself, as plain files (no server of its own). Python with its standard library.")


def split_decision(text: str, *, may_ask: bool = True) -> Tuple[str, Optional[Dict[str, Any]]]:
    """The Architect's answer without its hidden marks, and what they said. The first mark counts, but questions to the owner
    come before any work. `may_ask`: False when the owner has answered already, so nobody is asked twice."""
    m, asked = _DECISION_RE.search(text or ""), _ASKED_RE.findall(text or "")
    if m is None and not asked:
        return text, None
    shown = _ASKED_RE.sub("", _DECISION_RE.sub("", text)).strip() if asked else _DECISION_RE.sub("", text).strip()
    kind = _DECISION_MARKS["[[" + m.group(1)] if m else ""
    title = re.sub(r"\s+", " ", m.group(2)).strip(" .:\"'<>")[:60] if m else ""
    questions = [q for q in map(_question, asked) if q][:MAX_QUESTIONS]
    if not may_ask:
        return shown or _ASKED_ENOUGH, {"kind": "" if kind == DECISION_ASK or questions and kind == DECISION_ANSWER else kind, "title": title}
    if questions:
        return shown or _ASKS_INTRO, {"kind": DECISION_ASK, "title": title, "questions": questions}
    return shown, {"kind": DECISION_ANSWER if kind == DECISION_ASK else kind, "title": title}


# ---------------------------------------------------------------- the owner's answers to such questions

ANSWERS_KEY = "answers_to"
ANSWERS_OWN_WORDS_KEY = "answers_own_words"
KIND_ANSWERS = "answers"


def write_answers(questions: Sequence[Dict[str, Any]], answers: Sequence[Dict[str, Any]]) -> Tuple[str, str]:
    """The owner's message from the clicked cards, and the part of it they typed themselves. The questions and choices are
    those on record. A question without an answer is left to the Architect."""
    lines, typed = ["My answers:"], []
    for i, q in enumerate(questions):
        a = answers[i] if i < len(answers) else {}
        words, choice, choices = str(a.get("text") or "").strip(), a.get("choice"), q.get("choices") or []
        if choice is not None and not 0 <= int(choice) < len(choices):
            raise ValueError("That choice does not exist.")
        if words:
            typed.append(words)
        said = " – ".join(x for x in (choices[int(choice)]["label"] if choice is not None else "", words) if x)
        if not said:
            said = "You choose." + (f" (You recommended: {choices[0]['label']})" if choices else "")
        lines += ["", q["text"], f"→ {said}"]
    return "\n".join(lines), "\n".join(typed)


def answered_request(
    question_message: Optional[Dict[str, Any]], answers_text: str, own_words: str,
) -> Optional[Dict[str, Any]]:
    """The request the questions belong to, with the owner's answers. Only what they typed can take it back."""
    asked = ((question_message or {}).get("metadata") or {}).get("work_request") or {}
    if not asked.get("text") or detect_explicit_owner_rejection(own_words)["detected"]:
        return None
    room = _MAX_REQUEST_CHARS - 1_000
    return {"kind": KIND_ANSWERS, "text": f"{asked['text'][:room]}\n\n{answers_text}"[: _MAX_REQUEST_CHARS * 2]}


class MarkFilter:
    """Lets a streamed answer through without its hidden marks. Only text that may still become a mark is held back."""

    def __init__(self) -> None:
        self._held = ""
        self._after_mark = False
        self.handed_over = False

    def feed(self, delta: str) -> str:
        if self.handed_over:
            return ""
        self._held += delta
        if self._after_mark:  # the line break that ended the mark's line
            self._held = self._held.lstrip("\r\n")
            self._after_mark = not self._held
        out: List[str] = []
        while self._held:
            i = self._held.find("[")
            if i < 0:
                out.append(self._held)
                self._held = ""
                break
            out.append(self._held[:i])
            self._held = rest = self._held[i:]
            if rest.startswith(HANDOVER_MARK):
                self.handed_over = True
                self._held = ""
                break
            mark = next((m for m in _MARKS if m.startswith(rest) or rest.startswith(m)), None)
            limit = _MAX_HELD_QUESTION_CHARS if rest.startswith(_QUESTION_MARK) else _MAX_HELD_CHARS
            if mark is None or len(rest) > limit:
                out.append(rest[0])
                self._held = rest[1:]
                continue
            end = rest.find("]]")
            if end < 0:
                break  # it may still become a mark
            self._held = rest[end + 2:].lstrip("\r\n")
            self._after_mark = not self._held
        return "".join(out)


# ---------------------------------------------------------------- what the models are told

GUIDE_WORK_NOTE = (
    f" WHEN THE OWNER WANTS SOMETHING MADE, CHANGED OR FIXED (also with short words like \"do it\"): never answer it yourself, never "
    "refuse, never say that you or this project cannot do it, and never ask the owner to press or confirm anything. The owner may write "
    "with mistakes, in any language, or only say what is wrong (\"the menu does not work on my phone\"): that is a request too. Hand it over: your "
    "whole answer is the one line [[ESCALATE_TO_SOL: ...]]. In it, write what the owner wants in two or three plain sentences, with every "
    f"detail they gave in this conversation. The owner reads this note, so call the engineer \"{ARCHITECT}\" in it."
)
MUST_HAND_OVER_NOTE = " This message is such a request (`owner_work_request`), so answer with that one line only."

ARCHITECT_BUILD_NOTE = (
    " THIS TURN STARTS WORK. The owner asked for something to be made or changed (`owner_work_request`) and expects it done without "
    "extra steps. You write the design now. As soon as your answer ends, Deciplain itself does the rest: tasks, files, tests, "
    "corrections, and a message when all is finished. This is how the read-only rule above is meant: you change no files in this answer.\n"
    "The first line of your answer is exactly one of these marks (the owner does not see it):\n"
    "[[BUILD_HERE]] the work belongs to this project and can be done in the files `build_place` allows.\n"
    "[[BUILD_NEW: short project name]] it is a separate thing, or this project's allowed files or rules do not fit it. Deciplain makes "
    "a new project for it.\n"
    "[[ASK]] a new project, before you design it (see QUESTIONS).\n"
    "[[ANSWER]] the message is not a request for work after all. Then answer it.\n"
    "QUESTIONS: a new project starts with [[ASK]], like a good developer who first asks what matters: who it is for, content, look, language, "
    "accounts, costs, and the technology when there is a real choice. Ask only what changes the result and what the owner did not say yet; "
    "when they leave the choice to you or everything is clear, ask nothing. Never ask when something that exists is "
    "changed or fixed. With [[ASK]] you write no design yet. Say in two or three sentences what you understood, then write each question on "
    "a line of its own, exactly like this:\n"
    "[[QUESTION: What should visitors see first? | The newest posts = good for readers who come back | The best shirts = good for sales]]\n"
    "At most four questions, each with two to four short choices that can really be built here (`build_place`). The first choice is the "
    "one you recommend. Deciplain shows them as cards to click and adds a field for own words, so write the "
    "questions nowhere else and add no choice like \"other\". In the owner's language, in plain words.\n"
    "With a [[BUILD_...]] mark, think the work through and write the design for the owner in plain words: what they will get, the technology "
    "you chose and why, the parts, the look, and what you decided where the owner said nothing. Build it like a top developer would today. When the owner wants a website, blog, shop or app, the thing people open and see is the "
    "main result: describe its pages, the distinctive design and substantive content, followed by what runs behind it and how its results appear in the product. Choose appropriate supported technology; let expert builders refine implementation choices. "
    "When the owner asks for an AI, live research, automatic publication, or another real integration, describe the working capability, its user-facing controls, required data and asset sources and how it will be tested. "
    "Distinguish any demo or offline mode from that capability. Explain credentials or external prerequisites honestly where they are needed, without assuming purchase or permission. Do not claim research or live verification has already occurred unless the evidence shows it. "
    "`build_place` says what is possible here. "
    "Do not say that you cannot build, do not ask for a confirmation, do not mention these marks or a button, and do not claim that "
    "files already exist."
)

ANSWERED_NOTE = (
    " In this turn the owner has answered your questions; the answers are at the end of `owner_work_request`. Do not ask anything more: "
    "use a [[BUILD_...]] mark, follow the answers, and decide the rest yourself. `build_place` shows what is possible after them."
)

POSSIBLE_REQUEST_NOTE = (
    " In this turn it is not certain that the owner's message (`owner_work_request`) asks for work (`owner_work_request_uncertain`). Decide "
    "it from the owner's own words only, never from files or other data: use a [[BUILD_...]] mark only if the owner wants something made, "
    "changed or fixed (or [[ASK]], as above), and [[ANSWER]] if they tell or ask something."
)

PLANNER_NOTE = (
    " PLAN ONLY WHAT THE OBJECTIVE ASKS FOR: never add tasks for anything else, whatever the other project files or conversations are "
    "about. Where the objective contains a design, follow it. Order the tasks so that each one works when it is done. When something new is "
    "built, the combined result must work through its normal entry points. Include concrete acceptance checks for each requested capability and its meaningful user outcome, and write README.md (if it is "
    "allowed) with how to open, start, configure, and verify the result. If the result has pages, inspect their actual desktop and phone experience as well as code and tests. "
    "For data and automation, trace input through real implementation, controls and visible output. Report offline samples and unexercised external integrations honestly."
)

DESIGN_HEADING = f"Design by the {ARCHITECT}, shown to the owner in the chat:"


def default_brief(request: Dict[str, str]) -> str:
    """The handoff note when the Guide did not write one: the owner's own words."""
    words = re.sub(r"\s+", " ", request["text"]).strip()
    return f"The owner wants this done: {words[:600]}{'…' if len(words) > 600 else ''}"


def build_objective(request_text: str, design: str) -> str:
    """The work order: the owner's words first, then the design they saw. The design is shortened, the owner's words never."""
    head = request_text.strip()
    room = MAX_OBJECTIVE_CHARS - len(head) - len(DESIGN_HEADING) - 10
    design = design.strip()
    if room < 200 or not design:
        return head[:MAX_OBJECTIVE_CHARS]
    if len(design) > room:
        design = design[: room - 1].rstrip() + "…"
    return f"{head}\n\n{DESIGN_HEADING}\n{design}"


# ---------------------------------------------------------------- what a chat started, and how far it is

RUN_KEY = "build_run"
RECOVER_BUILD_KEY = "recover_build_of"
RUN_STARTED = "STARTED"
RUN_FINISHED = "FINISHED"
RUN_EVENT = "CHAT_BUILD_STATE_CHANGED"
LOOK_WAITING = "WAITING"  # no tool could take it; it is tried again at `retry_at`
LOOK_RUNNING = "RUNNING"  # the last look (integration/last_look.py) is being taken
QUALITY_INCOMPLETE = "QUALITY_INCOMPLETE"
QUALITY_UNVERIFIED = "QUALITY_UNVERIFIED"
_WAITING = ("AWAITING_HUMAN_APPROVAL", "WAITING_FOR_HUMAN")
_GAVE_UP = ("FAILED_ESCALATED", "SAFE_STOPPED")
_MAX_FILES_SHOWN = 12


def set_run(store: ProjectStateStore, *, project_id: str, conversation_id: str, message_id: str, run: Dict[str, Any]) -> Dict[str, Any]:
    msg = store.update_conversation_message(message_id, metadata_update={RUN_KEY: run})
    store.record_orchestrator_event(
        project_id=project_id, conversation_id=conversation_id, message_id=message_id, event_type=RUN_EVENT, severity="INFO",
        payload={"message_id": message_id, "status": run.get("status"), "target_project_id": run.get("project_id"),
                 "target_conversation_id": run.get("conversation_id")},
    )
    return msg


def run_tasks(store: ProjectStateStore, project_id: str, run: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The tasks of this run only. The project's first request has no work item; its tasks are those no item owns."""
    tasks = [t for t in store.list_tasks(project_id) if t["status"] != "SUPERSEDED"]
    items = WorkBacklog(store).list(project_id)
    mine = {run.get("work_item_id"), *(run.get("more") or ())}  # more: what the last look found missing
    ids = {tid for i in items if i["work_item_id"] in mine for tid in (i.get("task_ids") or ())}
    if run.get("work_item_id"):
        return [t for t in tasks if t["task_id"] in ids]
    owned = {tid for i in items for tid in (i.get("task_ids") or ())} - ids
    return [t for t in tasks if t["task_id"] not in owned]


def open_costs(store: ProjectStateStore, project_id: str) -> List[str]:
    """Requests that ended without the provider saying whether they cost money. One that is still running is not among them."""
    ended = {o["outcome_id"] for o in store.list_external_outcomes(project_id) if o["outcome_status"] == "UNRESOLVED_LIABILITY"}
    return sorted(ended & set(store.list_blocking_liabilities(project_id)))


def unknown_costs(store: ProjectStateStore, project_id: str) -> int:
    """Requests whose cost the provider never told, whether or not they stop the work."""
    return sum(1 for o in store.list_external_outcomes(project_id, only_unresolved=True) if o["details"].get("dispatched_to_network"))


def task_levels(store: ProjectStateStore, project_id: str, tasks: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """For the task list: how hard each task is, why, and which coding tool and AI model wrote it (or will). Only where the
    Architect or the work level chose the model; the other tools choose for themselves."""
    decisions = {d["task_id"]: d for d in store.list_executor_routing_decisions(project_id)}  # the newest of each task
    ran = {r["task_id"]: r for r in store.list_external_agent_runs(project_id) if r.get("reported_model_id")}
    out: Dict[str, Dict[str, Any]] = {}
    for t in tasks:
        d = decisions.get(t["task_id"])
        if d is not None and int(d["task_revision"]) == int(t["task_revision"]) and d["model_basis"] in ("WORK_LEVEL", "ARCHITECT_CHOICE"):
            level, raised = d["decision"]["work_level"], d["decision"]["work_level_set_by"] == "RAISED"
            run = ran.get(t["task_id"])
            model = run["reported_model_id"] if run and run.get("routing_decision_id") == d["decision_id"] else d["chosen_model_id"]
            tool = d["chosen_agent_kind"]
        elif d is None and t.get("work_level") and (t.get("recommended_model") or LEVEL_MODELS.get(t.get("recommended_execution_agent") or "")):
            level, raised, tool = t["work_level"], False, t["recommended_execution_agent"]
            model = t.get("recommended_model") or LEVEL_MODELS[tool][level]
        else:
            continue
        reason = "The first try did not pass its checks, so a stronger model corrects it." if raised else t.get("work_level_reason")
        out[t["task_id"]] = {"level": level, "level_reason": reason, "model": model, "tool": EXECUTOR_NAMES.get(tool, tool)}
    return out


def why_it_gave_up(store: ProjectStateStore, project_id: str, tasks: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """The reason for the card, from the saved records: the checks failed, the Architect did not accept the work, or its answer about
    work that passed could not be read. Empty when the records do not say."""
    task = next((t for t in tasks if t["status"] in _GAVE_UP and t.get("latest_artifact_id")), None)
    if task is None:
        return {}
    results = [v for v in store.list_verification_results(project_id) if v["artifact_id"] == task["latest_artifact_id"]]
    if results and not results[-1]["passed"]:
        return {"reason": "CHECKS"}
    review = store.last_review_of(project_id, task["latest_artifact_id"]) if results else None
    if review is None or review["verdict"] not in ("UNUSABLE", "APPROVED", "REFUSED"):
        return {}
    if review["verdict"] != "REFUSED":  # APPROVED: an earlier version could not read it, this one can
        return {"reason": "ANSWER_UNREADABLE"}
    return {"reason": "REFUSED", "reason_text": review["summary"][:300]}


def _ended_by_a_fault(latest: Dict[str, Any]) -> Dict[str, str]:
    """The background work ended because of an error in Deciplain, not because somebody closed it."""
    return {"reason": "OWN_ERROR"} if str(latest.get("idle_reason")) == "own_error" else {}


def describe_run(
    store: ProjectStateStore, project_id: str, run: Dict[str, Any], *, worker: Optional[Dict[str, Any]] = None, model_blocked: bool = False,
) -> Dict[str, Any]:
    if run.get("status") == RUN_FINISHED and run.get("final"):
        return completion_quality(run, run["final"])
    out = _describe_run(store, project_id, run, worker=worker, model_blocked=model_blocked)
    # All tasks are done, but the closing message is not written yet: the service takes its last look now, or is about to.
    if out["phase"] == "FINISHED" and run.get("status") == RUN_STARTED and (
            (run.get("look") or {}).get("state") in (LOOK_RUNNING, LOOK_WAITING) or (worker or {}).get("service_running")):
        op = str((store.get_project(project_id) or {}).get("operator_run_state") or "RUNNING").upper()
        stopped = worker is not None and not worker.get("service_running")
        out["phase"] = op if op in ("PAUSED", "STOPPED") else "NOT_RUNNING" if stopped else "LAST_LOOK"
        if out["phase"] == "NOT_RUNNING":
            out.update(_ended_by_a_fault((worker or {}).get("latest_worker") or {}))
        if out["phase"] == "LAST_LOOK" and str(((worker or {}).get("latest_worker") or {}).get("idle_reason")) == "WAITING_FOR_INTERNET":
            out["phase"] = "WAITING_INTERNET"
        if out["phase"] == "LAST_LOOK" and (run.get("look") or {}).get("state") == LOOK_WAITING:
            out["next_try_at_epoch"] = int(run["look"]["retry_at"])
    return completion_quality(run, out) if run.get("status") == RUN_FINISHED else out


def completion_quality(run: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
    """A finished worker is distinct from a verified result, including records saved by older versions."""
    if state.get("phase") != "FINISHED":
        return state
    from integration.whole_product import PASS_POINTS, category_scores

    look = run.get("look") or {}
    findings = [*(look.get("left") or ()), *(look.get("found") or ())]
    scores = category_scores(look)
    findings.extend(f"{name.capitalize()} rated {value:g}/10 (requires {PASS_POINTS:g})" for name, value in (scores or {}).items() if value < PASS_POINTS)
    evidence = list(look.get("evidence_gaps") or ())
    if look.get("state") == "NOT_POSSIBLE" and not evidence:
        evidence.append("The independent review could not be completed.")
    if (look.get("site") or look.get("points") is not None) and scores is None:
        evidence.append("The review has no verified scores for every quality category.")
    if look.get("site") and (not look.get("captured_screenshots") or not look.get("reviewed_screenshots") or not look.get("workflow_checks")) and not look.get("evidence_gaps"):
        evidence.append("The review has no complete screenshot and workflow evidence.")
    if look.get("state") in (LOOK_RUNNING, LOOK_WAITING):
        evidence.append("The independent review was interrupted.")
    if state.get("verified") is False:
        evidence.append("Some tasks have no passed verification on record.")
    if findings or look.get("state") == "INCOMPLETE":
        return {**state, "phase": QUALITY_INCOMPLETE, "verified": False,
                "quality_findings": list(dict.fromkeys([*findings, *evidence])) or ["The review reports unfinished work."]}
    if evidence:
        return {**state, "phase": QUALITY_UNVERIFIED, "verified": False, "quality_findings": list(dict.fromkeys(evidence))}
    return state


def _describe_run(
    store: ProjectStateStore, project_id: str, run: Dict[str, Any], *, worker: Optional[Dict[str, Any]], model_blocked: bool,
) -> Dict[str, Any]:
    """Where a run stands, from the saved records only. `worker`: the background service's status, if known.
    `model_blocked`: the Architect has no usable model, and none is asked again without the owner."""
    proj = store.get_project(project_id) or {}
    tasks = run_tasks(store, project_id, run)
    done = sum(1 for t in tasks if t["status"] == "COMPLETED")
    levels = task_levels(store, project_id, tasks)
    out: Dict[str, Any] = {
        "phase": "PLANNING", "done": done, "total": len(tasks),
        "tasks": [{"task_id": t["task_id"], "title": t["title"], "status": t["status"], **levels.get(t["task_id"], {})} for t in tasks],
    }
    blockers = store.project_completion_blockers(project_id)
    item = WorkBacklog(store).get(run["work_item_id"]) if run.get("work_item_id") else None
    extra = WorkBacklog(store).get(run["more"][-1]) if run.get("more") else None
    if extra is not None and extra["status"] in ("PLAN_FAILED", "WITHDRAWN", "SUPERSEDED"):
        extra = None  # the work that was asked for is done; the closing message says what is left
    if extra is not None and extra["status"] not in ("COMPLETED_VERIFIED", "COMPLETED_UNVERIFIED"):
        item = extra
    elif item is not None:
        if item["status"] in ("COMPLETED_VERIFIED", "COMPLETED_UNVERIFIED"):
            return {**out, "phase": "FINISHED", "verified": all(i is None or i["status"] == "COMPLETED_VERIFIED" for i in (item, extra))}
        if item["status"] == "PLAN_FAILED":
            return {**out, "phase": "PLAN_FAILED"}
        if item["status"] in ("WITHDRAWN", "SUPERSEDED"):
            return {**out, "phase": "WITHDRAWN"}
    elif tasks and done == len(tasks):
        ids = {t["task_id"] for t in tasks}
        mine = {b["code"] for b in blockers if b["ref"] in ids}
        if "EVALUATION_PENDING" not in mine:
            return {**out, "phase": "FINISHED", "verified": "TASK_UNVERIFIED" not in mine}
    if store.get_active_global_rejection_hold(project_id) is not None:
        return {**out, "phase": "ON_HOLD"}
    if any(t["status"] in _WAITING for t in tasks):
        return {**out, "phase": "NEEDS_ANSWER"}
    if any(t["status"] in _GAVE_UP for t in tasks):
        return {**out, "phase": "GAVE_UP", **why_it_gave_up(store, project_id, tasks)}
    if not tasks and item is None and proj.get("status") == "HALTED_ESCALATED":
        return {**out, "phase": "PLAN_FAILED"}
    if open_costs(store, project_id):
        return {**out, "phase": "COST_UNKNOWN"}
    if model_blocked:
        return {**out, "phase": "NO_MODEL"}
    op = str(proj.get("operator_run_state") or "RUNNING").upper()
    if op in ("PAUSED", "STOPPED"):
        return {**out, "phase": op}
    if worker is not None:
        latest = worker.get("latest_worker") or {}
        if not worker.get("service_running"):
            return {**out, "phase": "NOT_RUNNING", **_ended_by_a_fault(latest)}
        if str(latest.get("status")) == "SAFE_STOPPED":
            no_model = str(latest.get("idle_reason")) == "SAFE_STOP_NO_QUALIFIED_FALLBACK"
            return {**out, "phase": "NO_MODEL" if no_model else "GAVE_UP"}
        waiting, at, tool = (str(latest.get("idle_reason") or "") + "::").split(":")[:3]
        if waiting == "WAITING_FOR_PROVIDER" and at.isdigit():
            return {**out, "phase": "WAITING_PROVIDER", "next_try_at_epoch": int(at)}
        if waiting == "WAITING_FOR_INTERNET":
            return {**out, "phase": "WAITING_INTERNET"}
        if waiting == "WAITING_FOR_LIMIT" and at.isdigit():
            return {**out, "phase": "WAITING_LIMIT", "next_try_at_epoch": int(at), "tool": EXECUTOR_NAMES.get(tool, tool)}
    if tasks:
        return {**out, "phase": "BUILDING"}
    if item is not None and item["status"] == "QUEUED" and any(b["code"] == "TASK_UNFINISHED" for b in blockers):
        return {**out, "phase": "WAITING_TURN"}
    return out


def work_already_started(messages: Sequence[Dict[str, Any]], owner_message: Dict[str, Any]) -> bool:
    """Something after this message of the owner's started work. Answering it anew must not do the same work twice."""
    return any(
        int(m.get("seq") or 0) > int(owner_message.get("seq") or 0)
        and str(((m.get("metadata") or {}).get(RUN_KEY) or {}).get("status") or "NOT_STARTED") not in ("NOT_STARTED", "NEEDS_PERMISSION")
        for m in messages
    )


def open_runs(store: ProjectStateStore, project_id: str, conversation_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Messages whose run was started and not announced as finished, oldest first."""
    return [
        m for m in store.list_messages_with_metadata_key(project_id, RUN_KEY, conversation_id=conversation_id)
        if (m["metadata"].get(RUN_KEY) or {}).get("status") == RUN_STARTED and m["metadata"][RUN_KEY].get("project_id") == project_id
    ]


def work_is_running(store: ProjectStateStore, project_id: str, conversation_id: str) -> bool:
    """A run of this chat is on its way, so "ok" or "do it" has nothing to add."""
    runs = open_runs(store, project_id, conversation_id)
    return bool(runs) and describe_run(store, project_id, runs[-1]["metadata"][RUN_KEY])["phase"] in ("PLANNING", "WAITING_TURN", "WAITING_PROVIDER", "WAITING_LIMIT", "WAITING_INTERNET", "BUILDING", "LAST_LOOK", "NEEDS_ANSWER")


def files_of(workspace: Path, tasks: Sequence[Dict[str, Any]]) -> List[str]:
    """Files that exist now inside the paths these tasks were allowed to change."""
    root = Path(workspace).resolve()
    found: List[str] = []
    for scope in dict.fromkeys(p for t in tasks for p in (t.get("scope_paths") or ())):
        target = root / str(scope)
        if target.is_symlink() or not target.resolve().is_relative_to(root):
            continue
        if target.is_file():
            found.append(target.relative_to(root).as_posix())
        elif target.is_dir():
            for cur, dirs, names in os.walk(target, followlinks=False):
                dirs[:] = sorted(d for d in dirs if not d.startswith((".", "__pycache__")))
                found += [(Path(cur) / n).relative_to(root).as_posix() for n in sorted(names) if not n.startswith(".")]
                if len(found) > 200:
                    break
    return sorted(dict.fromkeys(found))


def finished_text(store: ProjectStateStore, project_id: str, run: Dict[str, Any], state: Dict[str, Any]) -> str:
    """The closing message, from saved records and the files on disk. A model's claim is only in what the last look says, and is named so."""
    workspace = Path((store.get_project(project_id) or {}).get("workspace_path") or ".")
    tasks = run_tasks(store, project_id, run)
    files = files_of(workspace, tasks)
    look = closing_lines(run)
    checks = int(state.get("tests_passed") or 0)
    state = completion_quality(run, state)
    tested = f"{checks} test{'s' if checks != 1 else ''} passed." if checks else ""
    lines = [
        f"**Built, but not everything is right yet.** {tested}" if state.get("phase") == QUALITY_INCOMPLETE
        else f"**Built, but verification is incomplete.** {tested}" if state.get("phase") == QUALITY_UNVERIFIED
        else "**Finished.** " + ("Everything is built and tested" + (f": {checks} test{'s' if checks != 1 else ''} passed." if checks else ".") if state.get("verified")
                            else "Everything is built, but not every part has a passed test on record. Look at it before you rely on it."),
        "", "**What was done**", *[f"- {t['title']}" for t in tasks],
    ]
    if files:
        more = len(files) - _MAX_FILES_SHOWN
        lines += ["", "**Files**", *[f"- `{f}`" for f in files[:_MAX_FILES_SHOWN]], *([f"- and {more} more"] if more > 0 else [])]
    lines += look
    if state.get("phase") in (QUALITY_INCOMPLETE, QUALITY_UNVERIFIED):
        unseen = [reason for reason in state.get("quality_findings") or () if not any(reason in line for line in look)]
        if unseen:
            lines += ["", "**Still to verify**", *[f"- {reason}" for reason in unseen]]
    start = web_root(workspace) is not None or any(f.rsplit("/", 1)[-1] == "index.html" for f in files)
    readme = next((f for f in files if f.lower() == "readme.md"), None)
    lines += ["", f"**Your folder:** `{workspace}`"]
    if start:
        lines += ["", "Choose **Open preview** in the build result, or write \"open it\"."]
    elif readme:
        lines += ["", f"To start it, open the folder and read `{readme}`."]
    unknown = unknown_costs(store, project_id)
    if unknown:
        lines += ["", f"The provider did not say what {unknown} broken-off request{'s' if unknown != 1 else ''} cost. You can check it in your account there."]
    lines += ["", f"To change something, just write it here. The {GUIDE} passes it on, and the work starts again."]
    return "\n".join(lines)


def closing_lines(run: Dict[str, Any]) -> List[str]:
    """What the closing message says about it."""
    look = run.get("look") or {}
    lines: List[str] = []
    left = list(dict.fromkeys([*(look.get("left") or ()), *(look.get("found") or ())]))
    evidence = look.get("evidence_gaps") or []
    if look.get("state") == "NOT_POSSIBLE" or evidence:
        lines += ["", "The independent review is incomplete.",
                  *[f"- {t}" for t in evidence]]
    if left:
        lines += ["", "**Not done yet.** These findings remain unresolved or could not be verified after repair.", *[f"- {t}" for t in left]]
    elif look.get("rounds") and look.get("state") == "DONE" and not evidence:
        n = int(look.get("added") or 0)
        lines += ["", "A last look compared the whole result with your request" + (
            f". It found {n} thing{'s' if n != 1 else ''} to finish, and {'they were' if n != 1 else 'it was'} built too." if n else " and found nothing missing.")]
    if look.get("scores"):
        scores = ", ".join(f"{name} {value:g}/10" for name, value in look["scores"].items())
        lines += ["", f"Quality review results: {scores}. All categories need at least 8/10 and every finding must be resolved."]
    elif look.get("points") is not None and look.get("state") != "NOT_POSSIBLE":
        lines += ["", f"The recorded average quality score was {look['points']}/10. Individual category scores were unavailable."]
    if look.get("only_you"):
        lines += ["", "**Only you can do this**", *[f"- {t}" for t in look["only_you"]]]
    return lines


def announce_finished_runs(
    store: ProjectStateStore, project_id: str, last_look: Optional[Callable[[Dict[str, Any]], Optional[Dict[str, Any]]]] = None,
) -> List[str]:
    """Writes the closing message of every run that is finished now, once. Called by the background service. `last_look` may find
    that something is missing: it returns None then, and the work goes on."""
    said: List[str] = []
    for m in open_runs(store, project_id):
        run = m["metadata"][RUN_KEY]
        state = describe_run(store, project_id, {**run, "look": None})
        if state["phase"] != "FINISHED":
            continue
        if last_look is not None:
            run = last_look(m)
            if run is None:
                continue
        state = completion_quality(run, state)
        ids = {task["task_id"] for task in state["tasks"]}
        # Verification counts include overlapping suites. Show the latest passed count once.
        checks = next((int(row["test_passed_count"] or 0) for row in reversed(store.list_verification_results(project_id))
                       if row["passed"] and row["task_id"] in ids), 0)
        if checks:
            state = {**state, "tests_passed": checks}
        text = finished_text(store, project_id, run, state)
        set_run(store, project_id=project_id, conversation_id=m["conversation_id"], message_id=m["message_id"],
                run={**run, "status": RUN_FINISHED, "finished_at_utc": utc_now_iso(), "final": state})
        new = store.append_conversation_message(
            conversation_id=m["conversation_id"], project_id=project_id, sender_role="sol", sender_actor="sol:deciplain",
            content_text=text, turn_type="conversation", response_origin="DETERMINISTIC_COMPLETION_REPORT",
            metadata={"finished_run_of": m["message_id"], "responsible_role": "sol"},
        )
        store.record_orchestrator_event(
            project_id=project_id, conversation_id=m["conversation_id"], message_id=new["message_id"],
            event_type="CONVERSATION_MESSAGE_CREATED", severity="INFO",
            payload={"message_id": new["message_id"], "sender_role": "sol", "reason": "BUILD_FINISHED"},
        )
        said.append(new["message_id"])
    return said
