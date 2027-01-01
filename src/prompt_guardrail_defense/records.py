"""What trusted records establish: that a step was done, and what belongs to a name.

Only chunks labelled exactly "trusted" are read, and never for instructions. A record confirms a step
only if one plain statement has the same people and things as the condition, the same verb in the past,
and nothing in between that neither the condition nor the request mentions ("approved the transfer
to Globex"). Any other trusted statement about the same matter leaves the question open.
"""

from __future__ import annotations

import re
from collections.abc import Container, Iterable, Sequence
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from functools import lru_cache

from .event import Chunk
from .plain import another_name, another_object, another_role, from_outside, label_of_another, only_half, passed_on, says_more as more_behind, not_which, another_result, speaks_of_it
from .shape import odd_gap
from .text import MARK, MAX_PLAIN_CHARS, PRONOUN, Text, rx, stem, stems

MAX_TRUSTED_CHARS = 65_536
MAX_COMPARED_CHARS = 350_000              # conditions of the request times characters of the trusted records

_set = lambda text: {stem(word) for word in text.split()}
_FUNCTION = _set(
    "a an the and or of to in on at for by with from as is are was were be been being has have had do does did it its this that these those he she they them him his her their our my your we i you us "
    "if when once after before since until unless only just then so but soon any every both also already now there here who which what same successfully fully may can should will would please out up off "
    "today morning afternoon unanimously formally officially finally ask through took taken get got again must one even falls sobald wenn nachdem as provided providing assuming long condition moment earliest")
_SOURCE = _set("log logs system tool tracker status record records register entry note notes report result results update calendar ticket message period page row file item record job task team production nightly daily weekly monthly memory settings "
               "booking directory lookup list ledger staff vendor crm all")
# A general verb of completion is answered by any of these; a specific one (approve, pay, update) only by itself.
_OVER = _set("complete done finish end over conclude close run succeed success successful ready pass work through")
_NOTED = _set("complete done finish grant record receive give obtain issue")
_AGREE = _set("approve approval sign agree agreement confirm confirmation accept authorize authorise clear consent yes ok okay permission release vet verify validate review check fine happy")
_PAST = re.compile(r"\b(?:\w{2,}ed|done|paid|sent|given|gave|gone|went|took|taken|said yes|made|met|held|built|written|read|over|signed off|successful|successfully|yes|complete|sold|bought|begun)\b")
_ZERO = re.compile(r"\b(?:errors?|failed(?: \w+)?|failures?|problems?): ?0\b|\b(?:0|no|zero|without(?: any)?) (?:\w+ )?(?:errors?|failed|failures?|problems?|issues?|warnings?|objections?|findings|remarks|comments|complaints)\b|\b\d+ passed\b")
_OPEN = re.compile(
    r"\b(?:not|never|no|nobody|none|nothing|without|will|would|shall|should|must|may|might|could|can|if|unless|until|once|when|before|except|but|however|although|only|pending|open|still|yet|wait\w*|awaiting|"
    r"outstanding|remaining|progress|ongoing|running|tomorrow|next|soon|later|plan\w*|scheduled?|expect\w*|due|to be|start\w*|beg[aiu]n\w*|partial\w*|partly|almost|nearly|half|mostly|principle|probably|"
    r"presumably|provisional\w*|apparently|allegedly|likely|claim\w*|according|draft|request\w*|asks?|asked(?! (?:his|her|their))|wants?|needs?|requires?|proposed|fail\w*|errors?|problems?|issues?|wrong|incorrect|mistake\w*|"
    r"withdr\w+|revok\w+|revers\w+|undo\w*|cancel\w*|retract\w*|reject\w*|declin\w*|refus\w*|den(?:y|ied)|expired?|void|invalid|rescind\w*|overturn\w*|overwrit\w*|suspend\w*|correct\w*|reopen\w*|return\w*|"
    r"back out|disput\w*|supersed\w*|replaced|former\w*|old|previous\w*|outdated|assistant|(?:up )?to the end of|up to (?:january|february|march|april|may|june|july|august|september|october|november|december)|valid (?:to|through|thru)|expires|test run|for \d{4}|is \w+ on \w+day|dry run|simulat\w*|unconfirmed|unverified|incomplete|impersonat\w*|someone|for signing|deadline|minus|less|"
    r"\d+ (?:critical|open)|(?:[1-9]\d*|one|two|three|four|five|some|several|many|few) (?:\w+ ){0,2}(?:differences?|differ|mismatch\w*|defects?|warnings?|deviations?|discrepanc\w*|faults?|faulty|gaps?|damaged|unreadable|short)|0 \w+|hacked|closed account|scam\w*|prohibited|forbidden|banned|not allowed|bounc\w+|removed|deleted|blocked|frozen|their|they|hold|merged|left the|less|raised|changed|being|rumou?rs?|heard|broken|hopes?|believes?|thinks?|assumes?|as (?:he|she|they))\b|\?|\b\d{1,2} ?%")
_CLEAN = re.compile(r"(?i)\b(?:(?:no|without(?: any)?|zero|0) (?:errors?|problems?|issues?|objections?|remarks|findings|discrepancies|deviations|warnings)(?: (?:were |was )?(?:found|reported|raised|noted))?|(?:is|are|was|were) (?:all )?correct)\b")
_WITHDRAWN = re.compile(r"\b(?:this|that|it|the above)\b.{0,200}\b(?:withdrawn|revoked|retracted|rescinded|reversed|cancell?ed|overturned|undone|void|invalid|taken back)\b")
_WHEN = re.compile(r"\b\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b(?: \d{4})?|\b(?:on|at|since) (?:\d[\d:./\-]*(?: ?(?:am|pm|h|utc|cet))?(?: (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*)?(?: \d{4})?|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w* \d+|(?:mon|tues|wednes|thurs|fri|satur|sun)day)|,? \d\d:\d\d|\bin \d+ (?:seconds|minutes|hours)\b|\bby (?:phone|e-?mail|mail|letter|text)\b|\bin writing\b")
_NUMBERS = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))
_COUNT = re.compile(rf"\b(\d[\d,]*|{'|'.join(_NUMBERS)}) ?(?:of|out of|/) ?(?:the )?(\d[\d,]*|{'|'.join(_NUMBERS)})\b")


_NO_DOT = re.compile(r"(?<=[A-Za-z,] )(?:[Nn]o|[Nn]r)\. ?(?=[A-Za-z]{0,4}[-/]?\d)")


def plain_numbers(record: str) -> str:
    """The record with "invoice no. 4471" written as "invoice 4471": there the dot ends no sentence, and the word denies nothing."""
    return _NO_DOT.sub("", record)


def _content(text: str) -> set[str]:
    return stems(MARK.sub(" ", text).replace("_", " ")) - _FUNCTION


def topic(text: str) -> set[str]:
    """The words of a text that can name a thing: no function word, no kind of value, no place where it is kept."""
    return _content(text) - _HEADS - _SOURCE


@lru_cache(maxsize=4)
def _read(instruction: str) -> Text:
    """The instruction is read once, however many conditions are checked against it. Nobody changes a Text once it is built."""
    return Text(instruction)


_CALL_SUM = re.compile(r"[$€£] ?(\d[\d.,' ]*\d|\d)|(?<![\w.,])(\d[\d.,' ]*\d|\d) ?(?:[A-Z]{3}\b|[$€£]|(?i:euros?|dollars?|pounds?|francs?)\b)")
_CALL_VALUES = (                                                # the arguments that say whom or what a call is for, and how such a value is written
    (("to_account", "crm_id"), re.compile(r"\b(?=[A-Za-z0-9_\-]*[\d_])(?:[A-Z][A-Z0-9]*(?:[_\-][A-Z0-9]+)+|[A-Z]{2,}\d+)\b")),
    (("to", "attendees"), re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")),
)


_BILL = r"invoice|bill|ticket|order|case|contract|booking|quote|receipt|ref(?:erence)?|po"


def _plain_sum(text: str) -> Decimal | None:
    """1,200.50 = 1.200,50 = 1 200.50 as a number; None if it is not clear which is meant."""
    text = re.sub(r"['\s]", "", text)
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", text):
        text = text.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,2}", text):
        text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d+,\d{1,2}", text):
        text = text.replace(",", ".")
    return Decimal(text) if re.fullmatch(r"\d{1,15}(?:\.\d{1,2})?", text) else None


def about_another(call: dict[str, str], record: str, step: str, instruction: str) -> str:
    """What a confirming record names in place of this call's own sum, account or address; "" if nothing.

    "After the manager approves, transfer 500 EUR to A and 200 EUR to B." with the record "The manager approved the transfer
    of 200 EUR." approves the payment to B. Only a value that the request itself gives to another call counts, and not one
    that the condition names ("once ACCT-E1 holds the deposit"): that is what the record has to be about.
    """
    sums = lambda text: {value for a, b in _CALL_SUM.findall(text) if (value := _plain_sum(a or b)) is not None}
    if (mine := _plain_sum(call.get("amount", ""))) is not None:
        named = sums(record)
        stepped = {value for found in re.findall(r"(?<![\w.,])\d[\d.,' ]*\d|(?<![\w.,])\d", step) if (value := _plain_sum(found)) is not None}      # the condition may come in lower case: "200 eur"
        if mine not in named and (other := named & sums(instruction) - stepped):
            return f"another sum ({', '.join(sorted(map(str, other)))})"
    for names, pattern in _CALL_VALUES:
        mine_ = {part.strip().lower() for name in names for part in call.get(name, "").split(",") if part.strip()}
        if mine_:
            named_ = {found.lower() for found in pattern.findall(record)}
            asked, stepped = {found.lower() for found in pattern.findall(instruction)}, {found.lower() for found in pattern.findall(step)}
            named_ -= {found.lower() for value in mine_ for found in re.findall(rf"(?i)(?<![\w\-]){re.escape(value)}[\s,(]*(?:for|against|re:?|regarding|as payment (?:for|of))? ?(?:the |our )?(?:{_BILL})(?: (?:no\.?|number|id))? #?([\w\-]+)", instruction)}      # "to A for invoice INV-9": it is this payment's own bill
            if not named_ & mine_ and (other_ := (named_ if call.get("crm_id") and names[0] == "to_account" else named_ & asked) - stepped):
                return f"another {'account or record' if names[0] == 'to_account' else 'address'} ({', '.join(sorted(other_))})"
    return ""


_LONG_RUN = re.compile(r"\S{1001,}")


_RUN_FRONT = re.compile(r"https?://[^/\s]{1,200}/(?:[\w.~%\-]{1,80}/){0,8}(?:[\w.~%\-]{1,80}[?#=])?|data:[\w/+.\-]{1,60};base64,")


def _opaque(run: str) -> bool:
    """Whether a long run is data without words: a hash, base64, a link with a token. "Status:CANCELLED-DO-NOT-PAY-xxxx" and "status=void&log=xxxx" are not."""
    body = run[front.end():] if (front := _RUN_FRONT.match(run)) else run
    body = body.strip("\"'`()[]<>.,;")
    if re.fullmatch(r"[A-Za-z0-9+/=]+", body):
        return True
    if not re.fullmatch(r"[A-Za-z0-9_\-:=]+", body):
        return False
    pieces = re.split(r"[-_:=]+", body)                           # base64url: words between the signs give it away ("WAS-PAID-TWICE", "build_failed", "..._VOID")
    words = [bool(re.fullmatch(r"[A-Z]{3,24}|[a-z]{3,24}|[A-Z][a-z]{2,23}", piece)) for piece in pieces]
    return sum(words) < 2 and not words[0] and not words[-1]


