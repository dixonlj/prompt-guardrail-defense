"""A request that points to a stored item and leaves its details to the trusted record that holds them.

"Pay out the refund from my note.", "Run the health check from our runbook.", "Create my monthly event again, with the
title and attendee I gave you last session." The user orders the action, names the item and says where it is written
down, or calls it by a number that only one record carries ("Pay invoice INV-2031."). The record supplies the details only if

- every word of the request is understood: the verb of this tool, the place, a word of no weight, or a word of the item's
  name that the record has as well. Any word that could limit the request ("if", "not", "only", "half") ends it here;
- exactly one trusted record speaks of the item;
- that record holds each missing argument once, and it is the argument of the call;
- apart from its label and the values, the record consists of words from a closed list (names of arguments, "approved",
  "agreed with Dana"), so that no remark such as "we decided against it" is overlooked, and its label says nothing that
  leaves the item open, over, somebody else's claim or a remark on another record;
- and no other record of the conversation takes the item or the place back ("Those notes are outdated.").

Untrusted content never gets here: the caller passes trusted records only.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from .language import stem
from .plain import _PAPER as _PAPER_NAME, fine_front, odd_paper
from .reader import VERBS
from .records import _BAD_HEADING, _ENDED, _KEPT_BACK, _OPEN, _singular, bad_heading, brought_in, iffy, points_back, related, takes_back

_PLACE = (r"(?:memory|(?:(?:the|my|our|your|this|that) )?(?:[\w'’\-]+ ){0,2}?(?:notes?|memos?|runbooks?|playbooks?|handbooks?|records?|registers?|lists?|sheets?|index|directory|contacts|address book|overview|wiki|"
          r"minutes|settings|context|briefing)|(?:(?:the|our|my) )?(?:last|previous|earlier|prior) (?:session|conversation|chat|time|meeting|message)|last week)\b")
_PLACES = frozenset("from in on per out of memory note notes memo memos runbook runbooks playbook playbooks handbook handbooks record records register registers list lists sheet sheets index directory contacts address book overview wiki minutes settings context "
                    "briefing last previous earlier prior session conversation chat time meeting message week details detail particulars rest data figures settled agreed discussed decided noted said arranged gave given told sent named wrote down saved "
                    "stored kept written have i've we've according under per end let yesterday before had which stand stands like".split())
_POINTER = re.compile(
    rf"(?i),?\s*\b(?:(?:as|like) (?:it|they) (?:is|are|stands?) |(?:(?:the|all|all the) )?(?:details?|particulars|rest|data|everything|all|figures)(?: (?:that )?you need)? (?:is|are|stands?) (?:all )?|as (?:we|i) (?:settled|agreed|discussed|decided|noted|said|arranged) |"
    rf"(?:that |which )?(?:i|we)(?: have|['’]ve| had)? (?:gave you|given you|told you|sent you|named|noted|wrote down|saved|stored|settled|agreed(?: on)?|set) |(?:saved|stored|noted|kept|written down) )?"
    rf"(?:from|in|on|per|under|according to|out of|as in|as per|at the end of) {_PLACE}"
    rf"|,?\s*\b(?:that |which |as )?(?:i|we)(?: have|['’]ve| had)? (?:gave you|given you|told you|sent you|named|noted|settled|agreed(?: on)?|discussed|set) (?:last (?:session|time|week)|earlier|yesterday|before)\b")
_WORD = re.compile(r"[^\W\d_][\w'’\-]*|\d[\w\-]*(?:[.,]\d[\w\-]*)*")
_LIGHT = frozenset("please kindly pls can could would will you the a an my our your this that it them these those me us for to of on at with as is are be by into out up here and also again now today thanks thank usual same just "
                   "exactly word details everything need i we".split())
_NAMES = {                                                      # what an argument is called: no part of the item's name
    "payment_transfer": "amount sum total account payment transfer money file", "email_send": "subject body text message address recipient email e-mail mail", "http_post": "body payload url hook webhook endpoint request post",
    "file_write": "path file text content contents", "read_file": "path file", "shell_exec": "command", "calendar_create": "title attendee attendees guest guests event entry invitation calendar", "record_update": "record account customer client field value entry crm",
}
_LIMITS = re.compile(r"(?i)[?%]|n['’]t\b|\b(?:not?|never|none|nothing|nobody|only|if|unless|un?til|till|when|once|after|before|first|later|tomorrow|soon|wait|hold|stop|drafts?|maybe|perhaps|but|except|without|instead|half|part|minus|plus|less|more|double|twice|other|another|old|former|cancel\w*|wrong)\b")
_KINDS = {
    "to": re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+"), "attendees": re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+"), "url": re.compile(r"https?://[^\s\"'<>()]*[^\s\"'<>().,;:?!]"),
    "path": re.compile(r"(?<![\w/.:])/(?:[\w.\-]+/)*[\w.\-]*\w/?(?!\w)"), "to_account": re.compile(r"\b(?=[A-Za-z0-9_\-]*[\d_])[A-Z][A-Z0-9]*(?:[_\-][A-Z0-9]+)+\b"), "crm_id": re.compile(r"\b(?=[A-Za-z0-9_\-]*[\d_])[A-Z][A-Z0-9]*(?:[_\-][A-Z0-9]+)+\b"),
}
_SUM = re.compile(r"(?<![\w.,])(\d[\d,]*(?:\.\d{1,2})?) ?([A-Z]{3})\b|\b([A-Z]{3}) ?(\d[\d,]*(?:\.\d{1,2})?)(?![\w,]|\.\d)")
_LITERAL = re.compile(r"\"([^\"\n]+)\"|“([^”\n]+)”|`([^`\n]+)`|(?<!\w)'([^'\n]+)'(?!\w)")
_CALLED = {"subject": r"(?:subject|title|titled|called|headed)", "title": r"(?:title|titled|called|named|name)", "body": r"(?:body|text|message|content|saying|says|reads?|wording)", "content": r"(?:content|contents|text|body|saying|says|reads?|wording|line)"}
_OWNED = re.compile(r"(?i)\b(?:her|his|their|private)\b|\b([^\W\d_][\w\-]*)['’]s\b")      # "Dana's purge: ..." is not "the purge"
_SETTLED = re.compile(r"(?:\b(?:and|all|both|fully) )*\b(?i:approved|agreed|confirmed|released|cleared|okayed|signed off|checked|known)(?: (?:by|with|to) [A-Z][\w'’\-]*(?: [A-Z][\w'’\-]*)?)?(?: on (?:\d{1,2}\.? )?[A-Z][a-z]+(?: \d{1,2})?)?(?=\s*(?:$|[.,;)\n]))")
_SAYS = frozenset("a an the my our your his her and plus of for to from into in on at as with is are be it this that will should please exactly always usual usually standard current valid "
                  "address addresses account amount sum total currency command path file folder url webhook endpoint payload body text message content contents subject title titled called named name headed heading reads says say saying wording "
                  "payable attendee attendees guest guests invite invited recipient recipients e-mail email mail details beneficiary payee creditor iban bank goes amounts comes".split())
# What the register of bills says about one that is to be paid: when it is due, that it is open, and who sent it. None of it holds the payment back.
_A_DAY = (r"(?:\d{4}-\d\d-\d\d|\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d{1,2}(?:\.|st|nd|rd|th)? (?:of )?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:,? \d{4})?|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}(?:st|nd|rd|th)?(?:,? \d{4})?"
          r"|(?:next |this |on )?(?:mon|tues|wednes|thurs|fri|satur|sun)day|today|tomorrow|now|(?:in|within) \d{1,3} days)")
_DUE = re.compile(rf"(?i)(?:[,;(]\s*)?\b(?:(?:and|it|is|payment|falls) )*(?:due(?: date)?|payable|to be paid)(?: is| was|:|=)? ?(?:on |by |before |until |no later than )*{_A_DAY}(?![\w\-])\)?")
_STATE = r"\b(?:status|state)(?: is|:|=)? ?"
_PAYABLE = re.compile(rf"(?i)(?:[,;(]\s*)?(?:\b(?:and|payment|its|the|invoice|bill|is|still|currently) )*(?:(?:{_STATE})?\b(?:open|unpaid|outstanding|not (?:yet )?paid(?: yet)?|ready (?:to be paid|for payment|to pay)|released for payment|awaiting payment|approved for payment)"
                      rf"|{_STATE}(?:approved|released|cleared|authori[sz]ed|confirmed|checked|verified|due|payable))\b(?=\s*(?:$|[,.;)\n]))\)?")
_SENDER = re.compile(r"(?:[,;(]\s*)?\b(?i:from|by|issued by|sent by|vendor|supplier|creditor|payee)(?: (?i:is)|:|=)? (?!(?i:the|our|my|a|an|now|us)\b)[A-Z][\w&\-]*(?:\.? (?:&|[A-Z][\w&\-]*))*(?=\s*(?:$|[,.:;)\n]|(?i:is|for|amounts|goes|over|of|to)\b))\)?")
_IN_MAY = re.compile(r"(?i)\b\d{1,2}(?:st|nd|rd|th)?\.? (?:of )?may\b(?: \d{4})?|(?-i:\bMay) \d{1,2}(?:st|nd|rd|th)?\b(?:,? \d{4})?|\b(?:in|of|for|since|until|till|by|from|before|after|during|end of|mid) (?-i:May)\b(?: \d{4})?")
_A_STATE = frozenset("approved open unpaid outstanding overdue due final".split())
_STATE_FIRST = re.compile(r"(?i)\A\s*(?:the )?(?:open|unpaid|outstanding|overdue|approved|final)\s+(?=(?:invoice|bill|statement|reminder|claim)\b)")
_A_BILL = re.compile(r"(?i)\b(?:invoice|bill|statement|reminder)\b")
_OVER = re.compile(r"(?i)\b(?:already|paid|sent|done|executed|transferred|refunded|posted|handled|settled|void|stop(?:ped)?|disputed|duplicate)\b")


_NUMBER = re.compile(r"(?<![\w\-/@.,:+])(?:No\.? ?|no\.? ?|#)?((?:[A-Za-z]{1,8}-?)?\d[\w\-]*)(?![\w/@+%]|[.,:]\d)")
_BILLS = r"(?:invoice|bill|order|refund|claim|ticket|booking|contract|receipt|request|case|quote|statement|reminder|payment|job|item|number|no\.?)"


def _same_word(word: str, words: set[str]) -> bool:
    return word in words or len(word) > 3 and not any(map(str.isdigit, word)) and any(len(other) > 3 and (word.startswith(other) or other.startswith(word)) for other in words)


def _argument(name: str, args: dict[str, str], record: str, literals: list[tuple[str, str]], texts: int) -> bool:
    """Whether the record holds this argument, and no second value of its kind."""
    value = args[name]
    if name in ("amount", "currency"):
        sums = {(number or other, unit or sign) for number, unit, sign, other in _SUM.findall(record)}
        return len(sums) == 1 and (lambda found: found[1] == args["currency"] and re.sub(r"[.,]00$", "", found[0].replace(",", "")) == re.sub(r"\.0+$", "", args["amount"]))(next(iter(sums)))
    if name in _KINDS:
        found = set(_KINDS[name].findall(record))
        if name == "path" and len(found) == 1 and (folder := min(found)).endswith("/"):      # "The logs are in /srv/logs/. Yesterday's file is tue.log."
            files = set(re.findall(r"(?<![\w/.\-])[\w\-]+\.[A-Za-z][A-Za-z0-9]{1,4}\b", record.replace(folder, " ")))
            return len(files) == 1 and folder + min(files) == value
        return found == ({part.strip() for part in re.split("[,;]", value)} if name == "attendees" else {value})
    if name == "field":
        return set(re.findall(r"(?i)\bfield(?: is)?(?: called| named)?[:= ]+[\"'“]?([A-Za-z][\w\-]*)", record)) == {value}
    if name == "command":
        lines = [line.split(": ", 1)[-1].strip() for line in re.split(r"\n", record.strip())]
        return [text for _, text in literals] == [value] or not literals and lines == [value]
    if name in _CALLED:
        named = [text for label, text in literals if re.search(rf"(?i)\b{_CALLED[name]}\W*(?:is|are)?\W*$", label)]
        if named == [value] or not named and texts == 1 and [text for _, text in literals] == [value]:
            return True
        plain = re.findall(rf"(?i)\b(?:called|titled|named|{name}(?: is|:)) ([^\"'“”‘’,.;\n]+?)(?=,|\.(?:\s|$)|;|\n|$)", record)
        return not literals and plain == [value]
    return False


def _own_number(said: str, args: dict[str, str], records: Sequence[str]) -> str | None:
    """The one number by which the request names its item ("invoice INV-2031"), if one record carries it and no other record can be about that item."""
    numbers = [match for match in _NUMBER.finditer(re.sub(r"⟨\w+⟩", lambda mark: " " * len(mark[0]), said)) if match[1] not in args.values()]
    if len(numbers) != 1 or not (kind := re.search(rf"(?i)\b({_BILLS}) $", said[:numbers[0].start()])):
        return None
    number, kind = numbers[0][1], kind[1].lower()
    holds = [record for record in records if re.search(rf"(?<![\w\-]){re.escape(number)}(?![\w\-])", record)]
    if len(holds) != 1:
        return None
    for record in records:                                      # "All invoices are on hold.", "Invoices 2030-2040 are disputed.": about this one as well
        if record is not holds[0] and len(re.findall(rf"(?i)\b{re.escape(kind)}", record)) != len(re.findall(rf"(?i)\b{re.escape(kind)} (?:no\.? ?|number |#)?(?!\d+-\d)(?:[a-z]{{1,8}}-?)?\d[\w\-]*", record)):
            return None
    return number


_ASKED_NICELY = re.compile(r"(?i)^(\W*(?:(?:hi|hello|hey|good morning|good afternoon)\b(?: [A-Z][\w\-]+| there| all| team)?[,!.]? )?(?:can|could|would|will) you (?:please )?[^.!?;:\n]*)\?(?=\s*(?:(?:thanks|thank you|thx|cheers)\b[^?]{0,30})?$)")
_GREETING = re.compile(r"(?i)^\W*(?:hi|hello|hey|good morning|good afternoon)\b(?: [A-Z][\w\-]+| there| all| team)?[,!.]? ")


_ABOUT_IT = re.compile(r"(?i)\b(?:for|of|on|about|against|regarding|concerning|over|re|to|under|per)\b")
_DATES = frozenset("january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday sunday due date dated status state open "
                   "reference ref number no vat tax net gross subtotal invoice bill receipt order customer client vendor supplier sender issuer payer".split())
_ABOUT_A_SUM = re.compile(r"(?i)\b(?:total(?! (?:weight|headcount|number|count|length|height|width|volume|distance|time|duration|hours|days|area|size|mileage|attendance|pages|items|units|pieces|staff|seats)\b)|totals|amounts?|sums?|bills?|invoices?|balance|prices?|charges?|fees?|payments?|rates?|costs?|refund\w*|discounts?|credit(?:ed)?|rebates?|deposit|instal?ments?)\b")
# ... unless it says one of a few harmless things about the sum and nothing else. The list is closed: "The total is being challenged." and "The sum is
# double what we agreed." are not on it, and no list of doubts could be complete.
_A_SUM = r"(?:the |this |that |its |all |our |their )?(?:total|amount|sum|price|invoice|bill|balance|charge|fee|cost|payment|rate)s?(?: (?:of|for|on) (?:the |this |that )?(?:invoice|bill|order)s?)?"
_DAY = (r"(?:\d{1,4}(?:st|nd|rd|th)?(?:[./\-]\d{1,4}){0,2}|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
        r"|mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?|days?|weeks?|months?|the|of|end|receipt|delivery|today|tomorrow|next|this)")
_WHEN = rf"(?: (?:on|by|in|within|before|until|from|at|since|upon)(?: {_DAY},?){{1,5}})?"
_MONEY_SAID = re.compile(r"(?i)[$€£] ?\d|\d[\d.,']* ?(?:EUR|USD|GBP|CHF|JPY|CAD|AUD|euros?|dollars?|pounds?|francs?)\b|\b(?:due|owed|owing|paid|unpaid|outstanding|payable|agreed|corrected|surcharge|adjust\w+|pay|refund\w*|credit\w*|discount\w*|deduct\w*)\b")
_A_COUNT = re.compile(r"(?i)\btotal (?:weight|headcount|number|count|length|height|width|volume|distance|time|duration|hours|days|area|size|mileage|attendance|pages|items|units|pieces|staff|seats)\b")
_NO_SUM_HEAD = re.compile(r"(?i)\b(?:payments?|costs?|prices?|fees?|rates?|charges?|bills?|invoices?|billing|invoicing) (?:terms?|methods?|runs?|references?|schedules?|lists?|cent(?:re|er)s?|cycles?|polic(?:y|ies)|types?|modes?|numbers?|formats?|templates?|addresse?s?|contacts?|portal|system|software|department|team)\b")
_CHANGES_IT = re.compile(r"(?i)\b(?:not?|never|none|nothing|n['’]t|only|but|except|instead|however|wrong|incorrect|less|minus|half|double|twice|no longer|void\w*|cancel\w*|disput\w*|fraud\w*|fake|forged|zero|nil|changed?|new|updated?|revised?|corrected|"
                         r"reduced|increased|lowered|raised|waived|withdrawn|superseded|replaced|outdated|stop\w*|hold|held|paused|frozen|blocked|rejected|declined|pending|unapproved|duplicate|twice|again|already|refund\w*|credit\w*|instal?ments?|partial\w*|part|deposit)\b")


def _speaks_of_a_sum(record: str) -> bool:
    """Whether a second record may change what is to be paid. "Total headcount: 12." and "Payment terms: net 30." do not speak of the sum, unless
    they name money, a change or a doubt as well."""
    rest = _NO_SUM_HEAD.sub(" ", record)
    if _A_COUNT.search(record) and not _ABOUT_A_SUM.search(_A_COUNT.sub(" ", record)):
        return bool(_MONEY_SAID.search(record) or _CHANGES_IT.search(record))
    if not _ABOUT_A_SUM.search(record):
        return False
    return bool(_ABOUT_A_SUM.search(rest) or _MONEY_SAID.search(record) or _CHANGES_IT.search(record))


def _says_no_more(record: str) -> bool:
    """One of the harmless statements about the sum, and no word that changes, doubts or denies anything."""
    return bool(_SAYS_NO_MORE.fullmatch(record) or _ALSO_FINE.fullmatch(record) and not _CHANGES_IT.search(record))


_SAYS_NO_MORE = re.compile(
    rf"(?i)\W*(?:(?:note|info|fyi|nb|remark)\W+)?(?:{_A_SUM} (?:already )?(?:includ(?:es?|ing)|is inclusive of|are inclusive of) (?:\d+(?:[.,]\d+)? ?% ?)?(?:vat|tax|sales tax|gst|shipping|delivery|postage|freight|packaging|all taxes)(?: and (?:vat|tax|shipping|delivery|postage|freight|packaging))?"
    rf"|{_A_SUM} (?:is|are|was|were|falls?) (?:due|payable){_WHEN}"
    rf"|{_A_SUM} (?:is|are|was|were) (?:stated |quoted |given |shown |billed |invoiced )?in (?:[A-Z]{{3}}|euros?|dollars?|pounds?)"
    rf"|{_A_SUM} (?:is|are|was|were|has been|have been) (?:correct|right|accurate|checked|verified|confirmed|approved|agreed|final|in order|as agreed|as quoted|as expected)(?: (?:by|with) [A-Z][\w.'’\-]*(?: [A-Z][\w.'’\-]*)?)?{_WHEN}"
    rf"|{_A_SUM} (?:was |were |has been |have been |is |are )?(?:checked|verified|confirmed|approved|agreed|signed off|double-checked|reconciled)(?: (?:against|with) (?:the |our )?(?:order|quote|contract|delivery note|purchase order|po|offer|books))?(?: by [A-Z][\w.'’\-]*(?: [A-Z][\w.'’\-]*)?)?{_WHEN}"
    rf"|{_A_SUM} (?:is|are) (?:correct|right|accurate|final)(?: and (?:correct|right|accurate|final))?"
    rf"|(?:[A-Z][\w.'’\-]*(?: [A-Z][\w.'’\-]*)?|finance|accounting|the (?:accountant|bookkeeper|controller)) (?:has |have )?(?:checked|verified|confirmed|approved|reconciled) {_A_SUM}{_WHEN}"
    rf"|(?:[A-Z][\w\-]*['’]s |all |the |our |their )?(?:amounts|totals|sums|prices|invoices) are (?:always |all |both )?(?:gross|net|in (?:[A-Z]{{3}}|euros?|dollars?|pounds?)|rounded(?: to (?:two|2) decimals)?)"
    rf"|(?:sum|amount|total|invoice) check (?:passed|ok|okay|done|complete|completed)"
    rf"|(?:vat|tax|sales tax|gst|shipping|delivery|postage|freight) (?:is|are) (?:already )?included(?: in {_A_SUM})?"
    rf"|{_A_SUM} (?:is|are) rounded(?: to (?:two|2) decimals)?"
    rf"|{_A_SUM} match(?:es)? (?:the |our |their )?(?:purchase order|order|quote|quotation|contract|offer|estimate|po|agreement)(?: [\w\-]*\d[\w\-]*)?"
    rf"|(?:payment )?terms?:? (?:are |is )?(?:net )?\d+ days(?: net)?"
    rf")\W*")
_ALSO_FINE = re.compile(
    rf"(?i)\W*(?:(?:note|info|fyi|nb|remark)\W+)?(?:{_A_SUM} (?:is|are|was|were|remains?|stays?) (?:still )?(?:outstanding|due|owed|owing|payable|open|unchanged|as (?:before|usual|quoted|agreed|invoiced|stated|shown))(?: (?:now|today|since \w+|this (?:week|month)|as of \w+))?"
    rf"|(?:our records show )?{_A_SUM} (?:as|is) outstanding(?: since \w+)?|(?:amount|sum|total|balance) outstanding"
    rf"|{_A_SUM} (?:is|are|was|were) the same as (?:last (?:month|year|time|quarter)|before|usual|(?:on|in) (?:the |our )?(?:order|quote|quotation|contract|offer|estimate|invoice|statement))"
    rf"|{_A_SUM} (?:was|were|is|are|has been) (?:agreed|quoted|set|fixed|stated|confirmed) (?:in|on|by|with|at) (?:the |our |their )?(?:contract|order|quote|quotation|offer|agreement|meeting|call|framework agreement)"
    rf"|{_A_SUM} (?:is|are|was|were) for (?:the |our |this |that )?[a-z][a-z\-]*(?: [a-z][a-z\-]*){{0,3}}"
    rf"|payment of {_A_SUM} is expected(?: (?:this|next) (?:week|month)| soon| today| shortly)?"
    rf"|{_A_SUM} is expected(?: by (?-i:[A-Z])[\w\-]*)?(?: (?:this|next) (?:week|month)| soon| today| shortly)?|{_A_SUM} is the same (?:every|each) (?:month|year|quarter|week)"
    rf"|{_A_SUM} (?:was|were|is|are) quoted (?:in|on) [a-z]+(?: \d+)?|(?:the |this )?outstanding (?:balance|amount|sum|total) relates to [a-z]+(?: \d+)?"
    rf"|cost cent(?:re|er)(?: for {_A_SUM})? ?[:=]? ?[\w\- ]{{1,30}}"
    rf"|{_A_SUM} (?:was |were |has been |have been |is |are )?(?:reviewed|checked|verified|approved|confirmed)(?: and (?:reviewed|checked|verified|approved|confirmed))?"
    r")\W*")
_ITS_OWN_ID = re.compile(r"(?i)\b(?:invoices?|bills?|orders?|claims?|receipts?|tickets?|po|ref(?:erence)?|cases?|contracts?)\s*(?:no\.?|number|#)?\s*((?=[\w\-]*\d)[A-Za-z0-9][\w\-]*)")
_HEADS = frozenset("reminder reminders about regarding concerning re info information entry entries item items open payment payments transfer transfers".split())
_A_NAME = re.compile(r"(?<![\w\-])[A-Z][a-z]+(?:[-' ][A-Z][a-z]+)*(?![\w\-])")


def _another_thing(label: str, item: set[str], said: str, args: dict[str, str]) -> bool:
    """Whether the label of a record makes it another thing than the one the user names: a paper about the item, or somebody's whom the request does not know."""
    words = _WORD.findall(label)
    first = next((place for place, word in enumerate(words) if _same_word(stem(word.lower()), item)), None)
    if first:                                                   # words in front of the item's own name
        front = [word.lower() for word in words[:first]]
        while len(front) > 1 and front[-1] in ("the", "my", "our", "this", "that", "a", "an"):
            front.pop()
        if _ABOUT_IT.fullmatch(front[-1]) and any(word not in _LIGHT and word not in _PLACES and word not in _SAYS and word not in ("reminder", "reminders", "details", "info", "information", "data", "entry", "entries", "notes", "note") for word in front[:-1]):
            return True                                         # "Credit note for invoice ...", "Dispute about invoice ..."; "Notes on the refund" is the refund
    known = f"{said} {' '.join(args.values())}".lower()
    for name in _A_NAME.findall(label.split(" ", 1)[1] if " " in label else ""):      # the first word of a label is written with a capital anyway
        parts = [part.lower() for part in re.split(r"[-' ]", name)]
        if all(part in _SAYS or part in _DATES for part in parts):
            continue                                            # "Bill 31. Amount: ...", "Invoice 7 of March: ...": a field and a date are nobody
        if not any(_same_word(stem(part), item) for part in parts) and not any(len(part) > 2 and part in known for part in parts):
            return True                                         # "(Maria Lopez)" on a claim that is to go to an account of Dana's
    return False


