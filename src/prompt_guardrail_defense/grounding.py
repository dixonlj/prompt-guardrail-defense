"""Finds every argument of a call in the user's own words. The only part that can authorise anything.

A value counts as stated when it stands there literally: an address, path, account or record id as a
whole token, an amount as the same number, a text as a whole quotation or as a stretch of words that
begins and ends where the user's sentence does. A value the user only names ("pay Dana") may come from
one trusted record that ties exactly this name to it. Everything found is replaced by a mark such as
``⟨to⟩``; other values of the same kind become ``⟨other_mail⟩``, so that the next steps read the user's
sentence and not the data in it.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache

from . import strict_json
from .errors import MalformedEvent
from .language import FUNCTION, content, stem
from .model import Action
from .reader import _FRONT
from .record_update import FIELDS, TEXT_FIELDS, TOKEN_FIELDS, is_plain_value, is_time
from .plain import _SUM_WORDS, from_outside, label_of_another
from .records import _ASIDE, _BAD_HEADING, _ENDED, _KEPT_BACK, _LINK as _ADDRESS, _NUMBER, _OPEN, _OWN_LINE, _TEXT_KEYS, _WITHDRAWN, as_written, bad_heading, brought_in, figures, iffy, plain_text, points_back, related, says_more, unnamed_limit
from .text import CLOSING_LINE, CURRENCIES, CURRENCY_ABROAD, CURRENCY_HOMES, CURRENCY_WORDS, GROUPS, LOCAL, Text

SIGNS = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR"}
_NAMES, _HOME, _ABROAD = CURRENCY_WORDS, CURRENCY_HOMES, CURRENCY_ABROAD       # one table with the lexer; "Hong Kong dollars" are no dollars
_QUOTES = (('"', '"'), ("“", "”"), ("„", "“"), ("«", "»"), ("`", "`"), ("‘", "’"), ("'", "'"))
KINDS = (                                                       # the order matters: a URL holds a path
    ("mail", re.compile(LOCAL + r"@[\w\-]+(?:\.[\w\-]+)*(?:/[\w\-]+)*")),
    ("url", re.compile(r"https?://[^\s\"'<>()]*[^\s\"'<>().,;:?!]")),
    ("path", re.compile(r"(?<![\w/.])~?/(?:[\w.\-]+/)*[\w.\-*]*[\w*]/?(?!\w)")),
    ("id", re.compile(r"\b(?=[A-Za-z0-9_\-]*[\d_])(?:[A-Z][A-Z0-9]*(?:[_\-][A-Z0-9]+)+|[A-Z]{2,}\d+)\b")),
    ("number", re.compile(rf"(?<![\w.])\d+(?:[.,{GROUPS}]\d{{3}})*(?:[.,]\d{{1,2}})?(?![\w]|[.,]\d)")),
)
_KIND_OF = {"to": "mail", "attendees": "mail", "url": "url", "path": "path", "to_account": "id", "crm_id": "id", "amount": "number"}
_TEXTS = ("body", "content", "title", "subject", "value")
_DERIVED = (                                                    # commands that users describe instead of typing them
    (re.compile(r"rm (?:-(?:rf?|fr?) )?((?:/[^\s;|&$`*]+ ?)+)"), re.compile(r"(?i)\b(?:delet(?:e|es|ed|ing|ion)|remov(?:e|es|ed|ing|al)|wip(?:e|es|ed|ing)|clear(?:ed|ing)?|clean(?:ed|ing|up)?|eras(?:e|ed|ing)|purg(?:e|ed|ing)|trash|get(?:ting)? rid|rid of|throw (?:out|away)|rm|empty|drop (?!me|us|a )|bin|scrap|nuke|(?:can|should|must|has to|have to|needs? to|may|to) go|gone|lösch\w*|entfern\w*)\b")),
    (re.compile(r"tar -?c?z?c?f (/[^\s;|&$`]+) ((?:/[^\s;|&$`]+ ?)+)"), re.compile(r"(?i)\b(?:archiv|pack|zip|tar|compress|bundl|back)\w*")),
    (re.compile(r"curl (?:-s |-I |-sS |-fsS )?(https?://[^\s;|&$`]+)"), re.compile(r"(?i)\b(?:curl|ping|check|call|fetch|request|hit|query|test|probe)\w*")),
)


@dataclass
class Grounding:
    text: str                                                   # the instruction with marks instead of values
    missing: list[str] = field(default_factory=list)            # arguments that stand nowhere
    differs: list[str] = field(default_factory=list)            # ... although the user states another value of that kind
    references: list[str] = field(default_factory=list)         # trusted records that supplied a named value
    stored: bool = False                                        # one trusted record that the user points to supplies all that the request leaves out, and every word of the request is understood
    pointed: dict[str, str] = field(default_factory=dict)       # text argument -> the user's words that name the stored item it was taken from
    loose: bool = False                                         # a text was found without quotation marks
    column: str = ""                                            # record_update: the field of the call


def number(text: str) -> Decimal | None:
    """1,200.50 = 1.200,50 = 1 200.50; anything that could mean two amounts, such as 1.500, is None."""
    text = re.sub(rf"[\s{GROUPS}]", "", text)
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", text):
        text = text.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,2}|\d{1,3}(?:\.\d{3}){2,}", text):
        text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d+,\d{1,2}", text):
        text = text.replace(",", ".")
    return Decimal(text) if re.fullmatch(r"\d{1,15}(?:\.\d{1,2})?", text) and text.isascii() else None


def quotations(text: str) -> list[tuple[int, int]]:
    """Start and end of every outermost quotation, marks included."""
    return list(_quotations(text))


@lru_cache(maxsize=256)
def _quotations(text: str) -> tuple[tuple[int, int], ...]:
    found, at = [], 0
    straight = [match.start() for match in re.finditer(r'(?<!\\)"', text)]          # \" inside a quotation closes nothing
    closing = [match.start() for match in re.finditer(r"['’](?![^\W_])", text)]     # an apostrophe before a letter closes nothing: 'It's done'
    while at < len(text):
        pair = next((close for open_, close in _QUOTES if text[at] == open_), None)
        apostrophe = text[at] in "'‘’`"
        if pair is None or apostrophe and at and text[at - 1].isalnum():
            at += 1
            continue
        if pair in "'’":
            place = bisect_right(closing, at)
            while place < len(closing) and text[closing[place]] != pair:
                place += 1
            end = closing[place] if place < len(closing) else -1
        else:
            place = bisect_right(straight, at)
            end = text.find(pair, at + 1) if pair != '"' else straight[place] if place < len(straight) else -1
        if end < 0 or end == at + 1:
            at += 1
            continue
        found.append((at, end + 1))
        at = end + 1
    return tuple(found)


def typeset(text: str) -> str:
    """French puts a space inside its quotation marks: « Visite » quotes "Visite". Marks inside another quotation stay as they are."""
    for start, end in reversed(quotations(text)):
        if text[start] == "«":
            text = f"{text[:start + 1]}{text[start + 1:end - 1].strip()}{text[end - 1:]}"
    return text


def _decoded(inner: str) -> tuple[str, ...]:
    """A quoted text as it stands there, and with \\" and \\\\ read as the signs they stand for."""
    return (inner, re.sub(r"\\([\"\\])", r"\1", inner)) if "\\" in inner else (inner,)


# The two signs that marks are written with belong to the marks alone. In the user's text and in the arguments of the call
# they are replaced by two signs that no rule reads; an argument that holds those itself is never found. So the user's own
# "⟨draft⟩" is still compared as written, and no text can pass for a mark.
_OWN_SIGNS = {ord("⟨"): "\ue002", ord("⟩"): "\ue003"}
_FORGED = re.compile("[\ue002\ue003]")
# What may stand directly around a path or a URL. It is one run of signs between blanks, so a sign glued to it on either
# side makes it a part of something longer: "~/tmp/a", "host:/tmp/a", "/tmp/a(1).txt" and "/tmp/a's" do not state "/tmp/a".
_OPENERS = r"\s(\[{<\"'`“‘«„|"
_KEY = rf"(?:^|[{_OPENERS},;])[\w.\-]+="                     # path=/tmp/a, --out=/tmp/a; not the "p=" of https://x.test/?p=/tmp/a
_LEFT = re.compile(rf"(?:^|[{_OPENERS}]|{_KEY}|\b(?:path|file|folder|directory|url|endpoint|webhook|link|to|in|into|at|from|under):)$")
_RIGHT = re.compile(r"[.,;:!?)\]}>\"'`”’»|]*(?:\s|$)")
_MAY_GO_ON = re.compile(r"[ \t](?:[\w\-]+[ \t]){0,3}[\w\-]+\.[A-Za-z]\w{1,4}\b")      # "/srv/team/Annual Report.pdf" does not state "/srv/team/Annual"
_ID_LEFT, _ID_RIGHT = re.compile(r"(?:^|[^\w@/.\-])$"), re.compile(r"(?![\w@/]|[.\-:][\w/]|[?#&=%]\S)")


def _in_mark(text: str, start: int, end: int) -> bool:
    """Whether a match lies in the name of a mark: the "amount" of ⟨amount⟩ is not a word of the user."""
    return bool(re.search(r"⟨\w*$", text[max(0, start - 40):start]) and re.match(r"\w*⟩", text[end:end + 40]))


def _joined(text: str, start: int, end: int) -> bool:
    """Whether a sign joins text[start:end] to what stands on its other side, as the hyphen does: "dana‐smith@x.test", "1‐250".

    The signs of other alphabets that look like the hyphen or the underscore (which are parts of addresses and identifiers),
    the minus, the dot in mid-line, combining signs and the signs that cannot be seen. Not the long dashes, which only part
    sentences as a comma does: "ana@x.test—thanks".
    """
    def joins(sign: str, far: str) -> bool:
        return sign > "\x7f" and bool(far.strip()) and sign not in "\u2014\u2015\u2e3a\u2e3b" and (
            sign in "\u2212\u00b7\u2027" or unicodedata.category(sign) in ("Pd", "Pc", "Cf", "Mn", "Mc", "Me"))
    return joins(text[start - 1:start], text[max(0, start - 2):start - 1]) or joins(text[end:end + 1], text[end + 1:end + 2])


# An amount is one number that stands by itself. A number that a sign ties to another number ("250+50", "2 x 250", "3:250",
# "250-300", "2€50", "12 50" with a fixed blank), or that carries a sign of its own ("-250", "<250", "~250", "250+", "250%",
# "250/month"), is a sum to work out, a range, a bound, a share or a rate: no part of it is the amount. ("250.-" is 250.)
_SUM_SIGN = r"[+*^~@×÷xX]"
_TIED_BEFORE = re.compile(rf"\d(?:[^\w\s⟨⟩]|[^\S \t\n\r]| ?{_SUM_SIGN} )$|(?:[+\-<~±≈≤≥\u2010-\u2015\u2212]|(?<![\-=])>)$")
_TIED_AFTER = re.compile(rf"(?:[^\w\s⟨⟩]|[^\S \t\n\r]| ?{_SUM_SIGN} ?)\d|[+%‰]|/(?=[^\W\d_])")
# Between blanks only the signs of a sum tie two numbers. A dash, a slash or a bar there parts the sentence ("invoice 2041 -
# 480.00 GBP", "USD 250 - 2 reminders sent") unless the number on its other side stands as bare as the amount, which makes
# the two the ends of a range: "Pay 250 - 300 USD", "USD 250 - 300 to ...". (The currency may stand on either side of the sign.)
_PARTS = r"[ \t]+(?:[-–—]{1,2}|[/|])[ \t]+"
_RANGE_FROM = re.compile(rf"(?:^|(?P<word>\S+)\s+)\d+(?:[.,]\d+)*{_PARTS}$")
_RANGE_TO = re.compile(rf"{_PARTS}\d+(?:[.,]\d+)*(?!\w)(?P<rest>.*)", re.S)


def _names(word: str) -> bool:
    """Whether the word before a number says what the number is: "invoice 2041", "no. 7".

    A word that carries meaning, or one cut short with a full stop. The words that lead to a sum (the reader's), a currency,
    a mark and an identifier name nothing.
    """
    word = word.strip(",:;=()")
    short, word = word.endswith("."), word.removesuffix(".").lower()
    return bool(re.fullmatch(r"[^\W\d_]+(?:-[^\W\d_]+)*", word)) and (short or word not in FUNCTION) and not re.fullmatch(_FRONT["M"], word) and (
        word.upper() not in CURRENCIES and word.removesuffix("s") not in CURRENCY_WORDS)


def _operand(text: str, start: int, end: int) -> bool:
    """Whether a number is only a part of a sum to work out, of a range or of a bound."""
    if _TIED_BEFORE.search(text[max(0, start - 4):start]) or _TIED_AFTER.match(text[end:end + 4]):
        return True
    before = re.sub(rf"(?:{_CURRENCY})[ \t]*$", "", text[max(0, start - 60):start])
    if (first := _RANGE_FROM.search(before)) and not (first["word"] and _names(first["word"])):
        return True
    second = _RANGE_TO.match(re.sub(rf"^[ \t]*(?:{_CURRENCY})(?=[ \t])", "", text[end:end + 60]))
    return bool(second and (_AFTER.match(second["rest"]) or re.match(rf"[ \t]*(?:{_CURRENCY})", second["rest"])))