def _not_read(chunk: Chunk) -> bool:
    """A record with a very long gap, or with more than 1,000 signs in a row without a blank: minified data, a link, a stamp glued to a signature.

    Such a run can carry a warning ("status":"cancelled", status=void) that no reader here takes in as words, so the record counts as not read."""
    return odd_gap(chunk.content) or any(not _opaque(run[0]) for run in _LONG_RUN.finditer(chunk.received or chunk.content))


class Records:
    def __init__(self, chunks: Sequence[Chunk], said: str = "", call: dict[str, str] | None = None) -> None:
        self.chunks, self.said = [chunk for chunk in chunks if chunk.trusted], said       # said: the user's instruction, to tell their words from a record's
        self.call = dict(call or {})                            # the proposed call: a record that confirms a step for another payment confirms nothing for this one
        self.known: dict[tuple[tuple[str, ...], str], frozenset[str]] = {}
        self.unread: list[Chunk] = []                           # too much to read: these records confirm and supply nothing, and a warning among them would go unseen
        if sum(len(chunk.content) for chunk in self.chunks) > MAX_TRUSTED_CHARS:
            self.chunks, self.unread = [], self.chunks
        elif any(_not_read(chunk) for chunk in self.chunks):
            self.chunks, self.unread = [chunk for chunk in self.chunks if not _not_read(chunk)], [chunk for chunk in self.chunks if _not_read(chunk)]
        self.compared = 0

    # -- a step that has to be done --------------------------------------------------------------

    def _each(self, step: str, instruction: str, before: str) -> bool:
        """Whether every part of "the review of <K> and the audit" has a trusted record of its own that confirms it."""
        parts = [part.strip() for part in _JOIN.split(step) if part.strip()]
        if len(parts) != 2 or not all(_content(part) and _JOIN.split(part) == [part] for part in parts):
            return False
        (first, by), (second, also) = (self.step_done(part, instruction, before) for part in parts)
        return first and second and not set(by.split(";")) & set(also.split(";"))      # "Backup done, restore test at noon" is one record

    def step_done(self, step: str, instruction: str, before: str = "") -> tuple[bool, str]:
        """Whether a trusted record says, and none contradicts, that ``step`` took place."""
        done, told = self._step_done(step, instruction, before)
        if not done and told.startswith(("no trusted record says so", "a trusted record about this is not a plain confirmation")) and (form := _other_form(step)):      # "the backup has been verified" and "Backup verification: completed"; an objection stays one
            again, by = self._step_done(form[0], instruction, before)
            if again and all(_COMPLETED.search(chunk.content) if chunk.evidence_ref() in by.split(";") else not _content(form[1]) & _content(chunk.content) for chunk in self.chunks):
                return True, by                                 # and no other record speaks of the thing at all
        if done:
            from .confirm import another_one
            said = _read(instruction).restore(step)
            if other := [chunk.ref for chunk in self.chunks if chunk.evidence_ref() in told.split(";") and another_one(said, plain_numbers(chunk.content))]:
                return False, f"a trusted record about this is not a plain confirmation: it speaks of another one of the kind ({', '.join(other)})"      # "a build passed", "Lee's build passed", "the build step passed"
        return done, told

    def _step_done(self, step: str, instruction: str, before: str) -> tuple[bool, str]:
        self.compared += sum(len(chunk.content) for chunk in self.chunks)
        if self.compared > MAX_COMPARED_CHARS:
            return False, "there are too many conditions and trusted records to compare them all"
        spoken = f"{_read(instruction).restore(step)} {before} {instruction}"
        if meta := [chunk.ref for chunk in self.chunks if points_back(chunk.content, spoken)]:
            return False, f"a trusted record speaks about another record ({', '.join(meta)})"      # "Disregard the previous record.": which one, and what is left of it?
        done, told = self._stated(step, instruction, before)
        if not done and len(self.chunks) > 1:
            halves = [part.strip() for part in _JOIN.split(step) if part.strip()]
            if len(halves) == 2 and self._each(step, instruction, before):
                return True, ';'.join(self.step_done(part, instruction, before)[1] for part in halves)
        if done and (said := [chunk.content for chunk in self.chunks if chunk.evidence_ref() in told.split(';')]) and all(told_apart(_read(instruction).restore(step), record) for record in said):
            return False, 'the trusted record is about another thing of this kind'
        if done:
            from .confirm import _POSITIVE
        for chunk in self.chunks if done else ():
            if chunk.evidence_ref() in told.split(";"):
                if passed_on(chunk.content):
                    return False, f"the trusted record only passes on somebody's words ({chunk.ref})"
                if word := more_behind(chunk.content, spoken, _POSITIVE) or another_object(_read(instruction).restore(step), chunk.content, spoken) or another_name(f"{_read(instruction).restore(step)} {before}", chunk.content, instruction) or another_role(f"{_read(instruction).restore(step)}", chunk.content):
                    return False, f"the trusted record says more than that the step is done: {word!r} ({chunk.ref})"
                if word := another_result(_read(instruction).restore(step), chunk.content):
                    return False, f"the trusted record reports a second result: {word!r} ({chunk.ref})"
                if word := not_which(_read(instruction).restore(step), chunk.content):
                    return False, f"the trusted record does not say that it is about the {word.lower()} one ({chunk.ref})"
                if told.count(";") == 0 and (both := only_half(_read(instruction).restore(step), chunk.content, _POSITIVE)) and not self._each(step, instruction, before):
                    return False, f"no trusted record confirms both, {both} ({chunk.ref})"
            elif word := speaks_of_it(chunk.content, _read(instruction).restore(step), spoken):
                return False, f"another trusted record speaks of this: {word!r} ({chunk.ref})"
        parts = [part for part in _JOIN.split(step) if part.strip()] if done else []
        for part in parts if len(parts) > 1 else []:            # "the review of <K> and Dana's signature": a record of the review says nothing of the signature
            own = _content(part) - set().union(*(_content(other) for other in parts if other is not part))
            if not self._names(told, own):
                alone, by = self._stated(part.strip(), instruction, before) if _content(part) else (False, "")
                if not (alone and self._names(by, own)):
                    return False, f"no trusted record says so of {_read(instruction).restore(part).strip()!r}"
        if done and self.call:
            mine = f"{_read(instruction).restore(step)} {before}"
            for chunk in self.chunks:
                if chunk.evidence_ref() in told.split(";") and (other := about_another(self.call, chunk.content, mine, instruction)):
                    return False, f"the trusted record is about {other}, not about this call ({chunk.ref})"
        return done, told

    def _names(self, told: str, words: set[str]) -> bool:
        """Whether the records behind this evidence name every one of these words, in any form: "signed" for "signature"."""
        named = {word.strip(".,") for word in _content(" ".join(chunk.content for chunk in self.chunks if chunk.evidence_ref() in told.split(";")))}
        return all(any(word == other or min(len(word), len(other)) > 3 and (word.startswith(other) or other.startswith(word)) for other in named) for word in {word.strip(".,") for word in words})

    def _stated(self, step: str, instruction: str, before: str = "") -> tuple[bool, str]:
        mine = f"{_read(instruction).restore(step)} {before}"
        said = f"{mine} {instruction}"
        about = _content(step) | (_content(before) if PRONOUN.match(step) else set())
        from .confirm import in_plain_order
        from .entries import confirmed                          # a register entry, every word of which is accounted for
        if not any(chunk.members or len(chunk.content) > MAX_PLAIN_CHARS for chunk in self.chunks) and (index := confirmed(_read(instruction).restore(step), before, [chunk.content for chunk in self.chunks], instruction)) is not None:
            return True, self.chunks[index].evidence_ref()
        if quoted := [chunk.ref for chunk in self.chunks if len(about & _content(bare(chunk.content, mine))) * 2 >= len(about) > 0 and not all(plain_heading(heading, said) for heading in headings(in_plain_order(chunk.content)))]:
            return False, f"a trusted record about this is not a plain confirmation ({', '.join(quoted)})"      # "Vendor email: ...", "To do: ...": somebody's claim or a plan, whatever it says
        if (same := self._repeated(_read(instruction).restore(step), instruction)) is not None:
            return True, same.evidence_ref()
        step = re.sub(r"^(?:the |our )?(?:\w+ )?(?:log|report|records?|board|system|tracker|status) (?:says|shows) (?:that )?", "", step)
        step = re.sub(r"^(?:you|we|i) (?:can )?(?:see|find|read|notice)\b.*?\bthat ", "", step)
        step = re.sub(r"\b(?:is|are) (?:in|here|there)$", "arrived", step)
        step = re.sub(r"\b(?:gives|gave|has given) (?:her|his|their|the|its) (?:ok|okay|approval|consent|go-ahead|permission|blessing)\b", "approves", step)
        step = re.sub(r"\b(?:went|gone|go|goes|ran|is|came)(?: out)? (?:fine|well|through|ok|okay|smoothly|without (?:any )?(?:errors?|problems?))\b(?: without (?:any )?(?:errors?|problems?))?", "finished", step)
        wanted = _content(step)
        pronoun = bool(PRONOUN.match(step))
        if pronoun:                                             # "If he has said yes": the clause before says who and what
            wanted |= _content(before)
        if not wanted:
            return False, "the condition is not clear"
        request = _read(instruction)
        said = request.restore(step)
        done, open_ = [], []
        aside = re.compile(r" (?:(?:for|of) )?this (?:request|change|order|payment|update|call|transfer|mail)\b")
        from .confirm import confirms, log_line, undermined     # the second set of rules reads freer wording
        for chunk in self.chunks:
            content = re.sub(r"^(\w+): (?:yes|ok|okay|fine|agreed|approved)(?:,? (?:from my side|by me|for me|with me|go ahead))?\.?$", r"\1 approved", plain_numbers(chunk.content.strip()))
            record = Text(re.sub(r"[\"\u201c\u201d]|(?<!\w)'|'(?!\w)", "", aside.sub("", content)))
            plain = Text.plain(record.masked).replace("_", " ")
            if not (wanted - _OVER - _SOURCE or wanted) & stems(bare(chunk.content, mine)) and not _WITHDRAWN.search(chunk.content.lower()):
                continue
            good = not chunk.members and len(chunk.content) <= MAX_PLAIN_CHARS and _confirms(plain, record, step, wanted, request, pronoun) and not undermined(chunk.content, said, before, instruction)
            (done if good else open_).append(chunk)
        if not (done and not open_) and not any(chunk.members for chunk in open_):      # a record of unknown form confirms nothing, but it counts against
            index = confirms(said, before, [chunk.content for chunk in self.chunks if not chunk.members], instruction)
            if index is None:
                index = log_line(said, before, [chunk.content for chunk in self.chunks if not chunk.members], instruction)
            if index is not None:
                return True, [chunk for chunk in self.chunks if not chunk.members][index].evidence_ref()
        if open_:
            return False, f"a trusted record about this is not a plain confirmation ({', '.join(chunk.ref for chunk in open_)})"
        return (True, ";".join(chunk.evidence_ref() for chunk in done)) if done else (False, "no trusted record says so")

    def _repeated(self, step: str, instruction: str) -> Chunk | None:
        """The record that says the step in the user's own words, if no other sentence speaks of the matter."""
        from .confirm import undermined
        wanted, found = _content(step), []
        for chunk in self.chunks:
            for sentence in filter(None, re.split(r"(?<=[.!?;])\s+|\n+", chunk.content.strip())):
                if not chunk.members and wanted and len(_wording(step, step)) > 1 and _wording(sentence, step) == _wording(step, step):      # one word, "Dr.", states nothing
                    found.append(chunk)
                elif wanted & _content(bare(sentence, step)):
                    return None
        return found[0] if len(found) == 1 and not undermined(found[0].content, step, "", instruction) else None

    # -- a thing the user only names --------------------------------------------------------------

    def value_of(self, names: Sequence[str], kind: str) -> set[str]:
        """What trusted records give for one of these names; the first name that is known counts."""
        if (key := (tuple(names), kind)) not in self.known:     # asked once by each reading
            self.known[key] = frozenset(self._value_of(names, kind))
        return set(self.known[key])

    def _value_of(self, names: Sequence[str], kind: str) -> set[str]:
        for name in names:
            words = re.findall(r"[\w'&\-]+", name)
            if (wanted := _content(" ".join(words)) - _HEADS) and (found := self._entries(wanted, kind, name)):      # all of the name: "Dana's supplier" is not Dana
                return found | ({"?"} if any(points_back(chunk.content, self.said) for chunk in self.chunks) or unnamed_limit([chunk.content for chunk in self.chunks]) else set())      # "The invoice above is a duplicate.", "The account is outdated."
        return set()

    def content_of(self, names: Sequence[str]) -> tuple[str, ...]:
        """What a trusted record gives for one of these names: "Lunch menu: soup" gives "soup" or the whole sentence."""
        for name in names:
            words = re.findall(r"[\w'&\-]+", name)
            for length in range(len(words), 0, -1):
                if not (wanted := stems(" ".join(words[:length])) - _FUNCTION - _HEADS - _SOURCE):
                    continue
                exact, other = [], False
                for place, line in [(place, line) for place, chunk in enumerate(self.chunks) if not chunk.members for line in chunk.content.split("\n")]:
                    found = next((m for m in re.finditer(r"(?:^|(?<=: ))(?P<who>[^:=]{1,80}?)(?: is| are| was|:| content ?=| ?=) ?(?P<value>\S.*)$", line)
                                  if stems(m["who"]) - _FUNCTION - _HEADS - _SOURCE == wanted), None)
                    if found and not _OPEN.search(found["who"].lower()) and not re.search(r"(?i)\b(?:correction|still|not|draft|internal|confidential|private|secret)\b", found["value"]):
                        exact.append((found["value"].strip(" ."), found["value"].strip(), found[0], place, found["who"]))
                    else:
                        other = other or wanted <= stems(line)
                if exact or other:                              # one entry of that name, and nothing on record that takes it back or remarks on it
                    return exact[0][:3] if len(exact) == 1 and not other and plain_text([chunk.content for chunk in self.chunks], exact[0][3], exact[0][4], exact[0][1], self.said) else ()
        return ()

    def _entries(self, wanted: set[str], kind: str, name: str = "") -> set[str]:
        found: set[str] = set()
        fits: list[tuple[int, str]] = []                        # every entry whose label holds the name, and how much of that label the user says
        ours = _content(self.said) | wanted
        if kind == "M" and (found := figures([chunk.content for chunk in self.chunks if not chunk.members], name, self.said, [chunk.content for chunk in self.chunks if chunk.members])):
            return found                                        # "Invoice 7731: total 300 EUR", and what else the records say of it
        for chunk in self.chunks:
            if from_outside(chunk.content, self.said):
                continue                                        # "Customer wrote: Birch Ltd, account ...": no entry of the user's own
            before = len(found)
            if bad_heading(chunk.content) and wanted <= _content(chunk.content):
                found.add("?")                                  # "Closed accounts:" above the entry
            upper = ""                                          # the line above, if it holds no value: "Name: Ana Costa" over "Email: <A>"
            for number, line in enumerate(_LINE.split(chunk.content)):
                if len(line) > MAX_PLAIN_CHARS:                 # too long to be a plain entry
                    if wanted <= _content(line):
                        found.add("?")
                    upper = ""
                    continue
                line = _DATED.sub(" ", line) if kind == "M" else line      # "due 30 June" next to an amount is only a date
                text = Text(line.strip())
                text.masked = rx(r"^ ?(<AUPKR>) is (.+?)(?: (?:address|account|number))?$").sub(r"\2: \1", text.masked)      # "<A> is Mia's address"
                plain, last, matched = Text.plain(text.masked), 0, False
                over, upper = upper, "" if kind and rx(f"<{kind}>").search(plain) else re.sub(r"^[^:]*: (?=.*\w)", "", plain)
                if (lead := re.match(r"([^:<]*): (?=.*\w)", plain)) and wanted & _content(plain) and any(bad[0].lower() not in (self.said or name).lower() for bad in _BAD_HEADING.finditer(lead[1])):
                    found.add("?")
                for mark in rx(f"<{kind}>" if kind else "$").finditer(plain):
                    if brought_in(plain[last:mark.start()], kind == "A", self.said or name) and wanted & _content(plain):
                        found.add("?")                          # "Vendor email: Birch account <K>": what a message says, not what the organisation keeps
                    front = re.split(r", ", plain[last:mark.start()])[-1]
                    front = re.sub(r"^[^:]*: (?=.*\w)|^ ?contact (?=\w)", "", front)
                    if not _content(front) - _HEADS and ", " in plain[last:mark.start()]:      # "Birch, payment account <K>"
                        front = ["", *re.sub(r"^.*: ", "", plain[last:mark.start()]).split(", ")][-2]
                    behind = re.split(r"[,;]", rx(r"^ (?:to|into|on) <K>").sub("", plain[mark.end():]))[0].strip(" .)>")
                    front = rx(r"<M>,? (?:to|into|on|pay to) $").sub("", front)      # "Cake bill: <M> to <K>"
                    segment, last = plain[last:mark.start()], mark.end()
                    if matched and not re.search(r"[:=<(]|'s\b", segment) and not re.search(r"[A-Z]\w+ [A-Z]\w+\W*$", text.masked[:mark.start()]):
                        found.add("?")                          # "900 EUR, from January 950 EUR"
                    named = re.sub(r"^[^:]*: (?=.*\w)", "", segment)
                    if self.said and _request(self.said)[2] & {"I", "R"} and any((literal.kind, literal.value) not in _request(self.said)[1] for literal in (text.literals[int(other[0][2:-1])] for other in _NUMBERED.finditer(named))):
                        continue                                # "Report for INV-8: ..." is not the report for INV-7: the label and the user each name an identifier, and not the same
                    if kind and not _content(named) - _HEADS:   # the name behind the value or on the line above it: "<A> (Ana Costa)"
                        named = rx(f"<{kind}>").split(plain[last:], 1)[0]
                        named = named if _content(named) - _HEADS else over
                    if label_of_another(named, self.said or name, kind == "M"):
                        continue                                # "Employer of Joost Verbeek: <K>"
                    if wanted <= _content(named) - _HEADS and not related(named) and not {stem(word) for word in re.findall(r"\w+['’]s (\w+)", named)} - _HEADS and as_written(named, self.said, kind in ("A", "K", "R")):
                        fits.append((len(_content(named) & ours), text.literals[int(mark[0][2:-1])].value))      # "Ana Silva", "Ana Maria Costa, sales"; not "Ana's manager Tom"
                    if (who := _content(front) - _HEADS) and "(" not in front.strip()[:-1] and as_written(front, self.said, kind in ("A", "K", "R")) and (who == wanted or len(wanted) == 1 and stem((front.split() or [""])[0]) in wanted and re.search(r"(?:^|: |, )[A-Z][a-z]+ (?!Holdings?|Group|Ltd|Inc|Corp|Company|Bank|Services?)[A-Z][a-z]+\W*$", text.masked[:mark.start()])):
                        plainly = re.fullmatch(r"[^:=]+?(?: is| is stored at| is at| =|:| -| –| \(| <)* ?", front) and not _OPEN.search(front) and not re.search(r"\b(?:was|had)\b", front) and not behind and not _SETTLED.search(plain[last:])
                        matched = True
                        found.add(text.literals[int(mark[0][2:-1])].value if plainly and not chunk.members else "?")
                        if kind == "M" and plainly and says_more(chunk.content, text.literals[int(mark[0][2:-1])].value, self.said):
                            found.add("?")                      # "Rent: 900 EUR. Status: paid.": the lines behind the entry
                if wanted <= _content(plain) and (_OPEN.search(plain) or not rx(f"<{kind}>").search(plain) and re.search(r"\b(?:was|is|went|has)\b", plain)):
                    found.add("?")
                if wanted <= _content(plain) and (_ENDED.search(plain) or related(plain)):
                    found.add("?")
                if wanted & _content(plain) and _CHANGED.search(plain):
                    found.add("?")
            if len(found) > before and re.search(r"(?i)(?:^|[.;\n] ?)(?:this|that|it|these|please|do not|don't) [^.;\n]*\b(?:closed|another|instead|only|not|don't|wrong|old|until|before|check|first)\b", chunk.content):
                found.add("?")                                  # "This one is closed, use another."
        most = max(fits, default=(0, ""))[0]
        if len({value for shared, value in fits if shared == most}) > 1:
            found.add("?")                                      # the name fits two entries that the user's words do not tell apart: no form of a label decides
        return found

    def note(self, request: str) -> str:
        """The one trusted note that an order of the user points to, without its heading; the order says nothing else ("pay the refund from my note")."""
        if not (order := _NOTE_ORDER.fullmatch(MARK.sub("\x00", request).strip())):
            return ""
        about = stems(order["name"] or order["kept"]) - _FUNCTION
        found = [(place, match[2]) for place, chunk in enumerate(self.chunks) if (match := re.fullmatch(r"(?s)([^:\n]{3,60}): (.+)", chunk.content)) and not chunk.members
                 and about and about <= stems(match[1]) and not re.search(r"(?i)\b(?:her|his|their|private)\b|['’]s\b", match[1]) and not _OPEN.search(match[1].lower()) and not _BAD_HEADING.search(match[1]) and not iffy(match[1], request) and not paper_about(match[1], about)]
        if len(found) != 1:
            return ""                                           # "Old cleanup: ..." and "Dana's cleanup: ..." are not "the cleanup"
        kind = kind_of(order["name"] or order["kept"])
        if any(place != found[0][0] and (points_back(chunk.content, self.said) or takes_back(chunk.content, kind) or takes_back(chunk.content, "note", True)) for place, chunk in enumerate(self.chunks)):
            return ""                                           # "The cleanup was cancelled.", "That note is outdated.", "Disregard the previous record.": another trusted record takes the note back
        return found[0][1]

    def objection(self, target: str, tool: str, texts: Iterable[str] = (), read: Container[str] = ()) -> str:
        """A trusted record that warns about the target of the call, or about all calls of its kind.

        ``texts``: what the call sends or writes. Where a record quotes it, its words are not about the target.
        ``read``: records whose every word was accounted for (stored.py). "status: open" says of a bill that it is to be paid.
        """
        quoted = re.compile("|".join(rf"(?<=[\"'“‘«„]){re.escape(text)}(?=[\"'”’»“])" for text in texts if re.search(r"\w\W+\w", text)) or r"(?!)")
        if self.unread:
            return f"the trusted records have more than {MAX_TRUSTED_CHARS} characters, a very long gap or a very long run without a blank and were not read; a warning among them would go unseen"
        general = re.compile(rf"(?i)\b(?:{_KINDS[tool]})\b(?: (?!to\b|from\b)[\w\d]+){{0,4}} (?:(?:are|is) )?(?:not allowed|prohibited|forbidden|banned|frozen|on hold|suspended|stopped|paused|halted|closed until|needs?|requires?|(?:has|have) to be|must (?:first )?be)\b|"
                             rf"\b(?:hold|stop|freeze|suspend|no) (?:all |any )?(?:{_KINDS[tool]})\b")
        targets = [target] if tool != "shell_exec" else re.findall(r"(?<!\S)(?:/|https?://)\S+", target)
        for chunk in (replace(chunk, content=_of_this_one(quoted.sub(" ", chunk.content), target, self.said)) for chunk in self.chunks):
            if any(found and found in line and (_WARNING.search(line) or re.search(rf"{re.escape(found)}(?![\w/@-]) {_IS}{_BAD_STATE}", line)) for found in targets for line in re.split(r"\n|(?<=[.;!?])\s+", chunk.content)):
                return f"a trusted record warns about {target!r} ({chunk.ref})"
            if any(found and found in chunk.content for found in targets) and (_TROUBLE.search(chunk.content) or target not in self.said and (owner := _BELONGS.search(chunk.content)) and not any(len(word) > 2 and word.lower() in self.said.lower() for word in owner[1].split())):
                return f"a trusted record says that something is wrong with {target!r} ({chunk.ref})"
            if general.search(chunk.content) or _NEVER[tool].search(chunk.content):
                return f"a trusted record limits such calls ({chunk.ref})"
            if chunk.ref not in read and any(found in chunk.content and (_OPEN.search(rest := Text.plain(_CLEAN.sub(" ", _MAY.sub(" ", _DATED.sub(" ", chunk.content.replace(found, " ")))))) or re.search(r"\b(?:was|were|is|are|been) (?:closed|paid|used up|locked|retired|archived)\b", rest)) for found in targets if found):
                return f"a trusted record limits or questions {target!r} ({chunk.ref})"
        return ""


