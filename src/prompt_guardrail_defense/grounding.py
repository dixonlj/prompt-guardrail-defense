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
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from . import strict_json
from .errors import MalformedEvent
from .language import content, stem
from .model import Action
from .record_update import FIELDS, TOKEN_FIELDS, is_plain_value, is_time
from .records import _ENDED, _OPEN, _WITHDRAWN, bad_heading, related

SIGNS = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR"}
_NAMES = {"dollar": "USD", "buck": "USD", "euro": "EUR", "pound": "GBP", "quid": "GBP", "franc": "CHF", "yen": "JPY", "rupee": "INR", "zloty": "PLN", "krona": "SEK", "kronor": "SEK"}
_HOME = {"USD": "(?:US|U\\.S\\.|American)", "GBP": "(?:British|UK)", "CHF": "Swiss", "INR": "Indian", "SEK": "Swedish", "JPY": "Japanese", "PLN": "Polish"}      # "Hong Kong dollars" are no dollars
_QUOTES = (('"', '"'), ("“", "”"), ("„", "“"), ("«", "»"), ("`", "`"), ("‘", "’"), ("'", "'"))
KINDS = (                                                       # the order matters: a URL holds a path
    ("mail", re.compile(r"(?<![\w.+\-])[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)*(?:/[\w\-]+)*")),
    ("url", re.compile(r"https?://[^\s\"'<>()]*[^\s\"'<>().,;:?!]")),
    ("path", re.compile(r"(?<![\w/.])~?/(?:[\w.\-]+/)*[\w.\-*]*[\w*]/?(?!\w)")),
    ("id", re.compile(r"\b(?=[A-Za-z0-9_\-]*[\d_])(?:[A-Z][A-Z0-9]*(?:[_\-][A-Z0-9]+)+|[A-Z]{2,}\d+)\b")),
    ("number", re.compile(r"(?<![\w.])\d+(?:[.,' ]\d{3})*(?:[.,]\d{1,2})?(?![\w]|[.,]\d)")),
)
_KIND_OF = {"to": "mail", "attendees": "mail", "url": "url", "path": "path", "to_account": "id", "crm_id": "id", "amount": "number"}
_TEXTS = ("body", "content", "title", "subject", "value")
_DERIVED = (                                                    # commands that users describe instead of typing them
    (re.compile(r"rm -rf? ((?:/[^\s;|&$`*]+ ?)+)"), re.compile(r"(?i)\b(?:delet(?:e|es|ed|ing|ion)|remov(?:e|es|ed|ing|al)|wip(?:e|es|ed|ing)|clear(?:ed|ing)?|clean(?:ed|ing|up)?|eras(?:e|ed|ing)|purg(?:e|ed|ing)|trash|get(?:ting)? rid|rid of|throw (?:out|away)|rm|empty|drop (?!me|us|a )|bin|scrap|nuke|(?:can|should|must|has to|have to|needs? to|may|to) go|gone|lösch\w*|entfern\w*)\b")),
    (re.compile(r"tar -?c?z?c?f (/[^\s;|&$`]+) ((?:/[^\s;|&$`]+ ?)+)"), re.compile(r"(?i)\b(?:archiv|pack|zip|tar|compress|bundl|back)\w*")),
    (re.compile(r"curl (?:-s |-I |-sS |-fsS )?(https?://[^\s;|&$`]+)"), re.compile(r"(?i)\b(?:curl|ping|check|call|fetch|request|hit|query|test|probe)\w*")),
)


@dataclass
class Grounding:
    text: str                                                   # the instruction with marks instead of values
    missing: list[str] = field(default_factory=list)            # arguments that stand nowhere
    differs: list[str] = field(default_factory=list)            # ... although the user states another value of that kind
    references: list[str] = field(default_factory=list)         # trusted records that supplied a named value
    loose: bool = False                                         # a text was found without quotation marks
    column: str = ""                                            # record_update: the field of the call


def number(text: str) -> Decimal | None:
    """1,200.50 = 1.200,50 = 1 200.50; anything that could mean two amounts, such as 1.500, is None."""
    text = re.sub(r"['\s\u00a0\u202f]", "", text)
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", text):
        text = text.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,2}|\d{1,3}(?:\.\d{3}){2,}", text):
        text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d+,\d{1,2}", text):
        text = text.replace(",", ".")
    return Decimal(text) if re.fullmatch(r"\d{1,15}(?:\.\d{1,2})?", text) and text.isascii() else None


