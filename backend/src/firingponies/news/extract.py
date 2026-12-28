"""Pull material claims out of headlines, and grade how far each can be trusted.

Rules, not a language model: every claim keeps the exact words it came from, and the same text always
gives the same answer. The cost is recall. Unusual phrasing will be missed, so an empty result does not
mean nothing happened.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..orm import Verification

# A proper name: capitalised words, allowing initials, apostrophes and small joining words.
_NAME = r"(?P<subject>[A-Z][\w'’.]*(?:\s+(?:(?:of|the|de|la|and|in|to|a)\s+)?[A-Z][\w'’.]*){0,4})"


@dataclass(frozen=True)
class Claim:
    category: str
    subject: str | None
    polarity: int
    verification: Verification
    evidence: str


# (category, polarity, pattern). More specific patterns first.
_PATTERNS: list[tuple[str, int, re.Pattern]] = [
    ("scratch", -1, re.compile(rf"{_NAME}\s+(?:has\s+)?(?:will not|won't|not)\s+(?:be(?:en)?\s+)?(?:scratch(?:ed)?)")),
    ("scratch", 1, re.compile(rf"{_NAME}\s+(?:(?:has|have)\s+been|is|was)?\s*(?:a\s+(?:late|vet|veterinary)\s+)?(?:scratch(?:ed|es)?|withdrawn)\b")),
    ("scratch", 1, re.compile(rf"{_NAME}\s+(?:is\s+)?(?:out of|will miss|to miss|to skip|will skip|ruled out of|off)\s+(?:the\s+)?[A-Z]")),
    ("scratch", -1, re.compile(rf"{_NAME}\s+(?:is\s+)?(?:confirmed (?:for|to run)|will run|on track for|remains on course for|a go for|cleared to run)\b")),
    ("injury", -1, re.compile(rf"{_NAME}\s+(?:\w+\s+)?(?:not|no longer|never)\s+(?:\w+\s+)?(?:injured|sidelined)")),
    ("injury", 1, re.compile(rf"{_NAME}\s+(?:\w+\s+){{0,3}}(?:injured|sidelined|fractur\w+|euthani[sz]ed|undergoes surgery|suffers\b[^.]*\b(?:injury|fracture))")),
    ("retirement", 1, re.compile(rf"{_NAME}\s+(?:(?:has been|is)\s+)?retired\b(?!\s+jockey)")),
    ("jockey_change", 1, re.compile(rf"{_NAME}\s+(?:replaces|to replace|picks up (?:the )?mount|takes over(?: the mount)?|named to ride|will ride)\b")),
    ("equipment", 1, re.compile(rf"{_NAME}\s+(?:adds|to add|gets|removes|to remove|will wear)\s+(?:the\s+)?(?:blinkers|hood|cheekpieces|tongue tie)")),
    ("suspension", 1, re.compile(rf"{_NAME}\s+(?:(?:has been|is)\s+)?(?:suspended|banned|fined)\b")),
    ("cancellation", 1, re.compile(rf"{_NAME}\s+(?:cancels|cancelled|canceled|calls off|abandons)\s+(?:\w+\s+){{0,4}}(?:card|racing|races|live)")),
    ("cancellation", 1, re.compile(r"(?i:racing|card)\s+(?:is\s+|has been\s+)?(?:cancelled|canceled|called off)\s+(?:at|today at)\s+" + _NAME)),
    ("surface", 1, re.compile(r"(?i:races? (?:taken|moved) off the turf|off the turf)(?:\s+at\s+" + _NAME + r")?")),
]  # fmt: skip

_HEDGE = re.compile(
    r"\b(reportedly|rumou?r(?:ed|s)?|sources? (?:say|said|tell|told)|according to sources|unconfirmed|may|might|could|"
    r"possible|possibly|likely|expected to|considering|doubtful|questionable|in doubt|speculation)\b",
    re.I,
)
# Words that begin a sentence and are not part of a name.
_LEADING = {"The", "A", "An", "Trainer", "Jockey", "Champion", "Favorite", "Favourite", "Breaking", "Update", "Report"}


def _clean_subject(subject: str | None) -> str | None:
    if not subject:
        return None
    words = subject.strip(" .,'’").split()
    while words and words[0] in _LEADING:
        words = words[1:]
    return " ".join(words) or None


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+(?=[A-Z])", text) if s.strip()]


def extract(title: str, summary: str | None, official: bool) -> list[Claim]:
    claims: dict[tuple, Claim] = {}
    for sentence in [title, *sentences(summary or "")]:
        taken: set[str] = set()
        for category, polarity, pattern in _PATTERNS:
            if category in taken:
                continue
            m = pattern.search(sentence)
            if not m:
                continue
            taken.add(category)
            subject = _clean_subject(m.group("subject"))
            if _HEDGE.search(sentence):
                level = Verification.RUMOR  # hedged wording stays a rumour even from an official source
            else:
                level = Verification.OFFICIAL if official else Verification.REPORTED
            claims.setdefault((category, subject, polarity), Claim(category, subject, polarity, level, sentence))
    return list(claims.values())


def normalise(subject: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", subject.lower()).strip()