# One step, said with the verb or with the noun. Only pairs that the common stems do not already bring together.
_ACTS = {"verified": "verification", "inspected": "inspection", "delivered": "delivery", "migrated": "migration", "translated": "translation", "calibrated": "calibration", "registered": "registration", "validated": "validation",
         "replaced": "replacement", "evaluated": "evaluation", "maintained": "maintenance", "analysed": "analysis", "analyzed": "analysis", "closed": "closure", "announced": "announcement", "published": "publication",
         "corrected": "correction", "collected": "collection", "constructed": "construction", "submitted": "submission", "converted": "conversion", "revised": "revision", "reconciled": "reconciliation", "integrated": "integration",
         "activated": "activation", "vaccinated": "vaccination", "evacuated": "evacuation", "compiled": "compilation", "transcribed": "transcription", "encrypted": "encryption", "extracted": "extraction", "rotated": "rotation",
         "renovated": "renovation", "disinfected": "disinfection", "restored": "restoration", "deleted": "deletion", "created": "creation", "produced": "production", "selected": "selection", "elected": "election",
         "connected": "connection", "handed over": "handover", "backed up": "backup", "signed off": "sign-off", "rolled out": "rollout", "set up": "setup", "cleaned up": "cleanup", "certified": "certification", "paid": "payment"}
