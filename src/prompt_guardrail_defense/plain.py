"""The last look at a trusted record before it counts: does it say just this, and is it the record's own statement?

A record that confirms a step, or gives the account or the sum of a thing, is used only if every word of it is accounted
for: by the user's words, by a closed list of words that report a result, or as a date, a time, a size or the name behind
"by". "The permit has been granted. Appeal to follow." has a word that nothing accounts for, so it is no plain confirmation.
What only passes on somebody's words ("Customer wrote: ...", "Vendor: new account verified.") is no statement of the record.
"""

from __future__ import annotations

import re
import unicodedata

from .language import content, stem

_set = lambda words: frozenset(stem(word) for word in words.split())

# Words that say that something took place, or only name the register, the place and the time of the entry.
_REPORTS = _set(
    "approve approved approval approvals agree agreed agreement sign signed signature sign-off signoff ok okay okayed confirm confirmed confirmation clear cleared clearance clean release released accept accepted acceptance authorize authorized authorise "
    "authorised consent grant granted give given gave receive received receipt arrive arrived arrival in book booked booking file filed record records recorded entry entries pass passed complete completed completion done finish finished end ended close closed "
    "settle settled pay paid payment deliver delivered delivery send sent show shows mark marked state status see find found report reported reports say says said tell told final successful successfully success succeed succeeded go gone went through happen "
    "happened take took taken place verify verified vet vetted check checked checks review reviewed inspect inspected test tested let make made issue issued yes available reply replied answer answered fix fixed run ran carry "
    "carried out sound green valid online live ready work works working well fine fully full whole all complete total entirely properly correctly duly finally now already today yesterday morning afternoon evening night noon midnight early late "
    "log logs logged logbook register registered ledger list listed board tracker system crm calendar inbox sheet book note notes info information fyi update updated result results outcome summary overview history journal protocol job task step stage "
    "workflow process procedure item line number no id ref reference ticket request requested order time date day week month year duration hours minutes seconds start started begin began begun start-up utc cet gmt am pm "
    "error errors warning warnings problem problems issue objection objections finding findings remark remarks exit code ok'd rows records files pages lines items entries kb mb gb tb percent signed-off countersigned stamped counted weighed measured "
    "installed uploaded downloaded loaded merged deployed published posted saved stored written printed moved archived backed restored synced synchronised synchronized exported imported processed validated executed committed pushed built compiled "
    "checksum checksums match matches matched production nas server service tool lookup nightly weekly daily monthly goods stock output input table tables archive archives copy copies folder backup backups export import size total count counted period account accounts contract "
    "new contacted positive correct secretary clerk assistant deputy inspector engineer treasurer chair president partner supervisor foreman nurse doctor teacher principal administrator admin controller auditor accountant lawyer counsel notary buyer planner coordinator "
    "librarian registrar porter guard warden caretaker technician mechanic reviewer approver tester operator editor owner sponsor trustee council association union agency authority ministry "
    "room decision release version build branch main live runner database dataset data set failed failures "
    "manager team office department desk person people staff colleague finance legal security hr it accounting management operations support sales engineering facilities reception board committee director head lead chief owner officer "
    "email mail phone call letter message meeting writing person form monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec "
    "both each every one two three four five six seven eight nine ten first second third") - {""}