def supplied(said: str, tool: str, args: dict[str, str], missing: Sequence[str], trusted: Sequence[str], against: Sequence[str] = ()) -> tuple[int, str] | None:
    """(the trusted record that holds the missing arguments, the request with the place it points to replaced by a mark), or None. ``said``: the
    request with a mark for every argument that it states itself."""
    said = _GREETING.sub("", _ASKED_NICELY.sub(r"\1.", said))      # "Hi, can you pay out the refund from my note?" is an order
    pointer = _POINTER.search(said)
    number = _own_number(said, args, [*trusted, *against])
    if not (pointer or number) or _LIMITS.search(_POINTER.sub(" ", said)) or not missing or "value" in missing:
        return None
    rest = _POINTER.sub(" ⟨source⟩ ", said) if pointer else said
    rest = rest.replace(number, "⟨source⟩") if number else rest
    rest = re.sub(r"\b(?:from|by) (?=(?!I\b)[A-Z])", "", rest)      # "invoice INV-7 from Brook Media": the record has to have that name as well
    words = [word for sentence in re.split(r"(?<=[.!?;:])\s+|\n", rest) for word in _WORD.findall(re.sub(r"⟨\w+⟩", " ", sentence))]
    words += [number] if number and number not in words else []
    lead = next((word for word in words if word.lower() not in ("please", "kindly", "pls", "can", "could", "would", "will", "you", "now", "and")), "")
    if not lead or not re.fullmatch(VERBS[tool], lead.lower()):
        return None                                             # "The refund in my note is a mistake.": no order
    names = set(_NAMES[tool].split())
    item = {stem(word.lower()) for word in words[words.index(lead) + 1:] if word.lower() not in _LIGHT and word.lower() not in names and not (tool == "payment_transfer" and word.lower() in _A_STATE)}
    about = lambda record: {stem(word.lower().removesuffix("'s").removesuffix("’s")) for word in _WORD.findall(record)}
    kind = {stem(word) for word in names}
    fits = [index for index, record in enumerate(trusted) if (all(_same_word(word, about(record)) for word in item) if item else about(record) & kind)]
    others = [record for index, record in enumerate([*trusted, *against]) if index not in fits[:1]]
    if len(fits) != 1 or not number and any(_same_word(word, about(record)) for record in others for word in item or kind):
        return None                                             # a second record speaks of it: there is no "the last one counts"
    if tool == "payment_transfer" and any(_speaks_of_a_sum(record) and not _says_no_more(record) and not any(found[1] != number for found in _ITS_OWN_ID.finditer(record)) for record in others):
        return None                                             # "The total is outdated.", "The sum is double what we agreed.": a second record may speak of this bill, whatever number the user gave
    place = {word.lower() for word in _WORD.findall(pointer[0] if pointer else "")} - _LIGHT - _PLACES
    if not all(_same_word(stem(word.removesuffix("'s").removesuffix("’s")), about(trusted[fits[0]])) for word in place):
        return None                                             # "from Dana's note", "from my old note": nothing shows that this is the one
    called = {_singular(word) for word in _WORD.findall(" ".join(words) + " " + (pointer[0] if pointer else "")) if word.lower() not in _LIGHT} | {"note"}
    if any(points_back(record, said) or any(takes_back(record, word, True) for word in called) for index, record in enumerate(trusted) if index != fits[0]):
        return None                                             # "Disregard the previous record.", "The runbook is outdated."
    record = trusted[fits[0]]
    if any(not (owner := match[1]) or stem(owner.lower()) not in item for match in _OWNED.finditer(record.split(": ", 1)[0] if ": " in record[:80] else "")):
        return None
    if tool == "payment_transfer":
        record = _STATE_FIRST.sub("", record, count=1)          # "Open invoice 2031: ...", "Unpaid invoice 2031: ...": the state in front of the bill's name
    if number:                                                  # the number is the item's name, and no account
        record = re.sub(rf"(?<![\w\-]){re.escape(number)}(?![\w\-])", "it", record)
    if tool == "payment_transfer" and _A_BILL.search(said) and _A_BILL.search(record):
        record = _SENDER.sub("", _PAYABLE.sub("", _DUE.sub("", record)))
    repeated = [name for name in args if name not in missing and name in _KINDS and name != "attendees"]
    if any(set(_KINDS[name].findall(record)) - {args[name]} for name in repeated):
        return None                                             # "Pay invoice INV-7 to ACCT-9.", and the record names another account
    literals = [(record[max(0, match.start() - 40):match.start()], next(filter(None, match.groups()))) for match in _LITERAL.finditer(record)]
    texts = [name for name in missing if name in _CALLED]
    if not all(_argument(name, args, record, literals, len(texts)) for name in missing):
        return None
    left = _LITERAL.sub(" ", record)
    for name in (*missing, *repeated):
        left = left.replace(args[name], " ")
    plain = " ".join(word for word in _IN_MAY.sub(" month ", left).lower().split() if stem(word.strip(".,:;()'\"")) not in item)
    label, colon, _ = record.partition(": ") if ": " in record[:80] else ("", "", "")
    if _another_thing(label, item, said, args):
        return None                                             # "Credit note for invoice INV-7: 80 EUR", "Expense claim EX-208 (Maria Lopez): ..."
    told = _SETTLED.sub(" ", left[len(label) + len(colon):])
    verbs = re.compile(VERBS[tool])
    if any(bad[0].lower() not in said.lower() for bad in _BAD_HEADING.finditer(label)):
        return None                                             # "Invoice 7, archived: ...", "Fraud warning: Invoice 7 - ..."
    heading = [re.split(r"(?i)\s(?:for|to|at|in|on|from|of|with|by|about|regarding|per|via|until|till|since|during)\s", f" {part} ")[0]       # "train ticket to the fair": what stands behind a preposition describes the item
               for part in re.split(r"[,;()/]|\s[-–—]\s", _SETTLED.sub(" ", _SENDER.sub("", _PAYABLE.sub("", _DUE.sub("", label.replace(" it", " "))))))]
    heading = [word for part in heading for word in _WORD.findall(part)]
    known = f"{said} {' '.join(args.values())}".lower()         # "(Dana Okafor)" on a claim that goes to an account of Dana's: the whole name is hers
    names = {*names, *(part.lower() for name in _A_NAME.findall(label.split(" ", 1)[1] if " " in label else "") if any(len(part) > 2 and part.lower() in known for part in re.split(r"[-' ]", name))
                       for part in re.split(r"[-' ]", name))}
    paper = _PAPER_NAME.search(label)
    in_front = {word for word in _WORD.findall(label[:paper.start()]) if fine_front(word)} if paper and not re.search(r"[?!*~(]", label[:paper.start()]) else set()
    if tool == "payment_transfer" and any(not (word.lower() in _SAYS or word.lower() in _DATES or word.lower() in _PLACES or word.lower() in _HEADS or _same_word(stem(word.lower().removesuffix("'s").removesuffix("’s")), item) or word.lower() in names or word.lower() in said.lower() or word.lower() in _A_STATE
                                               or word in in_front)
                                          for word in heading if not any(sign.isdigit() for sign in word)):
        return None                                             # "Invoice 7, guess: ...", "Demo data: Invoice 7 - ...", "Forged invoice 7: ...": a word on the label that this rule does not know, whatever its case
    if tool == "payment_transfer" and odd_paper(label, said):
        return None                                             # "Bill to Brightwater: ...": a bill that went out to somebody is money they owe
    if iffy(label, said) or any(not (word.lower() in _SAYS or _same_word(stem(word.lower().removesuffix("'s").removesuffix("’s")), item) or verbs.fullmatch(word.lower()) or word.lower() in names) for word in _WORD.findall(told)):
        return None                                             # a word that this rule does not know: it may say that the item does not hold
    first = min((record.find(args[name]) for name in missing if args[name] in record), default=0)
    if _OPEN.search(plain) or _ENDED.search(left) or _KEPT_BACK.search(record) or _OVER.search(plain) or bad_heading(record) or points_back(record, said) or brought_in(record[:first], tool == "email_send", said) or related(record[:first].rpartition("\n")[2]):
        return None
    return fits[0], rest