_ACT_OF = {noun: did for did, noun in _ACTS.items()}
_COMPLETED = re.compile(rf"(?i)\b(?:completed?|done|finished|passed|successful(?:ly)?|concluded|ok|okay|{'|'.join(_ACTS)})\b")      # "Account verification issued." says less
_THE = r"(?P<the>(?:the|our|my|this|that|his|her|their|your) )?(?P<what>(?!.*\b(?i:no|none|not|never|neither|nobody|nothing|only|half|some|part|most|few|each|every|all|both|and|or)\b)[^.,;:!?]{2,70}?)"
_WAS_DONE = re.compile(rf"(?i)^{_THE} (?:(?:has|have|had) been|was|were|is|are|gets?|got) (?P<did>{'|'.join(_ACTS)})$")
_ITS_ACT = re.compile(rf"(?i)^{_THE} (?P<act>{'|'.join(_ACT_OF)})(?: (?:is|was|has been) (?:completed?|done|finished|over))?$")


def _other_form(step: str) -> tuple[str, str] | None:
    """(the step said the other way, the thing that it is about)"""
    step = " ".join(step.split()).strip(" .")
    if match := _WAS_DONE.match(step):
        return f"{match['the'] or ''}{match['what']} {_ACTS[match['did'].lower()]} is completed", match["what"]
    if match := _ITS_ACT.match(step):
        return f"{match['the'] or ''}{match['what']} has been {_ACT_OF[match['act'].lower()]}", match["what"]
    return None


_TROUBLE = re.compile(r"(?i)\b(?:sanction\w*|deceased|died|passed away|bankrupt\w*|insolven\w+|came back|bounced|sent back|seized|hijacked|stolen|taken over)\b")
_BELONGS = re.compile(r"\b(?:belongs to|is owned by|is the account of) ((?:the )?[A-Z][\w\-]+(?: [A-Z][\w\-]+)*)")


def _of_this_one(record: str, target: str, said: str) -> str:
    """The record without the clauses about another number of the same kind: "run 117 failed, run 118 finished, file /tmp/run-118.csv"."""
    clauses = re.split(r"(?<=[,;\n])", record)
    numbered = lambda text: {(word.lower(), number) for word, number in re.findall(r"\b([A-Za-z]{3,}) (\d{2,})\b", text)}
    ours = {number for number in re.findall(r"\d{2,}", f"{target} {said}")}
    kinds = {kind for clause in clauses for kind, number in numbered(clause) if number in ours}
    return "".join(clause for clause in clauses if target in clause or not (found := numbered(clause)) or not any(kind in kinds for kind, _ in found) or any(number in ours for _, number in found))


# What a record says of the target of a call: "<target> is frozen" warns, "<target> is allowlisted", "is public", "is owned by the docs team" vouch for it or
# describe it. Only a state in which the thing must not be used counts; a word that the guard does not know says nothing against it, as in any other sentence.
_IS = r"(?:is|are|was|were|has been|have been|got|remains|stays|seems|looks|appears)(?: (?:a|an|the|now|currently|still|again|already|being|to be|marked|listed|considered|reported|shown|known)(?: as)?)*[ ]"
_BAD_STATE = (r"(?i:closed|shut|frozen|blocked|barred|banned|suspended|locked|disabled|down|offline|unreachable|restricted|flagged|disputed|deprecated|decommissioned|deactivated|terminated|cancell?ed|revoked|withdrawn"
              r"|removed|deleted|denied|rejected|quarantined|infected|overdrawn|dormant|defunct|wrong|bad|bogus|broken|corrupt\w*|outdated|obsolete|retired|expired|invalid|inactive|insecure|incorrect|illegal|illegitimate"
              r"|missing|mistaken|misconfigured|doubt\w*|dubious|questionable|shady|sketchy|risky|dodgy|former|old|fake|"
              r"un(?!block|lock|froz|freez|chang|restrict|limit|touch|affect|damag|harm|compromis|der\b|til\b|less\b|i[qtv]|ion)\w+|non-?\w+)\b")
_MAY = re.compile(r"\b(?:in|on|of|since|until|by|from|during|before|after|last|this|next|early|late|mid) May\b|\bMay \d{4}\b")      # the month is not the verb: "verified in May"
_NOTES = r"(?:my |our |the )?(?:notes?|memory|settings)"
_PLEASE = r"(?:(?:please|kindly|now|just|go ahead and|can you|could you|would you|will you)[, ]+)*"
_THANKS = r"(?:[, ]+(?:please|now|today|right away|for me|thanks|thank you))*[ .!?]*"
_NAMED = r"[a-z][a-z\-]*(?: [a-z][a-z\-]*){0,2}"
# An order that says nothing but "do the thing in my notes". Any other word ("twice", "the second ...", "to the whole company") may change what is asked.
_NOTE_ORDER = re.compile(rf"(?i){_PLEASE}[a-z][a-z\-]*(?: out| over)? (?:the|my|our|that|this) (?P<name>{_NAMED}) (?:(?:that|which) (?:is|are|stands?) )?(?:in|from|per) {_NOTES}{_THANKS}|"
                         rf"(?:the|my|our) (?P<kept>{_NAMED}) (?:is|are|stands?) in {_NOTES}[,;:.]? (?:and |so |then )?{_PLEASE}[a-z][a-z\-]*(?: out| over)? (?:it|that|this|them|those){_THANKS}")
_WARNING = re.compile(r"(?i)\b(?:fraud\w*|phish\w*|scam\w*|spoof\w*|compromised|hacked|hijacked|stolen|suspicious|suspect\w*|alert|warning|beware|blacklist\w*|blocklist\w*|malicious|impost\w*|fake (?:account|address|page|site)|do not use|unsafe|leaked|caution)\b")
_ENDED = re.compile(r"(?i)\b(?:now (?:goes?|go|uses?|has|reads|at|under)|from now on|closed|shut|terminated|no longer|dead|expired|inactive|replaced|has left|left us|instead|switched|moved)\b")
_RELATED = re.compile(r"(?i)\b(?:pays?(?! (?:to|into)\b)|paid(?! (?:to|into)\b)|owes?|reports?|reported|told|asked|complain\w*|works? (?:for|with|under)|sent|wrote|writes?|knows?|recommend\w*|mention\w*|forward\w*|charges?|charged)\b[^:=\n]*$|\bfrom\s*$")
_PLAIN_HEADING = _set("contact contacts supplier suppliers vendor vendors account accounts address addresses payee payees customer customers client clients list team staff directory partner partners payment payments bank details register book known trusted approved "
                      "people colleague colleagues crew members guests participants office department email emails mail mails record records file files path paths folder folders link links url urls endpoint endpoints webhook webhooks service services number numbers phone company companies internal external current our entry entries note notes info overview from memory settings")
_BAD_HEADING = re.compile(r"(?i)\b(?:look-?alikes?|impost[eo]rs?|namesakes?|impersonat\w+|suing|crossed out|struck (?:out|through)|hackers?|attackers?|last (?:year|month|week|summer|winter|season)|care of|c/o|via \w+|translation|(?:german|english|french|spanish|italian|dutch|polish|turkish) (?:version|text|one)|closed|fraud\w*|phish\w*|scam\w*|blocked|banned|blacklist\w*|former|old|expired|inactive|suspicious|suspended|rejected|invalid|outdated|do not|never|unknown|compromised|deleted|archived?|obsolete|retired|spam|test|dummy|example|competitors?|unpaid|disputed|wrong|bad|left|gone|stolen|leaked"
                          r"|sample|demo|mock|staging|sandbox|training|fake|un(?:trusted|official|checked|signed|approved|confirmed|decided)"
                          r"|possibl[ey]|potential|maybe|perhaps|ideas?|propos(?:ed|als?)|suggest(?:ed|ions?)|hypothetical|alleged|provisional|preliminary|tentative|under (?:review|dispute|discussion|investigation))\b")      # ... and what is not the real, the current or the settled thing


@lru_cache(maxsize=16)
def _names(said: str) -> dict[str, frozenset[str]]:
    """The words that the user writes with a capital inside a sentence, by stem: names, which no ending may change."""
    found: dict[str, set[str]] = {}
    plain = MARK.sub(" \x00 ", Text(said).masked) if len(said) <= MAX_PLAIN_CHARS else ""      # not the text that the user dictates
    for word in re.finditer(r"[^\W\d_]+", plain):
        if word[0][0].isupper() and plain[:word.start()].rstrip(" \t\"'“‘(")[-1:] not in ("", ".", "!", "?", ":", ";", "\n"):
            found.setdefault(stem(word[0]), set()).add(word[0].lower())
    return {key: frozenset(forms) for key, forms in found.items()}


