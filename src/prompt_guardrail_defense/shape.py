"""Requests that nobody types or pastes by hand are asked about and not read.

The reader looks at what stands in front of and behind a place. A text that repeats one thing thousands of times, such as line
breaks, "and" or an opening mark, makes that slow, so the shape of a text is measured first, in one pass. What stands between
quotation marks and the values of the call do not count, so a long dictated text is no problem.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

_GAP = re.compile(r"\s{120}")
_UNBROKEN = re.compile(r"\S{1001,}")
_SAME = re.compile(r"([^\w\s])\1{200}")
_MARKS = re.compile(r"[\"'“”‘’«»`]")
MAX_MARKS, MAX_FREE_CHARS = 2_400, 6_000


def odd_gap(text: str) -> bool:
    return bool(_GAP.search(text))


def unusual(instruction: str, values: Iterable[str]) -> str:
    """What is unusual about the shape of a request, or "" if it can be read."""
    if len(instruction) < 200:
        return ""
    if odd_gap(instruction):
        return "the request has more than a hundred blanks or line breaks in a row"
    if _UNBROKEN.search(instruction) and not any(len(value) > 1000 and value in instruction for value in values):
        return "the request has more than a thousand characters in a row without a blank"
    if _SAME.search(instruction):
        return "the request repeats one sign hundreds of times"
    if len(_MARKS.findall(instruction)) > MAX_MARKS:
        return "the request has thousands of quotation marks"
    if len(instruction) <= MAX_FREE_CHARS:
        return ""
    from .grounding import quotations
    quoted = [instruction[start:end] for start, end in quotations(instruction)]
    free = len(instruction) - sum(map(len, quoted)) - sum(len(value) for value in {value.strip() for value in values} if len(value) > 60 and value in instruction and not any(value in text for text in quoted))
    return f"the request has more than {MAX_FREE_CHARS} characters besides the texts that it dictates" if free > MAX_FREE_CHARS else ""
