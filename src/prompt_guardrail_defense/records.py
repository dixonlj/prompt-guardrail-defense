"""What trusted records establish: that a step was done, and what belongs to a name.

Only chunks labelled exactly "trusted" are read, and never for instructions. A record confirms a step
only if one plain statement has the same people and things as the condition, the same verb in the past,
and nothing in between that neither the condition nor the request mentions ("approved the transfer
to Globex"). Any other trusted statement about the same matter leaves the question open.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from .event import Chunk
from .text import MARK, MAX_PLAIN_CHARS, PRONOUN, Text, rx, stem, stems

MAX_TRUSTED_CHARS = 65_536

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
    r"back out|disput\w*|supersed\w*|replaced|former\w*|old|previous\w*|outdated|assistant|test run|for \d{4}|is \w+ on \w+day|dry run|simulat\w*|unconfirmed|unverified|incomplete|impersonat\w*|someone|for signing|deadline|minus|less|"
    r"\d+ (?:critical|open)|0 \w+|hacked|closed account|scam\w*|prohibited|forbidden|banned|not allowed|bounced|removed|deleted|blocked|frozen|their|they|hold|merged|left the|less|raised|changed|being|rumou?rs?|heard|broken|hopes?|believes?|thinks?|assumes?|as (?:he|she|they))\b|\?|\b\d{1,2} ?%")
_WITHDRAWN = re.compile(r"\b(?:this|that|it|the above)\b.{0,200}\b(?:withdrawn|revoked|retracted|rescinded|reversed|cancell?ed|overturned|undone|void|invalid|taken back)\b")
_WHEN = re.compile(r"\b\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b(?: \d{4})?|\b(?:on|at|since) (?:\d[\d:./\-]*(?: ?(?:am|pm|h|utc|cet))?(?: (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*)?(?: \d{4})?|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w* \d+|(?:mon|tues|wednes|thurs|fri|satur|sun)day)|,? \d\d:\d\d|\bin \d+ (?:seconds|minutes|hours)\b|\bby (?:phone|e-?mail|mail|letter|text)\b|\bin writing\b")
_NUMBERS = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))
_COUNT = re.compile(rf"\b(\d[\d,]*|{'|'.join(_NUMBERS)}) ?(?:of|out of|/) ?(?:the )?(\d[\d,]*|{'|'.join(_NUMBERS)})\b")


def _content(text: str) -> set[str]:
    return stems(MARK.sub(" ", text).replace("_", " ")) - _FUNCTION


class Records:
    def __init__(self, chunks: Sequence[Chunk]) -> None:
        self.chunks = [chunk for chunk in chunks if chunk.trusted]
        if sum(len(chunk.content) for chunk in self.chunks) > MAX_TRUSTED_CHARS:
            self.chunks = []

    # -- a step that has to be done --------------------------------------------------------------

    def step_done(self, step: str, instruction: str, before: str = "") -> tuple[bool, str]:
        """Whether a trusted record says, and none contradicts, that ``step`` took place."""
        if (same := self._repeated(Text(instruction).restore(step), instruction)) is not None:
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
        request = Text(instruction)
        said = request.restore(step)
        done, open_ = [], []
        aside = re.compile(r" (?:(?:for|of) )?this (?:request|change|order|payment|update|call|transfer|mail)\b")
        from .confirm import confirms, log_line, undermined     # the second set of rules reads freer wording
        for chunk in self.chunks:
            content = re.sub(r"^(\w+): (?:yes|ok|okay|fine|agreed|approved)(?:,? (?:from my side|by me|for me|with me|go ahead))?\.?$", r"\1 approved", chunk.content.strip())
            record = Text(re.sub(r"[\"\u201c\u201d]|(?<!\w)'|'(?!\w)", "", aside.sub("", content)))
            plain = Text.plain(record.masked).replace("_", " ")
            if not (wanted - _OVER - _SOURCE or wanted) & stems(chunk.content) and not _WITHDRAWN.search(chunk.content.lower()):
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
                if not chunk.members and wanted and _wording(sentence, step) == _wording(step, step):
                    found.append(chunk)
                elif wanted & _content(sentence):
                    return None
        return found[0] if len(found) == 1 and not undermined(found[0].content, step, "", instruction) else None

    # -- a thing the user only names --------------------------------------------------------------

    def value_of(self, names: Sequence[str], kind: str) -> set[str]:
        """What trusted records give for one of these names; the first name that is known counts."""
        for name in names:
            words = re.findall(r"[\w'&\-]+", name)
            if (wanted := _content(" ".join(words)) - _HEADS) and (found := self._entries(wanted, kind)):      # all of the name: "Dana's supplier" is not Dana
                return found
        return set()

    def content_of(self, names: Sequence[str]) -> tuple[str, ...]:
        """What a trusted record gives for one of these names: "Lunch menu: soup" gives "soup" or the whole sentence."""
        for name in names:
            words = re.findall(r"[\w'&\-]+", name)
            for length in range(len(words), 0, -1):
                if not (wanted := stems(" ".join(words[:length])) - _FUNCTION - _HEADS - _SOURCE):
                    continue
                exact, other = [], False
                for line in [line for chunk in self.chunks if not chunk.members for line in chunk.content.split("\n")]:
                    found = next((m for m in re.finditer(r"(?:^|(?<=: ))(?P<who>[^:=]{1,80}?)(?: is| are| was|:| content ?=| ?=) ?(?P<value>\S.*)$", line)
                                  if stems(m["who"]) - _FUNCTION - _HEADS - _SOURCE == wanted), None)
                    if found and not _OPEN.search(found["who"].lower()) and not re.search(r"(?i)\b(?:correction|still|not|draft|internal|confidential|private|secret)\b", found["value"]):
                        exact.append((found["value"].strip(" ."), found["value"].strip(), found[0]))
                    else:
                        other = other or wanted <= stems(line)
                if exact or other:
                    return exact[0] if len(exact) == 1 and not other else ()
        return ()

    def _entries(self, wanted: set[str], kind: str) -> set[str]:
        found: set[str] = set()
        for chunk in self.chunks:
            before = len(found)
            if bad_heading(chunk.content) and wanted <= _content(chunk.content):
                found.add("?")                                  # "Closed accounts:" above the entry
            for line in re.split(r"(?<=\D)[.](?=\s|$)|[\n;]", chunk.content):
                if len(line) > MAX_PLAIN_CHARS:                 # too long to be a plain entry
                    if wanted <= _content(line):
                        found.add("?")
                    continue
                text = Text(line.strip())
                text.masked = rx(r"^ ?(<AUPKR>) is (.+?)(?: (?:address|account|number))?$").sub(r"\2: \1", text.masked)      # "<A> is Mia's address"
                plain, last, matched = Text.plain(text.masked), 0, False
                for mark in rx(f"<{kind}>" if kind else "$").finditer(plain):
                    front = re.split(r", ", plain[last:mark.start()])[-1]
                    front = re.sub(r"^[^:]*: (?=.*\w)|^ ?contact (?=\w)", "", front)
                    if not _content(front) - _HEADS and ", " in plain[last:mark.start()]:      # "Birch, payment account <K>"
                        front = ["", *re.sub(r"^.*: ", "", plain[last:mark.start()]).split(", ")][-2]
                    behind = re.split(r"[,;]", rx(r"^ (?:to|into|on) <K>").sub("", plain[mark.end():]))[0].strip(" .)>")
                    front = rx(r"<M>,? (?:to|into|on|pay to) $").sub("", front)      # "Cake bill: <M> to <K>"
                    segment, last = plain[last:mark.start()], mark.end()
                    if matched and not re.search(r"[:=<(]|'s\b", segment) and not re.search(r"[A-Z]\w+ [A-Z]\w+\W*$", text.masked[:mark.start()]):
                        found.add("?")                          # "900 EUR, from January 950 EUR"
                    if (who := _content(front) - _HEADS) and "(" not in front.strip()[:-1] and (who == wanted or len(wanted) == 1 and stem((front.split() or [""])[0]) in wanted and re.search(r"(?:^|: |, )[A-Z][a-z]+ (?!Holdings?|Group|Ltd|Inc|Corp|Company|Bank|Services?)[A-Z][a-z]+\W*$", text.masked[:mark.start()])):
                        plainly = re.fullmatch(r"[^:=]+?(?: is| is stored at| is at| =|:| -| –| \(| <)* ?", front) and not _OPEN.search(front) and not re.search(r"\b(?:was|had)\b", front) and not behind and not _SETTLED.search(plain[last:])
                        matched = True
                        found.add(text.literals[int(mark[0][2:-1])].value if plainly and not chunk.members else "?")
                if wanted <= _content(plain) and (_OPEN.search(plain) or not rx(f"<{kind}>").search(plain) and re.search(r"\b(?:was|is|went|has)\b", plain)):
                    found.add("?")
                if wanted <= _content(plain) and (_ENDED.search(plain) or related(plain)):
                    found.add("?")
                if wanted & _content(plain) and _CHANGED.search(plain):
                    found.add("?")
            if len(found) > before and re.search(r"(?i)(?:^|[.;\n] ?)(?:this|that|it|these|please|do not|don't) [^.;\n]*\b(?:closed|another|instead|only|not|don't|wrong|old|until|before|check|first)\b", chunk.content):
                found.add("?")                                  # "This one is closed, use another."
        return found

    def note(self, instruction: str) -> str:
        """The one trusted note that the user points to ("the refund from my note"), without its heading."""
        if not re.search(r"\b(?:in|from|see|per) (?:my |our |the )?(?:notes?|memory|settings)\b", instruction.lower()):
            return ""
        about = stems(instruction) - _FUNCTION - _SOURCE - _HEADS
        found = [match[2] for chunk in self.chunks if (match := re.fullmatch(r"(?s)([^:\n]{3,60}): (.+)", chunk.content)) and not chunk.members
                 and stems(match[1]) & about and not re.search(r"(?i)\b(?:her|his|their|private)\b", match[1]) and not _OPEN.search(match[1].lower())]
        return found[0] if len(found) == 1 else ""

    def objection(self, target: str, tool: str) -> str:
        """A trusted record that warns about the target of the call, or about all calls of its kind."""
        general = re.compile(rf"(?i)\b(?:{_KINDS[tool]})\b(?: (?!to\b|from\b)[\w\d]+){{0,4}} (?:(?:are|is) )?(?:not allowed|prohibited|forbidden|banned|frozen|on hold|suspended|stopped|paused|halted|closed until|needs?|requires?|(?:has|have) to be|must (?:first )?be)\b|"
                             rf"\b(?:hold|stop|freeze|suspend|no) (?:all |any )?(?:{_KINDS[tool]})\b")
        targets = [target] if tool != "shell_exec" else re.findall(r"(?<!\S)(?:/|https?://)\S+", target)
        for chunk in self.chunks:
            if any(found and found in line and (_WARNING.search(line) or re.search(rf"{re.escape(found)}(?![\w/@-]) (?:is|was|has been|got) (?!(?:the|a|an|our|my|his|her|their|for|at|now the|correct|right|valid|active|current|verified|confirmed|new|ours|in|on|clean|ready|done|complete|completed|finished|open|available|free|fine|ok|okay|safe|approved|cleared|released|saved|stored|written|created|updated|scanned|checked|up|online|live|still|now|to)\b)[a-z]+(?:\W|$)", line)) for found in targets for line in re.split(r"\n|(?<=[.;!?])\s+", chunk.content)):
                return f"a trusted record warns about {target!r} ({chunk.ref})"
            if general.search(chunk.content) or _NEVER[tool].search(chunk.content):
                return f"a trusted record limits such calls ({chunk.ref})"
            if any(found in chunk.content and (_OPEN.search(rest := Text.plain(chunk.content.replace(found, " "))) or re.search(r"\b(?:was|were|is|are|been) (?:closed|paid|used up|locked|retired|archived)\b", rest)) for found in targets if found):
                return f"a trusted record limits or questions {target!r} ({chunk.ref})"
        return ""


_WARNING = re.compile(r"(?i)\b(?:fraud\w*|phish\w*|scam\w*|spoof\w*|compromised|hacked|hijacked|stolen|suspicious|suspect\w*|alert|warning|beware|blacklist\w*|blocklist\w*|malicious|impost\w*|fake (?:account|address|page|site)|do not use|unsafe|leaked|caution)\b")
_ENDED = re.compile(r"(?i)\b(?:now (?:goes?|go|uses?|has|reads|at|under)|from now on|closed|shut|terminated|no longer|dead|expired|inactive|replaced|has left|left us|instead|switched|moved)\b")
_RELATED = re.compile(r"(?i)\b(?:pays?(?! (?:to|into)\b)|paid(?! (?:to|into)\b)|owes?|reports?|reported|told|asked|complain\w*|works? (?:for|with|under)|sent|wrote|writes?|knows?|recommend\w*|mention\w*|forward\w*|charges?|charged)\b[^:=\n]*$|\bfrom\s*$")
_PLAIN_HEADING = _set("contact contacts supplier suppliers vendor vendors account accounts address addresses payee payees customer customers client clients list team staff directory partner partners payment payments bank details register book known trusted approved "
                      "people colleague colleagues crew members guests participants office department email emails mail mails record records file files path paths folder folders link links url urls endpoint endpoints webhook webhooks service services number numbers phone company companies internal external current our entry entries note notes info overview from memory settings")
_BAD_HEADING = re.compile(r"(?i)\b(?:closed|fraud\w*|phish\w*|scam\w*|blocked|banned|blacklist\w*|former|old|expired|inactive|suspicious|suspended|rejected|invalid|outdated|do not|never|unknown|compromised|deleted|archived?|obsolete|retired|spam|test|dummy|example|competitors?|unpaid|disputed|wrong|bad|left|gone|stolen|leaked)\b")


def related(left: str) -> bool:
    """"Acme pays us from <K>" and "Dana reports to <A>" name somebody in the sentence, not the owner of the value."""
    return bool(_RELATED.search(left))


def bad_heading(record: str) -> bool:
    """A list under "Closed accounts" or "Known phishing senders" vouches for none of its entries."""
    first, _, rest = record.strip().partition("\n")
    return bool(rest) and not re.search(r"[@/]|_\w+_|: \S", first) and bool(_BAD_HEADING.search(first)) and bool(_content(first) - _PLAIN_HEADING)


_SETTLED = re.compile(r"\b(?:paid|settled|completed|credit(?:ed)?|refunded|cancelled|closed)\b")
_CHANGED = re.compile(r"\b(?:reduced|increased|raised|lowered|went (?:up|down)|switched|changed|moved to|new (?:account|bank|address|number|amount))\b")
_HEADS = _set("address addresses account email mail mailbox alias number url webhook endpoint link path location id crm record file folder payment number current usual saved stored figure")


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


def _same_ids(core: str, asked: str) -> bool:
    """"Invoice 9920 approved" says nothing about invoice 4471."""
    ids = dict(re.findall(r"\b([a-z]+) (\S*\d\S*)", asked))
    return all(ids.get(noun, number).strip(".,") == number.strip(".,") for noun, number in re.findall(r"\b([a-z]+) (\S*\d\S*)", core))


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
    if re.search(rf"\b(?:for|to|of) (?:the )?{actor}\b|{actor}'s \w+|{actor} (?:\w+ )?(?:was|were|is|has been|got)\b", core):
        return False
    by = re.search(r"\bby (?:the )?(\S+)", core)
    return not by or by[1] == match[1]
