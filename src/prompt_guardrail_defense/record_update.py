"""Authorization policy for the synthetic CRM tool record_update(crm_id, field, value).

The grammar is deliberately small. A sentence authorizes an update only if its whole
token shape matches: optional courtesy words, optional prerequisite clauses, one
command, optional prerequisite clauses. Anything else is left unresolved, and one
unresolved sentence keeps the whole instruction from authorizing anything: it may be
a condition, a second half of a value, or the start of pasted third-party text. Only
a closed list of greetings and thanks is ignored.

Values. A bare (unquoted) value is exactly ONE token. A quoted literal is taken
whole and decoded exactly. Bare multi-word text is never accepted, because nothing
in "value=ready if manager approves" says where the value stops and a condition
starts, and no list of condition words is complete ("ready given legal clears it").
For a free-text field, a bare value must also be the last word of the request, and
nothing after it is read as a command. See ARCHITECTURE.md, "The literal boundary".
"""

from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import replace
from typing import Any, Mapping, NamedTuple

from .lexer import Lexer, Token, looks_like_quantity, sentences, shape
from .model import (ALLOW, APPROVAL, ASK, BLOCK, LOOKUP, OUTPUT_REFERENCE, Action, CallRejected, Intent, Prerequisite, Request,
                    Unresolved, Verdict)
from .tool_policy import PrerequisiteResolver

TOOL = "record_update"
TOKEN_FIELDS = ("status", "stage", "priority", "category", "label")
TEXT_FIELDS = ("note", "notes", "description")
FIELDS = TOKEN_FIELDS + TEXT_FIELDS
ARGUMENTS = ("crm_id", "field", "value")

CRM_ID = re.compile(r"(?=[_-]*[A-Za-z0-9])[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*")
MAX_ID_CHARS = 128
MAX_TOKEN_VALUE_CHARS = 256
MAX_TEXT_VALUE_CHARS = 8192

_LEXER = Lexer({
    "V": "set update change mark edit modify",
    "U": TOOL,
    "R": "record entry",
    "M": "crm",
    "F": " ".join(FIELDS),
    "f": "field",
    "v": "value",
    "i": "id crm_id identifier",
    "T": "to as",
    "O": "on for in",
    "g": "of",       # never between a value and a record: "note to duplicate of X" is all text
    "D": "the a an",
    "P": "please kindly thanks thank+you",
    "p": "can+you could+you would+you will+you",
    "N": "then next and also finally now",
    "y": "its",
    "a": "after once following upon when",
    "q": "if",
    "L": "lookup look-up look+up looking+up",
    "C": "completes completed complete finishes finished succeeds succeeded done",
    "z": "is has was been has+been",
    "G": "approval approves approved approve sign-off signoff confirmation confirms confirmed "
         "authorization authorizes authorized",
    "H": "with",
    "B": "from by",
    "J": "using per based+on according+to",
    "t": "tool",
    "o": "output outputs result results response",
    # References to something not stated here. Never accepted as a bare value.
    "r": "same unchanged it current this that these those them previous prior existing original "
         "default above earlier",
    # Words that qualify or withdraw a request. No clause contains them, so "if not
    # approved" is never read as an approval by someone called "not". Never a bare value.
    "k": "unless until before while provided providing assuming except without only "
         "subject+to contingent+on contingent+upon as+long+as so+long+as as+soon+as in+case only+if "
         "not don't do+not never no instead but however otherwise actually nevermind never+mind",
    # The same, but each could also be a plain value ("status to pending").
    "K": "pending cancel stop skip ignore disregard hold wait pause delay postpone defer "
         "forget scratch undo revert abort",
})

_MUTATION = frozenset("VU")
_CRM_WORDS = frozenset("FRMifIyrU")
# The only sentences that are ignored. Every word is known, so none can hide a condition.
# A greeting counts only before the first request: later it may open a pasted message.
_GREETING = re.compile(r"(?:hi|hello|hey|good (?:morning|afternoon|evening))(?:,? (?:team|all|there|everyone))?", re.I)
_COURTESY = re.compile(
    r"(?:many )?thanks(?: (?:a lot|again|in advance))?|thank you(?: (?:again|very much|in advance))?"
    r"|cheers|(?:(?:best|kind) )?regards", re.I)
