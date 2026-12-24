"""Shared discussion-room mention routing for wake waiters and inbox checks."""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Optional, Set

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


def forwarded(body: Optional[str]) -> Set[str]:
    """Assistants an answer hands work to: only an @name that opens a line counts."""
    heads = (_MENTION_RE.match(line.strip()) for line in (body or "").splitlines())
    return {ALIASES[head[1].lower()] for head in heads if head and head[1].lower() in ALIASES}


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


def woken(post: Mapping[str, Any], parent_author: Optional[str] = None) -> Set[str]:
    """Desktop sessions one saved message should wake.

    ``live_roles`` names the assistants who already answer it in the room, so
    their desktop sessions stay asleep. A brainstorm message wakes no desktop,
    and neither does a sticker or one left from a phone that may not start assistants.
    """
    here = set(post.get("live_roles") or ())
    if post.get("storm") or post.get("held") or post.get("sticker"):
        return set()
    return targets(post.get("author"), post.get("body"), parent_author,
                   default_roles=here or DEFAULT_TARGETS) - here