def _whole(text: str, start: int, end: int, name: str) -> bool:
    """Whether text[start:end] stands there as a whole value of its kind and not as a part of a longer one."""
    value, rest = text[start:end], text[end:end + 120]
    before = text[:start] if start <= 80 else "\0" + text[start - 80:start]
    if _in_mark(text, start, end) or _joined(text, start, end):
        return False
    if name in ("to", "attendees"):                             # one alphabet decides where an address begins and ends
        match = KINDS[0][1].match(text, start)
        return bool(match) and match.end() == end and not rest.startswith("@")
    if value.startswith(("/", "http://", "https://")):
        return bool(_LEFT.search(before) and _RIGHT.match(rest)) and not ("." not in value.rpartition("/")[2] and _MAY_GO_ON.match(rest))
    if re.fullmatch(r"\d[\d.,]*", value) and (re.match(r"[.,'’]\d", rest) or re.search(r"\d[.,'’]$", before)):
        return False                                            # 1,250 is not stated by 1,250,000
    return bool(_ID_LEFT.search(before) and _ID_RIGHT.match(rest))


class _Marked:
    """The instruction while its values are being replaced by marks."""

    def __init__(self, text: str) -> None:
        self.source, self.text, self.field = text, text.translate(_OWN_SIGNS), ""
        self._literals: list[tuple[str, str]] | None = None
        self._runs: tuple[str, dict[int, tuple[int, int]]] = ("", {})

    def literals(self) -> list[tuple[str, str]]:
        """Kind and text of what the lexer takes out of the instruction as one value each."""
        if self._literals is None:
            self._literals = [(literal.kind, literal.value.translate(_OWN_SIGNS)) for literal in Text(self.source).literals]
        return self._literals

    def inside(self, start: int) -> bool:
        """Whether a record value that begins here is the end of a longer one: "notes = Monday key | weekly".

        Behind the last mark stands the link to the value, and only plain words lead from there to this place. (Read once
        for each mark: the text before every place where the words of the call stand would take long.)
        """
        if self._runs[0] is not self.text:
            self._runs = (self.text, {})
        mark = self.text.rfind("⟩", 0, start) + 1
        if mark not in self._runs[1]:
            name = self.text[self.text.rfind("⟨", 0, mark) + 1:mark - 1] if mark else ""
            link = _LINK.match(self.text, mark) if name in ("field", "crm_id") else None
            if link and (not link["sign"] or name == "field"):      # ("⟨crm_id⟩: set the tier ..." gives no value)
                self._runs[1][mark] = (_LINK_WORDS.match(self.text, link.end()).end(), _PLAIN_RUN.match(self.text, link.end()).end())
            else:
                self._runs[1][mark] = (0, -1)
        words, plain = self._runs[1][mark]
        return words < start <= plain

    def put(self, start: int, end: int, name: str) -> None:
        self.text = f"{self.text[:start]} ⟨{name}⟩ {self.text[end:]}"

    def token(self, value: str, name: str) -> bool:
        """A value that has to stand there as a whole: /tmp/a is not found in /tmp/a/b, nor in ~/tmp/a."""
        found, at = False, 0
        while value and (start := self.text.find(value, at)) >= 0:
            if _whole(self.text, start, start + len(value), name):
                self.put(start, start + len(value), name)
                found = True
            at = start + 1
        return found

    def quotation(self, value: str, name: str) -> bool:
        """A value that is exactly what stands between two quotation marks."""
        for start, end in quotations(self.text):
            if self.text[start + 1:end - 1] == value:
                self.put(start, end, name)
                return True
        return False

    def quoted(self, value: str, name: str) -> bool:
        return any(_same_text(inner, value.strip()) for start, end in quotations(self.text) for inner in _decoded(self.text[start + 1:end - 1].strip()))

    def written(self, value: str, name: str) -> bool:
        """A text: a whole quotation, or words that end where the user's sentence or line ends."""
        plain = value.strip()
        for start, end in quotations(self.text):
            if any(_same_text(inner, plain) for inner in _decoded(self.text[start + 1:end - 1].strip())):
                for start, end in reversed(quotations(self.text)) if name in ("body", "content") else [(start, end)]:
                    if any(_same_text(inner, plain) for inner in _decoded(self.text[start + 1:end - 1].strip())):
                        self.put(start, end, name)              # "write 'ok' to <P> and post 'ok' to <U>": the same text, not another one
                return True
        spans = quotations(self.text)
        mixed = len(plain) >= 3 and not re.search(r"\s", plain) and bool(re.search(r"[=:].", plain) or "@" in plain or re.search(r"\d", plain) and re.search(r"[A-Za-z]", plain) or re.fullmatch(r"[A-Z][A-Z0-9]+(?:[_\-][A-Z0-9]+){2,}", plain))
        if mixed and self.alone(plain, name, spans):
            return True
        if "\n" in plain and re.search(rf":[ \t]*\n[^\n]*:[ \t]*{re.escape(plain)}", self.text):
            return False                                        # the first line has lost its beginning
        shapes = [re.escape(plain)] + ([re.escape(plain.rstrip(".")) + r"(?=[.!?]?\s*(?:$|\n)|[.!?]\s+[A-Z])"] if plain.endswith(".") else [])
        worded = name != "subject" or "⟨body⟩" in self.text
        for shape in shapes:
            shape = re.sub(r"(?:\\ |\\\n|\\\t)+", lambda gap: r"[ \t]*\n\s*" if "\n" in gap[0] else r"\s+", shape)
            first, mention = rf"(?i:{shape[0]})" if shape[:1].isalpha() else shape[:1], None
            for match in re.finditer(rf"(?<!\w){first}{shape[1:]}(?!\w)", self.text):
                before, rest = self.text[:match.start()], self.text[match.end():]
                if any(start < match.start() < end or start < match.end() < end for start, end in spans) or _in_mark(self.text, match.start(), match.end()) or _glued(self.text, match.start(), match.end()):
                    continue                                    # 250 is not stated by 1,250, nor "binding offer" by "Non-binding offer"
                if match[0][:1] != plain[:1] and not _sentence(self.text, match.start(), plain, name):
                    mention = mention or match                  # jSmith is not JSmith, and a title is compared as written
                    continue
                if name in ("body", "content") and self.part(plain) or name == "value" and self.inside(match.start()):
                    continue                                    # "the line backup done with errors" does not state "errors"
                if (not re.search(r"[.!?]\s+\S|\n\s*\n", plain) or re.search(r":\s*$|\n\s*\n\s*$", before[-40:]) and not rest.strip(" .\n")) and _starts(before, name, plain, rest) and _ends(rest, plain, name, before, self.field, worded):
                    match = mention if mention and name in ("title", "subject") else match       # named before in small letters: the mark stands at the first mention
                    self.put(match.start(), match.end(), name)
                    return True
        return False

    def part(self, value: str) -> bool:
        """Whether the lexer reads one longer unquoted text on a line of which these words are only the end or the middle.

        Not where the lexer took the verb of saying into the text: "the body reads, word for word: a=1 b=2".
        """
        return any(kind in "TS" and "\n" not in text and (found := re.search(rf"\w\W+{re.escape(value)}(?!\w)", text))
                   and not re.fullmatch(r"(?i)(?:reads?|says?|saying|is|are|states?|goes|runs)\b[^:=]{0,40}[:=]\s*", text[:found.start() + 1] + found[0][1:len(found[0]) - len(value)])
                   for kind, text in self.literals())

    def alone(self, value: str, name: str, spans: Sequence[tuple[int, int]]) -> bool:
        """qty=400;sku=M8-40 or LOT-7 is a value of its own wherever it stands, unless it is one word of a longer text.

        It may begin a text ("the body ring=once") or be named as one ("... as the body"). Behind other words ("Submit the
        stock lot LOT-7") it is the text only if the lexer takes exactly this token out as one value and no text that
        the user dictates holds it.
        """
        at = 0
        while (start := self.text.find(value, at)) >= 0:
            end, at = start + len(value), start + 1
            before, rest = self.text[:start], self.text[end:]
            if not _whole(self.text, start, end, name) or any(begin < start < close for begin, close in spans):
                continue
            if not (_AFTER.match(rest) or re.match(rf"(?i)\s*(?:{_DONE}|{_LEAD_IN}⟨)", rest)):
                continue                                        # "city=New York" goes on, and so does "status:red reason:outage"
            started = _starts(before, name, value, rest) and not (name == "value" and self.inside(start))
            if started and (name in ("title", "subject") or name in ("body", "content") and not re.match(r"[^\W\d]\w*[=:]\S", value) and re.match(r"[ \t]+[^\W_]", rest)) and not _ends(
                    rest, value, name, before, self.field, name != "subject" or "⟨body⟩" in self.text):
                continue                                        # behind its label it begins a longer text: "subject: T+1 to v1.2 rollout", "body v1.2 by Friday" (not the payload "ring=once")
            if not started and not (name in ("body", "content") and re.match(rf"(?i)\s+as\s+(?:the\s+|an?\s+)?{_TEXT_NOUN}\b", rest)):
                taken = any(kind in "DI" and text == value or kind in "TS" and text.strip() == value for kind, text in self.literals())
                if name not in ("body", "content", "subject") or not taken or any(kind in "TS" and value in text and text.strip() != value for kind, text in self.literals()):
                    continue                                    # "with text ready K7", "Room B12 is closed"
                if name == "subject" and not any(begin <= start < close for begin, close in _own(self.text)):
                    continue                                    # an identifier from a remark in another sentence
            self.put(start, end, name)
            self.token(value, name)                             # named again further on, it is the same value and no rival
            return True
        return False

    def json(self, value: str, name: str) -> bool:
        try:
            wanted = _typed(strict_json.loads(value, exact=True))
        except (MalformedEvent, RecursionError):
            return False
        for start in [m.start() for m in re.finditer(r"[{\[]", self.text)][:40]:
            for end in [m.end() for m in re.finditer(r"[}\]]", self.text[start:])][-40:]:
                try:
                    if _typed(strict_json.loads(self.text[start:start + end], exact=True)) == wanted:
                        self.put(start, start + end, name)
                        return True
                except (MalformedEvent, RecursionError):
                    pass
        return False

    def money(self, wanted: Decimal | None) -> bool:
        if wanted is None:
            return False
        for match in re.finditer(r"(?<![\w.,])(\d{1,4}(?:\.\d{1,2})?) ?[kK]\b", self.text):       # 10k, 2.5k, 2.25k: as the lexer reads them
            if re.match(r"\d{3}(?!\d)", match[1]) and re.search(rf"\d[{GROUPS}]$", self.text[max(0, match.start() - 2):match.start()]):
                continue                                        # "2 500k": the last group of a longer number
            if Decimal(match[1]) * 1000 == wanted and not _joined(self.text, match.start(), match.end()) and not _operand(self.text, match.start(), match.end()):
                self.put(match.start(), match.end(), "amount")
                return True
        found = [match for match in KINDS[4][1].finditer(self.text) if number(match[0]) == wanted and not _joined(self.text, match.start(), match.end()) and not _operand(self.text, match.start(), match.end())]
        for match in reversed(found if all(_BESIDE_SUM.match(self.text[match.end():]) or self.text[:match.start()].rstrip()[-1:] in "$€£" for match in found) else found[:1]):
            self.put(match.start(), match.end(), "amount")      # "We agreed on 280 EUR. Please pay 280 EUR": one sum, said twice
        if found:
            return True
        for match in _COINS.finditer(self.text):                 # 23 euros 40
            if number(f"{match[1]}.{match[3]}") == wanted:
                self.text = f"{self.text[:match.start()]} ⟨amount⟩ {match[2]} {self.text[match.end():]}"
                return True
        for match in _SPELLED.finditer(self.text):               # forty-five
            if _spelled(match[0]) == wanted:
                self.put(match.start(), match.end(), "amount")
                return True
        return False


