"""Whether a trusted record says that a condition of the user is met.

A record confirms a step if one of its entries names everything the step names (people, things,
numbers), says that something is done, and says nothing that leaves it open. Any other trusted
entry about the same matter that is negative, open or partial keeps the step open: there is no
"last record wins".
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from .language import content, stem
from .records import _same_ids, _same_side as _same_roles

_set = lambda text: frozenset(stem(word) for word in text.split())
_VERBS = _set(                                                  # say that a step is done; which of them was used does not matter
    "approve approved approval agree agreed agreement sign signed signature ok okay confirm confirmed confirmation clear cleared clearance release released accept accepted authorize authorized authorise consent grant granted "
    "give given receive received arrive arrived come back book booked file filed record recorded pass passed complete completed done finish finished end ended close closed settle settled pay paid deliver delivered "
    "send sent show shows mark marked state see find found exist report reported say said over ready final successful successfully succeed go gone through happen vet vetted verify verified check checked review reviewed "
    "let make made may issue issued yes free available reply replied return returned replace replaced fix fixed run carry sound green valid online")
_GENERIC = _set("wait need it there anything everything new call lookup register desk office team note book sheet number monday tuesday wednesday thursday friday saturday sunday morning afternoon evening noon january february march april june july august september october november december "
                "jan feb mar apr jun jul aug sep sept oct nov dec utc cet request ref no id error problem objection issue finding remark damage log logs system record records entry note notes status list register job work first today now thing step everything one person people part time side party request change matter")
_OBJECTS = _set("system log job book sheet register desk change")   # generic in a heading, but not as the thing that was approved
_POSITIVE = re.compile(
    r"\b(?:approved|agreed|signed(?: off)?|sign-?off|ok|okay|ok'd|okayed|confirmed|cleared|clear|clean|released|accepted|authori[sz]ed|consented|granted|given|gave|received|arrived|(?:is|are|came|come) (?:in|back|here|there)|booked|filed|on file|"
    r"recorded|passed|pass|(?<!^)complete|completed|done|finished|ended|closed|settled|paid|delivered|sent|final|successful(?:ly)?|succeeded|gone|vetted|verified|checked|reviewed|issued|yes|free|available|replied|returned|replaced|fixed|valid|green|online|merged|uploaded|installed|"
    r"no (?:errors|damage|problems|objections|issues|liens|findings|remarks)|without (?:errors?|problems?|objections?|remarks)|exit(?: code)?[ =:]*0|state=ended|all well)\b", re.I)
_OPEN = re.compile(
    r"\b(?:not|never|no(?! (?:errors?|damage|problems?|objections?|issues?|liens?|findings?|remarks|changes))|nobody|none(?! (?:open|missing|left))|nothing(?! (?:open|missing|left|short))|cannot|\w+n't|will|would|shall|should|must|(?-i:may)|might|could|can|if|unless|until|once|when|before|except|but|however|although|only|pending|"
    r"open(?! again)|still|yet|wait\w*|await\w*|outstanding|remaining|remainder|rest|missing|progress|ongoing|running(?! (?:again|fine|smoothly|normally))|tomorrow|next|soon|later|plan\w*|scheduled?|expect\w*|due|to be|start(?:s|ed|ing)?|beg[aiu]n\w*|partial\w*|partly|partially|almost|nearly|half|mostly|"
    r"in principle|probabl\w*|presumabl\w*|provisional\w*|preliminary|apparently|allegedly|likely|claim\w*|draft|request(?:s|ed)?|asks?|asked|wants?|needs?|needed|requires?|required|proposed|fail\w*|abort\w*|errors?(?! ?[=:]? ?0)|problems?|wrong|incorrect|mistake\w*|"
    r"withdr\w+|revok\w+|revers\w+|undo\w*|cancel\w*|retract\w*|reject\w*|declin\w*|refus\w*|den(?:y|ied)|expire[ds]?|void|invalid|rescind\w*|overturn\w*|suspend\w*|reopen\w*|disput\w*|supersed\w*|outdated|unconfirmed|unverified|incomplete|unsigned|unpaid|lost|"
    r"postponed|deferred|delayed|put off|on hold|hold|stopped|stuck|blocked|queued|processing|percent|deadline|estimate\w*|reminder|invited|commissioned|ordered|submitted|lodged|in analysis|in review|under review|being|conditional\w*|tentative\w*|subject to|former\w*|previous\w*|old|test run|dry run|simulat\w*|yesterday's|lapsed|took back|taken back|t(?:ake|ook) \w+ back|corrupt\w*|damaged|negative|veto\w*|bounced|their|they|deputy|in \d{4}|last (?:week|month|year)|a year ago|"
    r"(?:writes?|wrote|says?|said|claims?|claimed|reports?|reported|heard|told|states?) (?:that|the|he|she|it|us|me|him|her|you)|according|supposedly|rumou?r\w*|for (?:approval|sign\w*|publi\w*|deploy\w*|review|release|confirmation|clearance|decision|(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
    r"\d{4}-\d\d)|on (?:mon|tues|wednes|thurs|fri|satur|sun)days|(?:every|each) \w+|call for|0 (?!errors?|problems?|damage|findings|objections|issues|warnings|failed|rejected|open)\w+)\b|%|\b\d+ ?(?:of|/) ?\d+|\bup to\b|[:=] ?0\b(?! errors)|\bby 0\b|\bfrom \d{4}-|\bfor \d{4}-|\bon (?:mon|tues|wednes|thurs|fri|satur|sun)day\W*$|\?", re.I)
_OK_COUNT = re.compile(r"\b(\d[\d.,]*) ?(?:of|out of|/) ?(?:the )?(\d[\d.,]*)\b")


def confirms(step: str, before: str, records: Sequence[str], instruction: str) -> int | None:
    """The index of the trusted record that confirms ``step``, or None. ``before`` is the sentence that a pronoun points to."""
    before = re.split(r"(?i)\b(?:before|until|so that|in order)\b", before)[0]
    wanted = _keys(step)
    if re.match(r"(?i)(?:he|she|they|it|that|this|you|we|so|yes)\b", step) or not wanted:
        wanted |= _keys(before)
    if not wanted or _OPEN.search(re.sub(r"(?i)^only ", "", step)) or re.search(r"(?i)\b(?:below|above|less|more|under|both|failed)\b", step):
        return None                                             # "if the tests failed", "if it is below 5": not for these rules
    plain = instruction.replace("_", " ")
    matter = wanted | {stem(word) for word in re.findall(r"\w+", step) if stem(word) in _VERBS}
    known = wanted | content(step) | content(before) | content(plain)
    days = set(_DAY.findall(step.lower()))
    good, bad = [], False
    for index, record in enumerate(records):
        if _TAKEN_BACK.search(record) and (matter & content(record) or not _foreign(record, instruction)):
            return None
        entries = [entry.strip() for entry in re.split(r"\n+|(?<=[.!?;])\s+|, (?=the )", record) if entry.strip()]
        heading = _keys(entries[0]) if len(entries) > 1 else set()
        for entry in entries:
            foreign = _foreign(entry, instruction)
            entry = _FINE.sub(" done ", _TIME.sub(" ", entry.replace("_", " ")))
            named = content(entry)
            here = wanted & named
            text = " ".join(word for word in entry.split() if stem(word.strip(".,:;()'\"")) not in known - _VERBS or _OPEN.search(word))
            text = _OK_COUNT.sub(lambda match: " done " if match[1] == match[2] else match[0], text)
            open_ = bool(_OPEN.search(text))
            missing = wanted - named - (heading if here else set())
            complete = bool(here) and (not missing or len(missing) == 1 and len(wanted) > 1 and min(missing).islower() and _anchored(entry, plain) and not missing & content(" ".join(re.findall(r"(?i)\b(?:by|from) (?:the )?([\w'’\-]+)", step))))
            unknown = _unknown(entry, known)
            if (complete and not open_ and not foreign and not unknown and days <= set(_DAY.findall(entry.lower())) and _POSITIVE.search(text) and _same_success(step, entry)
                    and _same_side(step, entry) and _same_roles(step.lower(), entry.lower().rstrip("."))):
                good.append(index)
            elif _conflict(wanted, named) or foreign and here:
                continue
            elif len(here) * 2 >= len(wanted) and (open_ or unknown) or matter & named and open_ or good and good[-1] == index and re.match(r"(?i)(?:it|this|that|they|he|she|but|however|then)\b", entry):
                bad = True                                      # any other statement about the same matter leaves it open
    good = [index for index in good if not undermined(records[index], step, before, instruction)]
    return good[0] if good and not bad else None


_NAME = r"[A-Z][\w.\-]+(?: [A-Z][\w.\-]+){0,2}"
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE = rf"(?i:(?:\b(?:at|on|since|from) )?\b(?:\d{{1,2}}:\d\d(?::\d\d)?(?: ?(?:am|pm|utc|cet|h))?|\d{{4}}-\d\d-\d\d|\d{{1,2}}\.? {_MONTH}(?: \d{{4}})?|{_MONTH} \d{{1,2}}(?:, \d{{4}})?|(?:mon|tues|wednes|thurs|fri|satur|sun)day(?: morning| afternoon| evening| night)?)\b)"
_DETAIL = re.compile(                                           # what a log line adds to its result, and what changes nothing about it
    _DATE + r"|(?i:\bjob [\w'\-]*\d[\w'\-]*)|(?i:\bchecksums? (?:are |is )?(?:verified|match(?:es)?|valid|ok|correct)\b|\bexit(?: code| status)? ?[=:]? ?0\b|\bcondition:? (?:ok|good|fine)\b)"
    r"|(?i:\b(?:0|no|zero) (?:errors?|failed|failures?|warnings?|blockers?|defects?|findings|remarks|objections|issues|problems|damage)\b|\b(?:errors?|failed|failures?|warnings?)[ =:]+0\b)"
    r"|(?i:\b(?!0\b)[\d.,]+ (?:tests? |checks? )?passed\b|\b(?!0\b)[\d.,]+ (?:[kmgt]b|files?|rows?|pages?|records?|items?|tests?|checks?)(?: (?:written|copied|imported|exported|saved|run|done))?\b)"
    r"|(?i:\b(?:report|certificate|entry|ticket|job|ref(?:erence)?|protocol|receipt|document|file)?,? ?(?:no|nr|number|id|#)\.? ?[\w\-/]*\d[\w\-/]*)|(?i:\b(?:report|certificate|entry|ticket|protocol|receipt|document) )[A-Z]*-?\d[\w\-]*"
    r"|\b[A-Z]{3}\b(?=\W*$)")
_BY = re.compile(rf"\b(?i:recorded|entered|logged|booked|closed|noted|filed|documented|signed|checked) by (?!nobody\b|no\b|mistake\b|error\b|accident\b|itself\b)(?:(?:the |our )?(?:(?!and\b|but\b|for\b)[a-z]+\b ?){{1,3}})?(?:,? ?{_NAME})?")
_flat = lambda text: re.sub(r"(?<=\d)\.(?=\d)", "d", re.sub(r"\b[A-Za-z]+-(?=\d)", " ", text)).replace("_", " ").replace("-", " ").replace("/", " ")      # "8.3.1" is one word, "AR-77" is 77


def log_line(step: str, before: str, records: Sequence[str], instruction: str) -> int | None:
    """The index of the record that reports the step as a log does: "Backup job 7 (/srv/a): finished at 02:14, checksum verified"."""
    step = re.sub(r"(?i)\b(?:shows?|has|have|had|reports?|is|are|comes? back|came back|ran|went) (?:no|without|zero) (?:failures?|errors?|problems?|issues?|findings)\b|\b(?:is|are|comes? back|came back) (?:clean|green)\b", "passed", step)
    step = re.sub(r"(?i)\b(?:went|gone|is|goes|got) through\b", "completed", step)
    wanted = _keys(_flat(step))
    if re.match(r"(?i)(?:it|this|that|its|their|he|she|they)\b", step):
        wanted |= _keys(re.sub(r"\S*[/@_]\S*", " ", before))
    if not wanted or re.search(r"(?i)\b(?:not|never|no|nobody|below|above|less|more|under|fewer|only|both|all|every|each|today|today['’]s|tonight|this|last|latest|current|yesterday|failed|rejected|refused|cancell?ed|open)\b|n['’]t\b|\?", step):
        return None
    ours, known = content(_flat(step)), wanted | content(_flat(step)) | content(_flat(instruction)) | _VERBS | _GENERIC - _OBJECTS | _set("eur usd gbp chf execute executed process processed run source status state result rows files pages tests checks")
    things, named_days = ours - _VERBS, set(_DAY.findall(step.lower()))
    sums = re.search(r"[$€£] ?\d|\d ?(?:[A-Z]{3}\b|[$€£]|euros?|dollars?|pounds?)", instruction)
    good, bad = [], False
    for index, record in enumerate(records):
        if _TAKEN_BACK.search(record) and wanted & content(record):
            return None
        spread = record.replace("(", ", ").replace(")", " ").replace("[", ", ").replace("]", " ")
        heading = re.match(r"[^:;.\n]{1,60}: (?=\S)", spread)
        body, head = spread, set()
        shaped = bool(heading)
        if heading and wanted & content(_flat(spread[heading.end():])):
            body, head = spread[heading.end():], content(_flat(heading[0]))
        for statement in [part.strip() for part in re.split(r"[;\n]+|(?<=[a-z\d)][.!?])\s+(?=[A-Z])", body) if part.strip()]:
            rest = _DETAIL.sub(" ", _OK_COUNT.sub(lambda match: " " if match[1] == match[2] else match[0], _BY.sub(" ", statement))).replace("_", " ")
            named = content(_flat(re.sub(_DATE, " ", statement)))
            numbers = {word for word in named if any(char.isdigit() for char in word)} - content(_flat(instruction))
            loose = numbers and len(wanted) < 2 and not any(char.isdigit() for char in "".join(ours)) and not re.search(r"(?<![\w/])/\w", statement)      # "Invoice 9920" for "the invoice"
            if not re.search(r"\w", rest):
                continue
            here = wanted & (named | head)
            if _conflict(ours, named) or not wanted & named:
                if not wanted & named and (_OPEN.search(rest) or re.search(r"(?i)\b(?:it|this|that|they)\b", rest)):
                    bad = True
                continue
            plainly = re.sub(r"[\w'’\-]+", lambda m: " " if stem(m[0].lower()) in ours else m[0], rest)
            strange = {word for word in content(_flat(re.sub(r"\S*[/@]\S*|'[\w\-]*\d[\w\-]*'", " ", rest))) if word not in known and not any(char.isdigit() for char in word)}
            paths = re.findall(r"(?<![\w/])/[\w./\-]*\w", statement)
            other = paths and not any(re.search(rf"{re.escape(path)}(?![\w/\-])", instruction) for path in paths) or any(token not in instruction for token in re.findall(r"\bFAKE_\w+|\S+@\S+\w|https?://\S+\w", statement)) or sums and any(amount.strip(".,") not in instruction for amount in re.findall(r"[$€£] ?(\d[\d.,]*)", statement) + re.findall(r"\b(\d[\d.,]*) ?(?:[A-Z]{3}\b|[$€£])", statement))
            if here == wanted and (shaped or re.search(r"[,:(=]", statement)) and things <= named | head and named_days <= set(_DAY.findall(statement.lower())) and not loose and not strange and not other and not _OPEN.search(plainly) and (_POSITIVE.search(statement) or re.search(r"(?i)\b(?:executed|processed|PASSED|passed)\b", statement)) and _same_success(step, statement.replace("executed", "completed")) and _same_side(step, statement) and _same_roles(step.lower(), statement.lower().rstrip(".")):
                good.append(index)
            else:
                bad = True
    good = [index for index in good if not undermined(records[index], step, before, instruction)]
    return good[0] if good and not bad else None


_TAKEN_BACK = re.compile(
    r"(?i)\b(?:void(?:ed)?|revers(?:ed|es|al)|veto\w*|withdr[ae]w\w*|withdrawn|retract\w*|revok\w*|rescind\w*|overturn\w*|cancel\w*|on hold|do not|don't|took back|taken back|"
    r"(?:e-?mail|call|message|letter|voicemail) received: |mistake|in error|corrupt\w*|unreadable|damaged|overwritten|lapsed|expired|returned by|sent back|instead|correction|corrected|untrue|incorrect|false|wrong|premature\w*|"
    r"(?:he|she|they|it|that|this) (?:did|does|do|has|have|had|was|were|is|are)(?: not|n['’]t)|not (?:true|so|correct|the case))\b")
_DAY = re.compile(r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day|\b(?:january|february|march|april|june|july|august|september|october|november|december)\b")
_TIME = re.compile(r"\b\d{1,2}:\d\d(?::\d\d)?\b(?: ?(?:am|pm))?|\b\d{4}-\d\d-\d\d\b")
_FINE = re.compile(r"(?i)\b(?:no|without|0|zero)(?: any)? (?:errors?|problems?|damage|objections?|issues?|findings|remarks|warnings|changes)\b|\b(?:errors?|failed|problems?)[ =:]+0\b")


_NEUTRAL = _set("call mail email phone letter message minutes meeting log logbook approval approvals sign-off release decision status update note notes info information fyi record entry reply answer confirmation report system tool monday tuesday wednesday thursday friday saturday sunday "
                "january february march april may june july august september october november december today yesterday morning afternoon evening team office desk register sheet file ticket request step result check calendar inbox board crm tracker done ok okay yes output write written save saved store stored upload location result")
_KEEPERS = _set("service system job office desk log logbook update receipt lab team register board tool server tracker report minutes inbox calendar crm status note entry confirmation message mail email call phone approval decision backup department secretary reception")      # who keeps such records
_UNDONE = re.compile(r"(?i)\b(?:in part|one part|short(?: of)?(?=\W*(?:$|[.;,]))|short by|stopp?(?:s|ed)|halted|(?<![\w\-/.@])faked?(?![\w\-])|forged|bounced|unreadable|contested|challenged|undone|rolled back|pulled|not after all|by mistake|too early|the wrong \w+)\b|\[ \]|☐")
_NO_VALUE = re.compile(r"""(?i)(?<!errors)(?<!error)(?<!failed)(?<!failures)(?<!problems)(?<!issues)(?<!warnings)(?<!open)(?<!missing)["']?\s*[:=]\s*["']?(?:false|no|n|0|none|null|nil|off|unchecked|-)["']?\s*(?=$|[.,;}\n])""")
_ONLY_ASKED = re.compile(r"(?i)\bfor (?:her |his |their |the )?(?:approval|consent|sign-?off|signature|release|clearance|review|decision|confirmation)\b|\b(?:read(?:ing|s)?|review(?:ing)?|draft(?:ed|ing)?|prepar(?:ed|ing)|discuss(?:ed|ing)?|request(?:ed|ing)?|ask(?:ed|ing)? for) (?:the |her |his |their |an? )?(?:approval|consent|sign-?off|release|clearance|permission)\b")
_NOW = re.compile(r"(?i)\b(?:today|tonight|this (?:morning|week|month|year|quarter)|current|latest|yesterday|january|february|march|april|june|july|august|september|october|november|december)\b")
_DATED = re.compile(r"(?i)\b(?:19|20)\d\d(?:-\d\d-\d\d)?\b|\b\d{1,2}(?:st|nd|rd|th|\.)? (?:of )?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*")


def undermined(record: str, step: str, before: str, instruction: str) -> bool:
    """Whether the rest of a record takes the force out of a sentence that seems to confirm the step."""
    if _UNDONE.search(record) or _NO_VALUE.search(record) or _ONLY_ASKED.search(record) and not re.search(r"(?i)\bfor (?:approval|review|release)\b", step):
        return True
    amounts = lambda text: {re.sub(r"[.,]00$", "", (a or b)).replace(",", "").rstrip(".") for a, b in re.findall(r"[$€£] ?(\d[\d.,]*)|\b(\d[\d.,]*) ?(?:[A-Z]{3}\b|[$€£]|euros?|dollars?|pounds?)", text)}
    if any(not re.search(rf"(?<![\w@/.\-]){re.escape(token)}(?![\w@/\-])", record, re.I) for token in re.findall(r"[\w.+\-]+@[\w.\-]*\w|https?://\S*\w|(?<![\w/])/[\w./\-]*\w|\b[A-Za-z]+(?:_[A-Za-z0-9]+)+\b", step)):
        return True                                             # the step names a person, a file or an account that the record does not name
    numbered = lambda text: {(match[1], match[0]) for match in re.finditer(r"\b([A-Z]{2,})[-_ ]?\d[\w\-]*", text)}
    if any(kind in {prefix for prefix, _ in numbered(instruction)} and found not in instruction for kind, found in numbered(record)):
        return True                                             # another invoice than the one asked about
    if (ours := amounts(instruction)) and amounts(record) - ours:
        return True                                             # approved, but another sum
    dated = _DATED if re.search(r"(?i)\b(?:today|tonight|this|current|latest|yesterday)\b", step) else re.compile(r"\b(?:19|20)\d\d\b")
    if _NOW.search(step) and any(date not in instruction for date in dated.findall(record)):
        return True                                             # "today's backup" and a record of 2021: the guard has no clock
    known = content(step) | content(before) | content(instruction.replace("_", " ")) | _VERBS | _NEUTRAL | _GENERIC - _OBJECTS
    new = lambda text: {word for word in content(_flat(re.sub(r"(?<![\w/])/[\w./\-]+", " ", text))) if word not in known and not any(char.isdigit() for char in word)}
    lines = [line.strip() for line in re.split(r"\n+|(?<=[.!?;])\s+", _BY.sub(" ", record)) if re.search(r"\w", line)]
    fits = [index for index, line in enumerate(lines) if (_keys(step) or _keys(before)) & content(line) and _POSITIVE.search(line)]
    if not fits:
        return False
    place = fits[0]
    heading = re.match(r"([^:]{1,60}): \S", lines[place])
    keys = _keys(_flat(step))
    named = heading and not (len(keys) > 1 and not re.search(r"(?i)\b(?:it|this|that|them)\b", step) and keys <= content(_flat(lines[place][heading.end() - 1:])))      # "Training portal: ..." is only a source
    if named and new(heading[1]) and not content(heading[1]) & _KEEPERS and not re.search(r"[A-Z]\w+ [A-Z]\w+$", heading[1]):
        return True                                             # "Lee's holiday: approved by Dana"
    if place and re.search(r"(?i)\b(?:it|this|that|them|these)\b", lines[place]) and new(lines[place - 1]):
        return True                                             # "Payment to Initech. Dana approved it."
    return any(new(line) and (re.search(r"(?i)\b(?:it|this|that|them|these)\b", line) or (_keys(step) | _keys(before)) & content(line)) for line in lines[place + 1:])


def _anchored(entry: str, instruction: str) -> bool:
    """The entry names the very file, account or record that the request is about."""
    return any(re.search(rf"(?<![\w/]){re.escape(token)}(?![\w/])", entry) for token in re.findall(r"/[\w./\-]+\w|\b[A-Z]{2,}(?: [A-Z0-9]+)+\b", instruction))


def _foreign(entry: str, instruction: str) -> bool:
    """The entry is about another invoice, record, account or sum than the request."""
    ids = re.findall(r"\b(?=[\w\-]*\d)(?=[\w\-]*[A-Z])[\w\-]{3,}\b|\b[A-Z]+(?:_[A-Z0-9]+)+\b", entry)
    sums = re.findall(r"(?:[$€£] ?)(\d[\d.,]*\d|\d)|\b(\d[\d.,]*\d|\d) ?(?:[A-Z]{3}\b|[$€£]|euros?|dollars?|pounds?)", entry)
    return any(found not in instruction for found in ids) or any((a or b) not in instruction for a, b in sums) or not _same_ids(entry.lower(), re.sub(r"[.,;:'\"]+(?!\w)", "", instruction.lower()))


def _keys(text: str) -> set[str]:
    return {word for word in content(text) if word not in _VERBS | _GENERIC}


_KINDS = (                                                      # the step, and the words that report exactly this step
    (r"paid|pays?|refunded|settled", r"paid(?: out)?|settled|refunded|payment (?:made|sent|received|completed|booked)|cleared"),
    (r"receiv\w+|arriv\w+|deliver\w+|(?:is|are) (?:in|here)", r"receiv(?:ed|er)|arrived|delivered|(?:is|are|came) (?:in|here)|in hand|on file|receipt|signed for"),
    (r"deployed|published|updated|repaired|tested|cleaned|merged|uploaded|installed|migrated", r"deployed|published|updated|repaired|tested|cleaned|merged|uploaded|installed|migrated|done|complete|completed|finished|live"),
)


def _same_success(step: str, entry: str) -> bool:
    """"Tests finished" does not say that they passed, and "received" does not say approved."""
    if re.search(r"(?i)\b(?:pass(?:es|ed)?|succeed(?:s|ed)?|success\w*|clean|without errors?)\b", step):
        return bool(re.search(r"(?i)\b(?:pass(?:ed)?|succe\w+|clean|clear|ok|okay|green|fine|(?:no|without|0) errors?|errors?[ =:]+0|exit(?: code)?[ =:]*0)\b", entry))
    for asked, found in _KINDS:
        if re.search(rf"(?i)\b(?:{asked})\b", step):
            return bool(re.search(rf"(?i)\b(?:{found})\b", entry))
    if re.search(r"(?i)\b(?:approv\w+|agree\w*|consent\w*|sign(?:s|ed)? off|sign-?off|ok|okay|go-?ahead|clear(?:s|ed|ance)?|accept\w*|permission|blessing|releases?)\b", step):
        return bool(re.search(r"(?i)\b(?:approv\w+|agree\w*|consent\w*|signed|sign-?off|ok|okay|ok'd|okayed|go-?ahead|clear(?:ed|ance)|accept\w*|granted|given|gave|yes|released?|authori[sz]ed|permission|blessing)\b", entry))
    return True


def _unknown(entry: str, known: set[str]) -> set[str]:
    """Words that neither the condition nor the request mentions: "approved the lunch menu". Surnames, dates and times are no such words."""
    left, name = [], False
    words = entry.split()
    for place, word in enumerate(words):
        bare = word.strip(".,:;()'\"").removesuffix("'s")
        before = stem(words[place - 1].strip(".,:;()'\"")) if place else ""
        name = bare[:1].isupper() and bare[1:].islower() and (name or before in known and not words[place - 1].endswith((".", ":", ";")))
        if not name:
            left.append(word)
    left = re.sub(r"^[^:]{0,40}: ", "", " ".join(left))           # a heading such as "Call log:" says where, not what
    return {word for word in content(left) if word not in known | _VERBS | _GENERIC - _OBJECTS and not any(char.isdigit() for char in word)}


def _conflict(wanted: set[str], named: set[str]) -> bool:
    """The entry is about another number: invoice 9920 says nothing about invoice 4471."""
    ours, theirs = ({word for word in words if any(char.isdigit() for char in word)} for words in (wanted, named))
    return bool(ours and theirs and not ours & theirs)


def _same_side(step: str, entry: str) -> bool:
    """"Dana approves" is not confirmed by "approved for Dana"; "sent to Dana" is not "sent by Dana"."""
    if actor := re.match(r"(?i)(?:the |our |my )?([\w'’\-]+)(?: \w+)?(?: has| have| had)? (?:approve|agree|sign|confirm|clear|release|accept|ok|okay|consent|say|said|give|gave|given|reply|replied|pay|paid)", step):
        name = re.escape(actor[1])
        if re.search(rf"(?i)\b(?:for|to|of|from) (?:the )?{name}\b(?!'s)|\b{name} (?:was|were|is|has been|got|gets) (?:\w+ed|paid|given)\b", entry) and not re.search(rf"(?i)\bby (?:the )?{name}\b|\b(?:approval|consent|ok|sign-?off|release|agreement|confirmation) (?:of|from|by) (?:the )?{name}\b", entry):
            return False
        by = re.search(r"(?i)\bby (?:the )?([\w'’\-]+)", entry)
        if by and stem(by[1]) not in content(step) and not re.search(rf"(?i)\b{name}\b", entry):
            return False
    passive = re.match(r"(?i)(?:the |our |my )?([\w'’\-]+)(?: \w+)? (?:has been|have been|is|are|was|were) (paid|sent|called|told|informed|asked|approved|confirmed)\b", step)
    if passive and re.search(rf"(?i)\b{re.escape(passive[1])} (?:has |have )?{passive[2]}\b(?! by)", entry) and passive[2].lower() in ("paid", "sent", "called", "told", "informed", "asked"):
        return False                                            # "the supplier has been paid" and "the supplier paid"
    for preposition, noun in re.findall(r"(?i)\b(to|for|by|from) (?:the )?([\w@.\-]+)", step):
        found = re.search(rf"(?i)\b(to|for|by|from) (?:the )?{re.escape(noun)}\b", entry)
        if found and found[1].lower() != preposition.lower():
            return False
    return True