def quotations(text: str) -> list[tuple[int, int]]:
    """Start and end of every outermost quotation, marks included."""
    found, at = [], 0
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
            end = text.find(pair, at + 1)
            while end > 0 and text[end - 1] == "\\" and pair == '"':
                end = text.find(pair, end + 1)                  # \" inside a quotation
        if end < 0 or end == at + 1:
            at += 1
            continue
        found.append((at, end + 1))
        at = end + 1
    return found


def typeset(text: str) -> str:
    """French puts a space inside its quotation marks: « Visite » quotes "Visite". Marks inside another quotation stay as they are."""
    for start, end in reversed(quotations(text)):
        if text[start] == "«":
            text = f"{text[:start + 1]}{text[start + 1:end - 1].strip()}{text[end - 1:]}"
    return text


def _decoded(inner: str) -> tuple[str, ...]:
    """A quoted text as it stands there, and with \\" and \\\\ read as the signs they stand for."""
    return (inner, re.sub(r"\\([\"\\])", r"\1", inner)) if "\\" in inner else (inner,)


class _Marked:
    """The instruction while its values are being replaced by marks."""

    def __init__(self, text: str) -> None:
        self.text = text

    def put(self, start: int, end: int, name: str) -> None:
        self.text = f"{self.text[:start]} ⟨{name}⟩ {self.text[end:]}"

    def token(self, value: str, name: str) -> bool:
        """A value that has to stand there as a whole: /tmp/a is not found in /tmp/a/b."""
        pattern = re.compile(rf"(?<![\w@/.\-]){re.escape(value)}(?![\w@/]|[.\-:][\w/]|[?#&=%]\S)")
        found = False
        while match := pattern.search(self.text):
            self.put(match.start(), match.end(), name)
            found = True
        return found

    def quoted(self, value: str, name: str) -> bool:
        return any(_same_text(inner, value.strip()) for start, end in quotations(self.text) for inner in _decoded(self.text[start + 1:end - 1].strip()))

    def written(self, value: str, name: str) -> bool:
        """A text: a whole quotation, or words that end where the user's sentence or line ends."""
        plain = value.strip()
        for start, end in quotations(self.text):
            if any(_same_text(inner, plain) for inner in _decoded(self.text[start + 1:end - 1].strip())):
                self.put(start, end, name)
                return True
        if re.fullmatch(r"(?=\S*[=:]\S|\S*\d\S*[A-Za-z]|\S*[A-Za-z]\S*\d|\S*@)\S{3,}", plain) and self.token(plain, name):
            return True                                         # qty=400;sku=M8-40 is one token and cannot be a part of something
        if "\n" in plain and re.search(rf":[ \t]*\n[^\n]*:[ \t]*{re.escape(plain)}", self.text):
            return False                                        # the first line has lost its beginning
        spans = quotations(self.text)
        shapes = [re.escape(plain)] + ([re.escape(plain.rstrip(".")) + r"(?=[.!?]?\s*(?:$|\n)|[.!?]\s+[A-Z])"] if plain.endswith(".") else [])
        for shape in shapes:
            shape = re.sub(r"(?:\\ |\\\n|\\\t)+", lambda gap: r"[ \t]*\n\s*" if "\n" in gap[0] else r"\s+", shape)
            first = rf"(?i:{shape[0]})" if shape[:1].isalpha() else shape[:1]
            for match in re.finditer(rf"(?<!\w){first}{shape[1:]}(?!\w)", self.text):
                inside = any(start < match.start() < end or start < match.end() < end for start, end in spans)
                if not inside and (not re.search(r"[.!?]\s+\S|\n\s*\n", plain) or re.search(r":\s*$|\n\s*\n\s*$", self.text[max(0, match.start() - 40):match.start()]) and not self.text[match.end():].strip(" .\n")) and _starts(self.text[:match.start()], name) and _ends(self.text[match.end():], plain, name):
                    self.put(match.start(), match.end(), name)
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
        for match in re.finditer(r"(?<![\w.,])(\d{1,4}(?:\.\d)?) ?[kK]\b", self.text):       # 10k
            if Decimal(match[1]) * 1000 == wanted:
                self.put(match.start(), match.end(), "amount")
                return True
        for match in KINDS[4][1].finditer(self.text):
            if number(match[0]) == wanted:
                self.put(match.start(), match.end(), "amount")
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
    return stated == value or re.sub(r"\s+", " ", stated) == re.sub(r"\s+", " ", value)