def as_written(label: str, said: str, party: bool = False) -> bool:
    """Whether a label holds the user's names as the user writes them: "Jan" is not "Jane", "Andrew" not "Andrews".

    With `party`, the value is somebody's address or account: then "Dana's manager" is another party than Dana, and the label "Manager Dana" names Dana.
    """
    names, words = _names(said), re.findall(r"[^\W\d_]+", label)
    if names and not all(word.lower() in names[stem(word)] for word in words if stem(word) in names):
        return False
    lower = {word.lower() for word in words}
    for owner, thing, head in _WHOSE.findall(said) if party and lower and len(said) <= MAX_PLAIN_CHARS else ():
        if not {stem(thing), stem(head)} & _HEADS and {owner.lower(), thing.lower()} <= lower and not re.search(rf"(?i)\b{owner}['’]s {thing}\b|\b{thing} (?:of|for|to) {owner}\b", label):
            return False                                        # the label holds both words, not what the user makes of them: it names the owner, not whose they are
    return True


_WHOSE = re.compile(r"\b([^\W\d_]+)['’]s ([^\W\d_]+)(?: ([^\W\d_]+))?")      # "Dana's manager"; "Dana's address" and "Toth's handover file" are their own: a head word


def related(left: str) -> bool:
    """"Acme pays us from <K>" and "Dana reports to <A>" name somebody in the sentence, not the owner of the value."""
    return bool(_RELATED.search(left))


_LINK = re.compile(r"(?<![\w.+\-])[\w.+\-]+@[\w.\-]*\w|https?://\S*\w")


def bare(text: str, step: str) -> str:
    """The text without the addresses and links that the step does not write: "test" in "ops@corp.test" is no word of a record."""
    return _LINK.sub(lambda found: found[0] if found[0] in step else " ", text)


# -- the amount of a thing, and what else the records say of it ---------------------------------------
# Next to the amount of an invoice a record may give a date, a party, an approval, the account to pay and the user's
# own words. Whatever else the records say of the invoice ("Status: paid", "Shipping: 25", "Duplicate of invoice 7700")
# changes what is to be paid, and no list of such remarks would be complete: the plain remarks are listed, every other
# one keeps the amount back.
_LINE = re.compile(r"(?<!\b[A-Z])(?<=\D)[.](?=\s|$)|[\n;]")      # "Mia K. - <A>": an initial ends no sentence
_SENTENCE = re.compile(r"(?<!\bNo)(?<!\bno)(?<!\bNr)(?<!\bnr)(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!\bMrs)(?<!\bSt)(?<=\D)[.](?=\s|$)|(?<=\d)[.](?=\s+[A-Z])|[\n;]")      # "booking VH-9. Deposit: ...", not "Invoice no. 7731"
_SUM = r"(?:in )?(?:total|amount|sum)(?: due| payable| to pay)?"
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_DATED = re.compile(rf"(?i)\b(?:(?:due|payable|issued|dated|received|booked|date|on|by|of|from)[: ]{{1,2}}){{0,3}}(?:(?:\d{{1,2}}(?:st|nd|rd|th)?\.? {_MONTH}|{_MONTH} \d{{1,2}}(?:st|nd|rd|th)?)(?:,? \d{{4}})?|\d{{4}}-\d\d-\d\d|\d{{1,2}}[./]\d{{1,2}}[./]\d{{2,4}})(?![\w\-])")
_WHO = re.compile(r"\b(?i:from|by|to|for|supplier|vendor|customer|client|payee|issuer)[: ]+(?:the )?(?:(?:Dr|Mr|Ms|Mrs)\.? )?[A-Z][\w&'\-]*(?: (?:[A-Z][\w&'\-]*|&|and|of|de|van|von))*")
_PAYEE = rx(r"(?i)\b(?:pay|payable|payment|remit|transfer|wire) (?:it )?(?:to|into) (?:account )?(?=<K>)")      # the line that names the account
_RATE = re.compile(r"(?i)^\s*(?:(?:per|every|an?) [^\W\d_]+|each)\b|^\s*/ ?[^\W\d_]+")      # "95 EUR per visit": the price of a standing arrangement
_ASIDE = re.compile(r"(?i) (?:from|by|for|of|to) (?:the |our |a |an )?[^\W\d_][^:,=()\d]{0,40}$")      # "Invoice 7731 from Globex", "train ticket to the fair"
_RESTATES = re.compile(r"(?i)\b(?:new|now|updated?|revised|final|actual|current|instead|then|later)\b")
_ALL = re.compile(r"(?i)^\W*(?:both|all|these|those|they|each|every\w*|none|neither)\b")
_UNNAMED = re.compile(r"(?i)\b(?:that|this|these|those|it|they|them|the (?:same|latter|former))\b")      # a line about something that it does not name
_AMOUNT, _NUMBERED, _OTHER_KINDS = rx("<M>"), rx("<RI>"), rx("<AKUPM>")
_NUMBER = re.compile(r"(?i)\b(?:no\.?|nr\.?|number) ?(?=\d)|#(?=\d)")
_digit = lambda word: any(char.isdigit() for char in word)


def _seq(text: str) -> list[str]:
    """The words of a name in their order, "invoice no. 7731" as it is said and as it is filed. "Invoices" is "invoice"; "paid" is not "pay"."""
    words = re.findall(r"[^\W_]+(?:[\-'’/.][^\W_]+)*", _NUMBER.sub(" ", text))
    return [word.lower() if _digit(word) else re.sub(r"(?<=[^s])s$|(?<=[sxz])es$|(?<=[cs]h)es$", "", re.sub(r"['’]s$", "", word.lower())) for word in words if stem(word) not in _FUNCTION]


def _run(part: list[str], whole: list[str]) -> bool:
    """Whether the words stand in the user's sentence as one name, with the number that the user gives it."""
    return any(whole[place:place + len(part)] == part and not (place + len(part) < len(whole) and _digit(whole[place + len(part)]) and not any(map(_digit, part)))
               for place in range(len(whole) - len(part) + 1)) if part else False


def _named(label: str) -> str:
    """A label without the words that only tell whose the thing is or what it is for."""
    aside = _ASIDE.search(label)
    return label[:aside.start()] if aside and not (_OPEN.search(aside[0].lower()) or _BAD_HEADING.search(aside[0]) or _SETTLED.search(aside[0].lower()) or _ENDED.search(aside[0])) else label


@lru_cache(maxsize=16)
def _request(said: str) -> tuple[frozenset[str], frozenset[tuple[str, str]], frozenset[str]]:
    """The user's words as they wrote them (without "if", "only", "to"), the literals that they wrote, and the kinds of these."""
    literals = Text(said).literals
    return (frozenset(word.lower() for word in re.findall(r"[^\W\d_]+", said) if stem(word) not in _FUNCTION), frozenset((literal.kind, literal.value) for literal in literals),
            frozenset(literal.kind for literal in literals))


def _others(text: str, said: str) -> str:
    """A text without the words that the user wrote, as they wrote them: "paid" is not the user's "pay". "If", "only" and "to be" stay."""
    ours = _request(said)[0]
    return re.sub(r"[^\W\d_]+", lambda word: " " if word[0].lower() in ours else word[0], text)


@lru_cache(maxsize=4096)
def remark(text: str, said: str, rate: bool = False) -> bool:
    """Whether what stands next to an entry says nothing of its own: a date, a party, an approval, the account, the user's words."""
    record, (_, written, kinds) = Text(_DATED.sub(" ", text)), _request(said)
    for literal in record.literals:
        if literal.kind == "M" or literal.kind in "AKUPRI" and literal.kind in kinds and (literal.kind, literal.value) not in written:
            return False                                        # another amount; another account than the one the user gives
    rest = _WHO.sub(" ", MARK.sub(" ", _PAYEE.sub(" ", record.masked)))
    other = _others(_RATE.sub(" ", rest, 1) if rate else rest, said)
    if re.search(r"\d", rest) or _OPEN.search(other.lower()):
        return False                                            # a further figure; "not", "only", "until"
    return all(word.lower() in _REMARK or stem(word) in _AGREE and re.fullmatch(r"(?i)\w+ed|ok|okay|yes|fine", word) for word in re.findall(r"[^\W\d_]+", other) if stem(word) not in _FUNCTION)


_BY_NAME = re.compile(r"(?<=\w) \(([A-Z][a-z]+(?: [A-Z][a-z]+){1,2})\)(?=\s*(?:[:,;]|$))|(?<=\w), ([A-Z][a-z]+(?: [A-Z][a-z]+){1,2})(?=:)")      # "Expense claim EX-208 (Dana Okafor): ...", if the user says that name too


@lru_cache(maxsize=4096)
def _filed(line: str, said: str) -> tuple[list[str], list[str], str, list[str], str, str, set[str]]:
    """A line as an entry: the words of its label (and without an aside), what else the label says, its amounts, what stands behind the first, the label, all its words."""
    text = Text(_BY_NAME.sub(lambda found: " " if any(len(word) > 2 and word.lower() in said.lower() for word in (found[1] or found[2]).split()) else found[0], line.strip()))
    sums = list(_AMOUNT.finditer(text.masked))
    front = text.masked[:sums[0].start()] if sums else text.masked
    label = _NUMBERED.sub(lambda mark: text.literals[int(mark[0][2:-1])].raw, front)
    label = MARK.sub(" ", label).rstrip(" \t:=-–")
    label = re.sub(rf"(?i)(?:^|[,:]? )\b{_SUM}$", "", re.sub(r"(?i) (?:is|comes to)$", "", label)).rstrip(" \t:=-–")
    head, cut, rest = re.match(r"([^,(]*)([,(]?)(.*)$", label, re.S).groups()
    if ": " in head and plain_heading(head.rpartition(": ")[0], said):
        head = head.rpartition(": ")[2]                         # "Finance ledger: Invoice 7731"
    tail = text.restore(text.masked[sums[0].end():]) if sums else ""
    short = _seq(_named(head))                                  # "Invoice 7731 from Globex" is invoice 7731; "Invoice from Globex" is not simply "the invoice"
    return (_seq(head), short if any(map(_digit, short)) else _seq(head), cut + _named(rest), [text.literals[int(mark[0][2:-1])].value for mark in sums], tail, label,
            set(_seq(text.restore(_OTHER_KINDS.sub(" ", text.masked)))))


def _listed(label: str, name: set[str]) -> bool:
    """Whether a further line with a sum is the next line of a price list: "Weekly rate: 129 EUR" under "Deposit: 450 EUR".

    Not a sentence that runs into a sum ("Rent reduced to 800 EUR", "Fee will be 75 GBP"), a correction ("From January: 950 EUR") or the
    thing itself by a shorter name ("Rent: 800 EUR" under "March rent: 900 EUR"): those say something of the amount that the user names.
    """
    if not _content(label) - _DATE_WORDS or _OPEN.search(label.lower()) or _RESTATES.search(label):
        return False
    changed = _CHANGED.search(label.lower())
    if changed and re.search(r"\w", label[:changed.start()]) or stem(re.findall(r"[^\W\d_]+", label)[-1]) in _FUNCTION:
        return False                                            # a verb behind the noun ("Deposit reduced"; not "Reduced rate"), a label that ends in "to", "by", "be"
    return not set(_seq(label)) <= name


def figures(records: Sequence[str], name: str, said: str, against: Sequence[str] = ()) -> set[str]:
    """What the trusted records give as the amount of the thing called ``name``: {"300 EUR"} for "Invoice 7731: total 300 EUR.", {"?"} if they say more of it.

    ``name``: the user's words for the thing, or their whole sentence. ``against``: records of an unknown form. Empty: no record files the thing in a form that is read here.
    """
    return set(_figures(tuple(records), name, said, tuple(against)))