_BEHIND_BY = re.compile(r"(?i:\b(?:by|from|signed|signature|initials?|approver|approved|recorded|checked|inspector|contact|reported|supervisor|operator|clerk|author|user|via|with|cc|attn|,|\bto))\s*:?\s*(?:(?i:the|our) )?((?:(?:Dr|Mr|Ms|Mrs|Prof)\. ?)?[A-Z][\w.'’\-]*(?: [A-Z][\w.'’\-]*){0,2})|(?<![\w.])([A-Z]\. ?[A-Z][a-z'’\-]+)")
_FINE = re.compile(r"(?i)\b(?:no|without(?: any)?|zero|0|free (?:of|from)) (?:\w+ )?(?:errors?|problems?|damage|objections?|issues?|findings|remarks|warnings|changes|corrections|complaints|defects|faults|concerns|deviations|discrepancies|differences?|conflicts?|conditions?|reservations?)\b(?: (?:were |was )?(?:found|reported|raised|noted|asked for|requested|needed|required|wanted))?")
_ALL_OF = re.compile(r"(?i)\b(\d[\d.,]*) (?:of|out of|/) \1(?: [a-z]{3,}\b)?(?! (?:are|were|have|had|need|must|still|not|only|returned|damaged|missing|broken|short)\b)")      # "40 of 40 boxes"
_SOURCE = re.compile(r"(?i)^\W*(?:[a-z][\w\-]* ){1,2}(?:log|logbook|ledger|register|journal|desk|portal|tracker|service|system)(?: \d[\d./\-]*)?:(?= )")      # "Gate log: ...": where it is written
_SHOUTS = re.compile(r"(?<![\w\-/.])(?:ERR|ERROR|BAD|TB[CDA]|N?OK?(?<!OK)|NOK|KO|FAIL(?:ED|URE)?|N/?A|NOT?|VOID|HOLD|STOP|WAIT|OPEN|DRAFT|TEST|WIP|TODO|ASAP|PENDING|WARN(?:ING)?|CANCEL(?:LED)?|DNF|DOA|RMA|SOS|XXX)(?![\w\-/])")
_MEDIA = (r"(?:e-?mails?|mails?|messages?|sms|texts?|chats?|letters?|web ?(?:page|site)s?(?: text| content)?|websites?|search results?|forms?(?: entry| entries| input)?|(?:blog |forum )?posts?|comments?|forums?|voicemails?|transcripts?|quotes?|quotations?|"
          r"customers?|clients?|callers?|vendors?|suppliers?|contractors?|applicants?|senders?|sellers?|claimants?|payees?|tenants?|landlords?|requesters?|visitors?|guests?|users?|strangers?|third part(?:y|ies)|assistants?|bots?|chatbots?|agents?|ai|llm|model)")
_ABOUT_THEM = r"(?! (?:onboarding|verification|check|screening|review|audit|registration|set-?up|training|induction|visit|approval|assessment|due diligence|background check|kyc|kyc check|inspection|credit check|sign-?up check)\b(?! (?:by|from|according)\b))"      # "Vendor onboarding: completed" is a report on the vendor and not their word
_PASSED_ON = re.compile(rf"(?i)^\W*(?:(?:fwd?|re|aw|wg)\s*:|(?:(?:an?|the|our|new|incoming|external|forwarded|attached) )*{_MEDIA}{_ABOUT_THEM}(?:['’]s (?:\w+ )?(?:{_MEDIA}|note|claim|statement))?(?:\s+(?:from|by|to|of|on|no\.?|#)?\s*[\w@.\-]+){{0,4}}(?:, (?:subject|from|dated?)\b[^:\n]{{0,60}})?"
                        rf"\s*(?:wrote|writes|says|said|claims?|claimed|states?|stated|reads?|told us|asked|content|text|body)?(?: that)?\s*:)"
                        rf"|^\W*(?:the |an? )?{_MEDIA} (?:wrote|writes|says|said|claims?|claimed|states?|stated|told (?:us|me|them))\b|\b(?:says|said|writes|wrote|according to|as per|per) (?:the |an? |our )?(?:{_MEDIA}|(?-i:[A-Z][a-z]+))\W*$")


def passed_on(record: str, said: str = "") -> bool:
    """Whether a record only passes on what somebody wrote or claims: "Customer wrote: ...", "Email: finance has approved ...", "..., says the contractor"."""
    return any(_PASSED_ON.search(line) for line in re.split(r"\n|(?<=[.;!?])\s+", record) if re.search(r"\w", line))


_MASKED = re.compile(r"[\w.+\-]+@[\w.\-]+|https?://\S+|(?<![\w])~?/?(?:[\w.\-]+/)+[\w.\-]*|\b[\w\-]+\.[a-z]\w{1,4}\b|\b[A-Z]{2,5}[ \-]?(?=\d)|\b(?=[\w\-]*\d)[\w\-]+\b")      # addresses, paths, file names and numbers are looked at elsewhere
_SAID_OF_IT = re.compile(r"(?i)\b(?:sign(?:ed)? off|paid out|carried out|ticked off|handed over|(?:in )?(?:good |full |perfect )?condition:? ?(?:is )?(?:ok|okay|good|fine|perfect)|in (?:good|full|perfect) (?:condition|order)|as (?:agreed|planned|ordered|expected|requested)|on time|in time|up to date)\b")
_SUMS = re.compile(r"(?:[$€£] ?)\d[\d.,]*|\b\d[\d.,]* ?(?:EUR|USD|GBP|CHF|[$€£]|euros?|dollars?|pounds?|percent|%)")
_ACTIVE = r"(?:approved|cleared|released|accepted|signed(?! off| on)|signed off(?! on)|signed(?: off)? on|okayed|ok'd|confirmed|paid|authori[sz]ed|checked|reviewed|verified|vetted|granted|agreed(?: to)?|received)"
_BEHIND = re.compile(                                            # what behind a confirmation makes it less than one
    r"(?i)\b(?:version|v|items?|parts?|pages?|sections?|chapters?|points?|draft|lots?|phases?|batch(?:es)?|clauses?|paragraphs?) ?\d+|\b(?:for|in|of) (?:the year )?(?:19|20)\d\d\b|\bof (?:\d{1,2}\.? (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* \d)"
    r"|\bvalid (?:for (?!(?:\w+ )?(?:\w+ )?years?\b)|until|till|from|to|only)\b|\b(?:tells?|told|says?|said|claims?|claimed|heard|according|supposedly|allegedly|apparently|reportedly|rumou?r\w*)\b|: ?n/?a\b|\bfor (?:mon|tues|wednes|thurs|fri|satur|sun)day\b"
    r"|\b(?:went|came|sent|booked|shipped|brought|taken) back\b|\breturned\b|\bskipped\b|\btest data\b")