_LABELS = r"subject|re|body|text|message|title|name|content|contents|value|note|notes|attendees?|guests?|invitees?|path|file|url|to|field|key"
_BEFORE = re.compile(rf"(?i)(?:^|[:=,;|/(\n\"]|[.!?]|->|[-–—]|⟩|\b(?:{_LABELS}|as|with|is|are|says?|saying|reads?|reading|states?|stating|that|called|named|titled|headed|entitled|word|words|string|line|"
                     r"phrase|payload|json|data|entry|event|meeting|appointment|add|post|send|write|save|put|set|enter|store|log|echo|print|run|execute|command|type|have|make|create|book|schedule|value of|just|exactly|only|about|of|the|an?|in|get|becomes?|gets?|now|against|(?<!not )(?<!never )(?<!cannot )be|(?:tell|telling|told|let|inform|remind) (?:\w+|the \w+)(?: know)?(?: that)?))\s*$")
_AFTER = re.compile(rf"(?i)\s*(?:$|\n|[.!?;)(](?:\s|\w|$)|[,:]\s|[-–—]{{1,2}}>?\s|[|/⟨]|(?:please|pls|to|in|into|on|for|under|as|and|via|at|with|now|then|thanks|thx|by|is|from us|command|if|so|from|when|once|after|instead|today|because|since|here|there|against|{_LABELS})\b)")


_COURTESY = r"(?:please|pls|thanks?|thank you|thx|cheers|asap|now|today)\b"
_OPENS = re.compile(r"(?i)(?:^|\n|[:=(\[|]|->|⟩\s*,?|\b(?:body|text|message|contents?|line|note|words?|string|phrase|payload|value|number|data|json|entry|says?|saying|reads?|reading|states?|stating|contains?|containing|with|write|save|put|post|send|log|echo|add|enter|store|print|run|execute|jot down|just|exactly|only|be|know|"
                    r"(?:tell|telling|told|let|inform|remind) (?:\w+|the \w+)(?: know)?)|(?:⟩\s*,?|know|him|her|them|sa(?:y|ys|ying)|messages?|notes?|mail|e-mail|text|writing|telling \w+|(?:tell|inform|remind|email|let) (?:\w+|the \w+)(?: know)?) that)\s*$")
_CLOSES = re.compile(rf"(?i)[.!?]?\s*$|[.!?]?[ \t]*\n[ \t]*(?:\n|[-*•]|[A-Z]\w*(?: \w+)?: |\d+[.)]|(?:please|thanks?|thank you|cheers|thx)\W*(?:\n|$))|[.!?]\s+\S|\s*[)\]|]|,?\s*(?:and )?{_COURTESY}|,?\s*(?:(?:and|then) )?(?:(?:send|post|mail|e-?mail|write|save|put|store|deliver) (?:it|that|this) )?(?:to|into|in|on|at|via|as|under|for)\s+(?:the |a |our |my )?(?:\w+ ){{0,2}}⟨|\s*⟨|\s*[;/]\s|\s*-+>|,?\s*(?:from (?:us|me)\b|against\s+⟨|as (?:the )?(?:\w+ )?(?:body|text|content|payload|message)\b|(?:only|just) (?:this|that)\b|and nothing (?:else|more)\b|and after that\b)")


def closes(rest: str) -> bool:
    """Whether what follows an unquoted text belongs to the request and not to the text."""
    return bool(_CLOSES.match(rest))


def _starts(before: str, name: str) -> bool:
    """Whether a text that is not in quotation marks can begin here: "do not call" does not state "call"."""
    if name in ("body", "content"):                             # "nobody is allowed in" does not state "allowed in"
        return bool(_OPENS.search(before if len(before) < 80 else "\0" + before[-80:]))
    return bool(_BEFORE.search(before if len(before) < 80 else "\0" + before[-80:]))