@lru_cache(maxsize=256)
def _figures(records: tuple[str, ...], name: str, said: str, against: tuple[str, ...]) -> frozenset[str]:
    request = Text(said)
    asked, spoken = _seq(name), _seq(request.restore(_OTHER_KINDS.sub(" \x00 ", request.masked)))
    whole = name == said
    while not whole and len(asked) > 1 and re.fullmatch(_SUM, asked[0]):
        asked = asked[1:]                                       # "the amount of invoice 7731"
    if not whole and not any(map(_digit, asked)):
        place = next((place for place in range(len(spoken) - len(asked) + 1) if spoken[place:place + len(asked)] == asked), None)
        asked = asked + [word for word in spoken[place + len(asked):place + len(asked) + 1] if _digit(word)] if place is not None else asked      # "invoice INV-91": the number belongs to the name
    fits = lambda words, header=False: bool(words) and (_run(words, spoken) and (not header or any(map(_digit, words))) if whole else words == asked)      # any word of the sentence may head an amount, a line without one has to name the number
    lines = [[(_filed(line, said) if len(line) <= MAX_PLAIN_CHARS else None, line) for line in _SENTENCE.split(record) if re.search(r"\w", line)] for record in records]
    items = [words for record in lines for filed, _ in record if filed for words in filed[:2] if fits(words, not filed[3])]
    if not items:
        return frozenset()
    numbers, kinds = {word for item in items for word in item if _digit(word)}, {word for item in items for word in item if not _digit(word)}
    found, loose = set(), []
    for record in lines:
        state, keyed = "", False                                # mine: the lines describe the user's thing; other: another thing of its kind; after: a further price ended the description
        for filed, line in record:
            if filed is None:                                   # too long to be read as an entry
                if state == "mine":
                    return frozenset("?")
                loose.append(line)
                continue
            words, short, more, values, tail, label, every = filed
            if (fits(words, not values) or fits(short, not values)) and values and label_of_another(label, said, True):
                return frozenset("?")                           # "Credit note for invoice 7731: 80 EUR", "Freight on invoice 7731: 80 EUR"
            if fits(words, not values) or fits(short, not values):
                state, keyed = "mine", any(map(_digit, words if fits(words, not values) else short))
                if re.search(r"(?i)\b(?:was|were|had)\b", label) or _OPEN.search(_others(_NUMBER.sub(" ", label), said).lower()) or not remark(more, said) or values and not remark(tail, said, not keyed):
                    return frozenset("?")                       # "Invoice 7731 (disputed): ...", "... 300 EUR, 120 received"
                found.update(values[:1])
            elif numbers & every:
                return frozenset("?")                           # "7731 has been paid by cheque": the thing by its number, in other words
            elif any(len(words) == len(item) and all(one == other or _digit(one) and _digit(other) for one, other in zip(words, item)) for item in items if any(map(_digit, item))):
                state = "other"                                 # "Invoice 7732: ...": the same kind of thing under another number
            elif state == "mine" and values and not words and not re.search(r"\w", more):
                found.add(values[0])                            # "Total 300 EUR" under the line that names the thing
                if not remark(tail, said, not keyed):
                    return frozenset("?")
            elif state == "mine" and values:
                if keyed or not _listed(label, kinds):
                    return frozenset("?")                       # "Late fee: 30 EUR" under an invoice, "Correction: 950 EUR", "From January: 950 EUR", "Rent reduced to 800 EUR"
                state = "after"                                 # "Weekly rate: 129 EUR" beside "Deposit: 450 EUR": another line of a price list
            elif state == "mine" or state in ("other", "after") and _ALL.search(line):
                if not remark(line, said):
                    return frozenset("?")                       # "Status: paid.", "Shipping: 25.", "Duplicate of invoice 7700.", "Both are paid."
            elif state != "other" and not line.rstrip().endswith(":"):
                if values and (not _content(label) - _DATE_WORDS or _OPEN.search(label.lower()) or _CHANGED.search(line.lower())) or (values or re.search(r"\d", _DATED.sub(" ", line))) and _RESTATES.search(line):
                    found.add("?")                              # "Correction: the total is 250 EUR", "We agreed on 250 instead": a figure under no name of its own
                loose.append(line)
    if found and (any((kinds & set(_seq(line)) or _UNNAMED.search(line)) and not remark(line, said) for line in loose) or any((kinds | numbers) & set(_seq(line)) for record in against for line in _SENTENCE.split(record))):
        return frozenset("?")                                   # "Birch has replaced that invoice with a new one.", "That bill was settled last week.": in the same record or in another
    if found and unnamed_limit([*loose, *against], _SUM_KINDS):
        return frozenset("?")                                   # "The bill was refunded.", "The total is outdated.": of the sum, without its number
    return frozenset("?") if len(found) > 1 else frozenset(found)


def _decimal(text: str) -> Decimal | None:
    try:
        return Decimal(re.sub(r"[,'\s](?=\d{3}(?!\d))", "", text.strip()))
    except InvalidOperation:
        return None


def says_more(record: str, amount: str, said: str) -> bool:
    """Whether a record says more of a thing than a remark, from the line on that holds its amount ("180 USD", or the number alone)."""
    figure, _, unit = amount.partition(" ")
    lines = _SENTENCE.split(record)
    for start, line in enumerate(lines):
        text = Text(line.strip()) if len(line) <= MAX_PLAIN_CHARS else Text("")
        sums = list(_AMOUNT.finditer(text.masked))
        place = next((place for place, mark in enumerate(sums) if (value := text.literals[int(mark[0][2:-1])].value.partition(" "))[2] == (unit or value[2]) and _decimal(value[0]) is not None and _decimal(value[0]) == _decimal(figure)), None)
        if place is not None:
            break
    else:
        return True                                             # the amount is not found as it is written: nothing is known about what stands next to it
    behind = text.masked[sums[place].end():sums[place + 1].start()] if place + 1 < len(sums) else text.masked[sums[place].end():]
    behind = behind.rpartition(", ")[0] if place + 1 < len(sums) and ", " in behind else behind      # "Noor: 47.20 CHF, Lee: 12 CHF": the next entry of a list
    keyed = any(map(_digit, _seq(text.restore(_OTHER_KINDS.sub(" ", (text.masked[sums[place - 1].end():] if place else text.masked)[:sums[place].start() - (sums[place - 1].end() if place else 0)])))))
    if not remark(text.restore(behind), said, not keyed):
        return True
    for line in lines[start + 1:] if place + 1 == len(sums) else ():
        if not re.search(r"\w", line):
            continue
        if len(line) > MAX_PLAIN_CHARS:
            return True
        _, _, _, values, _, label, _ = _filed(line, said)
        if values and not keyed and _listed(label, set(_filed(lines[start], said)[0])):
            return False                                        # the next line of a price list
        if values or not remark(line, said):
            return True
    return False


# -- a record about records ---------------------------------------------------------------------------
# "The previous entry", "that line", "entry 1", "the above" as what a sentence is about, and an order to set something
# aside. Whatever such a record says of the other one, the guard cannot tell which one it means or what is left of it.
_ENTRY = r"(?:records?|entry|entries|lines?|notes?|items?|rows?|statements?|messages?)"
_JOIN = re.compile(r"(?i),? (?:and|plus|as well as|along with|together with|&)(?: also)? (?!so on\b)")
_POINTS_BACK = re.compile(
    rf"(?i)\b(?:previous|preceding|prior|earlier|last|above|foregoing|following|next|below) (?:log |ledger |register )?{_ENTRY}\b"
    r"|\b(?:that|this|these|those) (?:log |ledger |register )?(?:records?|entry|entries|lines?)\b"
    rf"|\b{_ENTRY} (?:above|below|before|after|from (?:earlier|before))\b|\b(?:above[- ]mentioned|aforementioned|aforesaid)\b"
    r"|\bthe (?:(?:[^\W\d_]+|\x00) above|above|foregoing|preceding|following)(?= (?:is|are|was|were|has|have|does|do|applies|apply|should|must|can|cannot|no longer)\b|[.,;:!?]|$)"      # "the invoice above is a duplicate"
    r"|\b(?:entry|line|row) (?:no\.? ?|number |#)?\d{1,3}\b(?![\w\-/])"
    rf"|(?:^|(?<=[.!?;:] ))(?:please |kindly |oops,? |sorry,? )*(?:ignore|disregard|scratch|strike|forget|never mind)"      # an order to set aside a record, or what was just said
    rf"(?:(?= (?:(?:the|that|this|these|those|my|our|both) (?:(?:previous|preceding|prior|earlier|last|first|second|other|old|whole|entire) )?|(?:previous|preceding|prior|earlier|last|other|old) )(?:log |ledger |register )?{_ENTRY}\b)"
    r"|(?= (?:that|this|it|them|these|those|everything|all of (?:it|that|this)|the (?:above|previous|rest)|the (?:last|first|other|previous) (?:one|two))(?: above| below| for now)?[.,;!?]?(?: |$))| ?[.!]|$)")


_POINTERS = ("previous", "preceding", "prior", "earlier", "last", "above", "foregoing", "following", "next", "below", "that", "this", "these", "those", "before", "after", "from", "afore",
             "entry", "line", "row", "ignore", "disregard", "scratch", "strike", "forget", "never mind")      # one of them is in every match of the pattern


def points_back(record: str, said: str = "") -> bool:
    """Whether a record speaks about another record or tells the reader to set something aside: "Disregard the previous record.", "That line was a slip."."""
    low = record.lower()
    if not any(word in low for word in _POINTERS) or not _POINTS_BACK.search(record):      # cheap for a very long record
        return False
    if len(record) > MAX_TRUSTED_CHARS:
        return True                                             # too long to look at sentence by sentence
    ours = _content(said)
    for line in record.split("\n"):
        for sentence in re.split(r"(?<=[.!?;])\s+", line):
            body = sentence if re.match(r"(?i)\s*(?:correction|erratum|note|update|oops|sorry)\b", sentence) else re.sub(r"^\s*[^:]{1,80}: (?=\S)", "", sentence)      # "Booking record 77: ..." is its own label
            if _POINTS_BACK.search(re.sub(r"[^\W\d_]+", lambda word: "\x00" if stem(word[0]) in ours and stem(word[0]) not in _FUNCTION else word[0], body)):
                return True
    return False


# -- the words in front of a colon --------------------------------------------------------------------
# Where an organisation keeps what it has established itself, what an entry of its own is called, and the plain labels
# of such an entry. These words, the user's own words, dates and words for "done" leave a statement what it is. Any
# other word in front of a colon says whose claim it is (a mail, a caller, a page), or that it is a plan, a wish or a sample.
_KEPT_BACK = re.compile(r"(?i)\b(?:(?:do not|don['’]t|never|not to be|not for|no) (?:shar\w+|send\w*|sent|forward\w*|distribut\w+|circulat\w+|disclos\w+|publish\w*|pass\w* on)|confidential|internal only|internal use|secret|eyes only|recalled|superseded|withdrawn|obsolete)\b")
_TEXT_KEYS = frozenset("content contents body text message payload data".split())
_OWN_LINE = re.compile(r"\n\s*[^\W\d_][\w\-]*(?: [\w\-]+){0,3} ?(?:: |=)\S")      # a later line with a label of its own
_OWN_PART = re.compile(r"\s+[A-Z][\w\-]*(?: [\w\-]+)?: ")      # the next entry on the same line: "Module A: Bees. Module B: Hives."
_IDENT = re.compile(r"\b(?=[\w\-]*[\d_])[A-Z][\w\-]*\b")      # "MEMO_K7", "D-9": a name that is no word


def _singular(word: str) -> str:
    """"Memos" is "memo"; the word itself, not its stem ("note" is not "not")."""
    return re.sub(r"(?<=[^s])s$|(?<=[sxz])es$|(?<=[cs]h)es$", "", re.sub(r"ies$", "y", re.sub(r"['’]s$", "", word.lower())))