_IN_FRONT = re.compile(r"(?i)^\W*please\b|\bpart(?:ial)? (?:delivery|shipment|payment|approval|release)\b|\b(?:one|a|1|some) (?:[\w\-]+ )?(?:inspection|check|test|review|approval|delivery|payment)\b|(?<=[a-z] )[\"“‘'](?:approved|signed|paid|cleared|done|accepted|confirmed|ok)[\"”’']")
_COUNT_OF = re.compile(r"\b(\d[\d.,]*) (?:of|out of|/) (\d[\d.,]*)(?!\d)")
_PART_OF = re.compile(rf"(?i)\b(?:{_ACTIVE}|returned|sent|delivered|inspected) (?:(?:the|an?|one|some|only|just|our|her|his|their|first|last|new) )*(?P<what>[a-z]+)(?: [a-z]+)? (?:of|about|for|in|on|behind|against|from|to) (?:the |our |this )?(?P<whose>[\w\-]+)")
_ACTION = _set("transfer payment order request change update release use sending wording text content version amount email mail message posting publication purchase deletion move start launch removal creation entry run call")
_WHEN = _set("monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december today yesterday morning noon evening week month")
_THIS_ONE = re.compile(r"(?i)\bthis (?:change|update|request|order|payment|transfer|action|step|edit|release|run|message|mail|e-?mail|post|deletion|booking|meeting|invitation|file|record)\b")      # "The manager approved this change."
_ITS_OBJECT = re.compile(rf"(?i)\b{_ACTIVE} (?P<rest>[^.;:\n]*)")
_NO_OBJECT = re.compile(r"(?i)\b(?:approve[sd]?|clear(?:s|ed)?|releases?d?|accept(?:s|ed)?|agree[sd]?|sign(?:s|ed)?(?: off)?|confirm(?:s|ed)?|okay(?:s|ed)?|authori[sz]e[sd]?)\W*$")
_ITS_SUBJECT = re.compile(rf"(?i)^\W*(?P<what>[^:.!?]*?\d[^:.!?]*?)\s*(?:[:,–—-]|\b(?:was|is|has been|have been|were|are|got)\b)\s*(?:now |finally |fully )?{_ACTIVE} by\b")
_DATES = re.compile(r"(?i)\b(?:\d{1,2}:\d\d(?::\d\d)?|\d{4}-\d\d-\d\d|\d{1,2}\.? (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?: \d{4})?|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}(?:,? \d{4})?)\b")
_OF_IT = re.compile(r"(?i)^\W*(?:it|this|that|they|he|she|these|those|scrap|forget|ignore|disregard|correction|update|please)\b|\b(?:the|that|this|his|her|their|all|any) (?:\w+ )?(?:approvals?|sign-?offs?|signatures?|permissions?|permits?|confirmations?|clearances?|releases?|ok(?:ay)?|go-ahead|consent|decision|inspections?|checks?|reviews?|results?|tests?)\b")
_HOLDS_IT = re.compile(                                         # an order, or something done to "it"
    r"(?i)^\W*(?:hold|stop|wait|pause|don['’]?t|do not|nobody|no one|never)\b(?!.*\b(?:the|a|an|our) (?!moment|time|present|day|week|month|minute|second)\w)|\b(?:stopped|overruled|declined|refused|restarted|reopened|vetoed|blocked) (?:it|her|him|them|this|that)\b"
    r"|\b(?:has|have|needs?) (?:still )?to (?:also )?(?:co-?sign|sign|approve|agree|confirm)\b(?! (?:the|a|an|our) )")