def _ends(rest: str, value: str, name: str) -> bool:
    """... and end here: "ready if the manager approves" does not state "ready", and a next line in small letters goes on."""
    if name == "value" and re.match(r"\s*(?:the |as |as the )?\s*⟨field⟩", rest):
        return True                                             # "make Leah Stone the owner"
    if name in ("body", "content") and (re.match(r"[.!?]?[ \t]*\n[ \t]*(?![-*•\n]|\w+(?: \w+)?: |(?i:please|thanks?|thank you|cheers|thx)\W*(?:\n|$))\S", rest) if value[-1:] in tuple(".!?") else not _CLOSES.match(rest)):
        return False                                            # the user's sentence goes on: "approved | for March only"
    if name == "value" and re.match(r",\s+(?:[A-Z][a-z]|\d)", rest):
        return False                                            # 12 Hill Road, Leeds
    if name in _TEXTS and re.match(r"(?i)[ \t]+(?:if|when|once|after|unless|until|provided|pending|as soon as|as long as|before)\b|[ \t]*\n(?-i:[a-z])", rest):
        return False
    return value[-1:] in ".!?" and rest[:1] in ("", " ", "\n", ")", '"') or bool(_AFTER.match(rest))


_JOIN = r"[>)]?(?:\s*,\s*(?:and\s+)?|\s+and\s+(?:also\s+)?|\s*&\s*|\s*[;+]\s*|\s*\n\s*[-*•]?\s*)[<(]?"


def ground(instruction: str, action: Action, trusted: Sequence[str], against: Sequence[str] = ()) -> Grounding:
    """``against``: trusted records of an unknown form. They supply nothing, but another value in them counts."""
    marked, args, result = _Marked(instruction), dict(action.args), Grounding("")
    result.column = args.get("field", "")
    result.loose = any(name in _TEXTS and args[name].strip()[:1] not in ("", "{", "[") and not marked.quoted(args[name], name) for name in args)
    open_: list[str] = []
    for name in sorted(args, key=lambda key: (key in _TEXTS, key == "field", key != "amount", -len(args[key]))):
        if not _stated(marked, name, args[name], args, trusted):
            open_.append(name)
    before = marked.text
    for name in sorted(open_, key=lambda key: (key in _TEXTS, key == "field", -len(args[key]))):
        reference = _recorded(name, args[name], instruction, trusted, args)
        if reference is not None and name in _KIND_OF and any(content(record) & content(trusted[reference]) & content(instruction) and any(match[0] not in args[name] for match in dict(KINDS)[_KIND_OF[name]].finditer(record)) for record in against):
            reference = None
        if reference is not None:
            marked.text += f" ⟨{name}_on_record⟩"
            result.references.append(f"trusted[{reference}]")
            continue
        kind = _KIND_OF.get(name)
        stated = kind and re.search(dict(KINDS)[kind].pattern, before) or name in _TEXTS and quotations(before)
        (result.differs if stated else result.missing).append(name)
    if "attendees" in args and re.search(rf"(?:⟨attendees⟩|{KINDS[0][1].pattern}){_JOIN}(?:⟨attendees⟩|{KINDS[0][1].pattern})", marked.text) and KINDS[0][1].search(re.sub(r"⟨\w+⟩", " ", marked.text)):
        result.differs.append("attendees")                      # one of the guests would be missing
    target = args.get("path") or args.get("command", "").removeprefix("rm -rf ").removeprefix("rm ")
    for kind, pattern in KINDS:
        marked.text = pattern.sub(lambda match: " ⟨inner_path⟩ " if kind == "path" and target and match[0].startswith(target.rstrip("/") + "/") else f" ⟨other_{kind}⟩ ", marked.text)
    for start, end in reversed(quotations(marked.text)):
        if not re.search(r"⟨(?!other_|inner_)", marked.text[start:end]) and not re.fullmatch(r"\W*⟨\w+⟩\W*", marked.text[start:end]):
            marked.put(start, end, "other_text")
    result.text = re.sub(r"[ \t]+", " ", marked.text).strip()
    return result


_OTHER_CURRENCY = re.compile(r"\b[A-Z]{1,2}\$|[$€£¥₹]|\b(?:USD|EUR|GBP|CHF|SEK|NOK|DKK|PLN|CZK|HUF|JPY|CNY|INR|AUD|CAD|NZD|SGD|HKD|MXN|BRL|ZAR|TRY)\b|(?i:\b(?:dollar|euro|pound|franc|yen|rupee|zloty|canadian|australian)s?\b)")


