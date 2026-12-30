"""Is there an internet connection right now? Work that needs it waits for it, instead of failing and using up its tries.

Only a connection is opened and closed again: nothing is sent, and nothing about the user or the project leaves the computer."""

from __future__ import annotations

import queue
import re
import socket
import threading
from typing import Callable, Sequence, Tuple
from urllib.request import getproxies

# Well known names of different companies: one that is down or blocked does not count as "no internet".
PLACES = (("api.anthropic.com", 443), ("www.google.com", 443), ("openrouter.ai", 443), ("github.com", 443))
LONGEST_LOOK_SECONDS = 6.0
LOOK_AGAIN_SECONDS = 10.0

# What the coding tools and the system say when a connection breaks. Read only from the error of a run that failed.
_BROKEN = re.compile(
    r"(?i)\b(?:connection\s+(?:error|refused|reset|closed|timed\s+out|lost)|econnrefused|econnreset|etimedout|enotfound|eai_again|enetunreach|enetdown|"
    r"fetch\s+failed|no\s+such\s+host|network\s+(?:error|is\s+down|is\s+unreachable)|unable\s+to\s+connect\s+to|i/o\s+timeout|error\s+sending\s+request|"
    r"could\s+not\s+resolve\s+host|dns\s+(?:lookup\s+failed|error)|temporary\s+failure\s+in\s+name\s+resolution|stream\s+disconnected)\b")


def sounds_like_a_broken_connection(text: str) -> bool:
    return bool(_BROKEN.search(text or ""))


def is_there(places: Sequence[Tuple[str, int]] = PLACES, *, wait: float = LONGEST_LOOK_SECONDS,
             connect: Callable[..., object] = socket.create_connection) -> bool:
    """True as soon as one place answers. Behind a proxy a direct connection says nothing, so the internet is taken to be there."""
    if any(getproxies().get(k) for k in ("https", "http", "all")):
        return True
    answers: "queue.Queue[bool]" = queue.Queue()

    def ask(place: Tuple[str, int]) -> None:
        try:
            connect(place, timeout=wait).close()  # type: ignore[attr-defined]
            answers.put(True)
        except OSError:
            answers.put(False)

    for place in places:  # looking up a name can hang longer than any time limit, so each one has its own thread
        threading.Thread(target=ask, args=(place,), name="internet-look", daemon=True).start()
    try:
        return any(answers.get(timeout=wait) for _ in places)
    except queue.Empty:
        return False
