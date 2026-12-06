"""Tells when two rules say the same thing, or are about the same subject.

Plain word overlap, no model: it catches repeats and near-repeats so that the write command can
refuse them. Judging a real contradiction is left to Claude, which is shown the related entries.
"""
import re
import unicodedata
from typing import FrozenSet, List

STOPWORDS = frozenset(
    """
    a an the to of in on at for from by with without and or but if then else when while until
    before after as is are was were be been it its this that these those there here we you i our
    your they them do does did dont doesnt not no never always only just must should shall will
    would can could may might need have has had so than too very all any each every per via into
    out up down over under again also instead rather please make sure use using used
    """.split()
)

# Two rules are "alike" from this much overlap of their words.
JACCARD_ALIKE = 0.5
CONTAINED_ALIKE = 0.75
# ... and "related" (shown to Claude, not refused) from this much.
JACCARD_RELATED = 0.2


def words(text: str) -> List[str]:
    text = unicodedata.normalize("NFKC", text).lower()
    text = text.replace("'", "").replace("’", "")
    return re.findall(r"[^\W_]+", text)


def normalized(text: str) -> str:
    return " ".join(words(text))


def _stem(word: str) -> str:
    """A crude stem: enough for 'merged', 'merges' and 'merge' to count as one word."""
    if not word.endswith("ss"):
        for suffix in ("ing", "ed", "es", "s"):
            if word.endswith(suffix) and len(word) - len(suffix) >= 3:
                word = word[: -len(suffix)]
                break
    if word.endswith("e") and len(word) > 3:
        word = word[:-1]
    return word


def tokens(text: str) -> FrozenSet[str]:
    found = words(text)
    kept = [word for word in found if word not in STOPWORDS] or found
    return frozenset(_stem(word) for word in kept)


def _jaccard(first: FrozenSet[str], second: FrozenSet[str]) -> float:
    if not first or not second:
        return 0.0
    return len(first & second) / float(len(first | second))


def same(first: str, second: str) -> bool:
    """The same words in the same order, whatever the case and punctuation."""
    return normalized(first) == normalized(second)


def alike(first: str, second: str) -> bool:
    """Near enough to be one rule said twice, or a new version of it."""
    one, two = tokens(first), tokens(second)
    if _jaccard(one, two) >= JACCARD_ALIKE:
        return True
    smaller = min(len(one), len(two))
    return smaller >= 3 and len(one & two) / float(smaller) >= CONTAINED_ALIKE


def related(first: str, second: str) -> bool:
    """About the same subject: worth a look, not a refusal."""
    return _jaccard(tokens(first), tokens(second)) >= JACCARD_RELATED