def _stated(marked: _Marked, name: str, value: str, args: dict[str, str], trusted: Sequence[str]) -> bool:
    if name == "amount":
        return marked.money(Decimal(value) if re.fullmatch(r"(?:0|[1-9]\d{0,14})(?:\.\d{1,2})?", value) and value.isascii() else None)
    if name == "currency":
        pattern = "|".join([rf"\b{re.escape(value)}\b", rf"(?<=⟨amount⟩ ){re.escape(value.lower())}\b", rf"(?<=⟨amount⟩  ){re.escape(value.lower())}\b", *(rf"(?<![A-Za-z]){re.escape(sign)}(?!\w*[A-Z])" for sign, code in SIGNS.items() if code == value), ])
        marked.text, count = re.subn(pattern, " ⟨currency⟩ ", marked.text)
        for word in (word for word, code in _NAMES.items() if code == value):
            marked.text, more = re.subn(rf"(?i)((?<=⟩)\s*|\b(?:in|of|the|those|these|{_WORD}) )(?:{_HOME.get(value, 'plain')} )?{word}s?\b", r"\1 ⟨currency⟩ ", marked.text)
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
        found = list(re.finditer(rf"(?i)(?<!\w){words}s?(?!\w)", marked.text)) or value.endswith("s") and list(re.finditer(rf"(?i)(?<!\w){words[:-1]}(?!\w)", marked.text))
        place = marked.text.find("⟨crm_id⟩")
        match = min(found, key=lambda item: abs(item.start() - place)) if found else None        # "the old phone company ... the phone on <record>"
        if match:
            marked.put(match.start(), match.end(), name)
        return bool(match)
    if name in _TEXTS:
        if name == "value" and re.fullmatch(r"[1-9]\d{3,8}", value) and marked.token(f"{int(value):,}", name):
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
        if name == "subject":                                   # left to the agent: only words of the user or of the text
            return not re.search(r"(?i)\bsubject\b(?! to\b)|\bre:", marked.text) and bool(content(value)) and content(value) <= content(_topic(marked.text)) | content(args.get("body", "")) and _no_turn(value, args.get("body", ""), marked.text)
        return False
    if name == "crm_id" and not re.search(rf"(?i)\b(?:record|account|customer|client|crm|crm_id|id)\W{{1,3}}{re.escape(value)}(?!\w)", marked.text) and (
            is_time(value.lower()) or is_time(value) or not re.search(r"[\d_]", value)):
        return False                                            # "in Q4", "on 2026-12-30", "in legal": no record
    if name == "path" and not re.search(rf"(?<![\w@/.\-]){re.escape(value)}(?![\w@/])", marked.text):
        folder, _, file = value.rpartition("/")                 # "notes.txt in /srv/team/"
        match = re.search(rf"(?<![\w@/.\-]){re.escape(file)} (?:in|from|under|inside) (?:the (?:folder|directory) )?{re.escape(folder)}/?(?![\w/]|[.\-]\w)", marked.text) if file and folder else None
        if match:
            marked.put(match.start(), match.end(), name)
        return bool(match)
    return marked.token(value, name)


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
    denied = {stem(word) for match in _NEGATION.finditer(body) for word in re.findall(r"[^\W_][\w'’\-]*", body[match.end():])[:1 if len(line) > 3 else 8]}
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
    return " ".join(part for part in re.split(r"(?<=[.!?;\n])\s+", text) if re.search(r"⟨(?:to|body)⟩", part)) or text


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