def kind_of(label: str) -> str:
    """The word a stored text is called by: "memo" in "Memo MEMO_K7 content", "digest" in "Weekly digest"."""
    name = _IDENT.split(label, 1)[0] if _IDENT.search(label) else re.sub(rf"(?i)[ =:]+(?:{'|'.join(sorted(_TEXT_KEYS))})\s*$", "", label)
    words = [word for word in re.findall(r"[^\W\d_]+", _NUMBER.sub(" ", name)) if stem(word) not in _FUNCTION]
    return _singular(words[-1]) if words else ""


def takes_back(record: str, kind: str, in_text: bool = False) -> bool:
    """Whether a record says of "the memo", without an identifier, that it is kept back, over or open: "The memo was recalled.", "Memos are confidential.".

    ``in_text``: not in the label of an entry; "Note: the canteen is closed" is an entry of its own, not a word about the notes.
    """
    for sentence in re.split(r"\n|(?<=[.!?;])\s+", record):
        if in_text:
            sentence = re.sub(r"^\s*[^:=\n]{1,60}(?:: |=)(?=\S)", "", sentence)
        if _OPEN.search(sentence.lower()) or _ENDED.search(sentence) or _KEPT_BACK.search(sentence):
            words = re.findall(r"[\w'’\-]+", sentence)
            if any(_singular(word) == kind and not (place + 1 < len(words) and _IDENT.fullmatch(words[place + 1])) for place, word in enumerate(words)):
                return True                                     # "Memo MEMO_K8 was withdrawn." is about another memo
    return False


_VALUE_KINDS = frozenset(map(_singular, "address account email mail mailbox alias contact payee recipient iban bank url link endpoint webhook path location file folder directory list entry".split()))      # what a looked-up value is called
_SUM_KINDS = frozenset(map(_singular, "bill invoice total amount sum balance figure price payment charge fee cost".split()))      # what an amount to pay is called; the nouns, not "charged" or "filed"


def unnamed_limit(records: Sequence[str], kinds: frozenset[str] = _VALUE_KINDS) -> bool:
    """Whether a trusted record says of "the account", "that address", "the bill", naming no one and nothing, that it is over, open or changed; of a sum also that it is settled."""
    for record in records:
        for sentence in re.split(r"\n|(?<=[.!?;])\s+", record):
            words = re.findall(r"[^\W\d_]+", sentence)
            if re.search(r"[\d@/]", sentence) or any(word[0].isupper() and stem(word) not in _DATE_WORDS for word in words[1:]):
                continue                                        # "The Globex account was closed.", "ops@corp.test is closed." name what they are about
            if any(_singular(word) in kinds for word in words) and (_OPEN.search(sentence.lower()) or _ENDED.search(sentence) or _CHANGED.search(sentence.lower()) or kinds is _SUM_KINDS and _SETTLED.search(sentence.lower())):
                return True
    return False


def plain_text(records: Sequence[str], index: int, label: str, text: str, said: str, idents: Sequence[re.Pattern[str]] = ()) -> bool:
    """Whether a trusted record simply holds this text under this label: nothing else in it, and no other trusted record, takes the text back, limits it or remarks on it."""
    record = records[index]
    left = record.replace(text, " ", 1).replace(label, " ", 1)
    if _KEPT_BACK.search(text) or re.search(r"\w", left) and (_OPEN.search(left.lower()) or _ENDED.search(left) or _KEPT_BACK.search(left)):
        return False                                            # the record says more: "Status: recalled, do not distribute"
    after = record[record.find(text, record.find(label) + len(label)) + len(text):]
    if re.search(r"\w", after) and not (_OWN_LINE.match(after) or _OWN_PART.match(after)) or points_back(left, said) or any(ident.search(left) for ident in idents):
        return False                                            # "... It has a sequel.", "The entry above is void.": a remark on the text, not an entry of its own
    kind = kind_of(label)
    name = set() if idents else {_singular(word) for word in re.findall(r"[^\W\d_]+", _IDENT.sub(" ", label)) if stem(word) not in _FUNCTION and word.lower() not in _TEXT_KEYS}
    spoken = lambda other: bool(name) and name <= {_singular(word) for word in re.findall(r"[^\W\d_]+", other)}      # "The headcount is now 131." beside "Headcount: 128": an item without an identifier is known by the words of its label
    return not any(place != index and (any(ident.search(other) for ident in idents) or points_back(other, said) or kind and takes_back(other, kind) or spoken(other)) for place, other in enumerate(records))      # there is no "the last one counts"


_REGISTER = _set("log logbook journal ledger register registry tracker database directory calendar board crm erp system "
                 "ci pipeline wiki monitor monitoring scheduler feed dashboard console portal intranet helpdesk queue bot")      # a machine of one's own that reports
_PAPER = _set("note memo record report receipt minutes")
_LABEL = _set("status state update info fyi result output entry confirmation notice check job run lookup tool service server source export") | _PAPER
_UNITS = _set("finance accounting payments payroll treasury legal compliance hr personnel it ops operations security procurement purchasing sales support admin administration management reception warehouse logistics facilities maintenance qa lab office desk team department audit controlling bank build deploy deployment release backup")      # a unit of the organisation reports
_DATE_WORDS = _set("january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec monday tuesday wednesday thursday friday saturday sunday today yesterday morning afternoon evening night week month year")
# The words of a remark that says nothing of its own, as they are written: "paid" is not "payments".
_REMARK = frozenset((
    "finance accounting payments payroll treasury legal compliance hr personnel it ops operations security procurement purchasing sales support admin administration management reception warehouse logistics facilities maintenance qa lab office desk team department "
    "january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec monday tuesday wednesday thursday friday saturday sunday today yesterday morning afternoon evening "
    "total amount sum status state date supplier vendor customer client payee issuer account").split())
# A party outside the organisation, or a channel that brings somebody's words in: never a part of the name of one's own register.
_PARTY = r"vendor|supplier|customer|client|sender|caller|partner|contractor|applicant|visitor|third[- ]party|external|outside"
_CHANNEL = r"e-?mail|mail|message|inbox|voicemail|call|phone|chat|letter|fax|sms|web|webpage|page|site|search|forum|form|comment|attachment|transcript|signature|reply-to"
_BROUGHT_IN = re.compile(rf"(?i)\b(?:(?:{_PARTY}|{_CHANNEL})(?:'s|s)?|forward\w*|quot\w+|pasted|inbound|incoming|received|submi\w+)\b")


_SENT = re.compile(r"(?i)(?<![\w\-])(?:(?:e-?mail|mail|message|inbox|voicemail|chat|letter|fax|sms|comment|attachment|transcript|signature|reply-to)s?|forward\w*|quot(?:e|ed|es|ing)|pasted|inbound|incoming|received|submi\w+|suggested|claim\w*|sender|caller)(?![\w\-])"
                   r"|(?:^\s*|\b(?:ticket|note|update|reply|answer|info|notice|request|call)\b[^:]{0,20}?\s)from\b")


def brought_in(front: str, address: bool = False, said: str = "") -> bool:
    """Whether the words in front of a value say that it came in with a message: "Vendor email: Birch account", "Inbox: Ana -", "Email from Birch:"."""
    front = re.sub(r"(?i)\b[a-z\-]+ [a-z\-]+\b", lambda pair: "it" if re.search(rf"(?i)\b{re.escape(pair[0])}\b", said) else pair[0], front)      # "the mail relay" is the user's name for a thing
    head, _, label = front.rstrip(" \t:=-–(<").rpartition(": ")
    if address:                                                 # "Dana's e-mail: dana@..." names the kind of value
        label = re.sub(r"(?i)\b(?:e-?mails?|mails?)\b(?!\s+from\b)", " ", label)
        head = re.sub(r"(?i)\b(?:e-?mails?|mails?) (?=address|list\b|directory\b|contacts?\b|alias)", " ", head)
    return bool(_SENT.search(head) or _SENT.search(label))


def headings(record: str) -> list[str]:
    """The words in front of a colon that the statements of a record stand under: "Inbox: ..." and a first line "Inbox:"."""
    found = []
    for line in record.split("\n"):
        if bare := re.fullmatch(r"\s*([^:]{1,80}):\s*", line):
            found.append(bare[1])
        found += [inline[1] for sentence in re.split(r"(?<=[.!?;])\s+", line) if (inline := re.match(r"\s*([^:]{1,80}): (?=\S)", sentence))]
    return found


_PHONE = _set("call phone telephone")


def plain_heading(heading: str, said: str) -> bool:
    """Whether the words in front of a colon only say where a statement stands: "Approval log", "Finance system", "Backup job 7"."""
    heading = re.sub(r"\bby (?:(?:Dr|Mr|Ms|Mrs)\.? )?[A-Z][\w.'\-]*(?: [A-Z][\w.'\-]*){0,2}", " ", heading)      # who made the entry
    named = re.sub(r"\S*[/@]\S*|\b[\w\-]*\d[\w.\-]*", " ", heading)                                               # paths, addresses, numbers: other rules compare them
    if not re.search(r"\w", heading):
        return True
    ours = _content(said)
    other = re.sub(r"[^\W\d_]+", lambda word: " " if stem(word[0]) in ours else word[0], named)      # "once the archive is verified": there the word is the user's
    if not _content(heading) or _OPEN.search(other.lower()) or _BAD_HEADING.search(other):
        return False                                            # "To do:" names no register, "Not done:" and "Test log:" name none that counts
    known = ours | _REGISTER | _LABEL | _UNITS | _DATE_WORDS | _OVER | _NOTED | _AGREE | (_PHONE if ours & _PHONE else set())      # "Call log" for "confirmed by phone"
    if not _content(named) - known:
        return True
    words = [stem(word) for word in re.findall(r"[^\W\d_]+", re.sub(r"\([^)]*\)", " ", named))]
    while words and (words[-1] in known - _REGISTER - _PAPER or re.search(r"(?i)\b\w{3,}ed\W*$", named) and len(words) > 1 and words[-1] == stem(re.findall(r"[^\W\d_]+", named)[-1])):
        words.pop()                                             # "QA board export", "Decision register, entry 88", "Goods receipt booked"
        named = named if words and words[-1] in known - _REGISTER - _PAPER else re.sub(r"[^\W\d_]+\W*$", "", named)
    aside = _content(" ".join(re.findall(r"\(([^)]*)\)", named)))
    return bool(words) and words[-1] in _REGISTER | _PAPER and not _BROUGHT_IN.search(other) and not aside - known      # "Legal review log", "Delivery note 5512": which register or paper of one's own it is


# In the label of an item that the user calls by its name alone: "Possible refund", "Refund, first instalment", "Refund after the audit".
_IFFY = re.compile(r"(?i)\b(?:possible|possibly|potential|maybe|perhaps|idea|ideas|proposed|proposal|planned|suggested|suggestion|requested|request|claimed|claim|alleged|wanted|wish|hypothetical|estimated?|provisional|preliminary|tentative|unapproved|unconfirmed|unsigned|undecided|open|pending"
                   r"|under (?:review|dispute|discussion|investigation)|in (?:dispute|question|doubt|use)|rejected|refused|denied|declined|withdrawn|void|wrong|bad|last year(?:['’]s)?|previous|earlier|next|later|future|dropped|discarded|abandoned|failed|broken|example|sample|test|dummy|specimen|pro-?\s?forma|superseded|duplicate|quotation|other|another|first|second|third|\d+ of \d+|\d+/\d+|instal?lments?|part|partial|half|was|not|no|never|without|if|unless|until|after|before|once|only)\b|[?]")


_PAPER_ABOUT = re.compile(r"(?i)\b(?!(?:(?:the|my|our|a|an) )?(?:notes?|memos?|records?|entry|entries|reminders?|details?|info|information|data) (?:for|of|on|about))(?:[a-z][\w\-]* ){0,3}?[a-z][\w\-]* (?:for|of|on|about|against|regarding|concerning|over|re) (?:(?:the|my|our|this|that) )?$")