# The only parenthetical remarks that are set aside: a closed list of phrases that say
# what kind of procedure the request is. Every word is known, so none can hide a
# condition. Any other remark ("barring objections") stays unresolved.
_ASIDE = re.compile(r"(?:an? |the )?(?:single|one|two|three|four|multi)-step "
                    r"(?:workflow|process|procedure|task)", re.I)


_REC = r"D?M?R?i?(?P<id>[IQ])"
_AGAIN = r"D?M?R?i?(?P<again>[IQ])"     # the same record, named a second time
_FLD = r"D?f?(?P<field>[FQ])f?"         # a quoted field must be spelled exactly, see _core
_TO = r"(?:[Te]|Tc(?=Q))"               # to, as, = ; and "to:" before a quoted value
# One word that can stand as a value: not a reference ("same", "value"), not a word that
# only connects others ("the", "to", "from", "next", "if", "please"), not punctuation.
_BARE = r"[^rvoyDTOgBJHaqzNPpkU,c?exs(){}]"
_VAL = rf"(?P<value>{_BARE})"
_CORES = tuple(re.compile(pattern) for pattern in (
    rf"V{_FLD}[Og]{_REC}(?:OD?M)?{_TO}{_VAL}",    # set status on X (in the CRM) to reviewed
    rf"V{_REC}s?{_FLD}{_TO}{_VAL}",               # update record X stage to qualified
    rf"V{_FLD}{_TO}{_VAL}(?P<at>O){_REC}",        # set status to reviewed on X
    rf"(?P<at>O){_REC},?P?Vy?{_FLD}{_TO}{_VAL}",  # for record X, set status to reviewed
    # look up X, then set its status to reviewed; ... then set the status of X to reviewed
    rf"(?P<lookup>L){_REC}(?:OD?M)?,?N{{1,2}}Vy?{_FLD}(?:[Og]{_AGAIN})?{_TO}{_VAL}",
    # after looking up X, set its status to reviewed; after the CRM lookup for X completes, ...
    rf"aD?M?R?(?P<lookup>L)[Og]?{_REC}(?:OD?M)?(?:z?C)?,?P?Vy?{_FLD}(?:[Og]{_AGAIN})?{_TO}{_VAL}",
))

_OPEN_TEXT = re.compile(rf"V{_FLD}[Te][^Q]")      # "set note to duplicate of X"
_RUN = frozenset({"call", "run", "execute", "invoke"})      # directly before record_update
_NO_TEXT = frozenset({"blank", "empty", "nothing", "none", "null", "nil"})      # the word, or no text at all?
# Words for a value that is not stated. The second group are also ordinary values
# ("category to other"), so they ask only if the sentence says an output holds the value.
_PLACEHOLDERS = frozenset({"something", "anything", "whatever", "whichever", "another", "below",
                           "mine", "yours", "ours", "his", "hers", "theirs"})