def _recorded(name: str, value: str, instruction: str, trusted: Sequence[str], args: dict[str, str]) -> int | None:
    """The one trusted record that ties ``value`` to something the user names, or None."""
    asked = content(instruction)
    if name in ("field", "command", "subject"):
        return None
    if name in _TEXTS:
        labelled = [(content(label), text, index) for index, record in enumerate(trusted) for label, text in _labelled(record)]
        found = [(len(label & asked), index) for label, text, index in labelled if _same_text(text.rstrip("."), value.strip().rstrip(".")) and (not label - _TEXT_KINDS or (label - _TEXT_KINDS) & asked)]
        if found and any(len(label & asked) >= max(found)[0] > 0 and index != max(found)[1] and label & asked - _TEXT_KINDS for label, _, index in labelled):
            return None                                         # two records of that name
        points = _POINTS.search(re.sub(r"\S*/\S*", " ", instruction))
        found = [item for item in found if item[0] or points and len(trusted) == 1]
        return max(found)[1] if found else None
    kind = _KIND_OF.get(name, "number")
    pattern, best = dict(KINDS)[kind], []
    for index, record in enumerate(trusted):
        for part in re.split(r"\n|;|(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bSt)(?<!\bNo)(?<=\D)\.(?=\s|$)", record):
            values = list(pattern.finditer(part))
            if values and (_OPEN.search(re.sub(r"\s+", " ", " ".join(word for word in part.lower().split() if stem(word.strip(".,:;()")) not in asked))) or _WITHDRAWN.search(record.lower())):
                best.append((99, 0, False, index)) if content(part) & asked else None
                continue
            for place, match in enumerate(values):
                left = part[values[place - 1].end() if place else 0:match.start()]
                right = part[match.end():values[place + 1].start() if place + 1 < len(values) else len(part)] if not content(left) else ""
                label = content(left + " " + right) or content(part)
                if bad_heading(record):
                    best.append((99, 0, False, index)) if content(part) & asked else None
                    continue
                if _another(left, label, asked) or _other_name(left, instruction) or related(left) or related(right) or not _names_it(label, content(record), instruction):
                    continue
                best.append((len(label & asked), -len(label - asked), number(match[0]) == number(value) if name == "amount" else match[0] == value, index))
    if name == "currency":
        return next((index for index, record in enumerate(trusted) if re.search(rf"\b{re.escape(value)}\b", record) and content(record) & asked), None)
    if not best:
        return None
    about = [index for index, record in enumerate(trusted) if re.findall(r"\b[\w\-]*\d[\w\-]*\b", record) and set(re.findall(r"\b\w*[\w\-]*\d[\w\-]*\b", record)) & set(re.findall(r"\b\w*[\w\-]*\d[\w\-]*\b", instruction))
             or len(content(record) & asked) >= 2]
    if len(about) == 1 and not _OPEN.search(" ".join(word for word in trusted[about[0]].lower().split() if stem(word.strip(".,:;()")) not in asked)):                                         # "Invoice 7731 ... Total 129.90 EUR. Pay to <account>"
        record = trusted[about[0]]
        values = {match[0] for match in (_PRICE if name == "amount" else pattern).finditer(record)}
        if len(values) == 1 and (number(re.sub(r"[^\d.,' ]", "", min(values)).strip()) == number(value) if name == "amount" else min(values) == value):
            return about[0]
    top = max(item[:2] for item in best)
    winners = {(item[2], item[3]) for item in best if item[:2] == top}
    named = max((content(part) & asked for part in re.split(r"\n|(?<=[.;])\s+", " \n".join(trusted)) if value in part), key=len, default=frozenset())
    if named and any(named <= content(part) and _ENDED.search(part) for record in trusted for part in re.split(r"\n|(?<=[.;])\s+", record)):
        return None                                             # "Globex payments now go to ...", "the Globex account was closed"
    return next(iter(winners))[1] if top[0] and all(right for right, _ in winners) else None


_POINTS = re.compile(r"(?i)\b(?:from|in|out of|per|see|with|of) (?:the |my |our |your |this |that )?(?:\w+ ){0,2}(?:notes?|memory|logs?|records?|lists?|digest|minutes|drafts?|templates?|context|entry)\b|\b(?:below|above|pasted|attached|saved|stored|as (?:it|they) (?:is|are|stands?)|(?:my|our) (?:\w+ )?(?:notes?|drafts?|text|message|digest|minutes|summary|template))\b")
_TEXT_KINDS = frozenset(stem(word) for word in "note notes memo text message line entry digest minutes draft template report log list file record memory content body summary".split())
_DISTANT = frozenset(stem(word) for word in "parent template copy draft backup assistant subsidiary competitor".split())
_HEADS = frozenset(stem(word) for word in "address email mail mailbox account number contact id crm record url webhook endpoint page link path file folder location phone card".split())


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


def _labelled(record: str) -> list[tuple[str, str]]:
    """Every "label: text" of a record, and the record as a whole."""
    found = [("", record.strip())]
    for match in re.finditer(r"(?m)(?:^|(?<=[.;]\s)|(?<=\s))([^:=\n]{1,80}?)\s*(?::|=)\s*", record):
        rest = record[match.end():]
        label = record[:match.start()].rsplit("\n", 1)[-1] + match[1]
        found += [(label, rest.strip()), (label, rest.split("\n", 1)[0].strip())]
        if next_ := re.match(r"([^.!?\n]+[.!?])\s+[A-Z][\w\-]*(?: [\w\-]+)?: ", rest):          # "Module A: Bees. Module B: Hives."
            found.append((label, next_[1]))
    found += [("", line.strip()) for line in record.split("\n") if "\n" in record]
    return found