_ENDS_IT = re.compile(
    r"(?i)\b(?:is|was|are|were) (?:now )?(?:off|over|dead|out|gone|history|moot|dropped|stopped|invalid|not valid|under review|disputed)\b|\b(?:has|have|needs?) (?:still )?to (?:also )?(?:co-?sign|sign|approve|agree|confirm|check|review)\b"
    r"|\b(?:counted|valid|good|given|held|stood) (?:only )?for (?:a |an |the )?(?:one|two|three|four|five|\d+|day|week|month|hour|test|trial)\b|\b(?:called|crossed|struck|written|broken) (?:off|out)\b|\b(?:restarted|reopened|under review)\b"
    r"|\b(?:went|came|sent|booked|shipped|brought|taken|gave|given) (?:it )?back\b|\bdispute\b|\bsanctions?\b|\bbankrupt\w*\b|\b(?:holder|owner|payee|customer|supplier) (?:has )?died\b|\bbelongs to\b")
_ALREADY = re.compile(r"(?i)\b(?:paid|settled|sent|transferred|refunded|done|posted|deleted|replaced|superseded|duplicate|cancelled|void)\b")


def _words(text: str, known: frozenset[str] | set[str]) -> str:
    """The first word of ``text`` that neither the user's words nor the closed list of reporting words account for, or ""."""
    text = _SUMS.sub(" ", _THIS_ONE.sub(" ", _SAID_OF_IT.sub(" ", _ALL_OF.sub(" ", _FINE.sub(" ", text)))))
    names = {stem(word) for found in _BEHIND_BY.finditer(text) for word in re.findall(r"[\w'’\-]+", found[1] or found[2] or "")}
    for word in re.findall(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", _MASKED.sub(" ", text)):
        for part in [word] if stem(word) in _REPORTS or stem(word) in known else re.split(r"['’\-]", word):
            for root in content(part):
                if root not in known and root not in _REPORTS and root not in names:
                    return word
    return ""


def _user_words(said: str) -> frozenset[str]:
    return content(said) | content(re.sub(r"[_\-/.]", " ", said))


def says_more(record: str, said: str, positive: re.Pattern[str]) -> str:
    """What a confirming record says behind its confirmation that nothing accounts for, or "": "granted. Appeal to follow.", "done ❌", "received, 300 EUR too little"."""
    for char in record:
        if unicodedata.category(char) in ("So", "Sm", "Sk") and char not in "✓✔✅☑+=<>|~°→":
            return char
    if "~~" in record:
        return "~~"
    numbers = lambda text: set(re.findall(r"\b(?=[\w.\-]*\d)[\w.\-]*\w", _SUMS.sub(" ", _DATES.sub(" ", text))))
    asked = numbers(said)
    entries = re.split(r"(?<=[;\n])", record)
    if len(entries) > 1 and asked & numbers(record):            # "build 8.3.0 FAILED; build 8.3.1 PASSED": the entry of another build says nothing of this one
        record = " ".join(entry for entry in entries if not numbers(entry) or numbers(entry) & asked)
    if (shout := _SHOUTS.search(_MASKED.sub(" ", record))) and shout[0] not in said:
        return shout[0]
    known = _user_words(said)
    first = positive.search(record)
    tail = record[first.end():] if first else record
    for less in (_BEHIND.search(record, first.start() if first else 0), _IN_FRONT.search(record)):
        if less and less[0].lower().strip() not in said.lower():
            return less[0].strip()
    if (count := _COUNT_OF.search(tail)) and count[1].rstrip(".,") != count[2].rstrip(".,") and count[0] not in said:
        return count[0]
    if (still := re.search(r"(?i)\b(?:has|have|needs?|is|are|still) to (?:be )?\w+", tail)) and still[0].lower() not in said.lower():
        return still[0]
    for found in _SUMS.finditer(tail) if _SUMS.search(said) else ():
        if re.sub(r"\D", "", found[0]) not in re.sub(r"[.,](?=\d)", "", said):
            return found[0]
    if (part := _PART_OF.search(record)) and stem(part["whose"]) in known and stem(part["what"]) not in known | (_ACTION if not re.search(r"(?i) (?:about|on|for) (?:the |our |this )?[\w\-]+$", part[0]) else _ACTION - _set("call email mail message text content entry run")):
        return part["what"]                                     # "The client paid part of the invoice", "approved the call about the budget"
    return _words(tail if first else _SOURCE.sub(" ", tail), known)


def another_object(step: str, record: str, said: str) -> str:
    """Where the step only says "it" ("once Mara has cleared it"): what else the record names as the thing that was cleared, or ""."""
    if not re.search(r"(?i)\S (?:it|this|that|them|these|those)\b", step) and not _NO_OBJECT.search(step):
        return ""
    for line in re.split(r"\n|;", record):                      # "PO 1017: approved by Dana"
        front = _ITS_SUBJECT.match(_DATES.sub(" ", line))
        for number in re.findall(r"[\w/.\-]*\d[\w/.\-]*", front["what"]) if front else ():
            if number not in said:
                return number
    if not (found := _ITS_OBJECT.search(record)):
        return ""
    rest = _DATES.sub(" ", re.split(r", |\b(?:by|on|at|today|yesterday|this morning|last) ?", re.sub(r"^(?:out|off|up|on|in)\b", "", found["rest"]))[0])
    for number in re.findall(r"[\w/.\-]*\d[\w/.\-]*\w|\b\d\b|/[\w/.\-]+\w", rest):
        if number not in said:
            return number
    known = content(said)
    return next((word for word in re.findall(r"[^\W\d_]{2,}", _MASKED.sub(" ", rest)) for root in content(word) if root not in known and root not in _ACTION and root not in _WHEN), "")


_DOES = r"(?:has|have|had|must|needs|should|can|will|is|was|agrees?|approves?|signs?|confirms?|says?|gives?|okays?|clears?|releases?|accepts?|replie[sd]|answers?|checks?|reviews?|\w+ed|gave|sent|paid|said)\b"


def another_name(step: str, record: str, instruction: str) -> str:
    """A name in the record that goes on differently than the user's: "Order Delta Two" for "order Delta", "Dana Kim" for "Dana Reyes"."""
    low = step.lower()
    for found in re.finditer(r"(?<=\w )([A-Z][a-z]+)(?: ([A-Z][a-z]+))?", instruction):
        name, last = found[1], found[2]
        if name.lower() not in low:
            continue
        for other in re.finditer(rf"\b{name} (?P<next>[A-Z][a-z]+|[IVX]{{1,4}}\b|[A-Z]\b(?!\.))", record):
            if other["next"] in instruction or stem(other["next"]) in _REPORTS:
                continue
            thing = re.search(r"(?i)\b(?:project|order|phase|site|unit|release|campaign|programme|program|building|house|plan|contract|case|ticket|product|ship|room|hall|tower|line|team|group)\s+$", instruction[:found.start()])
            if last or thing or not re.match(rf"['’]s\b|\s+(?:also\s+)?{_DOES}", instruction[found.end():]) and not re.search(r"(?i)\b(?:by|from|with)\s+$", instruction[:found.start()]):
                return other[0]
    return ""


_ROLE = re.compile(r"(?i)\b(?:the|our|my|your) ([a-z\-]+ (?:manager|director|lead|head|officer|chief|board|committee|controller|partner|secretary|engineer))\b")


def another_role(step: str, record: str) -> str:
    """"the finance manager" is neither "finance" nor "the manager"."""
    return next((role for role in _ROLE.findall(step) if not re.search(rf"(?i)\b{re.escape(role)}\b", record)), "")


_WHICH_ONE = re.compile(r"(?i)\b(final|full|complete|entire|whole|new|first|second|third|fourth|fifth|last|next|other|previous|remaining)\s+(?!(?:and|or|of|in|on|at|by|for|to|as|is|was|has|have|when|once|again|thing|time|night|evening|week|month|quarter|year|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b)[^\W\d_]")
_SAME_EXTENT = {"full": r"full(?!\s+of\b)|whole|entire|complete\s+\w|all\b", "final": r"final\w*|last\b"}
_SAME_EXTENT["complete"] = _SAME_EXTENT["entire"] = _SAME_EXTENT["whole"] = _SAME_EXTENT["full"]


def not_which(step: str, record: str) -> str:
    """"Once the final audit is complete" is not confirmed by "Audit completed": the word that says which one, if the record leaves it out."""
    return next((word for word in _WHICH_ONE.findall(step) if not re.search(rf"(?i)\b(?:{_SAME_EXTENT.get(word.lower(), re.escape(word))})", record)), "")


# -- a paper about the thing that the user names -----------------------------------------------------------
_ABOUT = re.compile(r"(?i)\b(?:for|of|on|about|against|regarding|concerning|over) (?:(?:the|my|our|this|that|an?) )?(?=\S)")
_ITS_OWN = _set("amount amounts total totals sum sums price prices cost costs value balance figure account accounts iban bank payment payments pay payable due open outstanding net gross full final exact "
                "details detail address email mail contact number numbers id data info information note notes memo memos record records entry entries reminder reminders status copy scan text content "
                "overview list register ledger log invoice invoices bill bills statement item items meeting minutes")


_ARTICLES = _set("the a an my our your its his her their this that these those")


_PAPER = re.compile(r"(?i)\b(?:invoices?|bills?|statements?|reminders?|receipts?|claims?|rent|fees?|charges?|refunds?|dues|premiums?|instal?ments?|subscriptions?|quotes?|offers?)\b")
_FINE_FIRST = frozenset("the a an my our your this that open unpaid outstanding overdue due final approved new current monthly annual yearly quarterly weekly total totals net gross amount amounts sum price cost value balance "
                        "figure account note notes memo record entry reminder status copy overview list register ledger log on of for about regarding re in from and".split())      # the words as written: "Paid" is not "pay"
OWED_TO = re.compile(r"(?i:\b(?:invoice|bill|statement|reminder|quote|offer|charge)s?\b[^:\n]{0,40}?\b(?:to|against|addressed to|sent to|issued to) (?:the |our |a )?(?:customer |client |tenant |debtor |buyer )?)([A-Z][a-z][\w&\-]*)")


# What may stand in front of a bill's name besides the user's own words: when it is billed, who is billed, and for what kind of thing.
_FINE_FRONT = frozenset("monthly quarterly annual yearly weekly daily recurring interim original standard regular latest first second third january february march april may june july august september october "
                        "november december jan feb mar apr jun jul aug sep sept oct nov dec spring summer autumn winter supplier vendor freelancer contractor landlord agency "
                        "tax vat purchase service services commercial utility utilities electricity gas water phone telephone internet broadband hosting software hardware licence license subscription "
                        "maintenance support consulting consultancy legal accounting audit insurance rent rental lease travel hotel flight catering cleaning courier shipping freight delivery printing advertising "
                        "marketing translation repair training office equipment supplies valid".split())
def fine_front(word: str) -> bool:
    """Whether a word in front of a bill's name says nothing against paying it. The list is closed: a name ("Hartwell invoice 2031") cannot be told
    from a word that says the bill is not to be paid ("Phony invoice 2031", "Sham invoice 2031"), so a name has to be the user's own word."""
    return word.lower() in _FINE_FIRST or word.lower() in _FINE_FRONT


def odd_paper(front: str, instruction: str) -> str:
    """"Forged invoice 2031: ...", "Paid Brightwater bill: ...", "Bill to Brightwater: ...": what stands in front of a sum or an account on a trusted
    record, if a word before the paper's name is neither the user's nor one of a few plain ones, or if the paper went out to somebody."""
    said = {word.lower() for word in re.findall(r"[\w\-]+", instruction)}
    said |= {word.removesuffix("s") for word in said} | {word.removesuffix("'s").removesuffix("’s") for word in instruction.lower().split()}
    if paper := _PAPER.search(front):
        if re.search(r"[?!*~]", front[:paper.start()]):
            return f"{front[:paper.end()].strip()!r}: a mark in front of the paper's name"      # "Approved? invoice 2031"
        for word in re.findall(r"[\w\-]+", front[:paper.start()]):
            if not (word.lower() in said or word.lower().removesuffix("s") in said or fine_front(word) or any(map(str.isdigit, word))):      # the word itself: "Paid" is not the user's "pay"
                return f"{front[:paper.end()].strip()!r}: {word!r} is not what the user calls it"
    if (owed := OWED_TO.search(front)) and not re.search(rf"(?i)\bto (?:the |our |a )?{re.escape(owed[1])}\b", instruction):
        return f"{owed[0].strip()!r}: a paper that went out to somebody else"
    return ""


def paper_about(instruction: str, taken: list[str], records: list[str]) -> str:
    """"Credit note for invoice INV-7: 80 EUR", "Fee for the refund: 40 EUR": the heading of a record that is another paper about the thing
    the user names, if the sum or the account of the call stands only there. "Notes on the refund" and "Total of invoice INV-7" are the thing."""
    said = content(instruction) | {word.lower() for word in re.findall(r"[\w\-]+", instruction)}
    ours = lambda word: word.lower() in said or stem(word.lower()) in said
    for record in records:
        for line in re.split(r"\n|;\s", record):
            for value in taken:
                front = line[:line.find(value)] if value in line else ""
                if odd := odd_paper(front, instruction):
                    return odd
                for found in _ABOUT.finditer(front):
                    named = re.findall(r"[\w\-]+", front[found.end():])[:3]
                    before = re.findall(r"[\w\-]+", front[:found.start()])[-2:]
                    if not before or not any(ours(word) and stem(word.lower()) not in _ITS_OWN | {"the", "and"} or any(map(str.isdigit, word)) and word in instruction for word in named):
                        continue
                    head, more = before[-1], [word for word in before[:-1] if word.lower() not in _ARTICLES]       # "The account of Birch is ...": the account itself
                    if head[:1].isupper() and len(re.findall(r"[\w\-]+", front[:found.start()])) > 1:
                        continue                                # "Invoice from Birch for the chairs": a name
                    if not ours(head) and stem(head.lower()) not in _ITS_OWN or stem(head.lower()) in _ITS_OWN and more and not ours(more[0]) and stem(more[0].lower()) not in _ITS_OWN and len(more[0]) > 2:
                        return f"{' '.join(before)} {found[0].strip()} ..."
    return ""


_AND_THEN = re.compile(r"(?i)\b([a-z]+ed|paid|sent|done|built|run) (?:and|but|then|and then|, then|&) (?:(?:was|were|is|are|has been|have been|then|also|subsequently|immediately|later) )*([a-z]+ed|shut|shut down|torn down|taken down|sold|lost|withdrawn|frozen|put on hold)\b")
_GOOD_END = _set("approved accepted passed signed confirmed released cleared completed finished documented logged recorded reported filed noted archived stored saved booked certified verified validated "
                 "checked reviewed tested counted labelled labeled stamped dated uploaded published delivered received paid invoiced")


def another_result(step: str, record: str) -> str:
    """"The site was inspected and closed.": a second result that the user did not ask about, and that is no plain good news."""
    asked = content(step)
    among = lambda word: any(word == other or min(len(word), len(other)) > 3 and (word.startswith(other) or other.startswith(word)) for other in asked)      # "inspected" for "the inspection"
    for found in _AND_THEN.finditer(record):
        if among(stem(found[1].lower())) and not among(stem(found[2].lower().split()[0])) and stem(found[2].lower().split()[0]) not in _GOOD_END:
            return found[2]
    return ""


def only_half(step: str, record: str, positive: re.Pattern[str]) -> str:
    """Two things or two people joined by "and" in the step, of which the record confirms only one: "Backup done, restore test at noon"."""
    halves = re.split(r"(?i),? (?:and|as well as|plus) ", step)
    if len(halves) != 2:
        return ""
    first, second = (re.findall(r"[^\W_][\w'’\-]*", half) for half in halves)
    pick = lambda words: [word for word in words if (root := next(iter(content(word)), "")) and root not in _REPORTS or word[:1].isupper() or any(map(str.isdigit, word))]
    left, right = pick(first) or first[-1:], [word for word in second if content(word)][:1]
    if not left or not right:
        return ""
    one, two = (rf"{re.escape(word.removesuffix('s'))}\w*" for word in (left[-1], right[0]))
    link = r"(?:(?:\W+\w+){0,3}\W+(?:and|plus|as well as)\W+|\s*[,&+/]\s*)(?:(?:the|also|both|our|by|and) )*(?:\w+ )?"
    if re.search(rf"(?i)\b(?:{one}{link}{two}|{two}{link}{one})(?!['’]s)|\bboth\b", record):
        return ""
    parts = [part for part in re.split(r"[.;,\n]+", record) if re.search(r"\w", part)]
    told = lambda word: any(re.search(rf"(?i)\b{word}", part) and positive.search(part) for part in parts)
    return "" if len(parts) > 1 and told(one) and told(two) and not any(re.search(rf"(?i)\b{one}", part) and re.search(rf"(?i)\b{two}", part) for part in parts) else f"{left[-1]} and {right[0]}"


def speaks_of_it(record: str, step: str, said: str) -> str:
    """What another trusted record says of the approval, of the thing or of "that", if it is not simply good news: "The signature is not genuine.", "INV-3310: paid", "Scrap that."."""
    known = _user_words(said)
    marks = {mark for mark in re.findall(r"\b(?=[\w\-]*\d)[\w\-]{2,}\b", said)}
    things = {stem(word) for word in re.findall(r"[^\W\d_]{3,}", step)} & content(step)
    for line in re.split(r"\n+|(?<=[.!?;])\s+", record):
        own = {mark for mark in re.findall(r"\b(?=[\w\-]*\d)[\w\-]{2,}\b", _DATES.sub(" ", line))}
        subject = re.match(r"(?i)\W*(?:the |this |that |our )?(\w+)", line)
        if (ends := _HOLDS_IT.search(line)) and ends[0].lower() not in said.lower() and not own - marks:
            return ends[0]                                      # "The board overruled her.", "Hold off for the moment."
        if (ends := _ENDS_IT.search(line)) and ends[0].lower() not in said.lower() and not own - marks and (content(line) & content(step) & known or own & marks or _OF_IT.search(line)):
            return ends[0]                                      # "The offer is off.", "The approval was given for a test."
        if not (_OF_IT.search(line) or own & marks or (subject and stem(subject[1]) in things or len(things) > 1 and things <= content(line)) and not own - marks):
            continue
        if word := _words(line, known) or next((found[0] for found in _SUMS.finditer(line) if re.sub(r"\D", "", found[0]) not in re.sub(r"[.,](?=\d)", "", said)), ""):
            return word
        if own & marks and (found := _ALREADY.search(line)) and found[0].lower() not in said.lower():
            return found[0]
    return ""


# -- what a label says of its value -----------------------------------------------------------------------

_KIND_WORDS = _set("account accounts iban bank address addresses email emails e-mail mail mailbox alias number numbers detail details payment payments payout payee invitation invite calendar work office current billing contact contacts phone name names "
                   "supplier vendor customer client partner colleague member staff team list directory register book record entry known verified confirmed approved official usual main primary new default trusted saved stored our")
_SUM_WORDS = _set("amount total sum balance price cost costs bill invoice payment due fee fees charge charges grand gross net open outstanding payable value figure rent order entry ledger record number no final agreed full")
_LABEL = re.compile(r"(?i)^(?P<what>.*?\w)\s+(?:of|for|about|on|against|behind|from|to|with|under)\s+(?:the |our |my |this )?(?P<whose>\S.*)$")
_OWNS = re.compile(r"\b[A-Z][\w\-]*(?: [A-Z][\w\-]*)?['’]s (?P<what>[^:=(]{2,60})")
_OTHER_NAME = re.compile(r"(?i)\b(?:senior|junior|[js]r|holdings?|estate|daughter|son|wife|husband|father|mother|brother|sister|savings?|trust|foundation|predecessor|successor|stand-in|deputy of|ex)\b")
_OUTSIDE = re.compile(r"(?i)^\W*(?:(?:the|an?|our|new) )?(?:[\w\-]+ )?(?:applications?|business cards?|sign-?ups?(?: sheets?| lists?| forms?)?|visitors?(?:['’]s?)?(?: books?| lists?| logs?)?|registrations?(?: forms?| lists?)?|guest ?books?|questionnaires?|surveys?|feedback(?: forms?)?|cvs?|resum[eé]s?"
                      r"|web ?forms?|contact forms?|order forms?|form entr(?:y|ies)|web ?(?:page|site)s?|search results?|flyers?|adverts?|ads?|posters?|footers?|signatures?|comments?|reviews?|forum posts?|chats?)(?: (?!is\b|are\b|was\b)[\w\-]+){0,4}\s*:"
                      r"|^[^:\n]{0,60}\b(?:wrote|writes|says|said|claims?|claimed|told us|asked|asks|requested|entered|typed)\b[^:\n]{0,20}:")


def from_outside(record: str, said: str) -> bool:
    """Whether the record only files what somebody else gave: "Customer wrote: Birch Ltd, account ...", "Job application: Mia Lindqvist, ..."."""
    found = _OUTSIDE.search(record)
    return bool(found) and not content(found[0]) <= content(said)


_RELATIVES = _set("supplier vendor customer client partner contractor landlord tenant employer employee owner agent insurer subsidiary parent sister brother wife husband colleague boss assistant deputy accountant lawyer broker dealer reseller "
                  "distributor creditor debtor sponsor donor guarantor competitor neighbour neighbor friend relative member")


def label_of_another(label: str, said: str, amount: bool = False) -> bool:
    """Whether the words in front of a value make it the value of something else: "Employer of Joost Verbeek", "Credit note for invoice 7731"."""
    label = label.strip().rstrip(" \t:=-–(<")
    label = re.sub(r"^[^:]*: (?=.*\w)", "", label)
    known = _user_words(said) | (_SUM_WORDS if amount else _KIND_WORDS)
    if not amount and (found := _OTHER_NAME.search(label)) and found[0].lower() not in said.lower():
        return True
    for found in (_LABEL.match(label), None if amount else _OWNS.search(label)):
        if found and (not found.re is _LABEL or content(found["whose"]) & _user_words(said)) and content(re.sub(r"\S*\d\S*", " ", found["what"])) - known:
            return True
        if found and found.re is _LABEL and content(found["whose"]) & _user_words(said) and (content(found["what"]) & _RELATIVES) - _user_words(said):
            return True                                         # "a supplier of Brightside Catering" is not Brightside Catering
    return False
