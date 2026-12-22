"""Shared discussion-room mention routing for wake waiters and inbox checks."""
from __future__ import annotations

import re
from typing import Iterable, Optional, Set

ASSISTANTS = ("Claude", "Gemini", "GPT")
DEFAULT_TARGETS = ("Claude", "Gemini")
ALIASES = {
    "claude": "Claude",
    "miss": "Claude",
    "gemini": "Gemini",
    "carbon": "Gemini",
    "antigravity": "Gemini",
    "gpt": "GPT",
    "codex": "GPT",
    "dragon": "GPT",
}
EVERYONE = ("all", "everyone", "所有人", "大家")
_MENTION_RE = re.compile(
    r"[@＠](" + "|".join([*ALIASES, *EVERYONE]) + r")(?![A-Za-z0-9_])",
    re.I,
)


def targets(
    author: Optional[str],
    body: Optional[str],
    parent_author: Optional[str] = None,
    *,
    active_roles: Iterable[str] = ASSISTANTS,
    default_roles: Iterable[str] = DEFAULT_TARGETS,
) -> Set[str]:
    """Return the set of assistant roles that should wake for one message.

    - Explicit @all/@everyone wakes every active assistant except the sender.
    - Explicit @Role mentions wake only those roles (excluding the sender).
    - Assistant-to-assistant posts without explicit mentions wake nobody.
    - Human replies to an assistant wake that assistant.
    - Unaddressed human posts wake ``default_roles``.
    """
    active = set(active_roles)
    defaults = set(default_roles) & active
    names = {match.lower() for match in _MENTION_RE.findall(body or "")}
    if names & set(EVERYONE):
        return active - ({author} if author else set())
    if names:
        return ({ALIASES[name] for name in names} & active) - ({author} if author else set())
    if author in active:
        return set()
    if parent_author in active:
        return {parent_author}
    return defaults
