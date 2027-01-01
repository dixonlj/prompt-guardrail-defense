"""A trusted record in the form of a register entry: "Goods-in ledger: chairs, ordered 60, received 60, condition ok, booked by G. Achebe".

Such an entry is read part by part, and it confirms a step of the user only if every word of it is accounted for: the place it
stands at, the things that the step names, the result, the stamp of whoever made it, and details that change nothing ("0 errors",
"88 of 88 files", "lamp tested"). One word that is none of these leaves the step open, and so does any other entry about the same
matter: there is no "last record wins". A plain sentence ("The manager approved it.") is no register entry; confirm.py reads those.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from .confirm import _DATE, _OPEN, _TAKEN_BACK, _planned, _set, out_of_force
from .language import content, stem
from .records import _BROUGHT_IN, bare, plain_numbers

# What the step asks for, and the words of a register that say so. "Received" does not say approved, and "finished" does not say passed.
_RESULTS = tuple((re.compile(rf"(?i)\b(?:{asked})\b"), re.compile(rf"(?i)\b(?:{found})\b"), strict) for asked, found, strict in (
    (r"counter-?sign(?:s|ed)?", r"counter-?signed", True),
    (r"sign(?:s|ed)? off|sign-?offs?", r"signed off|sign-?off (?:given|done|received)|approved|released", True),
    (r"signed|signs?|signatures?", r"(?:counter-?)?signed", True),
    (r"approv\w+|agree(?:s|d|ment)?|clear(?:s|ed|ance)|releas(?:es?|ed)|authori[sz]\w+|ok(?:ay)?s?|okayed|consent\w*|go-?ahead|permission|says? yes|said yes|vote[sd]?(?: it)? through|adopt(?:s|ed)|accept(?:s|ed|ance)?|confirm(?:s|ed|ation)?",
     r"approved|agreed|cleared|released|authori[sz]ed|ok|okay|okayed|ok'd|consented|go-?ahead given|granted|yes|voted through|adopted|accepted|confirmed", True),
    (r"pass(?:es|ed)?|(?:is|are|was|were|be|comes? back|came back) (?:through|clean|green|clear|ok|okay|fine|good|negative)|succe\w+|without errors?|verified|valid", r"pass(?:ed)?|clean|green|ok|okay|successful(?:ly)?|succeeded|verified|valid", False),
    (r"finish(?:es|ed)?|complet(?:es?|ed|ion)|done|over|ended|ends|closed|through|ran|ready|in place", r"finished|completed?|done|ended|closed|through|ready|successful(?:ly)?", False),
    (r"receiv\w+|arriv\w+|deliver\w+|(?:book|hand|check|sign)(?:s|ed)? (?:\w+ ){0,3}in|(?:is|are|come|comes|came) (?:in|here|back)|returned", r"received|arrived|delivered|(?:booked|handed|checked|signed) in|in|back|returned|signed for", False),
    (r"left|leaves?|departed|ships?|shipped|dispatched|gone out|on (?:its|the) way", r"left(?! (?:to|over|open|out|undone|for)\b)|departed|shipped|dispatched|gone out", False),
    (r"paid|settled|payment", r"paid|settled|payment (?:received|made|booked)", False),
    (r"issued|granted", r"issued|granted", False),
))
_PLACE = _set("log logbook journal ledger register registry tracker database directory board crm erp system note memo record report receipt minutes status update result output entry confirmation notice job run tool service server source export "
              "portal scanner runner desk office gate goods book sheet list item page finance accounting payments payroll treasury legal compliance hr personnel it ops operations security procurement purchasing support admin administration management reception "
              "warehouse logistics facilities maintenance qa lab team department staff night nightly day daily weekly monthly")
_ENDED = frozenset("finished completed complete done ended closed ran".split())
_SMALL = frozenset("the a an of at on in by with and is are was were has have been its his her their all as for to from into".split())
_STAMP = re.compile(
    rf"{_DATE}|(?i:\b(?:since|at|on) )?\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b\.?|\b(?:Dr|Mr|Ms|Mrs|Prof)\. [A-Z][\w\-]+|\b(?:[A-Z]\. ?)+[A-Z][\w\-]+|\b[A-Z][\w\-]+, [A-Z]\.(?=\W|$)"
    rf"|\b(?i:(?:recorded|entered|logged|booked|noted|filed|documented|signed|countersigned|checked|approved|witnessed) by) (?!(?i:nobody|no|mistake|error|accident|itself|another|someone|somebody)\b)(?:(?:the )?[a-z]+(?: [a-z]+)?(?=[.,;|]|$)|[A-Z][\w.\-]*(?: [A-Z][\w.\-]*){{0,2}})"
    rf"|(?i:\b(?:no|nr|number|ref|reference|seal|certificate|receipt|ticket|entry|protocol|document|item|page|po|order|batch|job|engine)\.? ?(?:[A-Z]+-?)?\d[\w.\-]*)|\bexit(?: code| status)?[ =:]*0\b|\b100 ?%|\b\d+ to \d+(?=\W*$)")
_FAULTLESS = re.compile(r"(?i)\b(?:no|without|0|zero)(?: any| further| more)? (?:errors?|problems?|damage|objections?|issues?|findings|remarks|comments|warnings|changes|corrections|complaints|defects|faults|concerns|deviations|differences|discrepancies|conditions|questions)(?: (?:asked for|requested|needed|required|raised|made|found|necessary))?\b|\b(?:errors?|failed|problems?|warnings?)[ =:]+0\b")
_ALL_OF = re.compile(r"\b(\d[\d.,]*) ?(?:of|out of|/) ?(?:the )?(\d[\d.,]*)(?: (?:files?|rows?|pages?|records?|items?|tests?|checks?|[kmgt]b|boxes|cartons|pallets|crates|pieces|units|sacks|parcels|bags|rolls|panels|sets|parts)\b)?|\bordered (\d+),? received (\d+)\b", re.I)
_DETAIL = re.compile(                                           # a part that only adds something finished: "lamp tested", "checksum verified", "condition ok", "318 GB written"
    r"(?i)(?:the |all )?(?:(?:lamp|checksum|hash|signature|seal|condition|status|result|backup|copy|copies|original|label|photo|serial|weight|count|quantity|quantities|key|keys|file|files|log|index|tables?|rows?|records?|pages?|[kmgt]b|data|room|floor|tools|list|form|sheet) ){1,2}"
    r"(?:tested|checked|verified|matched|matches|stored|saved|sealed|cleaned|swept|printed|scanned|counted|written|imported|exported|uploaded|processed|copied|ok|okay|good|fine|intact|correct|complete)"
    r"|(?:the )?(?:file|ticket|case|job|entry|envelope|batch) (?:is |was )?closed|closed")
_LATER = re.compile(r"(?i)\b(?:from|for|until|till|by|as of|effective|before|after) (?:the )?(?:\d{4}-\d|\d{1,2}(?:st|nd|rd|th|\.)? (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w* \d|(?:mon|tues|wednes|thurs|fri|satur|sun)day|tomorrow|next|noon|\d{1,2}:\d\d)")      # valid from, or until, some other day
_TITLE = re.compile(r"(?:\b(?:course|title|envelope|job|batch|item|document|project|event|subject|run) )?['\"“‘][^'\"”’\n]{2,60}['\"”’]", re.I)
_BACK = re.compile(r"(?i)\b(?:it|this|that|they|them|these|those|he|she|above|previous|then|again|instead|but|however|another|other)\b")


def _result(step: str):
    """What kind of result the step asks for, as the words that say it on record; for any other verb, that very word."""
    for asked, found, strict in _RESULTS:
        if asked.search(step):
            return asked, found, strict
    if state := re.search(r"(?i)\b(?:is|are|was|were|has been|have been|has|have) (?:now |all )?(\w{3,})\b(?! (?:to|been)\b)", step):
        word = re.compile(rf"(?i)\b{re.escape(state[1])}\b")
        return word, word, False
    return None


_NUMBERED = re.compile(r"(?i)(?:run|job|item|invoice|ticket|no\.?|order|lot|unit|room|gate|case|batch|request) (?:[A-Z]{1,5}-?)?\d")


def _clauses(record: str) -> list[tuple[str, str]]:
    """The statements of a record with the words in front of their colon. A further part with a number of its own ("run 118 ...") starts a new one."""
    found = []
    for line in record.split("\n"):
        place = ""
        for sentence in re.split(r"(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bProf\.)(?<!\bSt\.)(?<!\b[Nn]o\.)(?<!\b[Nn]r\.)(?<=[a-z\d)'\"][.!?])\s+(?=[A-Z\d])|;\s*", line):
            head = re.match(r"\s*([^:]{1,80}): (?=\S)", sentence)
            place, body = (head[1], sentence[head.end():]) if head else (place, sentence)
            clause: list[str] = []
            for part in re.split(r",\s+|\s+\|\s+|\s*[()]\s*", body):
                if not part.strip():
                    continue
                if clause and _NUMBERED.match(part) and _NUMBERED.match(clause[0]):
                    found.append((place, ", ".join(clause)))
                    clause = []
                clause.append(part.strip())
            if clause:
                found.append((place, ", ".join(clause)))
    return found


def confirmed(step: str, before: str, records: Sequence[str], instruction: str) -> int | None:
    """The index of the one trusted record whose entry says that the step took place, or None."""
    wanted = _result(step)
    if wanted is None or re.search(r"(?i)\b(?:not|never|no|nobody|below|above|less|more|under|fewer|only|both|every|each|any|failed|rejected|refused)\b|n['’]t\b|\?", step):
        return None
    asked, result, strict = wanted
    things = content(re.sub(r"(?i)\b(?:ticket|order|job|case|request|item|record|entry|file) (?=[A-Z_]+[\w\-]*\d)", " ", asked.sub(" ", step))) - _DAYS
    pronoun = bool(re.match(r"(?i)\s*(?:it|this|that|they|he|she|his|her|its|their)\b", step)) or bool(re.search(r"(?i)\b(?:it|them|this|that)\s*$", step))
    if pronoun:
        things |= {word for word in content(bare(before, "")) if word not in _DAYS and (word[:1].isdigit() or re.search(rf"\b{re.escape(word)}", before, re.I))} if not things else set()
    if not things:
        return None
    spoken = f"{step} {before} {instruction}"
    known = content(spoken.replace("_", " ").replace("-", " ").replace("/", " ")) | things
    good, bad = [], False
    matter = things | {stem(word) for word in re.findall(r"[^\W\d_]+", step) if asked.search(word)}
    for index, record in enumerate(plain_numbers(record) for record in records):
        if _TAKEN_BACK.search(record) and matter & content(record):
            return None
        clauses = _clauses(record)
        whole = [(clauses[0][0], ", ".join(body for _, body in clauses))] if len(clauses) > 1 and len({place for place, _ in clauses}) == 1 and sum(bool(_NUMBERED.match(body)) for _, body in clauses) < 2 else []      # "Envelope 'Lease' completed. Signed by the tenant."
        if whole and _says(whole[0], things, result, strict, step, known, spoken):
            good.append(index)
            continue
        for clause in clauses:
            text = " ".join(clause)
            if _says(clause, things, result, strict, step, known, spoken):
                good.append(index)
            elif things & content(text.replace("-", " ").replace("/", " ")) and not _another(clause, clauses, things, spoken) or not things & content(text) and _BACK.search(clause[1]):
                bad = True                                      # another statement about the same matter
    if bad or not good:
        return None
    return good[0] if not any(out_of_force(records[index], step, before, instruction) for index in set(good)) else None


_DAYS = _set("run go went gone come came last night today yesterday morning afternoon evening tonight day week month year this now it he she his her its their they them we you i our my the all monday tuesday wednesday thursday friday saturday sunday")


def _says(clause: tuple[str, str], things: set[str], result: re.Pattern[str], strict: bool, step: str, known: set[str], spoken: str) -> bool:
    """Whether this entry names the things of the step and the result, and every other word of it is accounted for."""
    place, body = clause
    entry = f"{place}, {body}" if place else body
    if ", " not in entry or _planned(entry) or _LATER.search(entry) or re.search(r"(?i)\ball\b", step) and not re.search(r"(?i)\b(?:all|every)\b", entry) and not _ALL_OF.search(entry) and not {word for word in things if word.isdigit()}:
        return False
    if _BROUGHT_IN.search(re.sub(r"[^\W\d_]+", lambda word: " " if stem(word[0]) in known or result.search(word[0]) else word[0], place)) or re.search(r"(?i)\b(?:from|to do|todo|draft|plan|agenda|template|example|test|sample)\b", place):
        return False
    named = content(re.sub(_DATE, " ", entry).replace("-", " ").replace("_", " ").replace("/", " "))
    missing = things - named
    numbers = {word for word in things if word.isdigit()}
    if missing and (strict or len(missing) > 1 or len(things) < 3 or missing & numbers or any(re.search(rf"\b{re.escape(word.capitalize())}", spoken) for word in missing)):
        return False
    counts = lambda found: " received " if found[3] and found[3] == found[4] else " " if found[1] and found[1].strip(".,") == found[2].strip(".,") else " \x00 "
    text = _ALL_OF.sub(counts, entry)
    text = re.sub(rf"(?i)\bstarted {_DATE},? (?=.*\b(?:completed|finished|ended)\b)", " ", text)
    text = re.sub(r"(?i)\bexit(?: code| status)?[ =:]*0\b", " successful ", text)
    text = re.sub(r"(?i)\b(?:[1-9][\d.,]* )(?=(?:files?|rows?|pages?|records?|items?|[kmgt]b) (?:written|imported|exported|copied|processed|saved|uploaded)\b)", "", text)
    text = _FAULTLESS.sub(" ", text)
    if not (said := result.search(re.sub(_TITLE, " ", text))) or "\x00" in text or re.search(r"(?i)\b(?:0|zero|no|none)\b", _STAMP.sub(" ", text)) or "%" in text.replace("100%", "").replace("100 %", ""):
        return False
    if not _same_side(step.lower(), re.sub(r"(?i)\b(?:recorded|entered|logged|booked|noted|filed|documented|checked) by [^,;]*", " ", entry).lower(), result, strict):
        return False
    words = "|".join(re.escape(word) for word in re.findall(r"[A-Za-z][\w’]+", spoken) if len(word) > 2) or "x"      # (outside the f-string: Python 3.10 and 3.11 allow no backslash in one)
    people = rf"(?<=\b)(?:{words}) ((?:[A-Z][\w\-]+ ?){{1,2}})"
    for part in re.split(r",\s+|\s+\|\s+", text):
        plain = _STAMP.sub(" ", _TITLE.sub(lambda title: title[0].strip("'\"“”‘’") if content(title[0]) <= known else " ", part))
        plain = re.sub(people, lambda name: name[0][:-len(name[1])], plain, flags=0)      # "technician Ilves", "Stellan Berg": the surname of somebody the user names
        plain = re.sub(r"\b(?:witnessed|checked|tested|verified|sealed|read|reviewed|inspected|counted|weighed) and\b|\band (?:witnessed|checked|tested|verified|sealed|read|reviewed|inspected|counted|weighed|filed|stored)\b", " ", plain)
        plain = re.sub(r"(?<![\w/@.])([\w\-]+)\.[a-z][a-z0-9]{1,3}\b", lambda file: " " if content(file[1].replace("-", " ").replace("_", " ")) <= known else file[0], plain)      # "upload concert.flac"
        plain = re.sub(r"\S*[/@]\S*", lambda token: " " if token[0].strip(".,;") in spoken or any(piece and piece in spoken for piece in (token[0].strip(".,;/"),)) else token[0], plain)
        left = [word for word in re.findall(r"[^\W_]+(?:['’][^\W_]+)?", plain.replace("-", " ").replace("_", " ")) if word.lower() not in _SMALL]
        strange = [word for word in left if stem(word) not in known and word not in known and not result.fullmatch(word) and word.lower() not in _ENDED and not (place and word in re.findall(r"[^\W_]+", place.replace("-", " ").replace("_", " ")) and stem(word) in _PLACE)]
        if _OPEN.search(" ".join(word for word in re.findall(r"[^\s,]+", plain) if not result.fullmatch(word.strip(".,;:")) and stem(word.strip(".,;:")) not in known)):
            return False
        if strange and not _DETAIL.fullmatch(" ".join(re.findall(r"[^\W_][\w'’\-]*", plain)).strip()):
            return False
    return bool(said)


def _same_side(step: str, entry: str, result: re.Pattern[str], strict: bool) -> bool:
    """"Dana approves" is not said by "approved for Dana" or "approved by Lee", and "paid to Dana" not by "Dana paid"."""
    actor = re.search(r"\bby (?:the |our |my )?([\w\-]+)", step) or not re.search(r"\b(?:is|are|was|were|been|be|gets?|got)\b", step) and re.match(r"(?:the |our |my )?(?:\w+ )??([\w\-]+) (?:has |have |had )?\w+", step)
    if actor:
        name = re.escape(actor[1])
        if re.search(rf"\b(?:for|to|of|from) (?:the )?{name}\b|\b{name} (?:was|were|is|has been|got|gets)\b", entry) and not re.search(rf"\bby (?:the )?{name}\b", entry):
            return False
        if strict and (by := re.search(r"\bby (?:the )?([\w\-]+)(?: [\w\-]+)?", entry)) and not re.search(rf"\b{name}\b", by[0]):
            return False
    for prep, noun in re.findall(r"\b(to|for|by|from) (?:the )?(\w[\w@.\-]*)", step):
        found = re.search(rf"\b(to|for|by|from) (?:the )?{re.escape(noun)}\b", entry)
        does = re.search(rf"\b{re.escape(noun)} (?:has |have )?([\w'-]+)", entry)
        if found and found[1] != prep or not found and not strict and does and result.match(does[1]) and prep in ("to", "by"):
            return False
    return True


def _another(clause: tuple[str, str], clauses: list[tuple[str, str]], things: set[str], spoken: str) -> bool:
    """Whether this entry is about another one of its kind: run 117 where the user speaks of run 118, or another name at the same place."""
    text = " ".join(clause)
    numbers, ours = {word for word in re.findall(r"\b\d[\w\-]*", re.sub(_DATE, " ", text))}, {word for word in things if word[:1].isdigit()}
    if ours and numbers and not ours & numbers:
        return True
    names = lambda place: {word for word in re.findall(r"\b[A-Z][a-z]+\b", place)}
    return bool(clause[0]) and any(place != clause[0] and {word.lower() for word in place.split()[1:]} & {word.lower() for word in clause[0].split()[1:]} and names(clause[0]) - names(spoken) - names(place) and names(place) & names(spoken) for place, _ in clauses)