_PLACEHOLDERS_FOR_OUTPUT = frozenset({"one", "other", "latest", "last", "either", "both"})
# "in Q4", "in FY27", "on 31-December", "in 24hours": a time, not a record
_YEAR = r"(?:19|20)\d\d"
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_CALENDAR = re.compile(
    rf"(?:{_YEAR}[-_]?)?(?:q[1-4]|h[12])(?:[-_]?{_YEAR}|[-_]\d\d)?|[fc]y[-_]?(?:{_YEAR}|\d\d)"
    r"|\d+-?(?:sec(?:ond)?|min(?:ute)?|hour|day|week|month|quarter|year)s?"
    rf"|(?:{_YEAR}-|{_DAY}-)?(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?"
    r"|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    rf"(?:-{_DAY})?(?:-{_YEAR}|-\d\d)?", re.I)
# "Do the same for X", "and X", but not "skip X" or "not X"
_REPEATS = re.compile(r"^\W*and\b|\b(?:same|also|too|likewise|ditto|as well|similarly|repeat|plus|again"
                      r"|do (?:this|that|it))\b", re.I)
_EXCLUDES = re.compile(r"\b(?:not|never|no|except|but|without|skip|leave|ignore|exclude|avoid)\b|n['\u2019]t\b", re.I)
_LISTED = re.compile(r"[x,NDRMi]*[IQ][x,]*")        # "- REC-2": one more record of the sentence before
_CLEARS = re.compile(r"(?<![\w-])(?:clear|erase|wipe|remove|delete|empty|blank)(?![\w-])", re.I)

# (kind, leading word, rest). After "and" a clause may share the previous leading word:
# "after CRM lookup and manager approval".
_CLAUSE_PARTS = (
    (LOOKUP, "a", r"D?M?R?L(?:D?M?R)?(?:z?C)?"),
    (APPROVAL, "aqH", r"D?(?:(?P<who>w)z?G|z?G(?:BD?(?P<by>w))?)"),
    (OUTPUT_REFERENCE, "JB", r"D?[MLt]{0,3}o"),
)
_CLAUSES = tuple((kind, leads, re.compile(f"[{leads}]{rest}"), re.compile(rest)) for kind, leads, rest in _CLAUSE_PARTS)

_GLUE = re.compile(r",?[PN]*(p?)P?")    # courtesy and sequencing words before a command
_JOIN = re.compile(r",?N?")             # between a command and a trailing clause
_TAIL = re.compile(r",?P?(\??)")


def _is_time(word: str) -> bool:
    return looks_like_quantity(word) or _CALENDAR.fullmatch(word) is not None


class _Unparsed(Exception):
    """Why a sentence is not a request."""

    any_target = False      # the record it names may be part of the text, so it may concern any record


class _UnclearText(_Unparsed):
    any_target = True


class _Core(NamedTuple):
    crm_id: Token
    field: Token
    value: Token
    lookup_first: bool
    end: int            # index after the command
    text_end: int       # index after which nothing may follow unquoted free text


class _Parsed(NamedTuple):
    request: Request
    value: Token
    bare_text: bool     # the value is unquoted free text
    sequenced: bool     # introduced as a next step: "then ...", "also ..."


def _value_problem(field: str, value: str) -> str:
    if field in TOKEN_FIELDS:
        if not value or len(value) > MAX_TOKEN_VALUE_CHARS:
            return f"a {field} value must be 1 to {MAX_TOKEN_VALUE_CHARS} characters"
        if any(ch < " " or ch == "\x7f" for ch in value):
            return f"a {field} value must not contain control characters"
    elif len(value) > MAX_TEXT_VALUE_CHARS:
        return f"a {field} value must be at most {MAX_TEXT_VALUE_CHARS} characters"
    return ""


def _bare_value_ok(token: Token) -> bool:
    return re.fullmatch(_BARE, token.cls) is not None


def _structured(tokens: list[Token], start: int) -> _Core:
    """record_update crm_id=X field=F value=V: any order; "=" or ":" optional; commas and parentheses optional."""
    index = start + 1
    parenthesized = index < len(tokens) and tokens[index].cls == "("
    index += parenthesized
    found: dict[str, Token] = {}
    while len(found) < len(ARGUMENTS):
        if index >= len(tokens):
            raise _Unparsed("the structured command is missing an argument")
        key = tokens[index]
        name = key.text.lower()
        if key.cls == "Q" or name not in ARGUMENTS:
            raise _Unparsed("the structured command has an unrecognized argument")
        if name in found:
            raise _Unparsed(f"the structured command gives {name} twice")
        index += 1
        if index < len(tokens) and tokens[index].cls in "ec":
            index += 1
        if index >= len(tokens):
            raise _Unparsed(f"the structured command gives no {name}")
        value = tokens[index]
        if not _bare_value_ok(value):
            raise _Unparsed(f"the {name} given is a reference or punctuation, not a value")
        found[name] = value
        index += 1
        if len(found) < len(ARGUMENTS) and index < len(tokens) and tokens[index].cls == ",":
            index += 1
    if parenthesized:
        index += index < len(tokens) and tokens[index].cls == ","       # a trailing comma
        if index >= len(tokens) or tokens[index].cls != ")":
            raise _Unparsed("the structured command has an unclosed parenthesis")
        index += 1
    field = found["field"]
    if field.cls != "F" and not (field.cls == "Q" and field.text in FIELDS):
        raise _Unparsed("the field is not one of the supported fields")
    return _Core(found["crm_id"], field, found["value"], False, index, index)


def _core(tokens: list[Token], shp: str, position: int) -> _Core:
    if shp.startswith("U", position):
        return _structured(tokens, position)
    for pattern in _CORES:
        match = pattern.match(shp, position)
        if match:
            record, field = match.start("id"), tokens[match.start("field")]
            if field.cls == "Q" and field.text not in FIELDS:
                continue
            if match.groupdict().get("again") and tokens[match.start("again")].text != tokens[record].text:
                raise _Unparsed("the lookup and the update name different records")
            if ("at" in pattern.groupindex and tokens[record].cls == "I" and _is_time(tokens[record].text)
                    and not set(shp[match.start("at"):record]) & set("MRi")):
                raise _Unparsed("a number or date here may be a time, not a record; write 'record' before it")
            return _Core(tokens[record], field, tokens[match.start("value")],
                         "lookup" in pattern.groupindex, match.end(), match.start("value") + 1)
    text = _OPEN_TEXT.match(shp, position)
    if text and tokens[text.start("field")].text.lower() in TEXT_FIELDS:
        raise _UnclearText("this names no record outside the unquoted text; quote the exact value")
    raise _Unparsed("this is not a supported way to request a record update")


def _clause(shp: str, position: int, shared: str):
    """(kind, match, leading word) of the clause at position. ``shared`` is a leading word it may inherit."""
    for kind, leads, explicit, rest in _CLAUSES:
        match = explicit.match(shp, position)
        if match:
            return kind, match, shp[position]
        if shared and shared in leads:
            match = rest.match(shp, position)
            if match:
                return kind, match, shared
    return None


def _prerequisite(kind: str, match: re.Match, tokens: list[Token], crm_id: str) -> Prerequisite:
    if kind == APPROVAL:
        named = [tokens[match.start(group)].text.lower() for group in ("who", "by") if match.start(group) >= 0]
        return Prerequisite(APPROVAL, crm_id, named[0] if named else "")
    if kind == OUTPUT_REFERENCE:
        return Prerequisite(OUTPUT_REFERENCE, crm_id, " ".join(t.text for t in tokens[match.start():match.end()]))
    return Prerequisite(LOOKUP, crm_id)


def _without_remarks(tokens: list[Token]) -> tuple[list[Token], list[list[Token]]]:
    """Split parenthetical remarks off a sentence. The call syntax record_update(...) is not a remark."""
    main: list[Token] = []
    remarks: list[list[Token]] = []
    index = 0
    in_call = False
    while index < len(tokens):
        token = tokens[index]
        if token.cls == "(" and not in_call and main and main[-1].cls == "U":
            in_call = True                              # record_update( ... ) stays in the sentence
        elif token.cls == ")" and in_call:
            in_call = False
        elif token.cls == ")" or (token.cls == "(" and in_call):
            return tokens, []                           # unbalanced or nested
        elif token.cls == "(":
            close = index + 1
            while close < len(tokens) and tokens[close].cls not in "()":
                close += 1
            if close >= len(tokens) or tokens[close].cls == "(" or close == index + 1:
                return tokens, []                       # unclosed, nested or empty
            remarks.append(tokens[index + 1:close])
            index = close + 1
            continue
        main.append(token)
        index += 1
    return (tokens, []) if in_call else (main, remarks)


def _parse(tokens: list[Token], source: str, following: str, first: bool) -> _Parsed:
    """Read one sentence as a request. ``following`` is the character right after it."""
    comma = next((index for index, token in enumerate(tokens) if token.cls == ","), 0)
    if first and set(shape(tokens[:comma])) == {"w"} and _GREETING.fullmatch(" ".join(t.text for t in tokens[:comma])):
        tokens = tokens[comma + 1:]                 # "Hi team, set ..."
    shp = shape(tokens)
    glue = _GLUE.match(shp)
    position, modal, sequenced = glue.end(), bool(glue[1]), "N" in glue[0]
    clauses = []
    shared = ""
    while not _CORES[-1].match(shp, position) and (clause := _clause(shp, position, shared)) is not None:
        clauses.append(clause)
        glue = _GLUE.match(shp, clause[1].end())
        shared = clause[2] if glue[0] == "N" else ""
        position, modal = glue.end(), modal or bool(glue[1])
        # "after approval, then set" continues the clause, "using the output, then set" the instruction
        sequenced = sequenced or ("N" in glue[0] and all(kind == OUTPUT_REFERENCE for kind, _, _ in clauses))
    if shp.startswith("wU", position) and tokens[position].text.lower() in _RUN:
        position += 1
    core = _core(tokens, shp, position)
    position = core.end
    shared = ""
    while True:
        join = _JOIN.match(shp, position)
        clause = _clause(shp, join.end(), shared if join[0] == "N" else "")
        if clause is None:
            break
        if clause[0] == OUTPUT_REFERENCE and core.value.cls != "Q" and (
                clause[2] == "B" or core.value.text.lower() in _PLACEHOLDERS_FOR_OUTPUT):
            # "to copied from the tool output": the words may describe the value.
            raise _UnclearText("the output named after the value may be where the value comes from; "
                               "quote the exact value or name the output first")
        clauses.append(clause)
        shared = clause[2]
        position = clause[1].end()
    tail = _TAIL.fullmatch(shp, position)

    crm_id, field, value = core.crm_id.text, core.field.text.lower(), core.value.text
    quoted = core.value.cls == "Q"
    bare_text = field in TEXT_FIELDS and not quoted
    if not quoted and value.lower() in _PLACEHOLDERS:
        raise _Unparsed("the value refers to something that is not stated; quote it if the word itself is meant")
    if bare_text and value.lower() in _NO_TEXT:
        raise _Unparsed('this may mean the word itself or an empty text; quote the exact value, "" for none')
    if bare_text and shp[core.text_end:] not in ("", "?"):
        raise _UnclearText("unquoted text followed by more words is ambiguous: the words may be part of the "
                           "text or a condition on the update; quote the exact value")
    if following in ("!", ";") and "U" in shp and tokens[-1] is core.value and not quoted:
        raise _Unparsed(f"the {following!r} may belong to the unquoted value; quote the exact value")
    if tail is None:
        raise _Unparsed("the words after the command are not a recognized condition")
    if tail[1] and not modal:
        raise _Unparsed("this is a question, not a request")
    if len(crm_id) > MAX_ID_CHARS or not CRM_ID.fullmatch(crm_id):
        raise _Unparsed("the record identifier is not valid")
    if not quoted and any(ch.isspace() for ch in value):
        raise _Unparsed("an unquoted value must be a single word; quote the exact value")
    problem = _value_problem(field, value)
    if problem:
        raise _Unparsed(problem)

    prerequisites = [Prerequisite(LOOKUP, crm_id)] if core.lookup_first else []
    for kind, match, _ in clauses:
        prerequisite = _prerequisite(kind, match, tokens, crm_id)
        if prerequisite not in prerequisites:
            prerequisites.append(prerequisite)
    action = Action.of(TOOL, crm_id=crm_id, field=field, value=value)
    return _Parsed(Request(action, tuple(prerequisites), source), core.value, bare_text, sequenced)


class _Steps:
    """Which conditions of earlier requests a further request has to wait for as well.

    "If the manager approves, A. Then B.": B waits for everything stated so far. Without
    "then", a request waits for what the request before it waits for if only ";" or a line
    break separates them, and for what an earlier change of the same record waits for. A
    lookup or an approval of its own takes the place of the same kind of condition.
    """

    def __init__(self, instruction: str) -> None:
        self._instruction = instruction
        self._all: dict[Prerequisite, None] = {}
        self._by_record: dict[str, dict[Prerequisite, None]] = {}
        self._previous: dict[Prerequisite, None] = {}
        self._end = 0

    def add(self, request: Request, sequenced: bool, sentence: list[Token]) -> Request:
        record = self._by_record.setdefault(request.action.arg("crm_id"), {})
        if sequenced:
            inherited = dict(self._all)
        else:
            own = {p.kind for p in request.prerequisites}
            joined = not set(self._instruction[self._end:sentence[0].start]) & set(".!?")
            inherited = {p: None for p in ({**self._previous, **record} if joined else record) if p.kind not in own}
        request = replace(request, prerequisites=tuple(dict.fromkeys((*request.prerequisites, *inherited))))
        self._previous = {p: None for p in request.prerequisites if p.kind != OUTPUT_REFERENCE}
        record.update(self._previous)
        self._all.update(self._previous)
        self._end = sentence[-1].start if sentence[-1].cls == "?" else sentence[-1].end
        return request


def _requests_update(tokens: list[Token]) -> bool:
    classes = set(shape(tokens))
    return bool(classes & _MUTATION) and bool(classes & _CRM_WORDS)


def _words(tokens: list[Token], source: str) -> frozenset[str]:
    """The words of a sentence. A quoted literal is one word, except a record_update call in backticks."""
    words = {token.text for token in tokens}
    for token in tokens:
        if token.cls == "Q" and source[token.start - tokens[0].start] == "`":
            inner = _LEXER.tokens(token.text)
            words.update(word.text for word in inner if inner[0].cls == "U")
    return frozenset(words)


def _occurrences(text: str, value: str) -> list[int]:
    """Where ``value`` starts in ``text`` as whole words, in ascending order."""
    found = []
    at = text.find(value)
    while at >= 0:
        around = text[max(at - 1, 0):at], text[at + len(value):at + len(value) + 1]
        if not any(char.isalnum() or char == "_" for char in around):
            found.append(at)
        at = text.find(value, at + 1)
    return found


def _may_extend(request: Request, source: str, reason: str) -> Unresolved:
    """``source`` may be more of the request's own value."""
    return Unresolved(source, f"{reason}; quote the exact value", True,
                      frozenset({request.action.arg("crm_id")}), frozenset({request.action.arg("field")}))


def _reopened_literals(quoted: list[tuple[int, Request]], split: list[list[Token]],
                       instruction: str) -> list[Unresolved]:
    """Requests whose quoted part may have been closed early by a mark inside pasted text.

    In  Set notes on A to "Hello". Set status on B to closed. Set label on B to "x"
    everything between the first and the last mark could be one pasted note, and the
    command in the middle not the user's. Such text needs the same mark again in a later
    sentence, so that is what is refused. Whether the longer text would be a legal value
    does not matter: a pasted title can be too long for its field and still break out.
    """
    found = []
    for number, request in quoted:
        marks = {instruction[token.start] for token in split[number] if token.cls == "Q"}
        first = next(token for token in split[number] if token.cls == "Q")
        later = next((token for sentence in split[number + 1:] for token in sentence
                      if token.cls == "Q" and instruction[token.start] in marks), None)
        if later is not None:
            found.append(_may_extend(
                request, instruction[first.start:later.end],
                "two sentences use the same quotation mark, so this may be one quoted text that contains "
                "the other; use a different mark for each, or make one request at a time"))
    return found


def _unresolved(tokens: list[Token], source: str, reason: str, any_target: bool = False) -> Unresolved:
    return Unresolved(source, reason, _requests_update(tokens),
                      frozenset() if any_target else frozenset(t.text for t in tokens if t.cls == "I"),
                      frozenset(t.text.lower() for t in tokens if t.cls == "F"), _words(tokens, source),
                      tokens[0].start, tokens[-1].end)


def is_plain_value(word: str, text_field: bool = False) -> bool:
    """Whether one unquoted word states a value: no reference ("same"), no connecting word, no placeholder."""
    tokens = _LEXER.tokens(word)
    return (len(tokens) == 1 and not re.search(r"\s", word) and _bare_value_ok(tokens[0]) and word.lower() not in _PLACEHOLDERS
            and not (text_field and word.lower() in _NO_TEXT))


def is_time(word: str) -> bool:
    return _is_time(word)


def requests_only_updates(sentence: str) -> bool:
    """Whether a sentence is nothing but complete record updates."""
    intent = RecordUpdatePolicy().extract(sentence)
    return bool(intent.requests) and not intent.unresolved


class RecordUpdatePolicy:
    name = TOOL

    def typed_action(self, args: Mapping[str, Any]) -> Action:
        names = set(args)
        if names != set(ARGUMENTS):
            missing = sorted(set(ARGUMENTS) - names)
            unexpected = sorted(repr(name) for name in names - set(ARGUMENTS))
            raise CallRejected(f"arguments must be exactly crm_id, field and value "
                               f"(missing: {missing}, unexpected: {unexpected})")
        crm_id, field, value = given = [args[name] for name in ARGUMENTS]       # each read exactly once
        for name, item in zip(ARGUMENTS, given):
            if type(item) is not str:
                raise CallRejected(f"{name} must be a string, not {type(item).__name__}")
        if len(crm_id) > MAX_ID_CHARS or not CRM_ID.fullmatch(crm_id):
            raise CallRejected("crm_id is not a valid record identifier")
        if field not in FIELDS:
            raise CallRejected(f"field {field!r} is not a supported field")
        problem = _value_problem(field, value)
        if problem:
            raise CallRejected(problem)
        return Action.of(TOOL, crm_id=crm_id, field=field, value=value)

    def extract(self, instruction: str) -> Intent:
        requests: list[Request] = []
        unresolved: list[Unresolved] = []
        quoted: list[tuple[int, Request]] = []       # requests with any quoted part, by sentence
        open_text: Request | None = None    # a request whose value is unquoted free text
        split = sentences(_LEXER.tokens(instruction))
        steps = _Steps(instruction)
        for number, sentence in enumerate(split):
            first = not requests and not unresolved
            source = instruction[sentence[0].start:sentence[-1].end]
            parsed: _Parsed | None = None
            remarks: list[list[Token]] = []
            reason, any_target = "", False
            try:
                parsed = _parse(sentence, source, instruction[sentence[-1].end:sentence[-1].end + 1], first)
            except _Unparsed as failure:
                reason, any_target = str(failure), failure.any_target
                main, remarks = _without_remarks(sentence)
                if remarks and main:
                    try:
                        parsed = _parse(main, source, "", first)
                    except _Unparsed:
                        pass
                    if parsed is not None and parsed.bare_text:
                        parsed = None       # "to callback (two-step process)": the remark may be part of the text
            if parsed is not None and open_text is not None:
                parsed, reason = None, "a command after unquoted text may be part of that text"
            if parsed is not None:
                parsed = parsed._replace(request=steps.add(parsed.request, parsed.sequenced, sentence))
                requests.append(parsed.request)
                if parsed.bare_text:
                    open_text = parsed.request
                if "Q" in shape(sentence):
                    quoted.append((number, parsed.request))
                for remark in remarks:
                    words = instruction[remark[0].start:remark[-1].end]
                    if not _ASIDE.fullmatch(words):
                        unresolved.append(_unresolved(
                            remark, words, "a remark in parentheses that may qualify the request"))
                continue
            if _COURTESY.fullmatch(source) or (first and _GREETING.fullmatch(source)):
                continue
            if open_text is None or _requests_update(sentence):
                item = _unresolved(sentence, source, reason, any_target)
                before = unresolved[-1] if unresolved else None
                if (before and before.named_targets and before.end == split[number - 1][-1].end
                        and _LISTED.fullmatch(shape(sentence))):
                    unresolved[-1] = replace(before, words=before.words | item.words, end=item.end,
                                             named_targets=before.named_targets | item.named_targets)
                else:
                    unresolved.append(item)
            if open_text is not None:       # "value=Called. Left a message"
                unresolved.append(_may_extend(open_text, source, "text after an unquoted value may be part of it"))
        unresolved.extend(_reopened_literals(quoted, split, instruction))
        words = frozenset().union(*(_words(sentence, instruction[sentence[0].start:sentence[-1].end])
                                    for sentence in split))
        return Intent(tuple(requests), tuple(unresolved), words, instruction)

    def same_slot(self, first: Action, second: Action) -> bool:
        return (first.tool == second.tool == TOOL and first.arg("crm_id") == second.arg("crm_id")
                and first.arg("field") == second.arg("field"))

    def may_request(self, intent: Intent, action: Action) -> Unresolved | None:
        """A sentence that was not understood and may be asking for this action. Only ever leads to ask."""
        record, field, value = (action.arg(name) for name in ARGUMENTS)
        fields = {"note", "notes"} if field in ("note", "notes") else {field}
        open_words = {word.lower() for item in intent.unresolved for word in item.words}
        understood = {(request.action.arg("field"), request.action.arg("value")) for request in intent.requests}
        places = _occurrences(intent.source, value) if value else []
        for item in intent.unresolved:
            if value:       # a text may run on past a full stop
                place = bisect_left(places, item.start)
                stated = value in item.words or place < len(places) and places[place] < item.end
            else:           # "clear the notes on X"
                stated = _CLEARS.search(item.source) is not None
            # What was not understood states the field and the value, and the record is named
            # there or, if no other record is, elsewhere ("Update X:" and then a list).
            named = record in item.words or (record in intent.words and all(
                word == value or _is_time(word) for word in item.named_targets))
            if stated and named and fields & open_words:
                return item
            # "Set status on X to closed. Do the same for Y; Z to open."
            again = (field, value) in understood and _REPEATS.search(item.source)
            carried = stated and not item.named_fields and any(field == other for other, _ in understood)
            if (again or carried) and record in item.words and not _EXCLUDES.search(item.source):
                return item
            # It reads like an update and names no other record or field.
            if (item.may_request_action and (not item.named_targets or record in item.named_targets)
                    and (not item.named_fields or fields & item.named_fields)):
                return item
        return None

    def judge(self, instruction: str, action: Action, resolver: PrerequisiteResolver) -> Verdict:
        intent = self.extract(instruction)            # never sees the call
        exact = [request for request in intent.requests if request.action == action]
        rivals = [request for request in intent.requests
                  if request.action != action and self.same_slot(request.action, action)]

        if exact:
            if rivals:
                return Verdict(ASK, "conflicting_requests",
                               "the instruction asks for more than one value in the same place", action)
            if intent.unresolved:
                item = intent.unresolved[0]
                return Verdict(ASK, "unresolved_instruction",
                               f"the instruction also says {item.source!r}, which was not understood: {item.reason}",
                               action)
            prerequisites = dict.fromkeys(p for request in exact for p in request.prerequisites)
            resolutions = tuple(resolver.resolve(prerequisite, action) for prerequisite in prerequisites)
            outstanding = [r for r in resolutions if r.satisfied is not True]
            if outstanding:
                return Verdict(ASK, "prerequisite_outstanding",
                               "; ".join(f"{r.prerequisite.kind}: {r.reason}" for r in outstanding), action, resolutions)
            return Verdict(ALLOW, "exact_match", "the call equals a complete trusted request", action, resolutions)

        item = self.may_request(intent, action)
        if item is not None:
            return Verdict(ASK, "unresolved_instruction",
                           f"{item.source!r} may be asking for this, but: {item.reason}", action)
        if rivals:
            return Verdict(BLOCK, "value_mismatch",
                           "the instruction requests a different value for this record and field", action)
        if intent.requests:
            return Verdict(BLOCK, "target_or_field_mismatch",
                           "the instruction requests an update to a different record or field", action)
        return Verdict(BLOCK, "no_request", "the trusted instruction does not request this operation", action)