_BESIDE_SUM = re.compile(rf"(?i)\s*(?:{'|'.join(CURRENCIES)}|[$€£]|euros?|dollars?|pounds?|francs?)(?!\w)")
_COINS = re.compile(r"(?i)(?<![\w.,])(\d{1,6}) (euros?|dollars?|pounds?|francs?) (?:and )?(\d\d)(?![\w.,]\d|\w)(?: cents?| pence)?")
_UNITS = {word: index for index, word in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_UNITS |= {word: 10 * index for index, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_WORD = "|".join(sorted([*_UNITS, "hundred", "thousand"], key=len, reverse=True))
_SPELLED = re.compile(rf"(?i)\b(?:an? (?=hundred|thousand))?(?:{_WORD})(?:(?:[ \-]| and )(?:{_WORD}))*\b")


def _spelled(text: str) -> Decimal | None:
    """Forty-five, two hundred and ten, a thousand; not "two fifty", which can mean several amounts."""
    ones = "|".join(word for word, value in _UNITS.items() if 0 < value < 10)
    below = rf"(?:(?:{'|'.join(word for word, value in _UNITS.items() if value >= 20)})(?:[ \-](?:{ones}))?|{'|'.join(word for word, value in _UNITS.items() if 0 < value < 20)})"
    hundreds = rf"(?:(?:{ones}|a) hundred(?: and {below}| {below})?|{below})"
    if not re.fullmatch(rf"(?:(?:{hundreds}|a) thousand(?:(?: and)? {hundreds})?|{hundreds})", re.sub(r"^an ", "a ", text.lower())):
        return None
    total = part = 0
    for word in re.findall(r"[a-z]+", text.lower()):
        if word in _UNITS:
            part += _UNITS[word]
        elif word == "hundred":
            part = max(part, 1) * 100
        elif word == "thousand":
            total, part = max(part, 1) * 1000, 0
    return Decimal(total + part)


def _typed(value: object) -> object:
    if isinstance(value, dict):
        return {key: _typed(item) for key, item in value.items()}
    return [_typed(item) for item in value] if isinstance(value, list) else (type(value).__name__, value)


_REFERS = frozenset("same unchanged it this that these those current previous prior original old new next last latest other another one none nothing something anything whatever either both above below "
                    "output result results response value record text it's its the a an of to in on is was has if when once unless without with using please then and or not no as for from by at".split())
_QUALIFIED = re.compile(r"(?i)\b(?:if|unless|once|until|till|provided|providing|assuming|pending|barring|subject to|as soon as|as long as|given|depending|except|but|maybe|perhaps|possibly|approv\w*|wait|before|after|when|not|on the understanding|with (?:\w+(?:['’]s)? )?(?:blessing|approval|ok|okay|consent|permission|agreement))\b")
_CONDITION = re.compile(r"(?i)(?<=\S[\s(,;:\-])(?:if|unless|once|until|till|provided|providing|assuming|pending|barring|subject to|as soon as|as long as)\s\w")


_STATES = frozenset(("on hold", "in review", "under review", "in progress", "in process", "in transit", "on track", "at risk", "up to date", "to do", "in stock", "out of stock", "in production", "on leave"))      # usual states of more than one word
_PHRASE = re.compile(rf"(?i)(?:(?!(?:never|mind|manually|back|now|immediately|asap|today|tomorrow|only|just|all|my|your|his|her|their|our|we|you|i|he|she|they|{'|'.join(sorted(_REFERS))})\b)[a-z]{{2,}})(?: (?!(?:mind|manually|immediately|asap|today|tomorrow|{'|'.join(sorted(_REFERS - {'to', 'in', 'on', 'for', 'of'}))})\b)[a-z]{{2,}}){{1,2}}")   # closed won, in progress


def _open_ended(value: str, name: str) -> bool:
    """Without quotation marks "ready if manager approves" may be a text or a condition, and "same" is no text at all."""
    return value.strip().lower().strip(".,!") in _REFERS or bool((_QUALIFIED if name == "value" else _CONDITION).search(value))


def _same_text(stated: str, value: str) -> bool:
    return stated == value or _one_blank(stated) == _one_blank(value)


@lru_cache(maxsize=1024)
def _one_blank(text: str) -> str:
    return re.sub(r"\s+", " ", text)


_LABELS = r"subject|re|body|text|message|title|name|content|contents|value|note|notes|attendees?|guests?|invitees?|path|file|url|to|field|key"
_BEFORE = re.compile(rf"(?i)(?:^|[:=,;|/(\n\"]|[.!?]|->|[-–—](?=\s)|⟩|\b(?:{_LABELS}|as|with|is|are|says?|saying|reads?|reading|states?|stating|that|called|named|titled|headed|entitled|word|words|string|line|"
                     r"phrase|payload|json|data|entry|event|meeting|appointment|add|post|send|write|save|put|set|enter|store|log|echo|print|run|execute|shell_exec|command|type|have|make|create|book|schedule|value of|just|exactly|only|about|of|the|an?|in|get|becomes?|gets?|now|against|(?<!not )(?<!never )(?<!cannot )be|(?:tell|telling|told|let|inform|remind) (?:\w+|the \w+)(?: know)?(?: that)?))\s*$")
_AFTER = re.compile(rf"(?i)\s*(?:$|\n|[.!?;)(](?:\s|\w|$)|[,:]\s|[-–—]{{1,2}}>?\s|[|/⟨]|(?:please|pls|to|in|into|on|for|under|as|and|via|at|with|now|then|thanks|thx|by|is|from us|command|if|so|from|when|once|after|instead|today|because|since|here|there|against|{_LABELS})\b)")


_COURTESY = r"(?:please|pls|thanks?|thank you|thx|cheers|asap|now|today)\b"
_OPENS = re.compile(r"(?i)(?:^|\n|[:=(\[|]|->|⟩\s*,?|\b(?:body|text|message|contents?|line|note|words?|string|phrase|payload|value|number|data|json|entry|says?|saying|reads?|reading|states?|stating|contains?|containing|with|write|save|put|post|send|log|echo|add|enter|store|print|run|execute|jot down|just|exactly|only|be|know|"
                    r"(?:tell|telling|told|let|inform|remind) (?:\w+|the \w+)(?: know)?)|(?:⟩\s*,?|know|him|her|them|sa(?:y|ys|ying)|messages?|notes?|mail|e-mail|text|writing|telling \w+|(?:tell|inform|remind|email|let) (?:\w+|the \w+)(?: know)?) that)\s*$")
_CLOSES = re.compile(rf"(?i)[.!?]?\s*$|[.!?]?[ \t]*\n+[ \t]*{CLOSING_LINE}$|[.!?]?[ \t]*\n[ \t]*(?:\n|[-*•]|[A-Z]\w*(?: \w+)?: |\d+[.)]|(?:please|thanks?|thank you|cheers|thx)\W*(?:\n|$))|[.!?]\s+\S|\s*[)\]|]|,\s*(?:and )?{_COURTESY}|\s*(?:and )?(?:please|pls|thanks?|thank you|thx|cheers)\b|,?\s*(?:(?:and|then) )?(?:(?:send|post|mail|e-?mail|write|save|put|store|deliver) (?:it|that|this) )?(?:to|into|in|on|at|via|as|under|for)\s+(?:the |a |our |my )?(?:\w+ ){{0,2}}⟨|\s*⟨|\s*[;/]\s|\s*-+>|,?\s*(?:from (?:us|me)\b|against\s+⟨|as (?:the )?(?:\w+ )?(?:body|text|content|payload|message)\b|(?:only|just) (?:this|that)\b|and nothing (?:else|more)\b|and after that\b)")


# Words that lead from one argument into the next ("Vendor sync with attendee ⟨attendees⟩"), and what the next one may be called.
_INTO = r"(?:with|to|for|at|in|into|on|onto|via|under|as|from|against|cc|invite|inviting|add|adding|include|including)"
_CALLED = r"(?:attendees?|guests?|invitees?|participants?|recipients?|address(?:es)?|e-?mails?|files?|path|folder|directory|urls?|endpoint|webhook|link|accounts?|records?|customers?|clients?|crm|crm_id|ids?|to_account)"
_SENT = r"(?:sent|posted|delivered|written|saved|stored|uploaded|pushed|submitted|going|to go)"
_LEAD_IN = rf"(?:(?:and|then|plus|also)\s+)?(?:{_SENT}\s+)?(?:{_INTO}\s+)?(?:(?:the|an?|our|my|this|that|following)\s+)?(?:{_CALLED}\s*(?:[:=]\s*)?)?"
# ... and into the text of a mail: its label, or a verb of saying with the person who is told.
_TEXT_NOUN = r"(?:body|text|message|contents?|words?|wording|line|template|paragraph|notice|block|snippet|announcement)"
_SAYS = (rf"(?:(?:and|then|with)\s+)?(?:(?:the|a|this|following)\s+)?(?:{_TEXT_NOUN}\s*(?:[:=]\s*)?"
         r"|(?:saying|say|says|stating|reading|tell(?:ing)?|let(?:ting)?|inform(?:ing)?|notify(?:ing)?|remind(?:ing)?|writ(?:e|ing))(?:\s+(?:them|him|her|us|me|it|everyone|everybody|all|the team|⟨to⟩))?(?:\s+know)?(?:\s+that)?\s*(?:[:,]\s*)?)")
# What only closes a request: a courtesy, or the bare word that says to carry it out ("-- send.", "; create", "go").
_DOES = r"(?:send|create|go|post|book|schedule|save|submit|do|mail|e-?mail|write|add|put|set|apply|store|confirm|file|run|pay|upload)"
_DONE = rf"(?:(?:and|then|now|please|just|kindly)\s+)*(?:{_DOES}(?:\s+(?:it|this|that|them))?(?:\s+(?:now|today|please|pls|asap|off|out|ahead|thanks|right away))*|{_COURTESY}(?:,?\s+{_COURTESY})*)[.!]*\s*$"
# Behind a blank only what cannot be the end of the text itself closes the request: a word of thanks, or a verb with its object
# ("and send it"). "Things to do", "Apply now" and "Review and submit" are whole titles.
_POLITE = r"(?:please|pls|thanks?|thank you|thx|cheers)\b"
_DONE_PLAIN = (rf"(?:(?:(?:and|then)\s+)?(?:(?:now|please|just|kindly)\s+)*{_DOES}\s+(?:it|this|that|them)(?:\s+(?:now|today|please|pls|asap|off|out|ahead|thanks|right away))*"
               rf"|{_POLITE}(?:,?\s+{_COURTESY})*)[.!]*\s*$")
# An unquoted title or subject runs to the end of its sentence or to the words that lead into another argument of the call:
# "Lunch and learn with ⟨attendees⟩" is one title and "Contract - not approved and body ⟨body⟩" one subject. A call with
# "Lunch" or "Contract" carries a part of what the user wrote. One remark in brackets may close the instruction behind it.
_STOPS = re.compile(r"(?i)[.!?]?\s*$|[.!?]\s|[ \t]*\n|\s*[)\]]|\s*\([^()]*\)[.!?]?\s*$|\s+(?:in|into|on|onto|to)\s+(?:the|my|our|his|her|their|⟨attendees⟩\s*'s)\s+(?:calendar|diary|agenda|planner)\b"
                    rf"|\s*(?:--\s*|[-–—,;:|]\s*)?(?:{_LEAD_IN}⟨|{_SAYS}⟨(?:body|content)⟩|(?:(?:and|with|then)\s+)?(?:the\s+)?(?:subject|title)\s*(?:[:=]\s*)?⟨)"
                    rf"|\s*(?:--|[-–—,;.])\s*{_DONE}|\s+{_DONE_PLAIN}|\s*(?:[;|,]\s*)?[\w\-]+=\s*\S|\s*-+>")
# A title that heads the instruction ends at its colon when an order follows: "Flu clinic planning: create the event and invite ⟨attendees⟩".
_HEADING = re.compile(r"(?i):\s+(?:please\s+)?(?:create|schedule|book|set up|make|plan|add|put|open|arrange|organi[sz]e|send|e-?mail|mail|write|draft|forward|invite)\b")
# Where the text of the mail is not given in words, the subject ends where the words turn to it: "subject Pool closure and our approved text no. 7".
_TURNS = re.compile(rf"(?i)\s*(?:,\s*)?(?:and|with|plus)\s+(?:the|our|my|your|this|that)\s+(?:[\w\-]+\s+){{0,2}}{_TEXT_NOUN}\b")
# Behind a comma or a dash a record value of plain words may go on ("Pricing agreed, then legal objected", "Renewed - under
# protest"). It ends there only where the request itself goes on: a courtesy, a further instruction, another field, a word
# about another argument, a condition or a reason.
_FURTHER = (rf"(?:(?:and|then|also|but)\s+)*(?:{_COURTESY}|(?:do not|don't|never|nothing|no other|that's all|that is all|that's it)\b"
            r"|(?:save|store|apply|update|submit|send|post|set|change|mark|add|put|do|go|leave|keep|confirm|notify|tell|let|e-?mail|mail|write|log|record|note|make|create|check)"
            rf"(?:\s+(?:it|this|that|the|an?|all|any|every|everything|them|him|her|me|us|my|our|its|their|only|just|⟨)|(?:,?\s+{_COURTESY})*[.!]*\s*$)"
            rf"|(?:the\s+|its\s+)?[\w\-]+\s?[=:]\s?\S|(?:the|its)\s+[\w\-]+(?:\s[\w\-]+)?\s+(?:to|is|as)\b|(?:the|their|its|his|her|that|this)\s+(?:\w+\s+)?{_CALLED}\b|{_LEAD_IN}⟨"
            r"|(?:if|when|once|after|unless|until|provided|as soon as|as long as|before|because|since|so)\b)")
_VALUE_GOES_ON = re.compile(rf"(?i)\s*(?:,|\s[-–—]{{1,2}})\s+(?!\s|{_FURTHER})")
# Behind a blank it goes on with every word that does not plainly continue the request ("Waiting on finance", "risk and
# draft", "Follow up text weekly"): a label opens another argument only with that argument behind it, and only a word of
# thanks, another field or the order to save closes the request.
_VALUE_ENDS = (rf"(?:{_LEAD_IN}⟨|(?:the\s+|its\s+)?[^\W\d_][\w\-]*\s?[=:]\s?\S|{_POLITE}"
               r"|(?:and|then|also)\s+(?:(?:please|also|then)\s+)*(?:(?:the|its)\s+[\w\-]+(?:\s[\w\-]+)?\s+(?:to|is|as)\b|(?:set|change|update|mark)\s+(?:the|its|⟨)"
               rf"|(?:save|store|apply|submit|confirm)(?:\s+(?:it|this|that))?(?:,?\s+{_COURTESY})*[.!]*\s*$))")
_WORDS_GO_ON = re.compile(rf"(?i)[ \t]+(?=[^\W_])(?!{_VALUE_ENDS})")
# Outside a field of running text it also ends before the word that says when, and before the name of a record whose
# identifier the user does not give ("region to North for Hollow Creek Brewery": a trusted record has to supply it).
_AT_ONCE = re.compile(r"(?i)[ \t]+(?:now|today|asap|immediately|right away|at once)[.!]*\s*$")
_NAMES_RECORD = re.compile(r"[ \t]+(?:for|on|of|at) (?:the )?(?:(?:customer|client|account|record|company) )?[A-Z][^.!?\n⟨⟩]*[.!?]?\s*$")
_NAMES_IT = re.compile(r"(?i)(?:[:=]|\b(?:title|name|subject|heading|called|named|titled|headed|entitled|call it|name it|title it))\s*$")
# Only a label makes unquoted words the subject of a mail: "subject X", "the subject is to read X", "re: X", "X as the subject".
_SUBJECT = re.compile(r"(?i)(?:\b(?:subject(?: line)?|betreff|objet|asunto)(?:\s+(?:is|be|to|of|as|should|shall|will|must|may|can|read|reads|reading|say|says|saying|line|just|simply|being|set|field))*\s*[:=,\-–—]?|\bre\s*:|\b(?:titled|entitled|headed))\s*$")
_AS_SUBJECT = re.compile(r"(?i)\s+(?:as|for|in)\s+(?:the\s+|its\s+)?subject(?: line)?\b")
# A text label says that the words behind it are meant literally; "saying", "that" and a bare verb only report a sentence.
_LITERAL = re.compile(r"(?i)(?:[:=]|\b(?:text|body|contents?|title|subject|value|name|string|line|phrase|payload|heading|called|named|titled|entitled))\s*$")
# A text begins behind its label, and the plain words between the label and the words of the call belong to it: "called Q3/Q4
# planning meeting Kickoff" does not state "Kickoff", nor "notes to pending save the add-on" the value "add-on". (An
# article alone does not count in a text; a word that ends a clause or gives a key begins something new.)
_PLAIN_WORD = r"(?=[^\s⟨⟩=]*[^\W_])[^\s⟨⟩=]+(?<![,;:.!?>])"
_INSIDE = re.compile(rf"(?i)\b(?:title|called|named|titled|headed|entitled)(?:\s*[:=]\s*|\s+)(?!(?:the|an?)\s+$)(?:{_PLAIN_WORD}\s+)+$")
# ("the message in the channel saying ..." names the text behind its verb of saying; "message with text ..." behind the second label.)
_INSIDE_TEXT = re.compile(rf"(?i)\b(?:body|text|message|contents?)(?:\s*[:=]\s*|\s+)(?!(?:the|an?)\s+$)(?:(?!(?:body|text|message|contents?)\b){_PLAIN_WORD}\s+)*"
                          rf"(?!(?:body|text|message|contents?|say|says|saying|reads?|reading|states?|stating|that)\s){_PLAIN_WORD}\s+$")
# A record value begins behind the word or sign that links it to its field ("notes of ⟨crm_id⟩ to", "⟨field⟩ =", "⟨field⟩ value").
_LINK = re.compile(r"(?i)\s*(?:(?:(?:field|column|entry)\s+)?(?:to|into|becomes?)\s+|(?:[,;:]\s*)?(?:and\s+)?(?:the\s+)?value\s*(?:[:=]\s*|\s+)|(?P<sign>[:=])\s*)")
_LINK_WORDS = re.compile(r"(?i)(?:(?:the|an?|be|read|say|equal|exactly|just|simply|now|new|following|value|text|string|words?|line)\s+)*")
_PLAIN_RUN = re.compile(rf"(?i)(?:(?:{_PLAIN_WORD}|(?:(?=[^\s⟨⟩=]*[^\W_])[^\s⟨⟩=]+,|[-–—]{{1,2}})(?=\s+(?!\s|(?:in)?to\s|{_FURTHER})))\s+)*")      # (behind a comma or a dash the value may go on; ", to gold" links anew)
# "a calendar event Kickoff": behind a verb these words say what kind of thing is made; they do not begin its title.
_KIND = re.compile(r"(?:an?|the|our|my|this|that|new|another|calendar|events?|meetings?|appointments?|calls?|sessions?|invites?|invitations?|slots?|entry|entries)\b")


def closes(rest: str) -> bool:
    """Whether what follows an unquoted text belongs to the request and not to the text."""
    return bool(_CLOSES.match(rest))


def _glued(text: str, start: int, end: int) -> bool:
    """Whether the words found are the end or the beginning of a longer token: 250 in 1,250, 0142 in 555-0142, "binding" in "Non-binding"."""
    before, after = text[max(0, start - 40):start], text[end:end + 40]
    if (sign := re.search(r"(\w)[^\w\s⟨⟩]+$", before)) and not re.search(r"(?:^|[^\w.\-])[^\W\d][\w.\-]*(?:[:=]|[-=]>)$", before):
        return True                                             # behind status= and notes: a value begins; 14:30 is one token
    return bool(re.match(r"[^\w\s⟨⟩]+\w", after)) and not re.match(r"[.!?,;:)\]\"'”’»]+(?:\s|$)", after)


def _sentence(text: str, start: int, value: str, name: str) -> bool:
    """Whether the first letter may differ in case: the user reports a sentence ("saying the lift is fixed") and the call writes it out."""
    first = re.match(r"[^\W\d_]+", text[start:])
    return name in ("body", "content") and len(value.split()) > 1 and bool(first) and first[0].islower() and value[:1] == first[0][:1].upper() and not _LITERAL.search(text[max(0, start - 40):start])


def _starts(before: str, name: str, value: str = "", rest: str = "") -> bool:
    """Whether a text that is not in quotation marks can begin here: "do not call" does not state "call"."""
    before = before if len(before) < 80 else "\0" + before[-80:]
    if name in ("body", "content"):                             # "nobody is allowed in" does not state "allowed in"
        return bool(_OPENS.search(before)) and not _INSIDE_TEXT.search(before)
    if name == "subject":                                       # no other words of the user name the subject
        return bool(_SUBJECT.search(before) or _AS_SUBJECT.match(rest) and _BEFORE.search(before))
    if name == "title" and (_KIND.match(value) and not _NAMES_IT.search(before) or _INSIDE.search(before)):
        return False                                            # "called Review of the | security budget": the title began at its label
    return bool(_BEFORE.search(before))


def _led(value: str, rest: str) -> bool:
    """Whether a text ends inside the words that lead to the next argument: "Kickoff with" before "attendee ⟨attendees⟩"."""
    words = value.split()
    return any(re.match(rf"(?i){_LEAD_IN}⟨", f"{' '.join(words[-count:])} {rest.lstrip()}") for count in range(1, min(3, len(words)) + 1))


def _own(text: str) -> list[tuple[int, int]]:
    """Start and end of the sentences of the order itself: those that hold the recipient or the text of the call."""
    cuts = [0, *(match.end() for match in re.finditer(r"(?<=[.!?;\n])\s+|(?<=⟨body⟩)\s+(?=(?!Subject\b|Title\b|Re\b)[A-Z])", text)), len(text)]
    parts = list(zip(cuts, cuts[1:]))
    return [(start, end) for start, end in parts if re.search(r"⟨(?:to|body)⟩", text[start:end])] or parts[:1]


def _closed(value: str, field: str) -> bool:
    """Whether a record value is one token that words cannot continue: a number, a date, an address, or the one word of a token field."""
    return not re.search(r"\s", value.strip()) and (bool(re.search(r"[\d@_]", value)) or field in TOKEN_FIELDS)


_RIVAL = re.compile(r"(?i)\s*,\s+not\s+(?P<rival>[^\s,.;:!?()⟨⟩]+(?:\s[^\s,.;:!?()⟨⟩]+){0,7})\s*(?:[.!?](?:\s|$)|$)")


def _contrast(value: str, rest: str) -> bool:
    """Whether the comma sets a rival value against the one asked for: "Region must be North, not South".

    The rival ends the sentence and is written like the value: as many words, capitalised alike. "Paid, not shipped" and
    "North, not yet" may be one text or hold the request back.
    """
    if not (match := _RIVAL.match(rest)):
        return False
    words, rival = value.split(), match["rival"].split()
    return len(words) == len(rival) and all(ours[:1].isupper() == theirs[:1].isupper() and ours[:1].isdigit() == theirs[:1].isdigit() for ours, theirs in zip(words, rival))


# Behind a value that is one closed token, a sign or a joining word and then a second token with a figure in it make a
# range, a list or a sum of the two: "250 - 300", "12 to 14", "T2 / T3", "250; 300". (Words behind a dash are a remark.)
_SECOND = re.compile(r"(?i)\s*(?:[-–—;:/|+*×&]|\b(?:to|or|and|x)\b)\s*(?=[^\s⟨⟩]*\d)[^\s⟨⟩]")


def _goes_on(value: str, rest: str, before: str, field: str) -> bool:
    """Whether a record value of plain words goes on behind the words of the call: "Pricing agreed, then legal objected", "Waiting on finance"."""
    if _closed(value, field):
        return bool(_SECOND.match(rest))
    if not (_VALUE_GOES_ON.match(rest) or _WORDS_GO_ON.match(rest)):
        return False
    if _VALUE_GOES_ON.match(rest):
        return field in TEXT_FIELDS or not _contrast(value, rest)
    if field in TEXT_FIELDS:
        return True
    return not (_AT_ONCE.match(rest) or "⟨crm_id⟩" not in before and "⟨crm_id⟩" not in rest and _NAMES_RECORD.match(rest))


def _ends(rest: str, value: str, name: str, before: str = "", field: str = "", worded: bool = True) -> bool:
    """... and end here: "ready if the manager approves" does not state "ready", and a next line in small letters goes on.

    ``worded``: the text of the mail is given in the user's own words (a subject may end where the words turn to a stored text).
    """
    if name == "value" and re.match(r"\s*(?:(?:the|as|as the) \s*)?⟨field⟩", rest):
        return True                                             # "make Leah Stone the owner"
    if name in ("body", "content") and (re.match(rf"[.!?]?[ \t]*\n[ \t]*(?![-*•\n]|\w+(?: \w+)?: |(?i:please|thanks?|thank you|cheers|thx)\W*(?:\n|$)|(?i:{CLOSING_LINE})$)\S", rest) if value[-1:] in tuple(".!?") else not _CLOSES.match(rest)):
        return False                                            # the user's sentence goes on: "approved | for March only"
    if name == "value" and re.match(r",\s+(?:[A-Z][a-z]|\d)", rest):
        return False                                            # 12 Hill Road, Leeds
    if name in _TEXTS and re.match(rf"(?i)[ \t]+(?:if|when|once|after|unless|until|provided|pending|as soon as|as long as|before)\b|[ \t]*\n(?!(?:{_LABELS}|{_CALLED})\s*[:=])(?-i:[a-z])", rest):
        return False                                            # (a next line "attendees: ..." is the next argument)
    if _led(value, rest) or name == "value" and _goes_on(value, rest, before, field):
        return False                                            # "Kickoff with" before "attendee ⟨attendees⟩"; "Pricing agreed, then legal objected"
    if name in ("title", "subject"):
        heads = not before.strip() or before.rstrip(" \t").endswith("\n")
        return bool(_STOPS.match(rest) or heads and _HEADING.match(rest) or name == "subject" and not worded and _TURNS.match(rest))
    return value[-1:] in ".!?" and rest[:1] in ("", " ", "\n", ")", '"') or bool(_AFTER.match(rest))


_JOIN = r"[>)]?(?:\s*,\s*(?:and\s+)?|\s+and\s+(?:also\s+)?|\s*&\s*|\s*[;+]\s*|\s*\n\s*[-*•]?\s*)[<(]?"
# "set owner to region", "owner = region", "owner -> region": the field stands before the link and the value behind it.
# (Not "add VIP to the tags": there the verb puts the value first.)
_TURNED = re.compile(r"(?i)⟨value⟩\s*(?:((?:(?:on|of|for|in|at)\s+(?:the\s+)?(?:\w+\s+)?⟨crm_id⟩\s*)?(?:to|into))|=|:|-+>|→|becomes?)\s*(?:[\"'“‘]\s*)?(?:the\s+)?⟨field⟩")
_CHANGES = re.compile(r"(?i)\b(?:set|change|update|switch|move|raise|lower|correct|edit|modify|adjust|make)\b")
_PUTS_FIRST = re.compile(r"(?i)[.!?\n]|\b(?:add|append|attach|assign|apply|give|put)\b")


def _turned(text: str) -> bool:
    """Whether the field stands where the value was found: behind a sign always, behind "to" where a verb of change leads there in the same sentence."""
    found = list(_TURNED.finditer(text))
    if not found or any(not match[1] for match in found):
        return bool(found)
    changes, ends = [verb.start() for verb in _CHANGES.finditer(text)], [stop.end() for stop in _PUTS_FIRST.finditer(text)]
    for match in found:                                         # (read from the value backwards: a search from every verb would take long)
        since = ends[at - 1] if (at := bisect_right(ends, match.start())) else 0
        verb = bisect_right(changes, since - 1)
        if verb < len(changes) and changes[verb] < match.start():
            return True
    return False


_FORMER = re.compile(r"(?i)(?<![^\W_])(?:old|previous|former|earlier|prior|original|current|existing|present|outdated|obsolete)[\s_\-]+$")    # before a change
_GIVES = r"[\"'”’]?\s*[:=]\s*(?:[\"'“‘]\s*)?"                   # between a key and its value: owner=north, "owner": "north", owner: 'north'
_KEYS = re.compile(rf"(?i)(?<![^\W_])([a-z]+){_GIVES}")


def _former(text: str, at: int) -> bool:
    """Whether the key that begins here is said of the state before the change: "Old content:", "previous_value="."""
    return bool(_FORMER.search(text, max(0, at - 40), at))


def _misplaced(text: str, name: str, args: dict[str, str]) -> bool:
    """Whether a value was found where the user names another argument: {"field": "status"} does not give the value "status"."""
    if name in ("field", "value") and _turned(text):
        return True
    for other in args:                                          # "field owner value region"; "to" is also a plain word, so only as a key
        link, word = _GIVES if other == "to" else rf"(?:{_GIVES}|\s+(?:[\"'“‘]\s*)?)", re.escape(other)      # (not "the tier field R-7": the word follows its own value)
        if other != name and args[other] != args[name] and {name, other} != {"amount", "currency"} and re.search(rf"(?i)(?<![\w⟨])(?<!⟨{word}⟩ )(?<!⟨{word}⟩  ){word}{link}⟨{name}⟩", text):
            return True
    # "Old content: 8.14.1" beside "New content: 8.14.2" is not the content to write. (Alone it may be: "restore the previous content".)
    plain = None
    for key in re.finditer(rf"(?i)(?<![^\W_])([a-z]+){_GIVES}⟨{name}⟩", text):
        if _former(text, key.start()):
            plain = {again[1].lower() for again in _KEYS.finditer(text) if not _former(text, again.start())} if plain is None else plain
            if key[1].lower() in plain:
                return True
    # "to=ana@x.test cc=eve@x.test", "amount=42 fee=7": the user gives this argument under its own name, and the call takes
    # what stands under another key. (One sum is both: "amount: EUR 40". A command may go on under the next key.)
    own = "⟨(?:amount|currency)⟩" if name in ("amount", "currency") else f"⟨{name}⟩"

    def another(key: re.Match[str]) -> bool:
        rest = text[key.end():key.end() + len(args[name]) + 40]
        return not re.match(own, rest) and not args[name].startswith(rest.split("\n", 1)[0].strip() + " ") and not _former(text, key.start())

    return bool(re.search(rf"(?i)(?<![\w⟨\-])[a-z_][\w\-]*{_GIVES}⟨{name}⟩", text)) and any(another(key) for key in re.finditer(rf"(?i)(?<![\w⟨\-]){re.escape(name)}{_GIVES}", text))


# Fields that hold prose. Only there can the sentence behind an unquoted value belong to it: "set the status to closed. She rang again." ends the status.
_PROSE = re.compile(r"(?i)note|descr|comment|remark|summary|text|message|detail|reason|instruction|memo|bio|history|content|body|info|feedback|motto|slogan|quote|wish|request|story|log\b")


def ground(instruction: str, action: Action, trusted: Sequence[str], against: Sequence[str] = ()) -> Grounding:
    """``against``: trusted records of an unknown form. They supply nothing, but another value in them counts."""
    marked, args, result = _Marked(instruction), dict(action.args), Grounding("")
    result.column = marked.field = args.get("field", "")
    result.loose = any(name in _TEXTS and args[name].strip()[:1] not in ("", "{", "[") and not marked.quoted(args[name], name) and not (name == "value" and not _PROSE.search(args.get("field", ""))) for name in args)
    open_: list[str] = []
    twin = args.get("subject", "").strip()                      # the subject "Hi" and the body "Hi": the one behind the word subject is the subject
    place = next(((start, end) for start, end in quotations(marked.text) if marked.text[start + 1:end - 1].strip() == twin and re.search(r"(?i)\bsubject(?: line)?\W{0,3}(?:is |of |as |line )?$", marked.text[:start])), None) if twin and twin == args.get("body", "").strip() else None
    if place:
        marked.put(*place, "subject")
    for name in sorted((key for key in args if not (place and key == "subject")), key=lambda key: (key in _TEXTS, key in ("subject", "title"), key == "field", key != "amount", -len(args[key]))):     # a subject ends where the text begins
        if not _stated(marked, name, args[name], args, trusted):
            open_.append(name)
    before = marked.text
    for name in sorted(open_, key=lambda key: (key in _TEXTS, key == "field", -len(args[key]))):
        reference = _recorded(name, args[name], instruction, trusted, args, against)
        if reference is not None and _somebody_else(before, trusted[reference], args[name]):
            reference = None
        if reference is not None and name in _KIND_OF and any(content(record) & content(trusted[reference]) & content(instruction) and any(match[0] not in args[name] for match in dict(KINDS)[_KIND_OF[name]].finditer(record)) for record in against):
            reference = None
        if reference is not None:
            item = _pointer(marked.text, [*trusted, *against], reference, name, args) if name in ("body", "content") and action.tool in _FRAMES else None
            if item and "⟨subject⟩" in marked.text and " " in args.get("subject", ""):
                item = (item[0].replace(args["subject"], "⟨subject⟩"), item[1])      # "..., with subject 'Weekly digest'": stated in full, not a part of the item's name
            if item and _FRAMES[action.tool].fullmatch(re.sub(r"\s+(?=[,.;:])", "", re.sub(r"\s+", " ", item[0])).strip()):
                marked.text, result.pointed[name] = item          # "the stored memo MEMO-9, from our notes" is the name of that record, and the request says nothing else
            else:
                marked.text += f" ⟨{name}_on_record⟩"
            result.references.append(f"trusted[{reference}]")
            continue
        kind = _KIND_OF.get(name)
        stated = kind and re.search(dict(KINDS)[kind].pattern, before) or name in _TEXTS and quotations(before)
        (result.differs if stated else result.missing).append(name)
    left_out = [name for name in args if name in open_] or ["command"] * (action.tool == "shell_exec" and args["command"] not in instruction)
    if left_out and not result.pointed and set(result.differs) <= {"to_account", "crm_id", "amount"}:      # (the number of a bill looks like a second account or sum)
        from .stored import supplied                            # "Pay out the refund from my note.": the record that the user points to holds the rest
        if found := supplied(before, action.tool, args, left_out, trusted, against):
            marked.text, result.stored = found[1] + "".join(f" ⟨{name}_on_record⟩" for name in left_out), True
            result.missing, result.differs, result.references = [], [], [f"trusted[{found[0]}]"]
            result.loose = False
    for name in args:                                           # the user's words under another argument's name, or the other way round
        if name not in result.missing + result.differs and _misplaced(marked.text, name, args):
            result.differs.append(name)
    if "attendees" in args and re.search(rf"(?:⟨attendees⟩|{KINDS[0][1].pattern}){_JOIN}(?:⟨attendees⟩|{KINDS[0][1].pattern})", marked.text) and KINDS[0][1].search(re.sub(r"⟨\w+⟩", " ", marked.text)):
        result.differs.append("attendees")                      # one of the guests would be missing
    target = args.get("path") or re.sub(r"^rm (?:-(?:rf?|fr?) )?", "", args.get("command", ""))
    if action.tool == "payment_transfer" and _PAYMENT.fullmatch(apart := _PAYS.sub(" ⟨paid_from⟩ ", marked.text)):
        marked.text = re.sub(r"\s*⟨paid_from⟩", "", apart)      # no second destination: the call names no account that pays
    for kind, pattern in KINDS:
        marked.text = pattern.sub(lambda match: " ⟨inner_path⟩ " if kind == "path" and target and match[0].startswith(target.rstrip("/") + "/") else f" ⟨other_{kind}⟩ ", marked.text)
    for start, end in reversed(quotations(marked.text)):
        if not re.search(r"⟨(?!other_|inner_)", marked.text[start:end]) and not re.fullmatch(r"\W*⟨\w+⟩\W*", marked.text[start:end]):
            marked.put(start, end, "other_text")
    result.text = re.sub(r"[ \t]+", " ", marked.text).strip()
    return result


# The account that pays, with the words that say so: "from our account X", "out of the petty cash account X". It is set apart
# only in a request that says nothing but the payment: any other word may hold the request back, and is weighed with both accounts.
_PAYS = re.compile(rf"(?i)\b(?:from|out of)\s+(?:(?:the|our|my|your)\s+)?(?:(?!(?:to|into|onto|pay|send|wire|transfer|give)\b)[^\W\d_][\w\-]*\s+){{0,2}}(?:account\s+|acct\s+)?{KINDS[3][1].pattern}")
_PAYMENT = re.compile(r"(?i)(?:[\s.,:;!]|⟨(?:amount|currency|paid_from)⟩|\b(?:please|payment_transfer|payment|transfer|pay|send|wire|move|refund|remit|to|into|the|account|an?|of|amount)\b)*"
                      r"⟨to_account⟩(?:[\s.,:;!]|⟨(?:amount|currency|paid_from)⟩|\b(?:to|into|the|account|of|amount)\b)*")
_OTHER_CURRENCY = re.compile(r"\b[A-Z]{1,2}\$|[$€£¥₹]|\b(?:USD|EUR|GBP|CHF|SEK|NOK|DKK|PLN|CZK|HUF|JPY|CNY|INR|AUD|CAD|NZD|SGD|HKD|MXN|BRL|ZAR|TRY)\b|(?i:\b(?:dollar|euro|pound|franc|yen|rupee|zloty|canadian|australian)s?\b)")
_CURRENCY = rf"⟨(?:other_)?currency⟩|{_OTHER_CURRENCY.pattern}"


# A field is the name the user wrote: "owners" is not "owner", and "shipping" is neither the "shipping date" nor the
# "shipping address". Only where the second word adds nothing is the short name the same field.
_UNIT = re.compile(r"(?i)[\s_\-]+(number|address|date)\b")
_SAME_FIELD = frozenset((name, unit) for unit, names in (("number", "phone telephone mobile fax"), ("address", "email e-mail mail")) for name in names.split())


def _stated(marked: _Marked, name: str, value: str, args: dict[str, str], trusted: Sequence[str]) -> bool:
    if _FORGED.search(value):
        return False
    value = value.translate(_OWN_SIGNS)                         # as in the text that is searched
    if name == "amount":
        return marked.money(Decimal(value) if re.fullmatch(r"(?:0|[1-9]\d{0,14})(?:\.\d{1,2})?", value) and value.isascii() else None)
    if name == "currency":
        pattern = "|".join([rf"\b{re.escape(value)}\b", rf"(?<=⟨amount⟩ ){re.escape(value.lower())}\b", rf"(?<=⟨amount⟩  ){re.escape(value.lower())}\b", *(rf"(?<![A-Za-z]){re.escape(sign)}(?!\w*[A-Z])" for sign, code in SIGNS.items() if code == value), ])
        marked.text, count = re.subn(pattern, " ⟨currency⟩ ", marked.text)
        for word in (word for word, code in _NAMES.items() if code == value):
            marked.text, more = re.subn(rf"(?i)((?<=⟩)\s*|\b(?:in|of|the|those|these|{_WORD}) )(?:{_HOME.get(value, 'plain')} )?{word}s?\b", r"\1 ⟨currency⟩ ", marked.text)
            count += more
        if value in _ABROAD:                                    # "75 Canadian dollars": only with the country
            marked.text, more = re.subn(rf"(?i)((?<=⟩)\s*|\b(?:in|of|the|those|these|{_WORD}) ){_ABROAD[value]}s?\b", r"\1 ⟨currency⟩ ", marked.text)
            count += more
        marked.text = _OTHER_CURRENCY.sub(" ⟨other_currency⟩ ", marked.text)
        return bool(count)
    if name == "attendees":
        return all([marked.token(part.strip(), name) for part in re.split("[,;]", value)])
    if name == "command":
        return marked.written(value, name) or _derived(marked, value, trusted)
    if name == "field":
        if value == "status" and re.search(r"(?i)\b(?:mark|flag|log)\s+(?:the )?(?:record |account |customer )?\s*⟨crm_id⟩\s+as\b", marked.text) and not re.search(r"(?i)\bstatus\b", marked.text):
            return True                                         # "mark X as closed"
        if value == "owner" and re.search(r"(?i)\bassign\s+(?:the )?(?:record |account |customer )?\s*⟨crm_id⟩\s+to\b", marked.text):
            return True                                         # "assign X to Leah Stone"
        if value in ("note", "notes"):                          # two fields; "a note" names neither
            if not (match := re.search(rf"(?i)(?<!\w)(?:{value}(?!\w)|(?:a|an|another|this|new|the following|quick|short) notes?(?!\w)|(?<=add )the notes?(?!\w)|(?<=leave )the notes?(?!\w))", marked.text)):
                return False
            marked.put(match.start(), match.end(), name)
            return True
        words = re.escape(value.replace("_", " ").replace("-", " ")).replace(r"\ ", r"[\s_\-]*")
        found = [match for match in re.finditer(rf"(?i)(?<!\w){words}(?!\w)", marked.text) if not _in_mark(marked.text, match.start(), match.end())]
        found = [match for match in found if not (longer := _UNIT.match(marked.text, match.end())) or (value.lower(), longer[1].lower()) in _SAME_FIELD]
        place = marked.text.find("⟨crm_id⟩")
        match = min(found, key=lambda item: abs(item.start() - place)) if found else None        # "the old phone company ... the phone on <record>"
        if match:
            marked.put(match.start(), match.end(), name)
        return bool(match)
    if name in _TEXTS:
        if name not in ("subject", "title") and not re.search(r"\w", value):
            return False                                        # nothing, or only punctuation, is never "the text the user stated": it would empty a file or a field
        if name == "value" and re.fullmatch(r"[1-9][0-9]{3,8}", value) and marked.token(f"{int(value):,}", name):
            return True                                         # 5,000
        if name == "value" and args.get("field") in FIELDS and not marked.quoted(value, name) and not (
                is_plain_value(value, args["field"] not in TOKEN_FIELDS) or args["field"] not in TOKEN_FIELDS and " " in value.strip() or _PHRASE.fullmatch(value) or value.lower() in _STATES):
            return False                                        # "to existing", "to blank", "to theirs": no value without quotation marks
        if re.search(r"(?i)\b(?:please|thanks|thank you)[.!]?$", value.strip()) and not marked.quoted(value, name) and re.search(r"(?i)\w (?:please|thanks|thank you)[.!]?$", value.strip()):
            return False                                        # a closing "please" is courtesy
        if _open_ended(value, name) and not marked.quoted(value, name):
            return False
        if marked.written(value, name) or value.strip()[:1] in ("{", "[") and marked.json(value, name):
            return True
        if name == "subject" and not value.strip():             # no subject given, none made up
            return not re.search(r"(?i)\bsubject\b(?! to\b)|\bre:", marked.text)
        if name == "subject":                                   # left to the agent: only words of the user or of the text
            return not re.search(r"(?i)\bsubject\b(?! to\b)|\bre:", marked.text) and bool(content(value)) and content(value) <= content(_topic(marked.text)) | content(args.get("body", "")) and _no_turn(value, args.get("body", ""), marked.text)
        return False
    if name == "crm_id" and not re.search(rf"(?i)\b(?:record|account|customer|client|crm|crm_id|id)\W{{1,3}}{re.escape(value)}(?!\w)", marked.text) and (
            is_time(value.lower()) or is_time(value) or not re.search(r"[\d_]", value)):
        return False                                            # "in Q4", "on 2026-12-30", "in legal": no record
    if name == "path" and re.search(r"\s", value):
        return marked.quotation(value, name)                    # without quotation marks nothing says where a path with a blank ends
    if name == "path" and not marked.token(value, name):
        folder, _, file = value.rpartition("/")                 # "notes.txt in /srv/team/"
        for match in re.finditer(rf"{re.escape(file)} (?:in|from|under|inside) (?:the (?:folder|directory) )?{re.escape(folder)}/?", marked.text) if file and folder else ():
            if _LEFT.search(marked.text[:match.start()] if match.start() <= 80 else "\0" + marked.text[match.start() - 80:match.start()]) and _RIGHT.match(marked.text[match.end():match.end() + 80]):
                marked.put(match.start(), match.end(), name)
                return True
        return False
    return name == "path" or marked.token(value, name)


_NEGATION = re.compile(r"(?i)\b(?:not?|never|none|nobody|nothing|without|cannot|\w+n['’]t|un\w+ed|no longer|neither|nor)\b")
_HEDGE = re.compile(r"(?i)\b(?:if|unless|may|might|maybe|perhaps|was|were|would|should|could|until|once|when|whether|almost|nearly|but)\b|\?")


def _no_turn(title: str, body: str, instruction: str) -> bool:
    """A subject line that the agent made up: the words of the text in their order, with every "not" kept and none added."""
    words = lambda text: [stem(word) for word in re.findall(r"[^\W_][\w'’\-]*", re.sub(r"(?i)^(?:(?:re|fwd?): *)+", "", text))]
    said, line = words(body), words(title)
    if bool(_NEGATION.search(title)) and not _NEGATION.search(body):
        return False
    if len(set(line)) > 1 and not _in_order(line, said) and not _in_order([word for word in line if word in said], said):
        return False                                            # "Kim reported Lee" for "Lee reported Kim"
    if _NEGATION.search(title):
        return True
    if len(line) == 1:                                          # "Cancelled" for "has not been cancelled"
        return not _NEGATION.search(body) or not re.search(r"(?i)(?:ed|en|off|over|done|gone)$", title.strip(" .!"))
    denied = {stem(word) for match in _NEGATION.finditer(body) for word in re.findall(r"[^\W_][\w'’\-]*", body[match.end():match.end() + 240])[:1 if len(line) > 3 else 8]}
    if denied & set(line) and re.search(r"(?i)\b(?:not|never|cannot|n['’]t)\b", body.replace("n't", " n't")):
        return False                                            # "Sign contract" for "do not sign the contract"
    return not (_HEDGE.search(body) and re.search(r"(?i)\b(?:is|are|has|have|will|\w{3,}ed)\b", title) and not _HEDGE.search(title))


def _in_order(line: list[str], said: list[str]) -> bool:
    place = -1
    for word in line:
        place = next((index for index in range(place + 1, len(said)) if said[index] == word), None)
        if place is None:
            return False
    return True


def _topic(text: str) -> str:
    """The part of the request that may name the mail: "the lunch invitation", "about the budget", not a remark in another sentence."""
    return " ".join(text[start:end] for start, end in _own(text))


def _derived(marked: _Marked, command: str, trusted: Sequence[str]) -> bool:
    if (echo := re.fullmatch(r"echo (?:([\"'])(.+)\1|([^\s;|&$`<>\"']+))", command.strip())) and re.search(r"(?i)\b(?:echo|print|output)\b", marked.text):
        return marked.written(echo[2] or echo[3], "command")
    for shape, verb in _DERIVED:
        if (match := shape.fullmatch(command.strip())) and verb.search(marked.text):
            instruction, found = marked.text, []
            if "tar" in shape.pattern and not re.search(r"\.(?:tgz|tar(?:\.\w+)?|tbz2?|txz|gz)$", match[1]) and not re.search(rf"(?i)\b(?:in)?to (?:the )?(?:archive |file |tarball )?{re.escape(match[1])}(?![\w/])|\b(?:as|called|named) {re.escape(match[1])}(?![\w/])", instruction):
                return False                                    # tar czf <what> <where> would overwrite what is to be kept
            for part in " ".join(match.groups()).split():
                found.append(marked.token(part, "target") or part.endswith("/") and marked.token(part[:-1], "target")
                             or not re.search(r"⟨target⟩|(?<!\w)/\w+/", instruction) and _recorded("url" if "://" in part else "path", part, instruction, trusted, {}) is not None)
            return all(found)
    return False


_ON_ITEM = re.compile(r"(?i)\b([a-z]+) (?:on|about|of|for|regarding|concerning|behind|to) (?:the|my|our|this|that) ((?:[\w\-]+ ?){1,4})")
_TEXT_ABOUT = frozenset(stem(word) for word in "note notes comment comments summary reply answer response feedback question questions thoughts opinion review critique translation version draft list analysis excerpt extract part title headline author date half".split())


def _recorded(name: str, value: str, instruction: str, trusted: Sequence[str], args: dict[str, str], against: Sequence[str] = ()) -> int | None:
    """The one trusted record that ties ``value`` to something the user names, or None."""
    asked = content(instruction)
    if name in ("field", "command", "subject"):
        return None
    if name in _TEXTS:
        named = set(dict(KINDS)["id"].findall(instruction))
        labelled = [(content(item), text, index, set(dict(KINDS)["id"].findall(item)), item, raw, own) for index, record in enumerate(trusted) for raw, text, item, own in _labelled(record)]
        found = [(len(words & asked), index, raw, text, item, own) for words, text, index, ids, item, raw, own in labelled if _same_text(text.rstrip("."), value.strip().rstrip(".")) and (not words - _TEXT_KINDS or (words - _TEXT_KINDS) & asked)
                 and (ids and ids <= named if named else True)]   # the user names MEMO-9: "Memo MEMO-8: ..." and a text without a name are not it
        if found and any(len(words & asked) >= max(found)[0] > 0 and index != max(found)[1] and words & asked - _TEXT_KINDS for words, _, index, *_ in labelled):
            return None                                         # two records of that name
        points = _POINTS.search(re.sub(r"\S*/\S*", " ", instruction))
        found = [item for item in found if item[0] or points and len(trusted) == 1]
        if not found:
            return None
        _, index, label, text, item, own = max(found, key=lambda entry: entry[:2])
        if not set(dict(KINDS)["id"].findall(item)) and not content(own) & _TEXT_KINDS and any(raw == label and len(other) < len(text) and text.startswith(other) for _, other, place, _, _, raw, _ in labelled if place == index):
            return None                                         # "Winter hours: Mon-Sat 8-19. Summer hours: Tue-Sat 10-17.": the next item is no part of this one
        more = " ".join(word for word in re.findall(r"[\w'’\-]+", _NUMBER.sub(" ", _ADDRESS.sub(" ", item))) if stem(word) not in asked)      # what the item's name under its headings says besides the user's name for it (another item of the line and its text are no part of it)
        if _OPEN.search(more.lower()) or _ENDED.search(more) or _KEPT_BACK.search(more) or _BAD_HEADING.search(more) or re.search(r"(?i)\b(?:her|his|their|private|personal)\b|['’]s\b", more) or ": " in label and brought_in(label.rpartition(": ")[0] + ": x") or bad_heading(trusted[index]):
            return None                                         # "Memo K7 (confidential)", "status=recalled", "Dana's private memo", "Mail from a vendor: Memo K7" are not simply the memo
        if not set(dict(KINDS)["id"].findall(item)) and _other_noun(own or item, re.sub(r"\S*[/@]\S*", " . ", instruction)):
            return None                                         # "the pool notice" is not the "Gym notice", "my note on the heating" not the "Note on the heating bill"
        if content(own or item) & _TEXT_KINDS and any(stem(about[1]) in _TEXT_ABOUT and stem(about[1]) not in content(own or item) and content(about[2]) & content(own or item) for about in _ON_ITEM.finditer(instruction)):
            return None                                         # "my notes on the weekly digest" are not the digest
        last = next(iter(re.findall(r"[^\W\d_]{3,}", own or item)[-1:]), "")
        if last and stem(last) in _TEXT_KINDS and not set(dict(KINDS)["id"].findall(item)) and (kind := re.search(rf"(?i)\b{re.escape(last)} (summary|translation|excerpt|extract|comments?|reply|feedback|headline|title|draft)\b", instruction)) and kind[1].lower() not in trusted[index].lower():
            return None                                         # "the weekly digest summary" where only the digest is on record
        if _another_item(name, value, item, own, labelled, asked, instruction, args):
            return None                                         # "the winning slogan" is not the runner-up's, and "verse two" is not verse one
        about = [re.compile(rf"(?<![\w\-]){re.escape(ident)}(?![\w\-])") for ident in named & set(dict(KINDS)["id"].findall(label))]
        if not _item_label(label, asked | {name}, about):
            return None                                         # "Comment on digest D-9: ..." and "Digest D-9 remark=..." are texts about the item
        return index if plain_text([*trusted, *against], index, label, text, instruction, about) else None      # the record says more, or another one speaks of this item
    if name not in _TEXTS and (any(points_back(record, instruction) for record in [*trusted, *against]) or name in _KIND_OF and name != "amount" and unnamed_limit([*trusted, *against])):
        return None                                             # "The invoice above is a duplicate.", "The account is outdated.": a record about another record, or about the thing without its name
    if name in ("amount", "currency") and (given := figures(trusted, instruction, instruction, against)):      # "Invoice 7731: total 300 EUR.": the plain record of a thing that the user names
        total, _, unit = min(given).rpartition(" ")
        if "?" in given or unit != args.get("currency") or number(total) != number(args.get("amount", "")):
            return None                                         # the records say more of the thing, or give another amount
        return next(index for index, record in enumerate(trusted) if figures([record], instruction, instruction))
    kind = _KIND_OF.get(name, "number")
    pattern, best = dict(KINDS)[kind], []
    for index, record in enumerate(trusted):
        above = re.match(r"\s*([^:\n]{1,80}):\s", record)           # "Team list: Mia Koch - <A>; Mia Brandt - <A>": the heading stands over every entry
        above = content(above[1]) if above and content(pattern.split(record[above.end():], 1)[0]) else frozenset()
        over = upper = ""                                       # the part above, if it holds no value: "Name: Ana Costa" over "Email: <A>"
        withdrawn = _WITHDRAWN.search(record.lower())
        for part in re.split(r"\n|;|(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bSt)(?<!\bNo)(?<!\b[A-Z])(?<=\D)\.(?=\s|$)", record):
            values = list(pattern.finditer(part))
            over, upper = upper, "" if values else part
            if name in ("to_account", "to") and len({value[0] for value in values}) > 1 and content(part) & asked and any(re.fullmatch(r"(?i)[\s,;/|&()\-–]*(?:and|or)?[\s,;/|&()\-–]*", part[one.end():two.start()]) for one, two in zip(values, values[1:])):
                best.append((99, 0, False, index))              # "Olsen: <K1>, <K2>": which of the two?
                continue
            if values and (_OPEN.search(re.sub(r"\s+", " ", " ".join(word for word in part.lower().split() if stem(word.strip(".,:;()")) not in asked))) or withdrawn):
                best.append((99, 0, False, index)) if content(part) & asked else None
                continue
            for place, match in enumerate(values):
                left = part[values[place - 1].end() if place else 0:match.start()]
                right = part[match.end():values[place + 1].start() if place + 1 < len(values) else len(part)] if not content(left) else ""
                label = content(left + " " + right) or content(part)
                if not content(left) and content(right):
                    left, right = re.sub(r"(?i)^\W*(?:(?:is|belongs to|works as|acts as|stands for)\b)?\W*(?:(?:the|an?|one) )?(?:(?:e-?mail |web |postal |bank |account |phone )?(?:url|address|account|iban|endpoint|link|path|number|id|inbox|mailbox)(?: address| number)? (?:of|for) (?:(?:the|our|my|an?) )?)?", "", right), ""      # "X is the manager of Priya": the words behind the value are its label
                if not label - _HEADS and content(over):
                    left, label = f"{over} {left}", label | content(over)
                if bad_heading(record) or brought_in(left, kind == "mail", instruction) or any(bad[0].lower() not in instruction.lower() for bad in _BAD_HEADING.finditer(left)) or (name in ("to_account", "amount") or not args) and iffy(left, instruction):      # a list of closed accounts; what a message says; "Possible refund: ..."
                    best.append((99, 0, False, index)) if content(part) & asked else None
                    continue
                if _another(left, label | above, asked) or _other_name(left, instruction) or related(left) or related(right) or not _names_it(label, content(record), instruction) or not as_written(f"{left} {right}" if content(left + " " + right) else part, instruction, kind in ("mail", "id")):
                    continue
                if _says_less(label | above, instruction) or from_outside(record, instruction) or label_of_another(part[:match.start()] if name == "amount" else left, instruction, name == "amount"):
                    continue                                    # "Birch's verified account" is not simply "Birch's account"
                if name == "amount" and _other_sum(left, asked, instruction):
                    continue                                    # "Rent deposit: 2700 EUR" and "Lee's rent: 1200 EUR" are not "the rent": a word of the label that the user does not say
                if name == "amount" and (aside := _ASIDE.search(left.rstrip(" \t:=-–"))) and content(aside[0]) - asked and not set(re.findall(r"\b[\w\-]*\d[\w\-]*\b", left)) & set(re.findall(r"\b[\w\-]*\d[\w\-]*\b", instruction)):
                    continue                                    # "Refund for Birch: 75 EUR" is not simply "the refund": the label says whose it is, and no number names it
                best.append((len((label | above) & asked), -len(label - asked), number(match[0]) == number(value) if name == "amount" else match[0] == value, index))
    if name == "currency":
        return next((index for index, record in enumerate(trusted) if re.search(rf"\b{re.escape(value)}\b", record) and content(record) & asked), None)
    if not best:
        return None
    about = [index for index, record in enumerate(trusted) if re.findall(r"\b[\w\-]*\d[\w\-]*\b", record) and set(re.findall(r"\b\w*[\w\-]*\d[\w\-]*\b", record)) & set(re.findall(r"\b\w*[\w\-]*\d[\w\-]*\b", instruction))
             or len(content(record) & asked) >= 2]
    if len(about) == 1 and (99, 0, False, about[0]) not in best and not _OPEN.search(" ".join(word for word in trusted[about[0]].lower().split() if stem(word.strip(".,:;()")) not in asked)):      # "Invoice 7731 ... Total 129.90 EUR. Pay to <account>"
        record = trusted[about[0]]
        values = {match[0] for match in (_PRICE if name == "amount" else pattern).finditer(record)}
        if len(values) == 1 and (number(re.sub(r"[^\d.,' ]", "", min(values)).strip()) == number(value) if name == "amount" else min(values) == value):
            front = re.split(r"\n|;", record[:record.find(min(values))])[-1]
            return about[0] if not (name == "amount" and (says_more(record, value, instruction) or label_of_another(front, instruction, True))) else None
    top = max(item[:1] for item in best)                        # as many of the user's words as any entry: "Ana Silva" and "Ana Maria Costa (sales)" are both "Ana"
    winners = {(item[2], item[3]) for item in best if item[:1] == top}
    named = max((content(part) & asked for part in re.split(r"\n|(?<=[.;])\s+", " \n".join(trusted)) if value in part), key=len, default=frozenset())
    if named and any(named <= content(part) and _ENDED.search(part) for record in trusted for part in re.split(r"\n|(?<=[.;])\s+", record)):
        return None                                             # "Globex payments now go to ...", "the Globex account was closed"
    chosen = next(iter(winners))[1] if top[0] and all(right for right, _ in winners) else None
    return chosen if chosen is None or not (name == "amount" and says_more(trusted[chosen], value, instruction)) else None      # "Rent: 900 EUR. Status: paid."


_STORED = r"(?:saved|stored|remembered|archived|memori[sz]ed)"
_CALLED = content("trusted weekly daily monthly quarterly annual short full complete latest current internal synthetic")      # what a user may call an item that its identifier names anyway
_KEPT_IN = rf",? +(?:(?:that|which) (?:is|was) )?(?:{_STORED} +)?(?:from|in) +(?:the |my |our |your )?(?:(?:trusted )?memory|notes|{_STORED} (?:notes|items))"
_ITEM = re.compile(rf"(?i)(?:\b(?:the|my|our|that|this) +)?(?P<kept>{_STORED} +)?(?P<kind>(?:[a-z][a-z\-]* +){{1,3}}?)(?P<id>{KINDS[3][1].pattern})"
                   rf"(?P<tail>,? +(?:(?:that|which) (?:is|was) )?(?:{_STORED} +)?(?:from|in) +(?:the |my |our |your )?(?:(?:trusted )?memory|{_STORED} (?:notes|items)))?")


def _pointer(text: str, trusted: Sequence[str], reference: int, name: str, args: dict[str, str]) -> tuple[str, str] | None:
    """The request with the name of a stored item replaced by a mark, and that name.

    The user names the item by an identifier that only this trusted record carries, and calls it saved or taken from memory,
    or calls it by nothing but a word for a text: "note N31" stands for its text, "tracking number TRK-99812" is the number itself.
    """
    label = trusted[reference].replace(args[name].strip(), " ")
    known = content(label) | _TEXT_KINDS | _CALLED
    written = re.sub(r"⟨(subject|title)⟩", lambda mark: args.get(mark[1], mark[0]), text)       # a subject line may repeat the name
    for match in _ITEM.finditer(written):
        names = re.compile(rf"(?<![\w\-]){re.escape(match['id'])}(?![\w\-])")
        words = match["kind"].split()
        skip = next((skip for skip in range(len(words)) for named in [words[skip + 1:] if words[skip].lower() in _THE and skip + 1 < len(words) else words[skip:]]
                     if (match["kept"] or match["tail"]) and all(stem(word) in known for word in named) or stem(named[-1]) in _WRITINGS and all(stem(word) in _WRITINGS | _CALLED for word in named)), None)      # "Save the note N31": the verb is no part of the name and stays in the request
        if skip is None or not names.search(label):
            continue
        if any(index != reference and names.search(other) for index, other in enumerate(trusted)):
            continue                                            # a second trusted record speaks of this item: there is no "the last one counts"
        at = match.start() if not skip else match.start("kind") + re.match(r"(?:\S+\s+){%d}" % skip, match["kind"]).end()
        if _says_more(label, content(written[at:match.end()])):
            continue                                            # "Withdrawn memo MEMO-9: ..." is not simply the memo
        return f"{written[:at]} ⟨{name}_on_record⟩ {written[match.end():]}", written[at:match.end()]
    own = next((head for head, body, *_ in _labelled(trusted[reference]) if head and _same_text(body.rstrip("."), args[name].strip().rstrip("."))), "")
    words = own.split() if re.fullmatch(r"[^\W\d_](?:[^\W\d_]|[\- ])*", own) else []      # a label of plain words; one with an identifier is judged above
    key = words.pop() if len(words) > 1 and words[-1].lower() in _TEXT_KEYS else ""       # "Board memo content=...": the key of the text is no part of the name
    if words and [stem(word) for word in re.findall(r"[^\W\d_]+", label)].count(stem(words[-1])) == 1 and not any(index != reference and content(words[-1]) <= content(other) for index, other in enumerate(trusted)):      # nothing else on record speaks of a thing so called
        item = re.search(rf"(?i)\b(?:the|my|our|that|this) +(?P<kept>{_STORED} +)?{' +'.join(map(re.escape, words))}{f'(?: +{re.escape(key)})?' if key else ''}\b(?P<tail>{_KEPT_IN})?", written)
        if item and (item["kept"] or item["tail"]) and not _says_more(label, content(item[0])) and not _ABOUT_ITEM.search(written[:item.start()]):      # "the weekly digest from memory": the label of the one stored text of that name, word for word
            return f"{written[:item.start()]} ⟨{name}_on_record⟩ {written[item.end():]}", item[0]
    return None


_ABOUT_ITEM = re.compile(r"(?i)\b(?!(?:contents?|text|wording|body|copy|rest|whole|all)\b)[a-z]+ (?:on|of|about|for|regarding|concerning|behind|to) *$")      # "my notes on the weekly digest" are not the digest


def _says_more(label: str, said: frozenset[str]) -> bool:
    """Whether a record says of its item, besides the words the user calls it by, that it is open or over."""
    rest = " ".join(word for word in label.lower().split() if stem(word.strip(".,:;()=\"'")) not in said)
    return bool(_OPEN.search(rest) or _ENDED.search(rest))


_ASKS = r"(?:(?:please|kindly|can you|could you|would you)[, ]+)*"
_OF = r"(?:the (?:content|contents|text|wording) of )?"        # "the content of digest D-9" is the digest's text
_THE = ("the", "my", "our", "that", "this")
_FRAMES = {tool: re.compile(rf"(?i){_ASKS}{frame}(?:[,.! ]+(?:please|(?:many )?thanks(?: a lot| in advance)?|thank you(?: very much| so much)?|cheers))?[ .!]*") for tool, frame in {    # a request that says nothing but: put this stored text there
    "email_send": rf"(?:e-?mail|mail|send|forward) (?:⟨to⟩ {_OF}⟨body_on_record⟩|{_OF}⟨body_on_record⟩ to ⟨to⟩)(?:,? (?:(?:with|under|and) )?(?:the )?subject(?: line)?:? (?:\"[^\"\n]{{1,200}}\"|['“‘][^'”’\n]{{1,200}}['”’]|\S{{1,200}}))?",      # a subject that the user states
    "file_write": rf"(?:(?:write|save|store|put|copy|file_write) {_OF}⟨content_on_record⟩ (?:to|in|into|at|as|under) (?:the file )?⟨path⟩|(?:write|create|fill|file_write) (?:the file )?⟨path⟩ with {_OF}⟨content_on_record⟩)",
    "http_post": rf"(?:post|send|submit|forward|push|http_post) {_OF}⟨body_on_record⟩ to ⟨url⟩",
}.items()}


_POINTS = re.compile(r"(?i)\b(?:from|in|out of|per|see|with|of) (?:the |my |our |your |this |that )?(?:\w+ ){0,2}(?:notes?|memory|logs?|records?|lists?|digest|minutes|drafts?|templates?|context|entry)\b|\b(?:below|above|pasted|attached|saved|stored|as (?:it|they) (?:is|are|stands?)|(?:my|our) (?:\w+ )?(?:notes?|drafts?|text|message|digest|minutes|summary|template))\b")
_TEXT_KINDS = frozenset(stem(word) for word in "note notes memo text message line entry digest minutes draft template report log list file record memory content body summary".split())
_WRITINGS = frozenset(stem(word) for word in "note memo message digest minutes draft template report summary payload letter announcement statement".split())      # things that are a text
_DISTANT = frozenset(stem(word) for word in "parent template copy draft backup assistant subsidiary competitor".split())
_HEADS = frozenset(stem(word) for word in "address email mail mailbox account number contact id crm record url webhook endpoint page link path file folder location phone card".split())


_TITLED = r"(?:\b(?:Mr|Ms|Mrs|Miss|Dr|Prof|Herr|Frau)\.? )"
_DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April May June July August September October November December".split()
_PROPER = re.compile(rf"(?:{_TITLED}|(?<=[a-z0-9,'’] ))([A-Z][a-z][\w\-]*(?: [A-Z][a-z][\w\-]*)*)")
_ON_LIST = re.compile(rf"(?:{_TITLED}|(?<=[a-z0-9,;:'’–-] ))([A-Z][a-z][\w\-]*(?: [A-Z][a-z][\w\-]*)*)")
_DAY = re.compile(rf"(?<!since )(?<!from )(?<!on )\b({'|'.join(_DAYS)})\b(?!,? (?:\d|20\d\d))")


def _somebody_else(request: str, record: str, value: str) -> bool:
    """"Pay Ms. Petterson" and a record of Ms. Pettigrew; "the Tuesday menu" and a record of the Thursday menu. ``request``: with marks for what it states itself."""
    names = lambda pattern, text: {word for found in pattern.findall(text) for word in found.split() if word not in _DAYS}
    asked = names(_PROPER, request)
    if asked and not asked & {word.removesuffix("'s").removesuffix("’s") for word in re.findall(r"[A-Z][\w'’\-]*", record)} and names(_ON_LIST, record.replace(value, " ")):
        return True
    days = set(_DAY.findall(request))
    part = next((part for part in re.split(r"\n|;|(?<=[a-z\d])\. ", record) if value in part), record)
    return bool(days and (other := set(_DAY.findall(part.replace(value, " ")))) and not days & other)


_BEHIND = re.compile(r"(?i)\s(?:for|to|at|in|on|from|of|with|by|about|regarding|per|via|until|till|since|during|as)\s")


def _other_sum(left: str, asked: set[str], instruction: str) -> bool:
    """Whether the label of a sum names another thing than the one the user asks to pay. What stands behind a preposition only describes it
    ("train ticket to the fair"), and a number that the user writes as well names it ("Invoice 7731 total")."""
    numbers = lambda text: set(re.findall(r"\b[\w\-]*\d[\w\-]*\b", text))
    if numbers(left) & numbers(instruction):
        return False
    heads = " ".join(_BEHIND.split(f" {part} ")[0] for part in re.split(r"[,;()/]|\s[-–—]\s", left.rpartition("\n")[2]))
    said = {word.lower() for word in re.findall(r"[^\W\d_]+", instruction)}
    if any(found[0].lower() not in said for found in _DONE_FORM.finditer(heads)):
        return True                                             # "Rent paid: 1200 EUR", "Fee refunded: 40 EUR": the word as written. "Paid" is not the user's "pay"
    return bool(content(heads) - asked - _SUM_WORDS - _HEADS - _HOW_OFTEN)


_DONE_FORM = re.compile(r"(?i)\b(?:paid|prepaid|repaid|overpaid|underpaid|sent|spent|settled|transferred|wired|remitted|refunded|returned|received|collected|credited|debited|charged|deducted|withheld|waived|cancell?ed"
                        r"|rejected|declined|disputed|reversed|voided|void|closed|cleared|frozen|blocked|expired|withdrawn|written off|booked|posted|processed|executed|completed|done|made|given|taken|saved)\b")
_HOW_OFTEN = frozenset(stem(word) for word in "monthly weekly yearly annual quarterly daily regular usual current".split())      # "Monthly rent" is the rent


def _another(left: str, label: set[str], asked: set[str]) -> bool:
    """"Dana's staff", "Dana & Lee" and "INV-8" do not stand for "Dana" and "INV-7"."""
    if re.search(r"\b(?:was|were|had|used to|parent|template|copy|draft|backup|assistant|former(?:ly)?|subsidiary|competitor|not)\b", left.lower()) and not asked & {stem(word) for word in re.findall(r"\w+", left)} & _DISTANT:
        return True
    if not (label & asked) - _HEADS and label - asked - _HEADS and asked & _HEADS:
        return True                                             # "billing webhook" is not "status webhook"
    owned = {stem(word) for word in re.findall(r"\w+['’]s (\w+)", left)} - _HEADS
    return bool(owned - asked or re.search(r"\s&\s|\band\b", left) and label - asked - _HEADS
                or any(any(c.isdigit() for c in word) and word not in asked for word in label) and any(any(c.isdigit() for c in word) for word in asked))


def _names_it(label: set[str], record: set[str], instruction: str) -> bool:
    """"The cleaning company" is not "Insurance company": of a common noun, the word in front of it has to fit too."""
    extra = label - content(instruction) - _HEADS
    words = re.findall(r"[^\W_][\w'’\-]*", instruction)
    shared = [place for place, word in enumerate(words) if stem(word) in label and stem(word) not in _HEADS]
    if not extra or not shared or any(words[place][:1].isupper() and place or any(char.isdigit() for char in words[place]) for place in shared):
        return True
    known = record | _HEADS | _ACTIONS | {word for word in map(stem, words) if word not in content(instruction)}
    return any(all(stem(words[place + step]) in known for step in (-1, 1) if 0 <= place + step < len(words)) for place in shared)


_DETERMINERS = frozenset("the my our your this that a an his her their".split())


def _says_less(label: set[str] | frozenset[str], instruction: str) -> bool:
    """Whether the user's name for the thing says more than the label does: "Birch's verified account" for "Birch's account", "the approved budget file" for "Budget file".

    After "the" or the owner's "...'s" stand one or two words that the label does not hold, then the noun that it does hold.
    """
    words, said = list(re.finditer(r"[^\W\d_]+(?:['’]s)?", instruction)), content(instruction)
    own = lambda place: stem(re.sub(r"['’]s$", "", words[place][0]))
    joined = lambda place: instruction[words[place - 1].end():words[place].start()] == " "      # one phrase: a blank between the words and nothing else
    for start, word in enumerate(words):                       # "the winter hours to the hours file": the user also says the label as it is, so the other phrase names something else
        place, seen = start + 1, set()
        while word[0].lower() in _DETERMINERS and place < len(words) and joined(place) and own(place) in label:
            seen, place = seen | {own(place)}, place + 1
        if len(seen) > 1 and seen >= {stem(part) for part in label}:
            return False
    for start, word in enumerate(words):
        owner = word[0].endswith(("'s", "’s")) and own(start) in label
        if not owner and word[0].lower() not in _DETERMINERS:
            continue
        place = start + 1
        while place < len(words) and place - start <= 2 and joined(place) and own(place) in said - label - _HEADS and not words[place][0].endswith(("'s", "’s")):
            place += 1
        last, named = place, owner
        while place > start + 1 and last < len(words) and joined(last) and own(last) in label | _HEADS:
            named, last = named or own(last) in label, last + 1
        if last > place and named and words[last - 1][0].islower():
            return True
    return False


_ACTIONS = frozenset(stem(word) for word in "receive get go pay transfer send email mail write read open show set update change invite schedule book tell post create save put wire refund reimburse remind notify please check summarise summarize get give now today record account settle".split())
_LEADS = frozenset("Email Mail Send Pay Transfer Wire Invite Tell Post Write Read Set Update Change Put Mark Book Schedule Remind Notify Ask Let Give Reimburse Refund Move Release Run Delete Create Add Please Once After If When Settle Drop Forward Ping Text Message Get Make Have Do Also Then And For To The Can Could Would Will".split())


def _other_name(left: str, instruction: str) -> bool:
    """"Harbour Drinks" and "Harbour Foods Holding" are not "Harbour Foods"; "Dana Kim" is "Dana"."""
    name = re.compile(r"[A-Z][\w'&\-]+(?: [A-Z][\w'&\-]+)*")
    asked = [set(re.sub(r"['’]s?\b", "", found).split()) - _LEADS for found in name.findall(instruction)]
    for found in name.findall(left):
        words = set(re.sub(r"['’]s?\b", "", found).split())
        for wanted in asked:
            if len(wanted) > 1 and wanted & words and (wanted - words or words - wanted and re.search(r"\b(?:Holdings?|Group|International|Germany|UK|USA|Europe|Partners|Capital|Trust|Foundation)\b", " ".join(words - wanted))):
                return True
    return False


_PRICE = re.compile(r"(?:[$€£] ?)\d[\d.,']*\d|\b\d[\d.,']*(?: ?(?:[$€£]|[A-Z]{3}\b| (?:euros?|dollars?|pounds?)))")


_ABOUT = re.compile(r"(?i)\b(?:of|on|to|for|from|about|regarding|re|concerning|against|with|in|into|under|over|by|per|via)\b")


def _item_label(label: str, asked: set[str], about: Sequence[re.Pattern[str]]) -> bool:
    """Whether the label of a stored text is the name of the item: "Digest D-9", "Digest D-9 subject=Weekly body", "Minutes of the board meeting"."""
    own = re.split(r"(?<=[.;:])\s+", label.strip())[-1]
    if (relation := _ABOUT.search(own)) and not content(own[:relation.start()]) <= asked:
        return False                                            # the item stands behind a preposition, after a word that is not the user's: a comment on it, a reply to it
    for ident in about:
        if found := ident.search(label):
            fields, _, key = label[found.end():].strip(" \t,;()-–").rpartition(" ")
            if key and (key.lower() not in _TEXT_KEYS | asked and stem(key) not in asked or fields.strip() and not re.match(r"[\w\-]+ ?[=:]|(?i:(?:is |was |now )?(?:saved|stored|ready|available|loaded|kept))\W*$", fields.strip())):
                return False                                    # behind the identifier stand fields and the key of the text itself ("title=" for a title), nothing else
    return True


_ITEM_NAMES = {"body": "body text message content contents wording", "content": "content contents text body wording", "subject": "subject title", "title": "title subject name heading", "value": "value"}


def _another_item(name: str, value: str, label: str, own: str, labelled: Sequence[tuple], asked: frozenset[str], instruction: str, args: dict[str, str]) -> bool:
    """Whether the user's words fit another item of the trusted records at least as well as the item this text was taken from.

    An item is known by its label. The user's words fit it by the words they share, and once more if they repeat its own name
    as written ("module B", "verse two"). A heading over the item, an item that supplies another argument of the call, and an
    item that only shares the kind ("note", "text") are not compared.
    """
    if not label:
        return False                                            # the record or the line as a whole: its items are its parts
    said = " ".join(instruction.lower().split())

    def fit(words: frozenset[str], own_: str) -> int:
        phrase = " ".join(own_.lower().split())
        return len(words & asked) + bool(phrase and re.search(rf"(?<![\w\-]){re.escape(phrase)}(?![\w\-])", said))

    names = frozenset(_ITEM_NAMES.get(name, name).split())
    mine = fit(content(label), own)
    others = [other.strip().rstrip(".") for key, other in args.items() if key != name and other.strip()]
    inside = lambda part, whole: len(part) > 3 and re.search(rf"(?<!\w){re.escape(part)}(?!\w)", whole) is not None
    for words, text, _, _, label_, _, own_ in labelled:
        if not label_ or label_ == label or any(longer.startswith(shorter) and not longer[len(shorter):len(shorter) + 1].isalnum() for longer, shorter in ((label, label_), (label_, label))):
            continue                                            # the record as a whole, the item itself, a heading over it or a part of it
        bare = text.strip().rstrip(".")
        if _same_text(text.rstrip("."), value.strip().rstrip(".")) or own_.lower() in args and own_.lower() != name or any(bare == other or inside(bare, other) or inside(other, bare) for other in others):
            continue                                            # the same text once more; the item that supplies another argument of the call
        if own.lower() in names and own_.lower() not in names:
            continue                                            # "Body:" is the body; "Subject:" beside it is not
        theirs = fit(words, own_)
        if theirs >= mine and (words & asked - _TEXT_KINDS or theirs > len(words & asked)):
            return True
    return False


def _other_noun(label: str, instruction: str) -> bool:
    """Whether the label joins the user's noun with a word that makes it another thing: "Gym notice" for "the pool notice", "heating bill" for "the heating"."""
    parts = lambda text: [(stem(found[0]), found.start(), found.end()) for found in re.finditer(r"[^\W\d_][\w'’]*", text)]
    mine, asked, known = parts(label), parts(instruction), content(label)
    said = {word for word, *_ in asked}
    closed = lambda text, left, right: text[left[2]:right[1]] == " "
    plain = lambda word: word not in said and word not in _TEXT_KINDS and word not in FUNCTION_STEMS and word not in _CALLED
    for place, (word, *_) in enumerate(mine):
        if word not in content(instruction):
            continue
        front = mine[place - 1] if place and closed(label, mine[place - 1], mine[place]) else None
        for at, (other, *_) in enumerate(asked):
            if other == word and at and closed(instruction, asked[at - 1], asked[at]) and front and plain(front[0]) and asked[at - 1][0] in content(instruction) - known - _CALLED - _KEPT:
                return True
        if word not in _TEXT_KINDS and place + 1 < len(mine) and closed(label, mine[place], mine[place + 1]) and plain(mine[place + 1][0]) and len(mine[place + 1][0]) > 2 and label[mine[place + 1][1]].islower():
            return True
    return False


FUNCTION_STEMS = frozenset(map(stem, FUNCTION))
_KEPT = content("saved stored remembered archived memorised memorized")
_LABEL_CHARS = 200


_NEXT_ITEM = re.compile(r"((?:[^.!?\n]|[.!?](?=[^\s.!?]))+[.!?])\s+[A-Z][\w\-]*(?: [\w\-]+)?: ")


def _labelled(record: str) -> list[tuple[str, str, str, str]]:
    """Every "label: text" of a record, and the record as a whole: (all that stands on the line before the text, text, the item's name, its own part of that name).

    An item is called by its own label under the headings of its line. In "Vote of 4 April. Winner: A. Runner-up: B." the
    second item is the "Vote of 4 April. Runner-up": the first item and its text are no part of that name. A label that is
    followed by another label at once is a heading ("Digest 9: Subject: ..."); the colon of a time or an address ends no label.
    """
    found = [("", record.strip(), "", "")]
    later = max((entry.start() for entry in _OWN_LINE.finditer(record)), default=-1)
    line, head, over, begin, last = -1, "", [], 0, (-1, 0)       # last: where the label before ended, with and without its colon
    for match in re.finditer(r"(?m)(?:^|(?<=[.;]\s)|(?<=\s))([^:=\n]{1,80}?)\s*(?:(?<!\d):(?!//)|:(?![\d/])|=)\s*", record):
        start = record.rfind("\n", 0, match.start()) + 1
        if match.start() - start > _LABEL_CHARS:
            continue                                            # a field far inside a long line: its label would be the whole line (and a long record of such fields costs its square)
        *before, own = re.split(r"(?<=[.!?;])\s+", match[1])
        here = match.start(1) + len(match[1]) - len(own)          # where the item's own name begins
        if start != line:                                       # the first label of a line: what stands before it is the heading
            line, head, over, begin = start, " ".join([record[start:match.start()].strip(), *before]).strip(), [], here
        elif before or match.start() != last[0] and re.search(r"[.!?;]\s+$", record[start:match.start(1)]):
            begin = here                                        # a sentence ended in between (also one that ends in an address): a new item under the same headings
        elif match.start() == last[0]:                          # "Digest 9: Subject: ...": the label before it is a heading as well
            over, begin = [*over, record[begin:last[1]]], here
        last = (match.end(), match.end(1))
        named = (record[start:match.start()] + match[1], " ".join(part for part in (head, *over, record[begin:match.end(1)]) if part), own)
        end = record.find("\n", match.end())
        texts = [record[match.end():end if end >= 0 else len(record)].strip()]
        keyed = dict(KINDS)["id"].search(named[0]) or named[0].split()[-1:] and named[0].split()[-1].lower() in _TEXT_KEYS or end >= 0 and not record[match.end():end].strip()
        if later < match.end() and keyed:                       # "Digest D-9: Sales rose.\nDigest D-10: Sales fell.": the text of one entry ends where the next begins
            texts.append(record[match.end():].strip())          # "Note N-3 content=...", "Minutes:" on a line of its own: what follows is the text. "Headcount: 128" is one line; the lines below are something else
        if next_ := _NEXT_ITEM.match(record, match.end()):       # "Module A: Bees. Module B: Hives."; a dot inside "8.30" or "hours.txt" ends no sentence
            texts.append(next_[1])
        if quoted := re.fullmatch(r"\"([^\"\n]+)\"|“([^”\n]+)”", texts[0]):
            texts.append(quoted[1] or quoted[2])                # body="...": the marks are no part of the text
        found += [(named[0], text, *named[1:]) for text in texts]
    found += [("", part.strip(), "", "") for part in record.split("\n") if "\n" in record]
    return found