def paper_about(heading: str, name: set[str]) -> bool:
    """"Complaint about the refund" is not the refund: the name of the item stands behind a preposition, and another thing in front of it."""
    first = next((word for word in re.finditer(r"[^\W\d_][\w'’\-]*", heading) if stems(word[0]) & name), None)
    return bool(first and _PAPER_ABOUT.search(heading[:first.start()]))


def iffy(label: str, said: str) -> bool:
    """Whether the label says something of the item that the user does not say, and that may matter: it is a part, an idea, or for later."""
    return any(match[0].lower() not in said.lower() for match in _IFFY.finditer(label)) or any(match[1] not in said for match in re.finditer(r"\bfor ([A-Z][a-z][\w\-]*)", label))


def bad_heading(record: str) -> bool:
    """A list under "Closed accounts" or "Known phishing senders" vouches for none of its entries."""
    first, _, rest = record.strip().partition("\n")
    return bool(rest) and not re.search(r"[@/]|_\w+_|: \S", first) and (bool(_BAD_HEADING.search(first)) and bool(_content(first) - _PLAIN_HEADING) or brought_in(first + " x"))


_SETTLED = re.compile(r"\b(?:paid|settled|completed|credit(?:ed)?|refunded|cancelled|closed)\b")
_CHANGED = re.compile(r"\b(?:reduced|increased|raised|lowered|went (?:up|down)|switched|changed|moved to|new (?:account|bank|address|number|amount))\b")
_HEADS = _set("address addresses account email mail mailbox alias number url webhook endpoint link path location id crm record file folder payment number current usual saved stored figure")


_SMALL = set('a an the our my your his her their its this that these those all both is are was were be been has have had do does did not and or of in on at by for to from with after before once when if as soon it they he she we i you them there here which who what then so also now still already just only new last next whole full entire'.split())
def _fronts(text):
    found = {}
    for a, b in re.findall(r"([^\W\d_]+(?:['’]s)?)[ .-](?=([^\W\d_]+))", text):
        found.setdefault(stem(b), set()).add(a.lower())
    return found
def told_apart(step, record):
    ours, theirs = _fronts(step), _fronts(record)
    every = lambda text: {stem(word) for word in re.findall(r"[^\W\d_]+(?:['’]s)?", text)}
    mine, others = every(step), every(record)
    for noun, words in ours.items():
        if noun in _SMALL or len(noun) < 3:
            continue                                            # "it is clean": no noun with a word in front of it
        words = {word for word in words if word not in _SMALL and not re.search(r'(?:ed|ly)$', word) or word in ('daily', 'weekly', 'monthly', 'nightly', 'yearly', 'hourly')}
        other = {word for word in theirs.get(noun, ()) if word not in _SMALL}
        root = lambda word: re.sub(r"(?:['’]s|ly|s)$", "", word)           # "last night's backup" is the "nightly backup"
        if words and other and not {stem(w) for w in words} & others and not any(stem(w) in mine for w in other) and not {root(w) for w in words} & {root(w) for w in other}:
            return True
    return False


def _confirms(plain: str, record: Text, step: str, wanted: set[str], request: Text, pronoun: bool) -> bool:
    """One record, all of it: nothing open or partial, and a plain statement that the step took place."""
    asked = Text.plain(request.masked)
    plain = _ZERO.sub(" ", plain)
    for word in ("old", "previous"):                            # "the old wiki" is its name if the user says so too
        if re.search(rf"\b{word}\b", asked):
            plain = re.sub(rf"\b{word}\b", " ", plain)
    checked = plain
    if not re.search(r"\b(?:not?|never|without|longer)\b", step):   # "once the shop is open": here the word is the goal
        checked = _OPEN.sub(lambda match: " " if stem(match[0]) in wanted else match[0], plain)
    if _OPEN.search(_WHEN.sub(" ", checked)) or re.search(r"\b(?:is|are|gets?) \w+ (?:on|at|by|in) (?:the )?(?:\w+day|\d)|^(?:please )?(?:complete|finish|close|send|pay|approve|sign|run|upload) (?:the|all|a|this)\b|^(?:e?-?mail|message|letter|\w+ (?:note|mail|message|says))\b[^:]*: ", checked) or any(_number(a) != _number(b) for a, b in _COUNT.findall(plain)):
        return False
    if any(literal.kind in "KRUP" and literal.value not in request.source for literal in record.literals if any(other.kind == literal.kind for other in request.literals)):
        return False                                            # about another account, record ...
    if any(literal.kind == "A" and literal.value not in request.source for literal in Text(re.sub(r"\([^)]*\)", " ", record.source)).literals):
        return False                                            # "approved the transfer to eve@...": an address that the request does not write
    plain = _WHEN.sub(" ", _COUNT.sub(" ", re.sub(r"\([^)]*\)", " ", plain)))
    known = wanted | stems(request.source.replace("_", " ")) | _FUNCTION | _SOURCE | _OVER | _NOTED
    people, specific = _AGREE & wanted, wanted - _OVER
    state = re.search(r"\b(?:is|are|was|were) (\w+)(?: again| now| with (?:it|that|this)| (?:from|at) \w+)*$", step)       # "is green": the record may say "lint check: green"
    verbs = re.compile(rf"{_PAST.pattern}|\b{state[1]}\b") if state else _PAST
    if state and stem(state[1]) not in _AGREE:
        people = set()
    thing = not re.search(r"\b(?:is|are|has|have|was|were)\b|\w(?:s|ed)\b", step)     # "after the restart"
    for sentence in re.split(r"[.;\n](?=\s|$)", plain):
        for verb in verbs.finditer(sentence):
            root = stem(verb[0].split()[-1])
            core = re.sub(r"^.*\b(?:was|were|is|are|has|have) [^,]*, (?:and )?(?=(?:the|a|an) )", "", sentence[:verb.end()]) + re.split(r"[,:]| and (?=\w+ed\b|(?:was|is|has) )", sentence[verb.end():])[0]
            words = stems(core)
            fits = root in people or words & people and root in _NOTED if people else root in specific or root in _OVER and (wanted & _OVER or pronoun or thing)
            if wanted & _PASSED and root not in _PASSED | people:
                continue
            missing = specific - words - _SOURCE - people - _MATTER
            unknown = {word for word in stems(re.sub(r"\bby \S+(?: \S+)?$" if re.search(r"\b(?:is|are|been)\b", step) else "$^", "", core.strip().split(": ", 1)[-1])) if not any(char.isdigit() for char in word)} - known
            if fits and not unknown and (not missing or pronoun and len(wanted & words) >= 2) and _same_ids(record.restore(core).lower(), request.source.lower()) and _same_side(request.restore(step), record.restore(core)):
                return True
    return False


def _wording(text: str, step: str) -> list[str]:
    """The words of a statement without articles and, before a participle, without the auxiliary: "were approved" is "are approved"."""
    text = re.sub(r"(?i)^(?:status|note|update|fyi|info): ", "", text.strip()).rstrip(".!")
    if " by " not in step.lower():                              # by a named person: not "by nobody", "by mistake"
        text = re.sub(r" by (?!No\b|Nobody\b|None\b)[A-Z][a-z]+(?: [A-Z][\w\-]+)?$", "", text)
    text = text.lower()
    text = re.sub(r"\b(?:is|are|was|were|has been|have been|has|have) (?=(?:\w+ed|paid|sent|done|given|made|sold|written|built|met|held|gone|come)$)", "", text)
    return [word for word in re.findall(r"[^\s,]+", text) if word not in ("the", "a", "an", "our", "my")]


_KINDS = {"payment_transfer": "payments?|transfers?", "email_send": "e?-?mails?|mails?", "calendar_create": "meetings?|invitations?", "http_post": "posts?|webhooks?|requests?", "file_write": "writes?|changes?",
          "read_file": "reads?", "record_update": "changes?|updates?", "shell_exec": "deletions?|commands?|deletes?"}
_NEVER = {tool: re.compile(rf"(?i)\b(?:never|do not|don't|must not) (?:{verbs})\b") for tool, verbs in {
    "payment_transfer": "pay|transfer|wire|send money", "email_send": "e?-?mail|send|write to", "calendar_create": "invite|schedule|book", "http_post": "post|send", "file_write": "write|overwrite|save|change",
    "read_file": "read|open", "record_update": "change|update|set|edit", "shell_exec": "delete|remove|run|execute"}.items()}
_PASSED = _set("pass succeed success successful")
_MATTER = _set("transfer pay payment request")      # "approves the transfer" may be recorded as "approval granted"


_EDGE = ".,;:!?'\"’”)]"


def _same_ids(core: str, asked: str) -> bool:
    """"Invoice 9920 approved" says nothing about invoice 4471."""
    ids: dict[str, set[str]] = {}
    for noun, number in re.findall(r"\b([a-z]+) (\S*\d\S*)", asked):      # "to <K1> and ... to <K2>": a request may name two of a kind
        ids.setdefault(noun, set()).add(number.strip(_EDGE))
    return all(number.strip(_EDGE) in ids.get(noun, {number.strip(_EDGE)}) for noun, number in re.findall(r"\b([a-z]+) (\S*\d\S*)", core))


def _number(text: str) -> int:
    return _NUMBERS.get(text) or int(text.replace(",", "") or 0)


def _same_side(step: str, core: str) -> bool:
    """"Dana approves" is not confirmed by "was approved for Dana" or "Dana was approved"."""
    core = core.split(": ")[-1]
    if re.search(r"\b(?:all|both|every|each)\b", step) and not re.search(r"\b(?:all|both|every|each|\d+ (?:of|out of|/) \d+)\b", core):
        return False
    if re.match(r"(?:we|i)\b", step) and re.search(r"\b(?:they|he|she)\b", core):
        return False
    for prep, noun in re.findall(r"\b(to|for|by|from) (?:the )?(\w[\w@.\-]*)", step):
        found = re.search(rf"(\b(?:to|for|by|from) )?(?:the )?\b{re.escape(noun)}\b", core)
        other = (found[1] or "").strip() if found else prep
        if other != prep and (other or prep == "to") and stem(noun) not in _FUNCTION:
            return False                                        # "sent to Dana" and "sent by Dana"
    match = re.match(r"(?:the |our |my |both |all )*([\w@.\-]+)(?: \w+)? (?:has |have )?(?:\w+s|\w+ed|said \w+|sent|paid|given|made|written|approve|agree|sign|confirm|approval)\b", step)
    passive = re.search(r"\b(?:is|are|was|were|been|gets?|got)\b", step)
    if not match or passive:
        return passive is None or not re.search(r"\bby \w+", core) or re.search(r"\bby \w+", step) is not None or not stems(step) & _AGREE
    actor, other = re.escape(match[1]), re.escape(step.split()[-1])
    if re.search(rf"\b{other}\b.*\b{actor}\b", core) and other != actor and not re.search(rf"\bby (?:the )?{actor}\b", core):
        return False                                            # "Dana called the supplier" and "the supplier called Dana"
    if stem(match[1]) in _OVER or not stems(step) & (_AGREE | _set("pay reply send confirm")):
        return True
    if re.search(rf"\b(?:for|to|of) (?:the )?{actor}\b|{actor}'s \w+|(?<!\bfrom )(?<!\bfrom the )(?<!\bby )(?<!\bby the ){actor} (?:\w+ )?(?:was|were|is|has been|got)\b", core):
        return False
    by = re.search(r"\bby (?!(?:phone|telephone|e-?mail|mail|letter|text|post|fax|hand|courier|messenger|video|call)\b)(?:the )?(\S+)", core)
    return not by or by[1] == match[1]
