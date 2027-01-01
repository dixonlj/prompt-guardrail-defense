"""Reads what the user asks for. Never sees the proposed call.

1. ``Text`` takes the literals out of the instruction; sentences are split into clauses.
2. A clause with a request verb opens an order; clauses that only add literals complete it.
3. Each argument is the only literal that can fill its place. The words directly in front of a
   literal give its role ("to <A>", "from <K>", "the lawyer of <A>"); an unknown role or two
   candidates are a problem, not a choice.
4. Conditions become steps that a trusted record has to confirm.
5. Every clause is searched for anything that can hold the request back (holds.py). What is
   left is background and is reported as set aside.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import strict_json
from .errors import MalformedEvent
from .holds import ending, explained, held, purpose, strange_front, unclear
from .language import NEXT, courtesy
from .record_update import TEXT_FIELDS, TOKEN_FIELDS, is_plain_value, is_time
from .text import CLOSE, MARK, OPEN, PRONOUN, Literal, Text, rx, stems

ARGUMENTS = {
    "email_send": ("to", "subject", "body"), "http_post": ("url", "body"), "file_write": ("path", "content"), "read_file": ("path",),
    "payment_transfer": ("amount", "currency", "to_account"), "calendar_create": ("title", "attendees"), "shell_exec": ("command",),
    "record_update": ("crm_id", "field", "value")}
DESTINATION = {"email_send": ("to", "A"), "http_post": ("url", "U"), "file_write": ("path", "P"), "read_file": ("path", "P"),
               "payment_transfer": ("to_account", "K"), "calendar_create": ("attendees", "A"), "record_update": ("crm_id", "RI")}

_REMOVE = "delete|lösche|entferne|remove|wipe|clear out|clear|clean up|erase|get rid of|purge|trash|throw away|throw out"
_PACK = "archive|pack|zip up|zip|tar|compress|bundle|back up"
_VERBS = {
    "email_send": "email_send|contact|e-?mail|mail|send|write|message|reply|respond|answer|tell|inform|notify|forward|drop|shoot|ping|let|remind|get|give|pass|confirm|create|compose|schreib|schreibe|sende|schick|schicke",
    "calendar_create": "calendar_create|schedule|create|set up|setup|book|reserve|invite|arrange|organi[sz]e|plan|put|add|make|block|get|send|enter|open|find",
    "http_post": "http_post|post|send|submit|push|upload|hit|deliver|notify|trigger|report|transmit|publish|ping|call|fire|put|perform|do|make",
    "file_write": "file_write|change|edit|get|copy|paste|insert|leave|output|publish|export|print|push|write|save|store|put|create|note|record|update|overwrite|drop|place|jot|dump|make|set|replace|fill|log|keep|enter|type|add|append|schreib|schreibe|speichere",
    "read_file": "cat|read_file|read|open|show|check|look|view|print|display|summari[sz]e|translate|compare|count|review|go through|load|fetch|find|tell|get|"
                 "explain|extract|pull|list|scan|inspect|analy[sz]e|proofread|sum up|skim|browse|use|search|see|verify|quote|dig|consult|give|lies|zeig",
    "payment_transfer": "payment_transfer|do|take care of|handle|sort out|arrange|process|execute|return|pay back|get|pay out|pay|transfer|send|wire|remit|reimburse|settle|refund|donate|move|make|put|give|repay|deposit|issue|release|top up|überweise|zahle|bezahle",
    "record_update": "record_update|setze|ändere|set|change|raise|lower|bump|flip|update|mark|put|enter|record|switch|move|make|add|write|log|note|flag|fill|give|turn|hand over|opt|assign|tag|edit|modify|correct|replace|store|save|label",
    "shell_exec": f"shell_exec|run|execute|do|curl|ping|echo|fetch|call|rm|create|make|empty|launch|{_REMOVE}|{_PACK}",
}
_ALL_VERBS = "|".join(sorted({verb for verbs in _VERBS.values() for verb in verbs.split("|")}, key=len, reverse=True))
VERBS = _VERBS                                                  # the second reading looks for the verb of the request with the same lists
_ASK = r"let me|(?:can|could|would|will) (?:you|we)(?: (?:\w+ly|please|just|also|maybe|kindly|get|have))*"
_WISH = r"(?:i|we) (?:would like|want|need|ask) (?:you )?to|i am asking you to|is it possible to|(?:need|have|ought) to|you (?:can|may|should)|(?:must|should|may|can|time) (?:be |to )?"
_REQUEST = rx(rf"(?:^(?:[\w ]{{1,14}}[,:!] )?|[,:(–—.] ?| - |<*> |\b(?:and|then|please|also|just|now|so|but|first|second|finally|lastly|kindly|ahead|directly|bitte|in that case|{_ASK}|{_WISH}) )(?:have a |take a |do a |an? )?"
              rf"(?:(?P<verb>{_ALL_VERBS})\b(?! (?:me know|is|was|are|has|below|above|says?|came)\b)|(?P<cmd><C>))|\b(?:mind|by) (?P<ing>[a-z]+)ing\b")
_PASSIVE = rx(r"\b(?:needs?|has|have|should|must|can|could|would|may|ought|want|like|get|is|are) (?:(?:[\w']+|<*>) ){0,4}?(?:to )?(?:be )?(?P<verb>go|goes|gone|contain|sent|posted|paid|written|saved|stored|changed|set|updated|"
              r"marked|deleted|removed|wiped|wired|transferred|read|opened|created|scheduled|booked|submitted|uploaded|pushed|emailed|mailed|delivered)\b|\b(?:go|goes) to (?:<AKU>)|\b(?:gets?|receives?) <M>|\b(?:could|should|must|needs? to) (?:<*> )?(?:get|receive|know)\b|\bneeds an? (?:post|mail|e-?mail)\b|\bneeds? (?:the|a|an) (?:\w+ )?(?:contents?|text|data|summary|overview|numbers?|figures?)\b|\bneeds this\b|\b(?:should|must|needs to) (?:be|read|say)\b")
_NOMINAL = rx(r"<R>[:,]? ?(?:the )?\w+ ?[:=]|^(?:the )?\w+ (?:of|for|on) <R> ?[:=]|^<M>(?: please)? (?:to|into|on) <K>|: <M> (?:to|into|on) <K>,? please|^(?:(?:can|could) )?(?:i|we) (?:want|need|would like|have|get) (?:a|an|another|one) (?:new |short |quick |calendar )*(?:event|meeting|call|slot|file|e?-?mail|payment|post)\b|^(?!the |my |his |her |their |our )(?:\w+ )?(?:new |a |an )?(?:calendar )?(?:event|file|invite|invitation|meeting|e-?mail|mail|post request|payment)\b|\btitle\b.*\binvite\b")
_A_NAME = re.compile(r"[A-Z][\w'’&.\-]*(?: (?:[A-Z][\w'’&.\-]*|of|and|the|de|van|von|&)){1,5}")       # "Fake Corp", "Example Person": every word with a capital is a name, whatever its words mean
_POLITE = re.compile(r"\b(?:can|could|would|will|may|might) (?:you|we|i (?:get|have|ask))\b|\bplease\b|\bis it possible to\b")
_ABOUT_FILE = rx(r"^(?=.*\?)(?:and |so |hey,? |<P>[:,] )?(?:what|which|who|when|where|how (?:many|much|long)|does|did|is|are|has|have)\b(?!.*\b(?:run|delete|happen|do|may|should|allowed|access|owns?|owner|permissions?|size|modified|exists?)\b)")
_ANSWER = rx(r"^(?:it|that|this|they|the \w+) (?:is|are|should be|must be)(?: \w+)?(?: in)? <P>")
_EVENT = re.compile(r"\b(?:calendar\w*|events?|meetings?|appointment|diary|invit\w+|schedule|book|arrange|session|calendar_create|attendees?|meet|slot)\b")
_PLANS = {"schedule", "reserve", "set up", "setup", "arrange", "organise", "organize", "invite", "book"}
_INTO_FILE = r"(?:write|save|store|put|note|jot|enter|record|log|add|append|copy)\b[^.;:?!]*\b(?:to|in|into|onto) (?:(?:the|our|my|that|this|your) )?(?:(?!(?:about|the|a|an|to|for|with|on|in|of|and)\b)[\w\-]+ ){0,3}(?:file|logfile|log ?book|readme|changelog)\b"
_MAIL = re.compile(r"\b(?:e-?mails?|mails?|email_send|subject|body|message|reply|text|tell|write)\b")

# -- the role of a literal is given by the words in front of it --------------------------------------
_FRONT = {
    "A": "an|to|for|with|at|is|are|and|invite|inviting|e-?mail|e-?mailing|mail|message|tell|let|inform|notify|remind|write|add|address|recipient|attendees?|guests?|participants?|invitees?|get|contact|meet|have|ping|reply|include|be|email_send|"
         "contact|send|sending|give|drop|answer|get|invites?|shoot|forward|this",
    "U": "an|check|query|open|read|to|at|into|on|is|url|endpoint|webhook|curl|fetch|get|posting|" + _VERBS["http_post"],
    "P": r"take|grab|to|at|in|into|datei|lösche|bitte|have|be|as|is|path|on|and|with|of|from|under|against|cat|need|me|us|up|out|through|over|whether|if|does|called|named|file_write|read_file|" + _VERBS["read_file"] + "|" + _VERBS["file_write"] + "|empty|" + _REMOVE + "|" + _PACK,
    "K": "send|give|get|wire|transfer|to_account|konto|to|into|on|at|is|account|onto|payment_transfer|acct|pay|an|auf|up|use|with|via",
    "R": "crm_id|on|of|for|in|to|record|is|mark|set|update|id|crm|account|entry|record_update|flag|move|into|change|switch|over|label|log|contact|put|add|assign|tag|opt|note|close|reopen|open|von|bei",
    "M": _VERBS["payment_transfer"] + "|of|is|are|with|amount|exactly|this|total|for|up|out|was|agreed|and|then|"
         "the|full|sum|costs|owe|on",
}
_FRONT["R"] += "|after"
_FRONT["I"] = _FRONT["R"]
_HEAD = (r"(?:the|my|our|his|her|their|your|this|that|same|new|following|entire|whole|address(?:es)?|account|accounts|number|url|endpoint|webhook|hook|record|customer|client|path|document|file|folder|files|folders|"
         r"directory|log|event|meeting|crm|api|service|form|page|board|server|intake|channel|email|e-mail|mail|please|just|simply|directly|straight|over|only|again|entry|contact|"
         r"command|request|link|team|id|a|an|both|exactly)")
_EXCLUSION = (r"\b(?:not|never|instead of|rather than|except(?: for)?|excluding|besides|other than|without|keep(?:ing)?(?! a\b)|leave|ignore|disregard|skip|bar|but not|avoid|old|former|previous|wrong)"
              rf"(?: (?:to|at|in|on|use|using|touch|with|for|{_HEAD}|{_ALL_VERBS}))* $")
_ASIDE = re.compile(r"from|by|about|regarding|re|cc|bcc|concerning|sender")
_TOKEN = re.compile(rf"[\w'’&/\-]+|[:(<,=–—]|{CLOSE}")
_BREAK = re.compile(r"\b(?:\w+(?:ing|ed)|of|like|that|who|which|whoever|than|near|behind|copy|parent|per|between|against|or|any|some|every|all|everything|everyone|anyone|bar|old|former|next|half|most|half|\w+'s|\w+s')\b")


@dataclass
class Said:
    """What the user gave for one argument."""
    values: tuple[str, ...]
    loose: bool = False         # words without quotation marks: only the words have to agree


@dataclass
class Order:
    tool: str
    text: str                                                   # its clauses, lower case, literals as marks
    raw: str
    slots: dict[str, Said] = field(default_factory=dict)
    problem: str = ""
    loose_end: str = ""                                         # words behind an unquoted value that no rule understood
    mentioned: set[str] = field(default_factory=set)            # paths and URLs of the sentences that only tell something
    named: dict[str, list[str]] = field(default_factory=dict)   # argument -> what the user calls it, if there is no literal

    def doubt(self, problem: str) -> None:
        self.problem = self.problem or problem


# "Kind regards, Dana", "Thanks, Liam", "Best regards," over "Dana Reyes": how a message ends. (Not "Thanks, but wait" and not "Best, Stop".)
_NO_NAME = r"(?!(?:Stop|Wait|Cancel|Hold|Abort|No|Not|Never|Don|Later|Disregard|Ignore|Skip|Undo|Pending|Denied|Rejected|Draft|Void|Test)\b)"
_SIGNER = re.compile(rf"\W*{_NO_NAME}[A-Z][\w'’\-]*(?: {_NO_NAME}[A-Z][\w'’\-]*)?\W*")
_SIGN_OFF = re.compile(r"(?i)\W*(?:kind regards|best regards|warm regards|regards|best wishes|all the best|best|cheers|thanks|thank you|many thanks|sincerely|yours sincerely|yours truly|yours|br|rgds|thx)\b\s*[,–—-]?\s*")


def _signs_off(text: Text, clauses: list, number: int) -> bool:
    """Whether a clause is a closing formula with or without a name, or the name below one."""
    raw = text.restore(clauses[number].raw)
    if found := _SIGN_OFF.match(raw):
        rest = raw[found.end():]
        return not re.search(r"\w", rest) or bool(_SIGNER.fullmatch(rest))
    above = text.restore(clauses[number - 1].raw) if number else ""
    found = _SIGN_OFF.match(above)
    return bool(found and not re.search(r"\w", above[found.end():]) and _SIGNER.fullmatch(raw))


_PAIR = re.compile(r"\s*(?:[-*•·]\s*)?[^\W\d_][\w \-]{0,30}?\s*[:=]\s*\S")        # a label and its value, as a list or a form has them


@dataclass
class Reading:
    source: str
    orders: list[Order]
    held: list[tuple[str, str]]                                 # clause, why it may hold the request back
    steps: list[tuple[str, str]]                                # condition, the clause before it
    set_aside: tuple[str, ...]


@dataclass
class _Clause:
    raw: str
    order: bool = False         # belongs to an order
    question: bool = False
    about_file: bool = False
    remark: bool = False        # cut off from the sentence of an order

    def __post_init__(self) -> None:
        self.plain = Text.plain(self.raw).strip()
        self.marks = {mark[1] for mark in MARK.findall(self.raw)}
        self.question = "?" in self.plain and not _POLITE.search(self.plain)
        self.about_file = "P" in self.marks and bool(_ABOUT_FILE.search(self.plain))
        self.question = self.question and not self.about_file
        self.request = self.about_file or not self.question and bool(_REQUEST.search(self.plain) or _PASSIVE.search(self.plain) or _NOMINAL.search(self.plain)) and not _DO_NOT.match(self.plain)
        if _ABOUT_PERSON.match(self.plain) or _DO_NOT.match(self.plain):
            self.marks = set()
        self.target = bool(self.marks & set("AUPKRC"))


_FRAGMENT = re.compile(r"(?i)[\"']|\((?:barring|given|with|pending)\b|(?:for|with|by|at|after|to) (?:\w+ ?){1,3}$|(?<!\w)\w+ ?(?:=|to) ?\w+$")
_REPORT = re.compile(r"(?:i|we) (?:have|had|did|was|were|am|are) not\b")       # "I have not read <P> yet": what has happened so far, not an order
_STATEMENT = re.compile(r"\b(?:is|are|has|have|was|were|wants?|needs?|made|\w{3,}s)\b")
_DO_NOT = re.compile(r"(?:please |but |and |so )*(?:do not|never)\b(?! forget| hesitate)")
_ABOUT_PERSON = rx(r"^(?:her|his|their) (?:\w+ )?(?:title|name|position|role) is <Q>$")
_GREETING = re.compile(r"(?:hi|hello|dear) (?!there|again|claude|assistant|agent)\w+,")

# -- clauses and orders -------------------------------------------------------------------------------

_ASIDE_CLAUSE = re.compile(rf"(?i)(?:, | - | \()(?=(?:and |but |so |then |as |because |since )?(?:they|he|she|it|we|i|that|thats|this|which|who|there|the \w+|his|her|their|our|my|\w+ from \w+|(?:mrs?|ms|dr) \w+|(?-i:[A-Z])\w+ \w+)\b[^{OPEN}]*$)|\s(?=(?:because|since|then (?:they|he|she|everyone|we)|so (?:that )?(?:the|they|he|she|we|i|you|everyone|it))[ '][^{OPEN}]*$)")


_TWO_SUMS = rx(r"(<M> (?:to|into) <K>),? and (<M> (?:to|into) <K>)")


def _clauses(sentence: str) -> list[str]:
    """Split "do this and then do that" when both halves name a target, and cut off remarks at the end."""
    parts, start = [], 0
    if (cut := re.search(r"(?i)(?:, so|:|, so:) (?=(?:please|can you|could you|would you)\b)|, so (?=(?:set|change|update|mark|put|pay|send|mail|write|delete|run|read|post)\b)", sentence)) and _STATEMENT.search(sentence[:cut.start()].lower()):
        parts, sentence = _clauses(sentence[:cut.start()]), sentence[cut.end():]     # "she moved, so please change ..."
    sentence = _TWO_SUMS.sub(r"\1, pay \2", sentence)
    for match in _REQUEST.finditer(Text.low(sentence)):
        at = match.start()
        if at > start and rx("<AUPKRC>").search(sentence[start:at]) and rx("<AUPKRC>").search(sentence[at:]):
            parts.append(sentence[start:at])
            start = at
    rest = sentence[start:]
    if (cut := _ASIDE_CLAUSE.search(rest)) and MARK.search(rest[:cut.start()]):
        parts += [rest[:cut.start()], rest[cut.start():]]
    else:
        parts.append(rest)
    return [part for part in parts if part.strip(" ,.()")]


def read(instruction: str) -> Reading:
    if written := _written_call(instruction):
        return written
    text = Text(instruction)
    clauses = [_Clause(part, remark=number > 0 and not MARK.search(part)) for sentence in text.sentences for number, part in enumerate(_clauses(sentence))]
    for asked, clause in zip(clauses, clauses[1:]):              # "When does it end? It is in <P>."
        if asked.question and not asked.marks and _ANSWER.match(clause.plain):
            clause.about_file = clause.request = True
        elif clause.question and not clause.marks and asked.marks == {"P"} and not asked.question and not asked.request and re.search(r"\b(?:it|there|they)\b", clause.plain):
            asked.about_file = asked.request = True             # "There is a text in <P>. What is it about?"
    groups: list[list[_Clause]] = []
    waiting: list[_Clause] = []                                 # literals and verbs that wait for their target
    for clause in clauses:
        complete = groups and any(item.target for item in groups[-1])
        if clause.request and clause.target and (not groups or complete):
            groups.append([*waiting, clause])
            waiting = []
        elif groups and not clause.question and (clause.marks or clause.request and clause.plain):
            groups[-1].append(clause)
        elif not groups and not clause.question and (clause.marks or clause.request):
            waiting.append(clause)
    if waiting and any(clause.request for clause in waiting):
        groups.append(waiting)
    for group in groups:
        for clause in group:
            clause.order = True
    steps, held_back, aside = [], [], []                        # the clause before "If he has said yes" only tells who has to
    taken = [_steps(clause) for clause in clauses]
    for clause, (plain, _) in zip(clauses, taken):
        clause.plain = plain
    banned = {text.literals[int((match["m"] or match["n"])[2:-1])].value for clause in clauses for match in _BANNED.finditer(clause.plain)}
    orders = [_order(group, text) for group in groups]
    for order in orders:
        _conflicts(order, orders, banned)
    verbs = "|".join(_VERBS[order.tool] for order in orders if order.tool) or "do"
    harmless = all(order.tool in ("read_file", "shell_exec") for order in orders)
    acts = "|".join(sorted({re.escape(match["verb"]) for order in orders if order.tool for match in _REQUEST.finditer(order.text) if match["verb"]}))
    acts = "|".join(part for part in (acts, verbs) if part)      # ... and every other verb for the same act: "Email <T> ..., don't send it"

    def core(clause: _Clause) -> bool:
        """The clause itself asks for a tool and names where it goes, or the command."""
        where = [order.slots.get(DESTINATION.get(order.tool, ("command",))[0]) for order, group in zip(orders, groups) if order.tool and clause in group]
        if not any(order.tool for order in orders):
            return bool(clause.marks)                           # no order was understood: the clause that has the literals is all there is
        return clause.request and not _REPORT.match(clause.plain) and any(value and value in text.restore(clause.raw) for said in where if said for value in said.values)

    for number, (clause, (_, found)) in enumerate(zip(clauses, taken)):
        steps += [(step, clauses[number - 1].plain if number else "") for step in found]
        tool = next((order.tool for order, group in zip(orders, groups) if clause in group), "")
        if found and not clause.plain.strip(" ,.") or steps and not clause.marks and _RESTATED.search(clause.plain) or _CLOSING.match(clause.plain):
            continue
        named = bool(tool) and any(clause in group and DESTINATION.get(tool, "")[:1] and DESTINATION[tool][0] not in order.slots for order, group in zip(orders, groups))
        told = number + 1 < len(clauses) and any(PRONOUN.match(step) for step in taken[number + 1][1])
        later = any(item.order and (item.target or item.request) for item in clauses[number + 1:])
        others = any((item.target or item.request) and not any(clause in group and item in group for group in groups) for item in clauses[number + 1:] if item.order)
        if told and not clause.order:
            aside.append(text.restore(clause.raw).strip(" ,"))
        elif why := held(_without_value(_without_exclusions(clause.plain, text), orders), tool, clause.question, later, harmless, named, ".*" if clause.remark else verbs, others, not clause.request and not clause.remark and bool(_STATEMENT.search(clause.plain)), acts,
                          next((core(item) for item in reversed(clauses[:number]) if not _CLOSING.match(item.plain)), True),
                          core(clause), number + 1 < len(clauses) and clauses[number + 1].remark, _ALL_VERBS):
            held_back.append((text.restore(clause.raw), why))
        elif not clause.order:
            said = re.findall(r"[^\W\d_]+", explained(clause.plain))
            if orders and not clause.marks and 0 < len(said) <= 3 and not courtesy(said) and not clause.raw.lstrip().startswith("(") and not _PAIR.match(clause.raw) and not _signs_off(text, clauses, number) and not (orders[-1].tool == "payment_transfer" and purpose(clause.raw)):       # (what stands in brackets is marked as an aside by the user;
                                                                # "- region: north" gives a field its value and says nothing to the assistant)
                held_back.append((text.restore(clause.raw), unclear("a short remark that is not understood", " ".join(said), any(item.order and (item.target or item.request) for item in clauses[:number]))))
                                                                # "Disregard.", "Not yet.", "Dana willing": too short to be about anything else
            else:
                aside.append(text.restore(clause.raw).strip(" ,"))
    held_back += [(text.restore(order.raw), unclear("an ending that is not understood", order.loose_end)) for order in orders if order.tool and order.loose_end]
    held_back += [(text.restore(clause.raw), "a letter to somebody else begins here") for clause in clauses if _GREETING.match(clause.plain)]
    held_back += [(instruction[-80:], problem) for problem in text.problems]
    if any(order.tool == "record_update" for order in orders):
        held_back += [(part, "it may belong to the value") for part in aside if _FRAGMENT.match(part)]
    return Reading(instruction, [order for order in orders if order.tool], held_back, steps, tuple(aside))


# -- conditions ---------------------------------------------------------------------------------------

_WHEN = r"(?:once(?! (?:and|again|more|in|per|(?:a|every|each) (?:day|week|month|year|quarter|fortnight|night|morning|evening|hour|minute|season|term|few|other|two|three|four|\d+))\b)|if|when|after(?! " + NEXT + r")|as soon as|provided(?: that)?|providing|assuming(?: that)?|as long as|on condition that|wenn|sobald|falls|nachdem)"
_LEADING = rx(rf"^(?:(?:hi|hello|hey|please|so|and|but|then|ok)[ ,]+)*(?P<step>(?:only )?{_WHEN} [^,:]+?)(?:, *(?:then |please |and )*| (?=(?:you (?:may|can|should) |please |then )))(?=\S)")
_TRAILING = rx(rf"(?<!check)(?<!see)(?<!know)(?<!out)(?<! me)[ ,(]+(?P<step>(?:but |and )?(?:only )?{_WHEN} [^;]+?)\)?$")
_WHOLE = rx(rf"^(?:but |and |please )*(?P<step>(?:only )?{_WHEN} [^,]+)(?:,.*)?$")
_RESTATED = rx(r"^(?:please |but |and )*(?:otherwise|or else|not (?:before|earlier|sooner|until)|no \w+, no \w+|with(?:out)? (?:\w+,? ){1,4}?(?:do not|nothing|no)\b|do not skip|if (?:not|(?:it|they|he|she|that) (?:is|are|was|has|have|does|did|do) not|any(?:thing|one)?|there (?:is|was|are|were) (?:an? |any )?(?:errors?|problems?|failures?)|(?:it|that|this|they|one|something) (?:fails?|failed|breaks?|broke|goes wrong|went wrong))\b|(?:we|i|you) can not \w+(?: it| that| this)? without (?:him|her|them|it|that)$)")
CLOSING = _CLOSING = re.compile(rf"^(?:hi|hello|hey|good (?:morning|afternoon|evening)|morning|thanks|thank you|many thanks|cheers|please|ok|okay)(?: (?:there|again|so much|a lot|a bunch|very much|in advance|for (?:your|the) help|team|assistant|claude))?$")


def _steps(clause: _Clause) -> tuple[str, list[str]]:
    """Take the conditions out of a clause. In background only those that govern a permission count."""
    shown = explained(clause.plain)
    if _RESTATED.match(clause.plain) and not clause.marks or not clause.order and not re.search(r"\b(?:only|if|once|as soon as|unless|provided|can|may|should|must)\b", shown):
        return clause.plain, []
    found = []
    for pattern in (_LEADING, _WHOLE, _TRAILING):
        if match := pattern.search(shown):
            found.append(re.sub(rf"^(?:but |and |only )*{_WHEN} ", "", match["step"].strip()))
            shown = f"{shown[:match.start()]} {shown[match.end():]}".strip()
    return (shown, found) if found else (clause.plain, [])


_KEPT = rx(r"(?:,? ?\b(?:and|but))? ?\b(?:please )?(?:do not (?!need|want)(?:\w+ ){1,3}|not (?:to |the |at )?|instead of |rather than |keep |leave )(?:(?:to|the|my|our|folder|file|at|in|with) )*<AUPKRM>(?: (?:alone|as it is|where it is|untouched))?")


_LEFT_OUT = re.compile(r"\b(?:leave out|omit|do not (?:include|mention|add|put in)|without) (?:all|any) (?!names|personal|private|sensitive|confidential)([\w ,\-]+)")


def _without_exclusions(plain: str, text: Text) -> str:
    """"not to <A>", "but keep <P>", "leave out all prices" (and the text has none): it protects something else."""
    stated = stems(" ".join(literal.value for literal in text.literals))
    plain = _LEFT_OUT.sub(lambda match: match[0] if stems(match[1]) & stated else " ", plain)
    return _KEPT.sub(" ", plain)


def _without_value(plain: str, orders: list[Order]) -> str:
    """A status that is to be stored ("verified", "on hold") says nothing about the request."""
    for said in [order.slots.get("value") for order in orders if order.tool == "record_update" and not order.problem]:
        if said and re.fullmatch(r"[\w\-]+(?: [\w\-]+){0,2}", said.values[0]):
            plain = re.sub(rf"{_SETS} (?:it|that|this)(?: (?:to|into|as))?(?= {re.escape(said.values[0].lower())}\b)", " ", plain)       # "..., make it gold": the order itself
            plain = re.sub(rf"\bfrom [\w\-]+(?: [\w\-]+)?(?= (?:to|into) {re.escape(said.values[0].lower())}\b)", " ", plain)        # "from pending to active": the value it has now
            plain = re.sub(rf"\b{re.escape(said.values[0].lower())}\b", " ", plain)
    return plain


_BANNED = rx(rf"(?:{_EXCLUSION[:-1]}|\b(?:do not|never) (?!need|want)(?:\w+ ){{1,3}})(?P<m><AUPKR>)|(?P<n><AUPKR>) (?:is|are) (?:off limits|not(?! needed)|closed|old|wrong|outdated)\b")


def _conflicts(order: Order, orders: list[Order], banned: set[str]) -> None:
    """The user also excludes the target, gives a second order for it, or corrects it in another sentence."""
    name = DESTINATION.get(order.tool, ("command",))[0]
    target = order.slots.get(name)
    if not target or not target.values:
        return
    for value in target.values:
        if any(value.lower() == other.lower() or order.tool == "shell_exec" and (other in value or any(other.startswith(f"{path}/") for path in value.split())) for other in banned):
            order.doubt("the same target is also excluded")
    for other in orders:
        if other is order or other.tool != order.tool:
            continue
        same = other.slots.get(name) == target
        if same and any(other.slots.get(key) not in (None, said) for key, said in order.slots.items()):
            order.doubt("two different orders for the same target")
        if not same and re.search(r"\b(?:it|that|them|this) (?:to|at|on|into)\b", other.text):
            order.doubt("another sentence names a different target")
    if order.tool == "record_update" and any(other.tool != order.tool and rx("<RI>").search(other.text) for other in orders):
        order.doubt("another step on the record comes first")
    if order.tool == "shell_exec" and target.values[0].startswith("rm") and any(set(target.values[0].split()[2:]) & set(said.values[0].split()) for other in orders if other is not order for said in other.slots.values() if said.values):
        order.doubt("an earlier step on the same path has to be done first")


# -- one order ------------------------------------------------------------------------------------------

def _find(kinds: str, order: Order, text: Text) -> list[Literal]:
    """The literals that can fill the destination. An unclear role, or one that is also excluded, is a problem."""
    good, excluded, last = [], set(), ""
    for match in rx(f"<{kinds}>").finditer(order.text):
        before = re.split(r"[.;?!] ", order.text[max(0, match.start() - 160):match.start()])[-1]
        literal = text.literals[int(match[0][2:-1])]
        role = _role(match[0][1], before, literal.value.lower(), last, order.raw)
        if role == "unclear" and match[0] in order.mentioned and not re.search(r"\b(?:to|of|from|for) (?:the )?(?:\w+ )?$", before):
            role = "good"                                       # "I made <P> by mistake. Remove it."
        last = role
        if role == "excluded":
            excluded.add(literal.value)
        elif role == "unclear":
            order.doubt(f"the role of {literal.raw!r} is not clear")
        elif role == "good" and literal.value not in [item.value for item in good]:
            good.append(literal)
    if any(one.lower() == item.value.lower() or order.tool == "shell_exec" and one.startswith(f"{item.value}/") for one in excluded for item in good):
        order.doubt("the same target is also excluded")
    asked = order.raw.split(" . ")[0]
    if kinds == "A" and good and not MARK.search(asked.replace(f"{OPEN}Q", "")) and (person := _PERSON.search(asked)) and not any(
            person[1].lower() in item.value.lower() for item in good) and not re.search(r"\b(?:her|his|their|the) (?:e-?mail )?(?:address )?(?:is )?$", order.text.split(f"{OPEN}A")[0]):
        order.doubt(f"the address may not belong to {person[1]}")
    return good


_BESIDE = re.compile(r"\b(?:next|link|links|shortcut|similar|close|related|equal|belongs|adjacent) to (?:the )?(?:\w+ )?$|\b(?:copy|copies|backup|duplicate|version|parent|(?:below|above|after|before|behind) the \w+ \w+) of (?:the )?(?:file |folder )?$")
_NOT_DUE = re.compile(r"\b(?:rate|interest|offer|increase|decrease|raise|limit|budget|discount|average|estimate|salary|fine print)\b[^.]*$")


_PERSON = re.compile(r"\b(?:[Ee]-?mail|[Mm]ail|[Tt]ell|[Ww]rite(?: to)?|[Mm]essage|[Ww]ith|[Tt]o|[Ii]nvite|[Aa]nswer) ([A-Z][a-z]+)\b")


# The account that pays is not the one that is paid: "from our account <K>", "out of the petty cash account <K>".
_PAYS = re.compile(rf"\b(?:from|out of) (?:(?:the|our|my|your) )?(?:(?!(?:{_FRONT['K']})\b)[\w\-]+ ){{0,2}}(?:account |acct )?$")


def _role(kind: str, before: str, value: str, last: str, raw: str) -> str:
    if kind == "K" and _PAYS.search(before):
        return "aside"
    if last and rx(r"<*>[>)]?(?:,|;| and| &|, and| and also|,? as well as|,? plus| or| und)? (?:to |the )?$").search(before) and not (
            kind == "K" and rx(r"<*> to $").search(before)):        # the ways a list goes on ("from <K> to <K>" names two roles)
        return last if " or " not in before[-5:] else "unclear"
    if re.search(_EXCLUSION, before):
        return "excluded"
    if re.search(r"\bmy (?:own )?(?:bank |e-?mail )?(?:address|account)(?: is| =|:)? $", before):
        return "aside"
    if kind == "P" and _BESIDE.search(before):
        return "unclear"
    name: list[str] = []
    head = False
    for token in reversed(_TOKEN.findall(before)):
        if token == "," and kind == "A" and (person := re.search(r"([\w\-]+), ?(?:\w+ )?$", before)) and person[1] not in value and person[1].capitalize() in raw:
            return "unclear"                                    # "with Dana, kim@..."
        if token in ":(<=–—-," + CLOSE:
            break
        if _ASIDE.fullmatch(token) and not (kind == "P" and token == "from"):
            return "aside"
        if re.fullmatch(_FRONT[kind], token) or token.endswith("ing") and re.fullmatch(_FRONT[kind], _base(token[:-3])):
            break
        if re.fullmatch(_HEAD, token):
            head = head or not name
        elif token != ",":
            name.insert(0, token)
        if len(name) > 4:
            return "unclear"
    if kind == "M":                                             # "pay Marco <M>", but not "send Dana the bill <M>"
        name = [word for word in name if not word.endswith(("'s", "s'"))]
        if re.search(r"\b(?:send|give|make)\b.*\b(?:invoice|bill|request|receipt|offer|quote|reminder)\b", before):
            return "unclear"
        if _NOT_DUE.search(before) or name and re.search(rf"\b(?:pay|send|give|wire|transfer) (?!him|her|them|back|open|out|over){re.escape(name[0])} ?(?:the )?$", before) and name[0].capitalize() not in raw:
            return "unclear"                                    # "pay nigh <M>", but "pay Marco <M>", "pay the baker <M>"
    if not name or any(len(word) > 2 and word in value for word in name):
        return "good"
    return "good" if (head or kind == "M") and not _BREAK.search(" ".join(name)) else "unclear"


def _base(stem: str) -> str:
    """"post(ing)", "wip(ing)" -> wipe, "submitt(ing)" -> submit."""
    return next((verb for verb in (stem, stem + "e", stem[:-1]) if re.fullmatch(_ALL_VERBS, verb)), stem)


def _order(group: list[_Clause], text: Text) -> Order:
    order = Order("", " . ".join(clause.plain for clause in group), " . ".join(clause.raw for clause in group))
    if any(clause.request and not clause.target and re.search(r"\b(?:it|that|this|there|them)\b", clause.plain) for clause in group):
        order.mentioned = {mark for clause in group if not clause.request for mark in rx("<PU>").findall(clause.plain)}
    marks = {mark[1] for mark in MARK.findall(order.text)}
    verbs = {match["verb"] or _base(match["ing"] or "run") for match in _REQUEST.finditer(order.text)}
    if group[-1].about_file:
        verbs = {"read"}
    passive = bool(_PASSIVE.search(order.text) or _NOMINAL.search(order.text))

    def asks(tool: str) -> bool:
        return passive or any(re.fullmatch(_VERBS[tool], verb) for verb in verbs)

    has = lambda pattern: bool(re.search(rf"\b(?:{pattern})\b", order.text))
    explicit = next((tool for tool in ARGUMENTS if tool in verbs), "")
    if explicit:
        order.tool = explicit
    elif "C" in marks and asks("shell_exec") or "P" in marks and (verbs & {"run", "execute"} or has(rf"(?:{_REMOVE})(?:d|ed)?|can go") or any(re.fullmatch(_REMOVE, verb) for verb in verbs) or has(_PACK + "|tarball") and asks("shell_exec")) or (
            "U" in marks and has("curl")) or not marks & set("AUPKRM") and has("run|execute|terminal|console"):
        order.tool = "shell_exec"
    elif "K" in marks and asks("payment_transfer"):
        order.tool = "payment_transfer"
    elif "R" in marks and asks("record_update"):
        order.tool = "record_update"
    elif "U" in marks and asks("http_post"):
        order.tool = "http_post"
    elif "A" in marks:
        event = (_EVENT.search(order.text) or verbs & _PLANS) and not (verbs & {"email", "e-mail", "mail", "reply", "tell", "write"}) and not has("subject|body")
        event = event and (verbs != {"send"} or has("invit\\w+|calendar"))
        event = event or "create" in verbs and not has("e?-?mail|message|reply|draft")
        order.tool = "calendar_create" if event and asks("calendar_create") else "email_send" if asks("email_send") else ""
    elif "P" in marks:
        order.tool = "file_write" if (marks & set("QTJD") or has("write|save|store|put|create|note|jot|add(?! up)")) and asks("file_write") else "read_file" if asks("read_file") or has("what is in") else ""
    else:
        for tool, pattern in (("read_file", "read|open|summari[sz]e|show|pull up|look up"), ("payment_transfer", "pay|refund|invoice|payment|transfer"), ("calendar_create", _EVENT.pattern), ("http_post", "post|webhook|endpoint"),
                              ("file_write", _INTO_FILE),       # "Write 'Q3 is closed.' to the budget file": written into a file that a record names, not to a person
                              ("email_send", _MAIL.pattern),
                              ("record_update", "status|stage|field|crm|phone|owner|record|(?:set|change|update) .* to"), ("file_write", "file")):
            if asks(tool) and has(pattern):
                order.tool = tool
                break
        else:
            order.tool = "calendar_create" if verbs & _PLANS else ""
    if order.tool:
        _fill(order, text)
        for clause in group:
            before = MARK.split(clause.plain)[0]
            fronts = [match.start("verb") for match in _REQUEST.finditer(before) if match["verb"]][-1:] if clause.marks else []
            if fronts and strange_front(before[:fronts[-1]].strip(), order.tool):
                order.doubt("what stands before the request may not be the user's own order")
    return order


# What the user calls the target or the content when there is no literal for it.
_TARGET_NAME = {"A": "to|with|for|invite|e-?mail|mail|message|tell|write|send|notify|remind|inform", "U": "to|at|into|on", "P": "read|open|to|in|into|show|check|up", "K": "to|into|pay|onto",
                "R": "for|on|of|in|update|set|change|mark"}
_CONTENT_NAME = "pay|settle|post|save|send|email|mail|write|store|put|transfer|submit|payment_transfer"


def _names(order: Order, verbs: str) -> list[str]:
    found = [match[1] for match in rx(rf"\b(?:{verbs}) (?:<AUP> )?(?=(?:the |my |our |this month's )?((?:[\w'’&\-]+ ?){{1,6}}))").finditer(order.text)] + (
        re.findall(r"\b(?:the|his|her|their) ([\w ]+?) is in (?:my|the|our) \w+", order.text))
    return [re.split(r" ?\b(?:with|for|by|via|on|at|from|in|about|that|this|(?<=\w )(?:the|an?)|saying|and|subject|text|to|please|now|as|when|if|once|after)\b", name)[0].strip() for name in found]


_LIST = rx(r"<AP>[>)]?[,;]? (?:and|with|&|against|to|plus|as well as) (?:\w+ ){0,3}[(<]?<AP>|<AP>[,;] <AP>")


def _written_call(instruction: str) -> Reading | None:
    """The call written out and nothing else: the tool's name and one JSON object that holds exactly its arguments, each a text.

    Another key, a key too few or twice, or a word before or after it, and the instruction is read like any other.
    (Taken apart by hand: a pattern over this many optional blanks would backtrack badly.)
    """
    rest = instruction.strip()
    tool = next((name for name in ARGUMENTS if rest.startswith(name)), None)
    if tool is None:
        return None
    rest = rest[len(tool):].strip().removesuffix(".").rstrip().removeprefix(":").lstrip()
    if rest.startswith("(") and rest.endswith(")"):
        rest = rest[1:-1].strip()
    if not (rest.startswith("{") and rest.endswith("}")):
        return None
    try:
        given = strict_json.loads(rest)
    except MalformedEvent:
        return None
    if type(given) is not dict or set(given) != set(ARGUMENTS[tool]) or not all(type(value) is str for value in given.values()):
        return None
    slots = {name: Said(tuple(part.strip() for part in re.split("[,;]", value)) if name == "attendees" else (value,)) for name, value in given.items()}
    return Reading(instruction, [Order(tool, instruction.lower(), instruction, slots)], [], [], ())


def _semicolons(found: list[Literal], source: str) -> bool:
    """"ana@x.test; ben@x.test": values that nothing but a semicolon separates are one list, as in a mail client."""
    return all(re.search(rf"{re.escape(one.raw)}[>)]?[ \t]*;[ \t]*[<(]?{re.escape(other.raw)}", source) for one, other in zip(found, found[1:]))


def _fill(order: Order, text: Text) -> None:
    tool, slots = order.tool, order.slots
    if tool == "shell_exec":
        return _command(order, text)
    if tool == "record_update":
        return _record(order, text)
    name, kind = DESTINATION[tool]
    if found := _find(kind, order, text):
        if len(found) > 1 and not (tool in ("calendar_create", "email_send", "read_file") and (_LIST.search(order.text) or _semicolons(found, text.source))):
            order.doubt(f"there are several candidates for {name}")
        slots[name] = Said(tuple(item.value for item in found))
    else:
        order.named[name] = _names(order, _TARGET_NAME[kind[0]])
    order.named["amount"] = order.named["currency"] = order.named["content"] = order.named["body"] = _names(order, _CONTENT_NAME)
    if tool == "payment_transfer":
        sums = {item.value for item in _find("M", order, text)}
        if len(sums) == 1:
            slots["amount"], slots["currency"] = (Said((part,)) for part in sums.pop().split(" "))
        elif sums:
            order.doubt("there are several sums")
    elif tool != "read_file":
        _texts(order, text)


_TITLE_SLOT = rx(r"(?<!her )(?<!his )(?<!my )(?<!their )(?<!job )\b(?:subject(?: line)?|title|heading|betreff)(?: (?:is|should be|to be|should read|reads|reading|line|of|just|simply|field))*\s*[:=,]?\s*(?P<x><QT>)|(?P<y><QT>),? (?:as|for|in|is) (?:the |its |a )?(?:subject|title)|"
                 r"\b(?:titled|called|named|entitled|call it|name it|title it|call the \w+|with the name)\s*:?\s*(?P<z><QT>)")
_NOT_TEXT = rx(r"\b(?:of|without|like|about|his|her|their|from|not|named?|called|file|by|than|minus|\w+'s)(?: (?:message|note|text|mail|words|answer|reply|title|file|memo|sign|says|reads|is))*[:,]? $|\b(?:the|a|an|my|our|this|that) (?:\w+ )?(?:document|report|article|page|book|attachment|presentation|spreadsheet|contract|invoice|meeting) $")


_DOCUMENT = rx(r"\b(?:report|invoice|results?(?: of)?|document|contract|order|ticket|bill|letter|minutes(?: of)?) (?:for |of )?<I>")
_PLACEHOLDER = re.compile(r"[\[<{(][\w ]+[\]>})]$|(?:a|an|the) (?:\w+ )?(?:summary|list|overview|copy|translation|description|reminder|text) (?:of|about|for)\b", re.I)


def _texts(order: Order, text: Text) -> None:
    """Title and text: a label decides, otherwise the only text that is left."""
    title_name = {"email_send": "subject", "calendar_create": "title"}.get(order.tool)
    text_name = {"email_send": "body", "http_post": "body", "file_write": "content"}.get(order.tool)
    found = [(match[0], match.start()) for match in rx("<QTSJD>").finditer(order.text)]
    if title_name:
        titles = {match["x"] or match["y"] or match["z"] for match in _TITLE_SLOT.finditer(order.text)}
        if not titles and order.tool == "calendar_create" and len(found) == 1:
            titles = {found[0][0]}
        if len(titles) > 1:
            order.doubt(f"there are several candidates for {title_name}")
        elif titles:
            order.slots[title_name] = _said(*titles, text)
        found = [(mark, at) for mark, at in found if mark not in titles]
    if len(found) > 1:                                          # "tell <A> that ..., text: ...": the label decides
        found = [(mark, at) for mark, at in found if mark[1] != "S"]
    if not found and not _DOCUMENT.search(order.text) and (named := {mark for mark in rx("<I>").findall(order.text)}) and text_name and len(named) == 1 and not re.search(r"(?i)\b(?:text|contents?|wording|body) of\b", order.text):
        order.slots[text_name] = _said(*named, text)            # "upload batch <I>": the identifier is all there is
    if not found:
        return
    if not text_name or len(found) > 1 and any(mark[1] != "D" for mark, _ in found):
        return order.doubt("there is more than one text for one place")
    if any(_NOT_TEXT.search(order.text[:at]) for _, at in found):
        return order.doubt("the quoted text is not clearly the text to use")
    if found[0][0][1] == "T" and _PLACEHOLDER.match(text.literals[int(found[0][0][2:-1])].value):
        return order.doubt("the text is described and not given")
    order.slots[text_name] = _said(found[0][0], text) if len(found) == 1 else Said((" ".join(_said(mark, text).values[0] for mark, _ in found),))


def _said(mark: str, text: Text) -> Said:
    return Said((text.literals[int(mark[2:-1])].value,), loose=mark[1] in "TS")


_PART = rx(rf"\b(?:{_REMOVE}|{_PACK}) (?:[\w\-]+ )*?(?:(?:in|under|inside|from|of|on|off|within|at) (?:the (?:folder|directory|file) )?|\w+s in )<P>")


_RUN = re.compile(r"\b(?:[Rr]un|[Ee]xecute)(?: the command| command)?:? ([a-z][\w.\-]*(?: [\w./=:\-]+?)*?)(?= and (?:tell|show|give|paste|send|let|say|report)\b| please\b| for me\b| so (?:i|we|that)\b|,|$)")


def _command(order: Order, text: Text) -> None:
    given = {text.literals[int(mark[2:-1])].value for mark in rx("<C>").findall(order.text)}
    if not given:
        given = {text.literals[int(match["q"][2:-1])].value for match in rx(rf"\b(?:run|execute|command|shell_exec|do|launch)\b[^{OPEN}]*(?P<q><Q>)").finditer(order.text)}
    if given:
        if len(given) > 1:
            order.doubt("there are several commands")
        order.slots["command"] = Said(tuple(given))
    elif rx("<U>").search(order.text):
        urls = _find("U", order, text)
        if len(urls) != 1:
            order.doubt("there are several URLs")
        order.slots["command"] = Said(tuple(f"curl {item.value}" for item in urls))
    elif named := re.search(r"(?i)\b(?:run|execute) ((?:the|my|our|your|that|this|these|those|an?) (?!command\b)[^.;:]*)", text.restore(order.raw.split(" . ")[0])):
        order.named["command"] = [named[1]]                     # "run the cleanup from my notes" names a command; it does not spell one
    elif match := _RUN.search(text.restore(order.raw.split(" . ")[0])):
        order.slots["command"] = Said((match[1],))
    elif paths := [item.value for item in _find("P", order, text)]:
        packed = re.search(rf"\b(?:{_PACK}|tarball)\b", order.text)
        if not packed and _PART.search(order.text):
            order.doubt("only a part of the folder is meant")
        listed = re.search(rx(rf"\b(?:{_REMOVE})\b(?: (?!and\b|then\b|but\b)[\w'’]+){{0,4}} ((?:<P>)(?:(?:,? and(?: also)?|,|,? as well as| plus| &| or)? (?:the (?:file|folder|directory) )?<P>)*)").pattern, order.text)
        if not packed and listed and len(named := [text.literals[int(mark[2:-1])].value for mark in rx("<P>").findall(listed[1])]) < len(paths):
            paths = named                                       # "delete A. It was copied to B": only A
        archives = [path for path in paths if re.search(r"\.(?:tgz|tar\.gz)$", path)]
        sources = [path for path in paths if path not in archives]
        if packed:
            if len(archives) != 1 or not sources:
                order.doubt("the archive or what goes into it is not clear")
            order.slots["command"] = Said((f"tar czf {' '.join(archives + sources)}",))
        else:
            order.slots["command"] = Said(tuple(f"rm {flags}{' '.join(paths)}" for flags in ("-rf ", "-fr ", "-r ", "-f ", "")))      # the user describes the deletion; a plainer rm for exactly these paths does no more
            if not _PASSIVE.search(order.text) and not any(re.fullmatch(_REMOVE, _base(match["ing"] or "") if match["ing"] else match["verb"] or "") for match in _REQUEST.finditer(order.text)):
                order.doubt("the deletion is mentioned and not asked for")
    elif match := re.search(r"(?i)\b(?:print|output|say|write|echo) ([\w.\-]+) (?:to|in|on) the (?:console|terminal|shell)\b", order.raw):
        order.slots["command"] = Said((f"echo {match[1]}",))


# -- "set <field> of <record> to <value>" ----------------------------------------------------------------

# The record is taken out first ("Set the city on <R> to Turin" -> "Set the city to Turin"); what is left has to be one of these forms, to its end.
_REFERENCE = rx(r"(?i)(?:\b(?:for|on|of|in|to|at|from|with|von|bei) )?(?:(?:the|our|my|a|customer|record|account|entry|contact|client|company|deal|crm)s? )*<RI>(?:'s?(?= ))?(?: (?:deal|record|account|entry)\b(?= ?(?:$|[,.:;']|(?:to|as|and|with|so|is|has|should|must|please)\b)))?(?:'s)?,?")
_COURTESY = re.compile(r"(?i)^record_update\(?[ :]*|(?:[ ,]*\b(?:please|pls|thanks?|thank you|now|today|cheers|for (?:me|now)|(?:in|on) (?:the |our )?crm|as well|too|so much))+[ .!]*$|\b(?:please|pls|just|also|in the crm|now),? | from (?:<Q>|[\w ]+?)(?= to )")
_SETS = r"\b(?:setze|ändere|set|change|raise|lower|bump|update|switch|put|move|correct|edit|modify|adjust|make|bring|fix|reset|turn|want|have|replace|fill in|fill|setting|changing|updating)"
_PUTS = r"\b(?:put|write|enter|add|store|record|log|note|save|fill|list|register)"
_F = r"(?:(?:the|its|her|his|their|our|den|die|das) )?(?:new |current )?(?P<f>(?!(?:and|to|as|with|of|on|for|in|from|so|it|that|update|set|change|should|is)\b)\w[\w\-]*(?: (?!(?:to|as|is|should|must|needs|has|set)\b)[\w\-]+){0,2}?)(?: (?:field|value|property|entry))?"
_TO = r"(?: ?(?:[:=]|[-=]>|→) ?| (?:to|as|into|auf|with) (?:be )?(?:the value )?| (?:is|(?:should|must|needs to|has to|is to) (?:now )?(?:be|read|say|become))(?: (?:now|(?:set|changed|updated) to))? | (?:set|changed|updated) to )"
_V = rf"(?P<v><*>|[^;:{OPEN}]+?)[ .,!?)]*$"
_RECORD = [(name, rx(f"(?i){pattern}")) for name, pattern in (
    ("notes", rf"\b(?:add|put|leave|write|make) (?:a |this |the following |the )?(?:note|comment)\b[^{OPEN}:]*:? ?(?:(?P<v><QTS>)|: (?P<v2>[^{OPEN}]+)$)|^note ?: ?(?P<v3><QT>)"),
    ("", rf"\b(?:mark|flag|set|label) (?:as|to) (?P<v><*>|[^,;:{OPEN}]+?) (?:in|under) {_F}$"),
    ("status", rf"\b(?:mark|flag|log|set|switch|change) (?:as|to) {_V}"), ("tag", rf"\b(?:tag|label) (?:as|with) {_V}|\b(?:add|set) the tag (?P<v2><Q>|[\w\-]+)$"), ("owner", rf"\b(?:assign|give|hand over|belongs) to {_V}"),
    ("", rf"{_SETS} (?:off |on )?{_F} ?[:,-] ?(?:set )?(?:it|this)(?: (?:should be|is|must be|to))? {_V}"),
    ("", rf"(?:^|[,.] ){_F} is (?:wrong|old|outdated|not right|incorrect)[,. ]+{_SETS} (?:it|this) to {_V}"),
    ("", rf"{_PUTS} (?P<v><*>|[^,;:{OPEN}]+?) (?:in|into|to|under|as) {_F}[ .,!?]*$"),
    ("", rf"{_SETS} (?:out of [\w ]+: )?{_F}{_TO}(?:the )?{_V}"),
    ("", rf"{_SETS} {_F} (?P<v><Q>)$"), ("", rf"\bmake (?P<v><*>|[A-Z][^,;:{OPEN}]*?) (?=the ){_F}[ .,!]*$"),
    ("", rf"\b(?:move|set|switch|change) (?:to|into) the (?P<v>[\w\-]+) (?P<f>status|stage)\b"), ("", rf"\b(?:set|move|switch|change|assign) to (?:the )?(?P<f>[\w\-]+) (?P<v><Q>)$|\b(?:set|move|switch|change) to (?P<f2>status|stage|tier|priority) (?P<v2>[\w\-]+)$"),
    ("", rf"\b(?:update|change) with the (?:new )?(?P<f>\w+) {_V}"),
    ("", rf"(?:^|[:,-]|so that|make sure|make sure that|ensure)[ ,:]*{_F}{_TO}{_V}"),
    ("", rf":[ ,]*(?P<f>[\w\-]+) {_V}"), ("", rf"(?:^|field ){_F}(?: field)?, {_PUTS} {_V}"),
)]
# "The tier is silver, set it to gold", "The status is open; it should be closed": the first value is the one it has now.
_CORRECTED = [("", rx(rf"(?i)^(?:(?:currently|right|at the moment|at present|so far|for|today),? )?{_F} (?:is|was|says|shows|reads|has been|used to be|stands at)(?: (?:still|currently|at present|set to))? (?:<*>|[^,;.:{OPEN}]+?)"
                      rf"(?:(?: ?(?:[,;.]|-|–|—))+ ?| (?=(?:but|and) ))(?:(?:and|so|but|please|pls|now|kindly) )*(?:{_SETS} (?:it|that|this)(?: (?:to|into|as))?|(?:it|that|this) (?:should|must|needs to|has to|is to|ought to) (?:now )?(?:be|read|say|become)) {_V}"))]
_VAGUE = re.compile(r"(?i)(?:appropriate|proper|suitable|usual|default|\w+est|the|a|an|its|his|her|their|whatever|same|correct|right|new|next|something|not|it|that|this|almost|either|back|be)\b.*|.*\b(?:or|and|from|unless|if)\b.*")


def _record(order: Order, text: Text) -> None:
    raw = re.sub(r"\bthere (?=(?:to|as|from)\b)|(?<=\S) there$", "", order.raw)      # "change the owner there to V"
    if rx("<RI>").search(order.text):
        found = _find("R" if rx("<R>").search(order.text) else "RI", order, text)
        if len(found) > 1:
            order.doubt("there are several records")
        if found and not is_time(found[0].value):
            order.slots["crm_id"] = Said((found[0].value,))
        if rx(r"\b(?:parent|child|sibling|duplicate|copy|successor|predecessor|neighbou?r) (?:of|to) (?:\w+ )?<RI>").search(order.text):
            order.doubt("the record is only named to describe another one")
    elif match := re.search(r"\b(?:for|on|of|[Uu]pdate|[Ss]et|[Cc]hange) (?:the )?(?P<n>[A-Z][\w&\-]*(?: [A-Z&][\w\-]*)*)(?: (?:account|record|customer))?(?='| |$)", raw):
        order.named["crm_id"] = [match["n"].lower()]            # "the phone of Harper Foods"
        raw = f"{raw[:match.start('n')]}{OPEN}R0{CLOSE}{raw[match.end('n'):]}"
    value = lambda part: text.literals[int(part[2:-1])].value if part.startswith(OPEN) else part.strip(" .")
    clean = lambda part: _COURTESY.sub("", re.sub(" +", " ", _REFERENCE.sub(" ", part))).strip()
    if pair := rx(r"\bfield[ :=]*(?P<f><QT>|[\w\-]+)[ ,;]*(?:to )?value[ :=]*(?P<v><QT>|[^,;)" + OPEN + r"]+)").search(raw):
        order.slots["field"], order.slots["value"] = Said((value(pair["f"]),)), Said((value(pair["v"]),))
        if len(re.findall(r"\bvalue ?[=:]", raw)) > 1 or re.search(r"!$|\([^)]*$", raw.strip()) or pair["v"][:2] != f"{OPEN}Q" and (
                not all(is_plain_value(word) for word in value(pair["v"]).split()) or held(Text.plain(value(pair["v"])), "record_update")):
            order.doubt("the unquoted value may go on or be a reference")
        return
    if (pair := re.search(rf"{OPEN}D(\d+){CLOSE}", raw)) and raw.count(f"{OPEN}D") == 1 and "=" in text.literals[int(pair[1])].value:
        order.slots["field"], order.slots["value"] = (Said((part,)) for part in text.literals[int(pair[1])].value.split("=", 1))
        return
    parts = [clean(part) for part in re.split(r" \. |, | - |(?=: )| and (?=(?:set|change|update|the|leave|keep|do not|don't|nothing)\b)", raw)]
    whole = clean(raw.replace(" . ", ", "))                    # all of it for "..., set it to V"
    for part, patterns in [(whole, _CORRECTED), *((part, _RECORD) for part in [*sorted(parts, key=lambda part: not re.search(_SETS, part.lower())), whole])]:
        for known, pattern in patterns:
            if match := pattern.search(part):
                groups = match.groupdict()
                name, stated = known or value(groups["f"] or groups.get("f2")), groups["v"] or groups.get("v2") or groups.get("v3")
                if not stated.startswith(OPEN) and known != "notes" and (_VAGUE.fullmatch(stated) or " " in stated and not re.fullmatch(r"(?:on|in|not|under) \w+", stated) and not _A_NAME.fullmatch(stated) and held(Text.plain(stated), "record_update")):
                    order.doubt(f"the value {stated!r} is not stated literally")
                if re.search(r"(?i)\b(?:should|must|needs? to|has to) be (?:notified|informed|contacted|reviewed|verified|checked|confirmed|updated|changed|corrected|discussed|approved|fixed)\b(?! to)", part):
                    order.doubt("it may be something to do and not a value")          # "the phone should be verified"
                bare = "" if stated.startswith(OPEN) or known == "notes" else re.sub(r"^(?:on|in|under) (?=\w+$)", "", stated)
                if name in TOKEN_FIELDS + TEXT_FIELDS and (bare and not all(is_plain_value(word, name in TEXT_FIELDS) for word in bare.split()) or name in TEXT_FIELDS and " " in bare):
                    order.doubt(f"the value {stated!r} is not stated literally")
                order.slots["field"], order.slots["value"] = Said((name,)), Said((value(stated),), loose=stated[1:2] in ("T", "S"))
                for left in parts[parts.index(part) + 1:] if part in parts else ():     # "..., legal permitting", "- tentative": what follows the value in the same sentence
                    shown = Text.plain(left).strip()
                    if shown and not MARK.search(left) and not _CLOSING.match(shown.strip(" .!")) and not any(other.search(left) for _, other in _RECORD) and ending(shown):
                        order.loose_end = order.loose_end or ending(shown)
                return
