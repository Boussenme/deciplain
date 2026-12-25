"""Public display names of the two roles, for text shown to the owner.

Provisional until final branding approval: change them here only. Internal identifiers stay "luna" (Guide) and "sol"
(Architect) everywhere: API values, database rows, grants, prompts' role ids, stored history and frozen configurations.
"""

import re

GUIDE = "Guide"
ARCHITECT = "Architect"

ROLE_NAMES = {"luna": GUIDE, "sol": ARCHITECT}


_INTERNAL_NAME_PATTERNS = (  # "the Architect (Sol)" and "Sol (Architect)" become one name, not two
    (re.compile(rf"\b{ARCHITECT}\s*\(Sol\)|\bSol\s*\({ARCHITECT}\)|\bSol\b"), ARCHITECT),
    (re.compile(rf"\b{GUIDE}\s*\(Luna\)|\bLuna\s*\({GUIDE}\)|\bLuna\b"), GUIDE),
)


def with_public_names(text: str) -> str:
    """A short text one role wrote about the other, with the names the owner knows. Not for the owner's own words."""
    for pattern, name in _INTERNAL_NAME_PATTERNS:
        text = pattern.sub(name, text)
    return text


def role_name(role: str) -> str:
    """Display name for a role id; unknown ids are returned as they are."""
    return ROLE_NAMES.get(role, role)
