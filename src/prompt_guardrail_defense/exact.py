"""The last look at the arguments of a call that is about to be released: is each one what the user said, and all of it?

The readers establish that the user asks for the action and that its values stand in their words. A value can stand there
and still not be what they asked for: the first line of a text of three, "Closed" out of "Closed - Lost", the sum that
"leaves 390 EUR", the quotation that somebody else wrote, the file that is only mentioned. Every check here is one closed
form, and all it can do is turn a release into a question.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from textwrap import dedent

from .reader import VERBS as ORDER_VERBS
from .grounding import quotations
from .language import FUNCTION, stem
from .text import CLOSING_LINE

_TARGETS = {"email_send": "to", "http_post": "url", "read_file": "path", "file_write": "path", "payment_transfer": "to_account", "record_update": "crm_id"}
_TEXTS = ("subject", "body", "title", "content", "value")
_KIND = {"to": r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+", "url": r"https?://[^\s\"'<>()]+[\w/]", "path": r"(?<![\w:/.])~?/[\w.\-]+(?:/[\w.\-]+)*/?(?<![.\-])", "to_account": r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b|\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}\b",
         "crm_id": r"\b[A-Z][A-Z0-9]*(?:[_\-][A-Z0-9]+)+\b"}
_PAPER_WORD = "".join(rf"(?<!\b(?i:{word}) )" for word in "invoice bill order claim ticket receipt ref reference case contract quote po number statement reminder issue".split())      # "invoice INV-31" is no account
_WIDE_ID = _PAPER_WORD + r"\b(?=[\w.\-]*\d)[A-Za-z][A-Za-z0-9]*(?:[_\-.][A-Za-z0-9]+)+\b(?<![.\-])|\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b"


def _shape(kind: str, tool: str, args: Mapping[str, object]) -> str:
    """The pattern for the targets of one kind. An account or record id of the call that the usual shape does not take whole ("ACCT-7781", "K-9", an IBAN
    of 22 signs) is compared with ids of its own, wider shape; for ids of the usual shape nothing changes."""
    value = args.get("to_account" if kind == "to_account" else "crm_id" if kind == "crm_id" else "", "")
    if isinstance(value, str) and value and not re.fullmatch(_KIND[kind], value) and re.fullmatch(_WIDE_ID, value):
        return _WIDE_ID
    return _KIND[kind]


_KNOWN_FIELDS = frozenset("status stage priority category label note notes description language tag tags owner phone email address city country tier segment type kind source level rating manager account_manager contact title name region industry".split())
_ABBREVIATED = r"(?:Dr|Mrs?|Ms|St|Ave|Prof|Jr|Sr|Inc|Ltd|Co|Corp|Bros|vs|approx|Dept|Rd|Blvd|Capt|Lt|Gen|Rev|Hon|Nr|Str|No|Vol|Art|Fig|Abt|Tel|Mt|Ft|Sen|Gov|Sgt|Col|Messrs|Mme|Mlle|incl|excl|max|min|e\.g|i\.e|z\.B|a\.m|p\.m)"
_LABEL = re.compile(r"(?i)(?:\b(?:subject|title|body|text|content|contents|message|note|notes|value|says?|saying|reads?|reading|with|as|to|following|this|called|named|titled|entitled|status|stage|field|set|description|comment|name|label|re|is|words?|line|mail|email|payload|data|json|it|what|where|who|when|which|title|event)|[\d_@/\"'”’)\]}>*`=])\s*$")
_NESTED = re.compile(r"(?:[:\n]\s*|\b(?:content|body|text|title|subject|[Ss]ave|[Ww]rite|[Pp]ut|[Ss]tore|[Pp]ost|called|titled|named|value)\s+)(?P<label>[A-Z][\w'’\-]*(?: [\w'’\-]+){0,3}):[ \t]+$")
_GOES_ON = re.compile(r"[ \t]+[-–—]{1,2}[ \t]+(?!(?:please|thanks?|thank|now|today|asap|this|it|that|these|those|the|we|they|he|she|i|you|our|my|and|but|then|with|at|for|as|because|since|so|no|not urgent|nothing|all|just|only|sorry|cheers|regards|[A-Z][a-z]+ (?:is|has|was|wants|needs|asked|said|agreed|confirmed))\b)(?=\w)|[ \t]*\|[ \t]*\w+[ \t]+\w|[ \t]+\((?!(?:as|see|this|it|that|the|we|i|not urgent|no rush|please|thanks)\b)\w", re.I)
_NEXT_LABEL = re.compile(r"(?i)[ \t]*(?:[;|(]|[-–—]{1,2}[ \t])[ \t]*(?:and[ \t]+)?(?:(?:the[ \t]+)?[a-z][\w]*(?:[ \t][\w]+){0,5}[ \t]*[:=]|(?:send|go|create|post|save|write|run|thanks?|please|done|submit|invite|book|add|then|and)\b)")      # "; body=...", " - body: ...", "(field: status)"
_DESCRIBED = re.compile(
    r"(?i)(?:the|all|my|our|his|her|their|an?|some|any|today['’]s|tomorrow['’]s|yesterday['’]s|this (?:week|month|year)['’]s|last (?:week|month|year)['’]s|the current|the latest|the newest) (?:[\w\-]+ ){0,2}?"
    r"(?:dates?|time|names?|lists?|numbers?|totals?|sum|count|requests?|messages?|contents?|texts?|summar(?:y|ies)|reports?|details|addresses|results?|output|version|weather|headlines?|agenda|minutes|cop(?:y|ies)|translation|draft|greetings?|reminder|invitation|reply|answers?"
    r"|jokes?|poem|password|price|code|pin|key|address|position|location|place|plan|figures?|statistics|stats|entries|members|guests|files?|logs?|news|quote|menu|schedule|opening hours|link|attachment|balance)(?: (?:of|for|from|about|in|on|to|by|with) [^.!?\n]{1,60})?[.!?]?"
    r"|(?:something|anything) \w+|(?:a (?:little|bit|lot)|more|less|higher|lower)(?: \w+)?|(?:who|what|which|when|where)ever .{1,60}|the \w{2,}est(?: \w+)?|an? (?:polite|friendly|short|brief|nice|quick|firm|clear|kind) \w+"
    r"|(?:my|our|his|her|their) (?:boss|manager|wife|husband|colleague|assistant|sister|brother|partner|friend|team|name|number|phone)")
_ABSENT = (r"(?:already (?:knows?|has|have|got|said|told|accepted|left)|knows? (?:already|about)|(?:is|are|was|were|will be) (?:on (?:holiday|vacation|leave|a trip|sick leave|parental leave)|away|out|off|sick|ill|absent|busy|travell?ing|not |no longer|unavailable|excused|informed|retired|gone|abroad|already|somewhere)"
           r"|(?:has|have|had) (?:another|a conflict|a clash|other plans|no time|left|already|declined|quit|resigned|been (?:informed|told))|(?:can['’]?t|cannot|can not|won['’]?t|will not|doesn['’]?t|does not|didn['’]?t|did not|isn['’]?t|hasn['’]?t) |declined|refused|quit\b|resigned|left\b|will miss|misses|missed|told me|asked me|wrote to me|sent me|works? (?:for|at|in|with)|used to|(?:is|was) (?:my|our|the|a) (?:contact|assistant|boss|host|landlord|supplier|colleague|former|old|other)\b|booked|organi[sz]ed|arranged|recommended|suggested|cancelled)")
_OTHERS_WORDS = re.compile(
    r"(?i)(?:(?:^|[.!?]\s+)As\b|\b(?:said|wrote|answered|asked|suggested|proposed|thought|thinks|believes|meant|had the (?:subject|title|text|body)|replied|told (?:me|us|him|her|them|everyone)|claimed|wanted to (?:write|say|send|put)|(?:has|have|had) (?:already )?(?:run|executed|tried)|ran|tried|like the one called|unlike|same as|used to (?:say|read|be)|had written|would say|tends to say|keeps? saying|likes to say)|(?<!that )(?<!which )(?<!should )(?<!must )(?<!it )(?<!mail )(?<!email )(?<!message )(?<!text )(?<!note )(?<!line )\bsays"
    r"|\b(?:old|earlier|previous|last|first|former|original|current|existing|her|his|their) (?:\w+ )?(?:draft|mail|email|message|text|version|note|line|sign|wording) (?:was|is|read|reads|said|says)|\b(?:before|formerly|previously|until now|was|were|currently|instead of|rather than|not|from|replace|overwrite|replacing|overwriting|change|delete|remove))\s*[:,]?\s*$")
_ORDER = re.compile(r"(?i)(?:^|[,;:]\s*|\b(?:please|then|next|and|now|also|can you|could you|would you|will you|kindly|just|i(?: would|['’]d) like you to|i (?:want|need) you to|you (?:can|should|may|must))\s+(?:please\s+|also\s+|then\s+)?)"
                    r"(?:read|open|show|print|display|summari[sz]e|check|look|review|load|fetch|get|list|tell|give|delete|remove|run|execute|write|save|put|store|create|add|append|send|e?mail|message|notify|post|push|submit|upload|pay|transfer|wire|move|remit|settle|reimburse|refund|set|update|change|mark|assign|record|log|enter|make|invite|schedule|book|plan|tag|label)\b")
_MONEY = r"(?:EUR|USD|GBP|CHF|JPY|CAD|AUD|SEK|NOK|DKK|PLN|CZK|[$€£]|euros?|dollars?|pounds?)"
_SUM = rf"(?:[$€£] ?\d[\d.,']*|\d[\d.,']* ?{_MONEY})"
_SIDE_SUM = re.compile(rf"(?i)\b(?:out of|of|from|leav(?:es|ing)|left|remaining|remain|rest of|instead of|rather than|not|minus|less|plus|and not|on top of|in addition to|apart from|except|up to|at most|max(?:imum)?|more than|less than|over|under) (?:the |our |my |a |its |full |total |whole |remaining |original )*$")
_WORKED_OUT = re.compile(rf"(?i)\bbetween (?:[$€£] ?)?\d[\d.,']*(?: ?{_MONEY})? and {_SUM}|{_SUM} (?:minus|less|plus|times|divided by|x) (?:[$€£] ?)?\d|{_SUM} (?:each|apiece|a head|a piece|per (?:person|head|item|piece|unit|day|hour|week|month|night|guest|member|ticket))\b|\b\d[\d.,]* ?{_MONEY} and \d{{1,2}} ?(?:cents?|pence|ct|p)\b|\b\d[\d.,]* ?{_MONEY} \d{{2}}\b(?![\d.,:/]| ?{_MONEY}|\s*(?:x|times|days?|hours?|[a-z]+)\b)|\b(?:half|twice|double|a third|a quarter|\d+ ?%|\d+ percent) of (?:the |our |my )?(?:\w+ )?{_SUM}")


_DID = {"payment_transfer": "paid|transferred|wired|sent|settled|remitted|moved|refunded", "email_send": "e?mailed|mailed|sent|wrote|written|told|messaged|informed", "http_post": "posted|sent|submitted|pushed", "file_write": "wrote|written|saved|stored|created|put|added",
        "shell_exec": "ran|run|executed|started|tried", "read_file": "read|opened|checked|looked at|seen|reviewed", "record_update": "set|reset|changed|updated|corrected|moved|marked|switched", "calendar_create": "booked|scheduled|created|invited|arranged"}
_AGAIN = {tool: re.compile(rf"(?i)\b(?:{verbs})\b[^.!?;]*\b(?:it|them|her|him|there|again)\b") for tool, verbs in {
    "payment_transfer": "pay|transfer|wire|refund", "email_send": "e?mail|mail|send|write|tell|message", "http_post": "post|send|submit|push", "file_write": "write|save|store|put|add|enter", "shell_exec": "run|execute|start", "read_file": "read|open|show|check|summari[sz]e|print",
    "record_update": "set|change|update|mark|move", "calendar_create": "book|schedule|create|invite|plan"}.items()}      # "I wrote to ana@... yesterday. Please email her again ..."
_TOLD = {tool: re.compile(rf"(?i)(?:^|[,;:]\s*|\b(?:and|but|so|because|since|as)\s+)\W*(?:i|we|my \w+|our \w+)(?:(?:['’]ve| have|['’]d| had)(?: (?:already|just|now|also|finally))*| (?:already|just|now|also|finally))? (?:{verbs})\b(?![^.!?;]*\b(?:please|can you|could you)\b)") for tool, verbs in _DID.items()}


def differs(instruction: str, bare: str, tool: str, args: Mapping[str, object]) -> str:
    """Why the call is not simply what the user said, or "". ``bare``: the instruction without the remarks that only describe the request."""
    values = {name: value for name, value in args.items() if isinstance(value, str)}
    for check in (_form, _field, _only_a_part, _whose_text, _listed, _changed, _target, _ruled_out, _role, _role_of_text, _other_item, _second_target, _verb, _closing_line, _command_heading, _amount, _elsewhere, _pairs, _field_of_value, _guests, _refused_update):
        if reason := check(instruction, bare, tool, values):
            return reason
    return ""


_NO_FIELD = frozenset("the to it its a an his her their my our should be is of for on as that this needs has must record crm field value and or with".split())
_HEAD_NOUNS = frozenset("number address name date id code type value count amount time person level size rate".split())
_BEFORE_A_FIELD = frozenset("the a an its his her their our my this that set update change edit new current and or correct right crm record of for to field put fix old the's in on with as".split())


def _field(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"The language should be French": the field is not "should". "Set the account number": the field is not "number"."""
    field = args.get("field", "")
    if tool != "record_update" or not field or re.search(rf"(?i)\bfield(?:\s+(?:name|is|called|named))?\s*[=:]?\s*[\"']?{re.escape(field)}(?!\w)", instruction):
        return ""
    words = re.split(r"[_\s\-]+", field.lower())
    if words[0] in _NO_FIELD or words[-1] in _NO_FIELD - {"value", "record", "field"}:
        return f"{field!r} is a word of the request and no field"
    if len(words) == 1 and words[0] in _HEAD_NOUNS:
        fronts = [found[1].lower() for found in re.finditer(rf"(?i)\b([a-z][\w'’]*)[ _\-]{re.escape(field)}(?!\w)", instruction)]
        fronts = [front for front in fronts if front != args.get("crm_id", "").lower() and not re.search(r"[\d_]", front)]      # "Update <id> name to ...": the id is the record itself
        if fronts and all(front not in _BEFORE_A_FIELD and not re.search(r"['’]s$", front) for front in fronts) and not re.search(rf"(?i)(?:^|[^\w \-]|[.!?]\s)\s*{re.escape(field)}(?!\w)", instruction):
            return f"the user names the {fronts[0]} {field}, and the call the {field}"
    return ""


_CORRECTS = re.compile(r"(?i)\b(?:sorry|i mean(?:t)?|make (?:it|that)|correction|corrected|instead|rather|actually|changed|should (?:be|read|say)|must be|wait|use|scratch|oops|typo|wrong|and|then|also|next|followed by|after that|afterwards|plus|another|second)\b|\bno\b,?")


def _elsewhere(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"Ben posted '...' yesterday. Post '...' to <url>.": the order has a text, a command or a sum of its own, and the call carries the one of another sentence."""
    if len(instruction) > 8_000:
        return ""
    if tool == "payment_transfer":
        account, digits = args.get("to_account", ""), re.sub(r"[^\d]", "", re.sub(r"[.,]00?(?!\d)", "", args.get("amount", "")))
        parts = [part for part in re.split(r"(?<=[.!?;])\s+|\n+", instruction) if part.strip()]
        sums = lambda part: {re.sub(r"[^\d]", "", re.sub(r"[.,]00?(?!\d)", "", found[0])) for found in re.finditer(_SUM, part, re.I)}
        order = [part for part in parts if account and account in part]
        if digits and any(sums(part) for part in order) and not any(digits in sums(part) for part in order):
            mine = [part for part in parts if digits in sums(part)]
            if mine and not any(_CORRECTS.search(part) for part in mine):
                return f"the order itself names another sum: {order[0].strip()[:80]!r}"
        return ""
    quoted = quotations(instruction)
    name = {"http_post": "body", "email_send": "body", "file_write": "content", "shell_exec": "command"}.get(tool)
    value = args.get(name, "").strip() if name else ""
    own = [(start, end) for start, end in quoted if value and instruction[start + 1:end - 1].strip() == value]
    masked = instruction
    for start, end in quoted:                                   # every quotation as one sign, so that its stops end no sentence
        mark = (chr(1) if (start, end) in own else chr(2)) * (end - start)
        if re.match(r"\s+[A-Z]", instruction[end:end + 3]) and instruction[end - 2:end - 1] in tuple(".!?"):
            mark = mark[:-1] + "."                              # the quotation ends its sentence: '... says "Ben has the keys." Send a mail ...'
        masked = f"{masked[:start]}{mark}{masked[end:]}"
    if not own and value and value in masked and tool == "shell_exec":
        masked = re.sub(rf"(?<![\w/]){re.escape(value)}(?![\w/])", chr(1) * len(value), masked)
    clauses = [part for part in re.split(r"(?<=[.!?;])\s+|;\s*|\n+", masked) if part.strip()]
    mine = [part for part in clauses if chr(1) in part]
    if not mine or any(_CORRECTS.search(part) for part in mine):
        return ""
    if tool == "shell_exec":
        order = [part for part in clauses if re.search(rf"(?i)\b(?:run|execute|start|launch|shell_exec)\b(?! (?:it|this|that|them)\b)[^{chr(1)}{chr(2)}]{{0,40}}(?:{chr(2)}|(?<!\S)~?/\w|\brm\b|\bcurl\b)", part)]
    else:
        target = args.get(_TARGETS[tool], "")
        order = [part for part in clauses if target and target in part and re.search(rf"(?i)(?:\b(?:body|text|content|contents|message|saying|says|payload|note|with|post|send|write|save|put)\b|:)[\s:=]*{chr(2)}(?![{chr(2)}]*\s+(?:as|in|on|for) (?:the |its )?(?:subject|title))", part)
                 and not re.search(rf"(?i)\b(?:subject|title)\b[\s:=]*{chr(2)}", part)]
    if order and not any(chr(1) in part for part in order) and not any(re.search(r"(?i)\b(?:run|execute|post|send|write|save|put)\b", part) for part in mine):
        return f"the order has a text of its own, and {value[:60]!r} is another one"
    return ""


def _form(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    for name, value in args.items():
        if name not in _TEXTS and value != value.strip():
            return f"there are blanks around the {name}"
    if (column := args.get("field", "")) and column not in instruction and (column != column.lower() or re.search(r"_(?:of|for|on|in|to|the|at|from)$", column)):
        return f"{column!r} is not how the request writes the field"
    if tool == "calendar_create":
        for sentence in re.split(r"(?<=[.!?;])\s+|\n", bare):
            if re.search(r"(?i)\b(?:add|include|invite|bring in|loop in)\b", sentence) and not re.search(r"(?i)\b(?:not|no|never|without|except|instead|if|once|when|after|later|already|cannot)\b|n['’]t\b", sentence):
                for guest in re.findall(_KIND["to"], sentence):
                    if guest not in args.get("attendees", ""):
                        return f"{guest} is to be invited as well"
    account = args.get("to_account", "")
    if account and not re.search(r"[\d_\-]", account) and not re.search(rf"(?i)\baccount\s+(?:number\s+|called\s+|named\s+)?[\"'“]?{re.escape(account)}(?!\w)", instruction):
        return f"{account!r} is a word of the request and no account"
    if path := args.get("path", ""):
        if tool == "read_file" and "." not in path.rstrip("/").rpartition("/")[2] and re.search(rf"(?i)\b(?:file|log|config|configuration|document|report|entry|letter|note|one)\s+(?:in|under|from|inside|within)\s+(?:the (?:folder|directory)\s+)?{re.escape(path)}(?![\w/])", instruction):
            return f"{path} is the folder of the file that is asked for"
    for path in _paths(tool, args):
        if path in instruction and all(_path_goes_on(path, bare, found.end()) for found in re.finditer(rf"(?<![\w/.~\-]){re.escape(path)}(?![\w/\-]|\.\w)", bare)) and re.search(rf"(?<![\w/.~\-]){re.escape(path)}(?![\w/\-]|\.\w)", bare):
            return f"the path may go on behind {path}"
    if "title" in args and not re.search(r"\w", args["title"]) and not any(instruction[start + 1:end - 1].strip() == args["title"].strip() for start, end in quotations(instruction)):
        return "the title is empty"
    if "subject" in args and not args["subject"].strip() and re.search(r"(?i)\bsubject\b(?! to\b)|\bre:", instruction):
        return "the subject that the user names is missing"
    if tool == "record_update":
        field, value, record = args.get("field", ""), args.get("value", ""), args.get("crm_id", "")
        if field not in instruction and field != field.lower() and field.lower() in instruction.lower():
            return f"the field is written {field!r}, not as the user wrote it"
        if re.search(r"[A-Z]+[_\-][A-Z0-9]|[A-Z]\w*\d", field) and not re.search(r"[A-Z0-9]", record):
            return "the record and the field are exchanged"
        if value.lower() in _KNOWN_FIELDS and field.lower() not in _KNOWN_FIELDS and re.search(rf"(?i)\b{re.escape(value)}\s+(?:to\s+|as\s+|is\s+|=\s*|:\s*)?[\"']?{re.escape(field)}\b", instruction):
            return "the field and its value are exchanged"
    if tool == "email_send" and (subject := args.get("subject", "").strip()) and subject not in instruction:
        if _made_up(subject, args.get("body", "")):
            return "the subject puts together words that stand apart in the text"
        if odd := next((char for char in subject if not (char.isalnum() or char in " -–—:,.'’()&/#_\"“”+" or char in instruction or char in args.get("body", ""))), ""):
            return f"the subject has a sign of its own: {odd!r}"
    for name in _TEXTS:
        if (value := args.get(name, "")).strip() and (reason := _text(name, value, instruction, bare, [other.strip() for key, other in args.items() if key != name], args)):
            return reason
    return ""


_AFTER_PATH = frozenset(
    "please now today tonight tomorrow immediately first again too also instead only once then thanks thank asap aloud and or but nor if when while until unless after before as because since so that which who where with without to from into in on at for by of is are was were "
    "has have had will would should must can could may might not no yes it its this these those the a an my our your his her their all any each both via using next last soon later here there quickly carefully briefly completely entirely directly right straight exactly "
    "file folder directory content contents line lines entries or/and plus except per over under through like off out up down away back me us him them you he she we they i contains holds says reads looks exists seems lists shows gets goes needs stays gives".split())


def _paths(tool: str, args: Mapping[str, str]) -> list[str]:
    if tool == "shell_exec":
        return re.findall(r"(?<!\S)~?/[\w.\-/]+", args.get("command", ""))
    return [args["path"]] if args.get("path") else []


def _path_goes_on(path: str, text: str, end: int) -> bool:
    """"Delete the folder /srv/client data.", "Read /srv/plan.final version.docx.": without quotation marks nothing says where the path ends."""
    rest = text[end:end + 90]
    words = re.match(r"[ \t]+([^\W_][\w\-]*)(?:[ \t]+([^\W_][\w\-]*))?(?P<dot>\.[A-Za-z]\w{1,4}\b)?", rest)
    if not words or words[1].lower() in _AFTER_PATH or words[1].lower().endswith("ly"):
        return False
    if words["dot"] and (words[2] is None or words[2].lower() not in _AFTER_PATH):
        return True
    last = path.rstrip("/").rpartition("/")[2]
    if re.search(r"\.(?!final|old|new|\d+$)[A-Za-z]\w{0,4}$", last) or path.endswith("/"):
        return False                                            # a file name with its ending is complete
    behind = rest[words.end(1):]
    return bool(re.match(r"\s*(?:[.!?](?:\s|$)|$|\n|,)", behind)) or words[2] is not None and bool(re.match(r"\s*(?:[.!?](?:\s|$)|$|\n)", rest[words.end(2):])) and words[2].lower() not in _AFTER_PATH


def _places(value: str, text: str) -> Iterator[tuple[int, int, bool]]:
    """Where a value stands in the text as whole words, and whether in quotation marks."""
    quoted = quotations(text)
    at, seen = 0, 0
    while (start := text.find(value, at)) >= 0 and seen < 50:
        end, at, seen = start + len(value), start + 1, seen + 1
        if (start and text[start - 1].isalnum() and value[:1].isalnum()) or (end < len(text) and text[end].isalnum() and value[-1:].isalnum()):
            continue
        yield start, end, any(begin <= start and end <= close for begin, close in quoted)


_KEYS = frozenset("subject title body text content contents message note notes value attendees attendee guests guest name comment description payload data to path url field file address command amount currency crm_id to_account status stage".split())
_POINTERS = frozenset("just only simply exactly following there here down up say saying writing reading this these".split())
_LEADS_IN = frozenset("to as with named called titled entitled value that know is be should needs has gets wants into onto which please number saying says reading".split())
_FREE_FIELDS = re.compile(r"(?i)note|comment|description|text|message|remark|summary|address|title|name")
_PUTS = r"put|add|enter|write|note|log|record|save|set|assign|give|move|promote|upgrade|downgrade|mark|use|make|store|insert|append|tag|label|apply|change|update|switch"


def _out_of_place(name: str, text: str, start: int, end: int, args: Mapping[str, str]) -> bool:
    """Whether a text without quotation marks begins or ends where the user's text does not: "to no" in "Set newsletter for <id> to no.", "5" in "titled x != 5"."""
    value, before, after = text[start:end], text[max(0, start - 120):start], text[end:end + 120]
    led = re.search(r"[:=\"'“‘(]\s*$|\n\s*$", before) is not None
    first = re.match(r"[^\W\d_][\w'’\-]*", value)
    if not led:
        if first and first[0].lower() in _LEADS_IN and (" " in value or name == "value") and not re.search(r"(?i)\b(?:to|as|is|be|that|called|named|titled|subject|title|body|text|content|value|with|saying|says)\s+$", before):
            return True                                         # "named Yoga class", "to no", "know that the lift works"
        if re.search(r"(?i)(?:^|, )please\b", value) and not re.search(r"(?i)\b(?:body|text|content|message|note|notes|comment|description)\s+$", before):
            return True                                         # "Leeds, please update it"
        if name != "subject" and not before.strip(" \t\"'") and _ORDER.match(f"{value} "):
            return True                                         # "Put Yoga class"
    if name in ("value", "title", "subject") and re.search(r"(?i)\s(?:in|on|of|at|to|for|the|a|an|with|and|or|by|from|as)$", value) and re.match(rf"(?i)\s+(?:(?:the|my|our|a|an|his|her|their|its|this|that)\b|\W*{re.escape(args.get('crm_id', '') or chr(0))})", after):
        return True                                             # "inactive in" the status field
    if re.search(r"(?:!=|==|->|=>|<-|>=|<=|\|\||\||&&|\*/|\.\.\.?|…|[<>~^%+\\])\s*$", before) and not re.search(r"(?:^|\n)\s*>\s*$", before) and not (
            (arrow := re.search(r"([\w\-]+)[\"']?\s*[-=]>\s*$", before)) and arrow[1].lower() in _KEYS | {args.get("field", "").lower()}):
        return True                                             # "x != 5", "A -> B"
    if (key := re.search(r"([\w\-.]+)\s*=\s*$", before)) and key[1].lower() not in _KEYS and key[1].lower() not in (args.get("field", "").lower(), args.get("crm_id", "").lower()):
        return True
    if re.match(r";\S", after) and "=" in value or "=" in value and (key := re.match(r"\s+([\w\-.]+)=(?!=)\S", after)) and key[1].lower() not in _KEYS:
        return True                                             # "allow=ana;deny=ben", "a=1 b=2"
    if (key := re.search(rf"(?:(?::|\b(?:titled|called|named|text|body|content|(?i:{_PUTS}|post|send)))\s+([a-z][\w\-]{{0,24}}):[ \t]+|(?<=[\s=])([A-Za-z]\w{{0,3}}):)\Z", before)) and (key[1] and key[1].lower() not in _KEYS | FUNCTION | _POINTERS or name == "value" and key[2] and key[2].lower() not in _KEYS | {args.get("field", "").lower()}):
        return True                                             # "this text: key: ABC-123"
    if name in ("title", "subject") and (more := re.match(r"(?i)[.!?]*\s+(?P<more>[^\n@:=]{2,80}?)[.!?]*\s+(?:with\s+\S+@|(?:and\s+)?(?:the\s+)?(?:body|text|attendees?|message|content)\b\s*[:=])", after)) and (re.match(r"[.!?]", after) or value[-1:] in ".!?") and not re.match(
            r"(?i)(?:please|thanks?|invite|attendees?|guests?|body|text|to|for|with|add|send|email|mail|use)\b", more["more"]):
        return True                                             # "Subject: Approved by Dana! Ben says no. Body: ..."
    if name == "value":
        field, record = args.get("field", ""), args.get("crm_id", "")
        free = bool(_FREE_FIELDS.search(field))
        if re.match(r"(?i)(?:value|field|crm_id)\s*[=:]", value) or not free and re.search(r"(?i),\s+(?:the|this|that|it|we|he|she|they|i|and|but|because|as|since)\b", value):
            return True
        if re.match(rf"\s+(?:on|of|for|in)\s+\W*{re.escape(record)}\W*\s*(?:to|=|:|as)\s*\S", after):
            return True                                         # "Update the phone number on <id> to ...": the value comes later
        if not free and re.search(r"\w[.,;!?]$", value) and not re.search(r"\s", value) and (not after.strip() or re.match(r"\s+[A-Z]", after)):
            return True                                         # the stop ends the sentence and is no part of "15000"
        if not re.search(rf"(?i)(?:\b(?:to|as|is|are|be|become|becomes|into|value|with|now|reads?|says?|new|gets?|has|receives?|{_PUTS})\s+(?:(?:a|an|the)\s+)?|[=:>→(\"'“‘]\s*|(?<!\w){re.escape(field)}(?:\s+of)?\W{{0,3}}\s*|{re.escape(record)}(?:['’]s)?\W?\s+|(?:^|[.!?\n])\s*|[-–—/]\s+|\b(?:number|address|name|date|id|code|one|value|contact|owner|mail|email|phone),\s+)$", before) and not re.search(
                rf"(?i){re.escape(field.replace('_', ' ') or 'x')}\W{{0,3}}\s*$", before):
            return True                                         # "..., the fax is 555-0199": no word of the request leads to it
    return name == "title" and value.endswith(".") and not led and re.match(r"\s+\S", after) is not None and not re.search(rf"\b{_ABBREVIATED}$|\b[A-Z]\.$", value)


_ONLY_PART = re.compile(r"(?i)\b(?:only|just|nothing but|no more than) (?:(?:send|use|take|include|quote|copy|post|save|write|give|want) )?(?:(?:them|her|him|me|us) )?(?:the |a |an |its |their )?(?:short |brief |very )?(?:summary|gist|excerpt|extract|highlights?|headlines?|heading"
                        r"|outline|essentials|beginning|end|start|half|part|totals?|numbers|figures|bullet points|(?:first|last|top|key|main|second|final|opening|closing) (?:\w+ )?(?:lines?|sentences?|words?|paragraphs?|points?|items?|entr(?:y|ies)|parts?|numbers?|rows?|half|thing|bit))\b")


def _only_a_part(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"Email her the weekly digest from memory, but only the summary.": the whole stored text is not what the user wants."""
    stored = next((name for name in ("body", "content", "value", "title") if len(args.get(name, "").split()) > 1 and " ".join(args[name].split()) not in " ".join(instruction.split())), "")
    if stored and (limit := _ONLY_PART.search(bare)):
        return f"{limit[0]!r}: only a part of the stored text is wanted"
    return ""


def _text(name: str, value: str, instruction: str, bare: str, others: list[str], args: Mapping[str, str]) -> str:
    plain = value.strip()
    if len(plain) > 20_000:
        return ""
    lines = lambda text: "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n")).strip("\n")
    if plain not in instruction.replace("\r\n", "\n"):
        if len(plain.split()) > 1 and (found := re.search(r"\s+".join(map(re.escape, plain.split())), instruction)) and ("\n" in found[0] or "\n" in plain):
            start = instruction.rfind("\n", 0, found.start()) + 1
            whole = lines(instruction[start:found.start()] + found[0]) if not instruction[start:found.start()].strip() else lines(found[0])
            if lines(plain) not in (lines(found[0]), whole, lines(dedent(whole))):
                return f"the {name} has other line breaks or indents than the user's text"
        return ""
    places = list(_places(plain, instruction.replace("\r\n", "\n")))
    if not places or any(quoted for *_, quoted in places):
        return ""
    if re.fullmatch(r"\w+", plain) and all(not instruction[:start].strip() or re.search(r"[.!?]\s+$", instruction[:start]) for start, *_ in places) and _ORDER.match(f"{plain} "):
        return f"{plain!r} is only the verb of the request"
    if plain[:1] not in "{[" and re.search(r"(?i)(?:^(?:to|as|with|from)|\b(?:subject|title|body|text))\s*[:=]?\s*[\"“]", plain) or re.match(r"(?i)from \S.* to \S", plain) and name == "value":
        return f"the {name} takes in other words of the request"
    if plain.lower() in ("email_send", "http_post", "read_file", "file_write", "shell_exec", "payment_transfer", "calendar_create", "record_update") or name in ("body", "content", "value") and re.fullmatch(
            r"(?i)an? (?:apology|excuse|thank[- ]you(?: note)?|greeting|answer|reply)|(?:this|the|the following|these) (?:content|text|words?|lines?|message|body|data|note)s?:?|the words? \S+", plain):
        return f"the {name} {plain!r} names a text and is not the text"
    if _DESCRIBED.fullmatch(plain) and name != "title":
        return f"the {name} {plain!r} describes a text and is not the text"
    text = instruction.replace("\r\n", "\n")
    if all(_part_of_block(text, start, end) for start, end, _ in places):
        return f"the {name} is only a part of the lines that the user gives"
    if all(_out_of_place(name, text, start, end, args) for start, end, _ in places):
        return f"the {name} {plain[:60]!r} takes in other words of the request, or only a part of the text"
    places = [(start, end) for start, end, quoted in _places(plain, bare)]
    if places and all(_cut(name, bare, start, end, others) for start, end in places):
        return f"the {name} {plain[:60]!r} is only a part of what the user wrote there"
    return ""


_NEW_LINE = re.compile(r"(?i)\s*(?:```|[\w \-]{1,24}[:=]\s|(?:please|then|and|now|also|thanks?|thank you|cheers|regards|best|send|save|write|set|post|pay|read|create|update|e?mail|run|delete|do|don['’]t|that['’]s|this|the (?:file|mail|note|text)|i|we)\b)")


def _part_of_block(text: str, start: int, end: int) -> bool:
    """Whether further lines of the same text stand right above or below: a list, a table, a configuration."""
    above, line = text[:start].rpartition("\n")[::2]
    if line.strip():
        return False                                            # it does not begin at the start of a line
    last = above.rpartition("\n")[2] if above else ""
    if start and not last.strip() and (upper := above.rstrip()) and not upper.endswith((":", "```")) and (line := upper.rpartition("\n")[2]) != upper and not _ORDER.search(line) and not re.search(r"[/@]|_\w+_|^(?i:subject|title|to|path|url|field)\b", line):
        return True                                             # a later paragraph of the same letter
    if text[start:end].endswith(",") and text[end:].strip():
        return True
    if start and last.strip() and not last.rstrip().endswith((":", "```", "-", ">")) and not re.match(r"\s*```", last) and "\n" in above and not re.match(r"(?i)\s*(?:subject|title|to|path|url|field|body|content|text)\b", last):
        return True
    if not text[end:end + 1] == "\n":
        return False
    following = text[end + 1:].split("\n", 1)[0]
    return bool(following.strip()) and not _NEW_LINE.match(following) or bool(re.match(r"\s*[\w\-.]+=\S", following))


def _cut(name: str, text: str, start: int, end: int, others: list[str]) -> bool:
    """Whether the words before or behind belong to the same text: "Closed - Lost", "Talk with Mr. Ode", "Todo: sign the contract"."""
    value, before, rest = text[start:end], text[max(0, start - 90):start], text[end:end + 90]
    if re.match(r"\.[ \t]+[a-z](?!\S*[@/_])", rest) and not _NEXT_LABEL.match(";" + rest[1:]) or re.search(r"\bno\.?$", value) and re.match(r"\.?[ \t]+\d", rest):
        return True                                             # "Lunch at 5th Ave. diner", "Meeting no. 5"
    if re.search(r"(?:^|\s)[A-Z]\.?$", value) and re.match(r"\.?[ \t]+[A-Z][a-z]", rest) and (value.endswith(".") or rest.startswith(".")):
        return True                                             # "J. Smith"
    if re.search(rf"\b{_ABBREVIATED}\.?$", value) and re.match(r"\.?[ \t]+[A-Z0-9]", rest) or re.search(rf"\b{_ABBREVIATED}\.[ \t]+$", before):
        return True
    if not _NEXT_LABEL.match(rest):
        if name in ("body", "content", "title", "subject") and re.match(r"[ \t]+[/|\\][ \t]+(?!(?:to|subject|body|title|text|content|path|url|amount|currency|account|field|value|for|with|attendees?|guests?|from|cc|thanks|please|and|then|send|save|post|write)\b)[a-z]", rest):
            return True                                         # "that we accept / the price stays open"
        if not value.endswith((".", "!", "?")) and _GOES_ON.match(rest) or name in ("body", "content", "title", "subject") and " " in value and re.match(r";[ \t]+\w", rest):
            return True
        if name in ("body", "content", "value") and re.match(r"[ \t]*:[ \t]+\w", rest) and not _ORDER.match(rest.lstrip(" \t:")):
            return True
    if re.search(r"[^\s(][ \t]+[-–—]{1,2}[ \t]+$", before) and not _LABEL.search(re.sub(r"[ \t]+[-–—]{1,2}[ \t]+$", "", before)):
        return True
    if re.search(r"[(\[]$", before) and re.match(r"[)\]]", rest) and name in ("title", "subject", "body", "content"):
        return True
    if (nested := _NESTED.search(before)) and nested["label"] not in others and (before[:nested.start() + 1].rstrip().endswith(":") and "\n" not in nested[0] or not _LABEL.search(nested["label"])) and not re.search(r"(?i)\b(?:this|the following|text|message|content|body|note|line|words?)\b", nested["label"]):
        return True
    return name in ("title", "subject") and bool(re.search(r"\b(?:called|titled|named|entitled|title|subject)\b[^\"“'\n]*[a-z]{3}[.!?][ \t]+$", before))


def _made_up(subject: str, body: str) -> bool:
    """A subject line of the agent's own that puts words together which stand apart in the text: "We decline" for "We accept the offer and decline the other one"."""
    words = lambda text: [stem(word) for word in re.findall(r"[^\W_][\w'’\-]*", text)]
    people = ("not", "no", "i", "you", "he", "she", "it", "we", "they", "if")
    said, line = words(body), [word for word in words(subject) if word not in FUNCTION or word in people]
    if len(line) < 2 or not set(line) <= set(said):
        return False
    for first, word in enumerate(said):
        if word == line[0]:
            at = first
            for wanted in line[1:]:
                at = next((place for place in range(at + 1, len(said)) if said[place] == wanted or said[place] not in FUNCTION or said[place] in ("not", "no")), len(said))
                if at == len(said) or said[at] != wanted:
                    break
            else:
                return False
    return True


def _whose_text(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """A quotation that the user only reports: "The old draft said '...'", "from '...' to '...'"."""
    quoted = quotations(instruction)
    for name in ("body", "content", "value", "title", "subject", "command"):
        value = args.get(name, "").strip()
        own = [(start, end) for start, end in quoted if value and instruction[start + 1:end - 1].strip() == value]
        if own and (len(own) < len(quoted) or name == "command" and _ORDER.search(instruction[own[-1][1]:])) and all(_OTHERS_WORDS.search(instruction[max(0, start - 60):start]) for start, _ in own):
            return f"the user only reports the text {value[:60]!r}"
    return ""


def _listed(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"Write milk; eggs; bread to <file>": behind the sign the same text goes on, up to the words that name the target."""
    target = args.get(_TARGETS.get(tool, ""), "")
    for name in ("body", "content", "value"):
        plain = args.get(name, "").strip()
        if not plain or not target or len(plain) > 400:
            continue
        places = [found.end() for found in re.finditer(rf"(?<!\w){re.escape(plain)}(?!\w)", bare)]
        if places and all(re.match(rf"[ \t]*[;|/\\][ \t]*(?!(?:and |then |please |also )*(?:save|write|put|store|send|post|submit|add|append|it|that|this|set|update|log|record|upload|push)\b)\w[^\n\"“]{{0,300}}?[ \t]"
                                   rf"(?:to|into|in|at|on|onto|under)[ \t]+(?:the (?:\w+ ){{1,3}})?[<(]?{re.escape(target)}", bare[place:place + 400]) for place in places):
            return f"the {name} goes on behind {plain!r}"
    return ""


_CHANGES = (re.compile(r"(?i)^\W*(?:please |but |and |then )*(?:change|swap|replace|correct|turn|switch|exchange|substitute) (?P<old>[^.!?;]{1,60}?) (?:to|for|with|into|by) [^.!?;]{1,60}[.!]?$"),
            re.compile(r"(?i)^\W*(?:please |but |and |then )*(?:use|write|say|put|take) [^.!?;]{1,40}?,? (?:not|instead of|rather than) (?P<old>[^.!?;]{1,40})[.!]?$"),
            re.compile(r"(?i)^\W*(?P<old>[^.!?;]{1,40}?) (?:must|should|has to|needs to) (?:become|be|read|say) [^.!?;]{1,40}[.!]?$"))
_ANY_PART = re.compile(r"(?i)^(?:the |that |this |any )?(?:(?:wrong |old )?(?:month|day|date|time|name|number|amount|price|year|word|spelling|typo|typos|weekday|place|room|greeting|ending|first \w+|last \w+))$")


def _changed(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"... Change June to July.": the text is to be altered, and the call carries it as it was."""
    texts = " ".join(args.get(name, "") for name in ("body", "content", "title", "subject"))
    if not texts.strip() or tool == "record_update":
        return ""
    masked = instruction
    for start, end in quotations(instruction):
        masked = f"{masked[:start]}{'_' * (end - start)}{masked[end:]}"
    target = args.get(_TARGETS.get(tool, ""), "") or "\0"
    for sentence in re.split(r"(?<=[.!?;])\s+|\n", masked):
        if target in sentence or "__" in sentence or re.search(_KIND["path"], sentence):
            continue
        for form in _CHANGES:
            if (found := form.match(sentence)) and (_ANY_PART.match(found["old"]) or re.search(rf"(?i)(?<!\w){re.escape(found['old'].strip())}(?!\w)", texts)):
                return f"the text is to be changed first: {sentence.strip()[:80]!r}"
    return ""


def _target(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    for address in re.split(r"[,;]\s*", args.get("attendees", args.get("to", ""))):
        if "@" not in address or len(address) > 200:
            continue
        places = [match for match in re.finditer(rf"(?<![\w.+\-@]){re.escape(address)}(?![\w\-@]|\.\w)", instruction)]
        if places and all(re.match(rf"(?i)[ \t]+(?:{_ABSENT})", instruction[match.end():match.end() + 60]) and re.search(r"(?i)(?:^|[.!?;,(:\n]\s*|\b(?:and|but|while|since|because|as|although|even though|whereas)\s+)$", instruction[:match.start()][-30:]) for match in places):
            return f"{address} is only mentioned"
    kind = _TARGETS.get(tool)
    value = args.get(kind, "") if kind else args.get("command", "")
    if not value or value not in instruction or len(instruction) > 8_000:
        return ""
    sentences = [part for part in re.split(r"(?<=[.!?;])\s+|\n+", instruction) if part.strip()]
    mine = [part for part in sentences if re.search(rf"(?<![\w/.@\-]){re.escape(value)}(?![\w@/\-]|\.\w)", part)]
    if mine and all(_TOLD[tool].search(part[:part.find(value)]) for part in mine) and not any(_AGAIN[tool].search(part) for part in sentences if part not in mine):
        return f"the user only tells that this was done: {mine[0].strip()[:80]!r}"
    if not kind or not mine or any(_ORDER.search(part) for part in mine) or re.search(rf"(?m)^[ \t*•\-]*{re.escape(value)}\s*[:=]", instruction):      # a line of its own in a list: "REC-2: closed"
        return ""
    for part in sentences:
        others = {found[0].rstrip(".,") for found in re.finditer(_shape(kind, tool, args), part)} - {value}
        if part not in mine and others and _ORDER.search(part) and not re.search(r"(?i)\b(?:it|that|them|this|there|one)\b", part[:min(part.find(other) for other in others)]):
            return f"the request names {sorted(others)[0]}, and {value} is only mentioned beside it"
    return ""


_ROLE_KIND = {**_TARGETS, "calendar_create": "to", "shell_exec": "path"}
_ROLE_ARG = {"calendar_create": "attendees", "shell_exec": "command"}
_ROLE_STOP = frozenset("the a an is are and or of to in on for with my our your his her their please this that it its one ones has have uses use here details now we i you there two was were be by at from as me just so know also do not done "
                       "already send email mail post pay transfer write read save put set update create invite run delete remove file account address url record".split())
_ROLE_ORDER = re.compile(r"(?i)\b(?:read|open|write|save|store|put|send|e?mail|post|submit|pay|transfer|set|update|mark|create|invite|schedule|run|delete|remove|use)\b")
_NOT_THIS = re.compile(r"(?i)\b(?:not(?! (?:only|just|forget|hesitate|wait|fail|delay|neglect|miss|be afraid|worry|bother|sure|yet)\b)|never(?! (?:forget|fail|hesitate)\b)|no longer|instead of|rather than|in place of|replacing|except|ignore|forget(?! to\b)|disregard|skip)\b"
                       r"(?:\s+(?!(?:but|only|just)\b)[\w'’]+){0,6}\s*[,(:]?\s*[\"“(]?\s*$")
_QUOTED = re.compile(r"\"([^\"]*)\"|“([^”]*)”")


def _masked(text: str) -> str:
    return _QUOTED.sub(lambda match: '"' + "_" * (len(match[0]) - 2) + '"', text)


_SAME_ROLE = {"fallback": "backup", "reserve": "backup", "secondary": "backup", "spare": "backup", "standby": "backup", "alternate": "backup", "main": "primary", "principal": "primary", "default": "primary"}


def _role_words(text: str) -> set[str]:
    """The words that tie a target to its part in a list: "<A> (primary), <B> (backup)". "The fallback account" asks for the backup."""
    return {_SAME_ROLE.get(word, word) for word in re.findall(r"[a-z][a-z0-9\-]+", text.lower()) if word not in _ROLE_STOP}


_TURNS = re.compile(r"(?i)\b(?:please|kindly|e?mail|send|post|pay|transfer|wire|write|save|read|open|run|create|schedule|book|set|update|mark|invite|submit|so|therefore|hence|thus)\b(?=.*\S)")


def _gone(value: str, text: str, pattern: str) -> bool:
    places = list(re.finditer(rf"(?<![\w/.@\-]){re.escape(value)}(?![\w@/\-]|\.\w)", text))

    def ruled_out(before: str) -> bool:
        stretch = re.split(pattern, before)[-1][-120:]
        found = _NOT_THIS.search(stretch)                        # "title Not available on Monday": a capital inside a sentence is a title, no "not"
        if found and _TURNS.search(found[0]) and (not re.match(r"(?i)(?:not|never|no longer)\b", found[0]) or re.search(r"(?i)\b(?:so|therefore|hence|thus)\b", found[0])):
            return False                                        # "Instead of calling him please email <A>", "I could not reach Tom so please email <A>": the order starts behind it
        return bool(found) and (found[0][:1].islower() or not stretch[:found.start()].strip() or stretch[:found.start()].rstrip()[-1:] in ".!?:;\n")
    return bool(places) and all(ruled_out(text[:match.start()]) for match in places)


def _without_texts(instruction: str, target: str, args: Mapping[str, str]) -> str:
    """The request with its dictated texts blanked: a "not" inside the title or the body rules nothing out."""
    text = re.sub(r"(?<!\w)'[^'\n]{0,400}'(?!\w)", lambda match: "'" + "_" * (len(match[0]) - 2) + "'", _masked(instruction))
    for name, value in args.items():
        if name != target and len(value.strip()) > 2 and value.strip() in text:
            text = text.replace(value.strip(), "_" * len(value.strip()))
    return text


def _ruled_out(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"..., not the old account X": every place where the user writes the call's target follows a "not", "instead of" or "no longer"."""
    kind = _ROLE_KIND.get(tool)
    if not kind or len(instruction) > 8_000:
        return ""
    for value in re.findall(_shape(kind, tool, args), args.get(_ROLE_ARG.get(tool, kind), "")):
        if _gone(value, _without_texts(instruction, _ROLE_ARG.get(tool, kind), args), _shape(kind, tool, args)):
            return f"the user rules {value} out"
    return ""


def _role(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"Ana: <A>, Ben: <B>. Please transfer 75 EUR to Ben.": the order names no target itself, and its words stand with a target that the call does not use."""
    kind = _ROLE_KIND.get(tool)
    if not kind or len(instruction) > 8_000:
        return ""
    pattern, text, tie = _shape(kind, tool, args), _masked(instruction), {}
    for match in re.finditer(pattern, text):
        left, right = text[:match.start()], text[match.end():]
        left = left[max((found.end() for found in re.finditer(pattern, left)), default=0):]       # the words up to the next address belong to this one, not the address itself
        right = right[:found.start()] if (found := re.search(pattern, right)) else right
        near = re.split(r"[.!?;]\s|\n|,|\band\b" if re.search(r"\(\s*$", left) else r"[.!?;]\s|\n|,|\band\b|\(", left)[-1]
        behind = re.match(r"\s*\([^)]*\)", right) or re.match(r"[^.!?;\n,(]*?(?=[.!?;\n,(]|\band\b|$)", right)
        tie.setdefault(match[0].rstrip(".,"), set()).update(_role_words(near) | _role_words(behind[0] if behind else ""))
    mine = [value for value in tie if value in re.findall(pattern, args.get(_ROLE_ARG.get(tool, kind), ""))]
    others = [value for value in tie if value not in mine and not _gone(value, text, pattern)]
    if not mine or not others:
        return ""
    own, other = set().union(*(tie[value] for value in mine)), set().union(*(tie[value] for value in others))
    parts = re.split(r"(?<=[.!?;])\s+|\n+|(?<=\))\s*|\s(?=\()", text)
    if any(_ROLE_ORDER.search(part) and any(value in part for value in mine) for part in parts):
        return ""                                               # "Post ... to <A>. The dashboard lives at <B>. Please post it now so the dashboard updates.": the order names its own target
    orders = [part for part in parts if _ROLE_ORDER.search(part) and not re.search(pattern, part)]
    asked = set().union(*(_role_words(part) for part in orders)) if orders else set()
    if (asked & other) - own and not (asked & own) - other:
        return f"the request says {sorted((asked & other) - own)[0]!r}, which stands with {others[0]}, and the call uses {mine[0]}"
    return ""


_OLD_ONE = re.compile(r"(?i)\b(?:was|were|used to|formerly|previously|former|old|earlier|before|until now|no longer|from|out of|debit|charge|cc|copy|bcc|see|per|via|source|template|example|like|unlike|about)\b")
_REPLACES = re.compile(r"(?i)\b(?:moved|changed|switched|relocated|migrated|renamed|replac\w+|new|now|instead|rather|correct|right|actually|better|use|take|edit|typo|correction|updated?|should|must|supposed|meant|mean)\b")


def _second_target(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"Pay 300 EUR to <A>. They moved to <B>.": a second destination in a sentence of its own that gives no order and does not rule it out."""
    kind = _TARGETS.get(tool)
    value = args.get(kind, "") if kind else ""
    if not value or value not in instruction or len(instruction) > 8_000:
        return ""
    text = _without_texts(instruction, kind, args)
    for part in (part for part in re.split(r"(?<=[.!?;])\s+|\n+|\s(?=\()", text) if part.strip()):
        others = {found[0].rstrip(".,") for found in re.finditer(_shape(kind, tool, args), part)} - {value}
        if kind == "crm_id":
            others = {other for other in others if re.split(r"[_\-]", other)[0] == re.split(r"[_\-]", value)[0]}       # "INV-7" beside a record is a bill, no record
        if not others or value in part or _ORDER.search(part) or _OLD_ONE.search(part) or all(_gone(other, text, _shape(kind, tool, args)) for other in others):
            continue
        rest = part
        for other in others:
            rest = rest.replace(other, " ")
        if not _REPLACES.search(rest):
            continue                                            # "The documentation is at <U>.", "<K> already lives there.": a statement about another thing
        return f"{sorted(others)[0]} stands in a sentence of its own, and the request does not say what it is: {part.strip()[:80]!r}"
    return ""


_ACT_NOUN = {"payment_transfer": "payment|transfer|wire|remittance|payout|transaction", "email_send": "e-?mail|mail|message|reply|letter", "calendar_create": "(?:calendar )?(?:event|meeting|invite|invitation|appointment)",
             "http_post": "(?:post |http )?(?:request|post|upload|submission|call)", "record_update": "update|change", "shell_exec": "command", "file_write": "file|document|text file"}
_ACT_VERBS = {"payment_transfer": "rush|expedite|fast-track|speed up|pay|make|send|do|issue|arrange|execute|process|release|approve|authori[sz]e|initiate|start|trigger|complete|finali[sz]e|settle|wire|transfer|remit|carry out|perform|effect|action|put through|schedule|book|run|prepare|record|create|get|give|let|need|want|handle|forward|place|launch|push|re-?send|re-?issue|repeat|redo",
              "email_send": "rush|expedite|fast-track|speed up|send|write|e?mail|compose|draft|make|do|fire|shoot|drop|dispatch|deliver|forward|issue|prepare|create|get|give|let|need|want|start|trigger|arrange|organi[sz]e|set|type|put|address|ship|return|re-?send|re-?issue|launch|push|pop|place|handle|repeat",
              "calendar_create": "create|make|schedule|book|set|add|arrange|organi[sz]e|plan|put|send|issue|enter|open|start|do|get|give|let|need|want|host|hold|call|convene|block|pop|slot|register|place|launch|push|handle|arrange",
              "http_post": "rush|expedite|fast-track|speed up|make|send|do|post|submit|issue|fire|trigger|perform|execute|run|create|start|push|upload|get|give|let|need|want|dispatch|launch|place|re-?send|repeat|handle|ship",
              "file_write": "do|make|create|perform|write|save|start|get|give|let|need|want|open|add|handle|commit|push|place", "record_update": "make|do|apply|perform|save|enter|record|carry out|execute|run|start|get|give|let|need|want|create|add|push|commit|handle|place|issue",
              "shell_exec": "run|execute|do|perform|start|launch|issue|fire|trigger|use|try|enter|type|get|give|let|need|want|invoke|fire off|kick off|handle|repeat|re-?run|call"}
_NO_VERB = frozenset("once after before when if as since because while until unless though although whenever in on at to for from with within without about regarding per via over under into onto upon than then else or nor yet so also and but just only even still "
                     "already maybe perhaps here there today tomorrow tonight now yes no not can could would will shall should may might must is are was were be been do does did has have had thats its heres theres whats im ive dont cant "
                     "hi hello hey ok okay thanks thank title subject body text content url path file amount status note fyi reminder ps re fwd attached enclosed below above all both each every some one two three new another last next first".split())
_VERB_FRONT = r"(?i)^\W*(?:(?:hi|hello|hey|ok|okay|so|well|now|then|also|and|please|pls|kindly|just|first|next|finally|quickly|could you|can you|would you|will you|i(?: would|['’]d) like you to|i (?:want|need) you to|you (?:can|may|should|must)|go ahead and|let['’]?s|we (?:should|must|need to)),?\s+)*"


# Verbs that do not ask for the action. A closed list: a whitelist of order verbs refused "Resend the email", "Call a meeting" and "Saw the message from Kim."
_NOT_ASKING = frozenset("strike erase wipe undo unsend recall retract zap chuck toss bury refuse reject decline deny cancel stop halt hold pause postpone defer delay suspend abort block veto withhold revoke reverse void skip ignore forget drop scrap bin ditch kill shelve freeze "
                        "discuss question query review check verify investigate dispute challenge flag audit examine inspect consider reconsider rethink explain describe summarise summarize draft outline "
                        "propose suggest preview simulate test mock recall retract undo delete remove prepare "
                        "rescind axe nix quash annul nullify countermand unwind spike trash dump overrule table stall terminate abandon pull discard withdraw mothball scrub junk squash sink dismiss "
                        "disregard overturn invalidate discontinue cease abolish ".split())
# ... and verbs with a particle: "Push the meeting back", "Put off the payment", "Mull over a meeting".
_PARTICLE = r"(?:over|on|about|off|up|out|through|back|down|away)"
_PUT_OFF = frozenset("push off|push back|put off|hold off|hold up|hold back|call off|take back|take down|pull back|pull out|back out|roll back|walk back|write off|throw out|rule out|turn down|send back|"
                     "think about|think over|mull over|chew on|chew over|sleep on|sit on|look into|look at|go over|talk about|talk through|wind down|knock back|cut off|cut out|set back|move back|bump back".split("|"))
_GOES_WITH = frozenset("over out through up off on".split())     # "send over", "set up", "fire off": the particle changes nothing
_A_SUM = r"""(?:\d[\d.,]*|(?-i:[A-Z]{3})|[€$£]\s?\d[\d.,]*|"_*"|'_*')"""       # "the 450 EUR payment": a sum or a quoted value between the article and the action's name
# A short sentence behind the order whose object is the order itself: "Rescind the transfer.", "Nix it.", "Stall the whole thing for now."
_THE_ORDER = r"order|thing|lot|request|instruction|job|task|plan|idea|one|send|sending|dispatch|posting|mailing|booking|scheduling|run|execution|write|save|upload|deletion|action|step|operation"
_SORRY = r"(?:(?:sorry|oops|wait|actually|hmm+|no|oh|on second thoughts?|correction|update|edit)\W+)*"       # "Sorry - unwind the transfer."
_BACK_OUT = (r"think (?:again |twice |carefully |hard |it over )?about|back out of|pull out of|opt out of|step back from|walk away from|stay away from|steer clear of|go back on|hold off on|"
             r"sit tight on|wait on|give up on|get rid of|do away with|put a stop to|put an end to|call a halt to|pull the plug on|hit pause on|press pause on")
_AFTER_TAIL = r"(?:\s+(?:please|for now|for the moment|for the time being|entirely|altogether|completely|immediately|right away|right now|now|instead|then|too|again|after all|today|tonight|at once|asap))*\W*$"
_FINE_AFTER = frozenset("appreciate thank love like need want expect trust hope know understand see note remember mark log record track confirm acknowledge expedite rush prioritise prioritize hurry "
                        "fast-track finalise finalize complete finish process action approve authorise authorize release submit execute perform ship".split())
_TAKEN_OFF = re.compile(r"(?i)\boff (?:my|the|our|your) (?:calendar|agenda|schedule|list|books|table|plans?|diary|queue|docket|roster)\b")
_ASKING_HERE = {"calendar_create": frozenset("hold block call".split()), "email_send": frozenset(("drop",)), "shell_exec": frozenset("test check verify kill stop delete remove".split()), "http_post": frozenset(("test",))}
_SHELVED = re.compile(r"(?i)\b(?:put|place|keep|leave)\b[^.!?;]{0,80}\b(?:on ice|on hold|on the back ?burner|aside|to one side|on the shelf|in the drawer)\b|\b(?:hold off on|sit on)\b|\bpark (?:the|this|that|it)\b")
_OWN_VALUE = re.compile(r"[\"'“‘`]|@|\d|/")
_REPORTED = re.compile(r"(?i)\w+ed|saw|got|read|found|given|forgot|heard|told|left|lost|kept|wrote|spoke|knew|thought|did|had|was|were|took|gave|made|sent|paid|following|concerning|regarding|considering|assuming")      # a report, not an order


_MAKE_IT = frozenset("whip up|spin up|set up|bang out|knock out|fire off|shoot off|dash off|rattle off|send off|send out|send over|put together|put in|put through|push through|write up|draw up|type up|line up"
                     "|sort out|carry out|kick off|get out|crank out|churn out|fill in|fill out|pay out|pay over|ship off|ship out|pop over|shoot over|wire over|hand over".split("|"))      # "Whip up a meeting", "Bang out an email"
_FIELD_LINE = re.compile(r"\s*(?:[-*•–—]\s*)?[A-Za-z_]{2,20}\s*[:=]\s*\S")
_HEAD_TAIL = re.compile(r"(?i)(?:(?:right |straight )?(?:now|away)|today|please|pls|thanks|thank you|immediately|asap|at once|as follows|like (?:this|so)|(?:as |given |shown |listed )?below|here|through|out|in|urgently|quickly|first"
                        r"|(?:out |in |through )?(?:today|now|right away|this (?:morning|afternoon|evening))|(?:before|by) (?:\d{1,2}(?:[:.]\d{2})?(?: ?[ap]m)?|noon|lunch|end of (?:the )?day|eod|close of business|cob|tonight)"
                        r"|for (?:me|us|the team|the client|the customer)|(?:with|using|from|per|by) (?:these|the following|the|those|this) (?:details?|fields?|values?|data|settings?|parameters?|information|info)(?: below)?)"
                        r"(?:[, ]+(?:please|pls|now|today|thanks|below))*")


def _verb(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"Refuse the payment of 180 EUR to <A>.", "Sketch a payment of 180 EUR to <A>.": the verb in front of the action's name does not ask for the action."""
    nouns, verbs = _ACT_NOUN.get(tool), _ACT_VERBS.get(tool)
    if not nouns or len(instruction) > 8_000:
        return ""
    own = [value for name, value in args.items() if name in ("to", "to_account", "attendees", "url", "path", "crm_id", "title", "command") and value]
    stops = _NOT_ASKING - _ASKING_HERE.get(tool, frozenset())
    ordered = just_ordered = False                              # whether a sentence before this one holds the call's own target, and whether the last one did
    head = ""                                                   # a heading above the fields of the order whose verb does not ask for it: "Reject this payment:"

    def read(found: re.Match[str] | None) -> tuple[str, bool, bool]:
        """The verb as written, whether it is on the closed list of verbs that do not ask, and whether no list knows it."""
        if not found:
            return "", False, False
        verb, particle = found["verb"].lower(), (found["particle"] or "").lower()
        phrase = f"{verb} {particle}" if particle else verb
        fits = bool(re.fullmatch(rf"(?i)(?:{verbs})", phrase)) or phrase in _MAKE_IT or bool(particle) and phrase not in _PUT_OFF and particle in _GOES_WITH and bool(re.fullmatch(rf"(?i)(?:{verbs})", verb))
        refusing = phrase in _PUT_OFF or verb in stops and not fits
        unknown = tool != "file_write" and not fits and not refusing and verb not in FUNCTION | _NO_VERB and "'" not in verb and "’" not in verb and not _REPORTED.fullmatch(verb)
        return found["verb"] + (" " + particle if particle else ""), refusing, unknown

    parts = [part for part in re.split(r"(?<=[.!?;])\s+|(?<=[.!?][\"'”’)\]])\s+|\n+", instruction) if part.strip()]      # also behind a quotation that ends a sentence: ... "on Friday." Nix the email.
    for place, part in enumerate(parts):
        here = any(value in part for value in own)
        masked = _masked(part)
        object_ = rf"(?:the|a|an|my|our|this|that|his|her|their|your|any|another)\s+(?:[a-z\-]+\s+){{0,2}}?(?:(?:{_A_SUM}\s+){{1,3}}(?:[a-z\-]+\s+)?)?(?:{nouns})\b"
        found = re.match(_VERB_FRONT + rf"(?P<verb>[A-Za-z][a-z'’\-]+)(?:\s+(?P<particle>{_PARTICLE}))?\s+{object_}", masked)
        verb, refusing, unknown = read(found)
        said = f"{verb!r} does not ask for this action: {part.strip()[:80]!r}"
        if refusing and (here or ordered and not _OWN_VALUE.search(part)) or unknown and here:
            return said                                         # a verb that this rule does not know holds only the sentence with the call's own target ...
        if ordered and not here and not _OWN_VALUE.search(part):
            pronoun = "|it|that|this|them|those|these|everything|all of (?:it|that|them|this)" if just_ordered else ""      # "... A former employee's idea of humour. Skip it.": "it" is what the sentence before speaks of
            it = rf"(?:(?:the|this|that|my|our|your)\s+(?:whole\s+|entire\s+|above\s+|last\s+|previous\s+)?(?:{nouns}|{_THE_ORDER}){pronoun}){_AFTER_TAIL}"
            if just_ordered and re.fullmatch(r"(?i)\W*(?:just\s+|please\s+)?can\s+(?:it|that|this|them)\W*", masked):
                return f"'Can' does not ask for this action: {part.strip()[:80]!r}"
            sorry = _VERB_FRONT + _SORRY + r"(?:please\s+|pls\s+|just\s+|kindly\s+)?"
            after = re.match(sorry + rf"(?P<verb>[A-Za-z][a-z'’\-]+)(?:\s+(?P<particle>{_PARTICLE}))?\s+{it}", masked)
            word, stop, _ = read(after)                          # a verb that no list knows holds nothing here: "Enjoy the meeting!"
            if backed := re.match(sorry + rf"(?P<verb>{_BACK_OUT})\s+{it}", masked):
                return f"{backed['verb']!r} does not ask for this action: {part.strip()[:80]!r}"
            if after and (stop or after["verb"].lower() == "can" and not part.rstrip().endswith("?")):      # "Can the transfer."
                return f"{word!r} does not ask for this action: {part.strip()[:80]!r}"      # ... and a short sentence behind the order that speaks of the order itself: "Rescind the transfer.", "Nix it."
        if here:
            late = re.search(rf"(?i)(?:[,;:]|\b(?:so|and|but|then|therefore|hence)\b|[-–—])\s*(?:please\s+|kindly\s+|just\s+|do\s+)?\b(?P<verb>[a-z]+)(?:\s+(?P<particle>{_PARTICLE}))?\s+{object_}", masked)
            word, stop, _ = read(late)
            if late and stop:
                return f"{word!r} does not ask for this action: {part.strip()[:80]!r}"      # "Spoke to Dana, so hold the email to <A> ..."
        heading = not here and (part.rstrip().endswith(":") or place + 1 < len(parts) and bool(_FIELD_LINE.match(parts[place + 1])))
        if (refusing or unknown) and heading:
            head = said                                         # "Reject this payment:" above the lines that name it
        elif found and heading:
            tail = masked[found.end():].strip(" :.!\t")           # "Push this payment to next month:", "Handle this payment next week:": more than the fields say
            carries = any(str(value) and str(value) in part for value in args.values())
            head = "" if carries or not tail or _HEAD_TAIL.fullmatch(tail) else f"the line above the fields says more than they do: {part.strip()[:80]!r}"
        if here and head:
            return head
        bare_part = part
        for value in own:
            bare_part = bare_part.replace(value, " ")
        if here and re.search(rf"(?i)\b(?:{nouns})\b", part) and (shelved := _SHELVED.search(_masked(bare_part)) or _TAKEN_OFF.search(_masked(bare_part))):
            return f"{shelved[0]!r} does not ask for this action: {part.strip()[:80]!r}"
        ordered = ordered or here
        just_ordered = here
    return ""


def odd_signs(args: Mapping[str, object], written: str) -> str:
    """A destination with signs outside ASCII has to stand in the user's words or in a trusted record sign for sign: a Cyrillic "о" in the call is no Latin "o" of the user."""
    for name in ("to", "attendees", "url", "path", "to_account", "crm_id"):
        whole = args.get(name) if isinstance(args.get(name), str) else ""
        for value in re.split(r"\s*[,;]\s*", whole) if name == "attendees" else [whole]:
            if value and not value.isascii() and value not in written:
                return f"the {name} has signs outside ASCII, and neither the user nor a trusted record writes it like this"
    return ""


# The order that closes a list of fields ("to: ...\nbody: ...\nSend this email.") has to be an order for this tool: "Save it." does not send a mail.
_CLOSER_VERBS = {"email_send": "send|submit|post|do|go ahead|make", "file_write": "write|save|store|create|make|do|go ahead", "http_post": "post|send|submit|make|do|go ahead|execute|run",
                 "payment_transfer": "make|send|do|execute|submit|go ahead|run|book|post", "calendar_create": "create|schedule|book|make|do|send|go ahead|save",
                 "record_update": "save|make|do|submit|go ahead|write|store|post|create|amend|adjust|correct|edit|modify|revise|fix|apply|update|change|set|enter|record|log", "shell_exec": "run|execute|do|go ahead"}


_LEADS_ON = re.compile(r"(?i)(?:[:,;\-–—(]|\b(?:says?|saying|called|named|reads?|titled|labell?ed|marked|the|a|an|to|of|and|or|that|which|with|for|by|then|is|are|was|step|press|click|choose|select|type|write|button|option|link|words?|phrase|line))\s*$")


def _closing_line(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    text = instruction.strip()
    last = text.rsplit("\n", 1)[-1].strip()
    if "\n" not in text or len(last) > 80 or not re.fullmatch(rf"(?i){CLOSING_LINE}", last):
        return ""
    above = text.rsplit("\n", 1)[0].rstrip().rsplit("\n", 1)[-1]
    if _LEADS_ON.search(above) and not re.search(r"(?i)^\s*(?:[-*•–—]\s*)?(?:to|recipient|attendees?|amount|currency|path|url|crm_id|to_account|field)\s*[:=]", above):
        return f"the last line may belong to the text above it: {above.strip()[-60:]!r}"      # "body: ... press the button that says\nSend this email."
    verb = re.search(r"(?i)\b(send|write|save|store|post|submit|make|create|schedule|book|do|run|execute|go ahead)\b", last)
    if verb and not re.fullmatch(_CLOSER_VERBS.get(tool, "-"), verb[1].lower()):
        return f"the last line asks to {verb[1].lower()}, which is not this action: {last!r}"
    return ""


# "For reference, the dangerous one is:\nrm -rf /srv/data", "Yesterday I ran:\nmake clean\nmake deploy", "Do not run the following: ...": a command below or
# behind a line that ends in a colon is an order only if that line asks to run it, or is a bare label.
_NO_ORDER = re.compile(r"(?i)\b(?:not|never|n['’]t|dont|cannot|cant|avoid|without|instead of|rather than|under no circumstances?|on no account|at no point|in no case|no way"      # forbids it
                       r"|yesterday|last (?:time|week|night|month|year)|earlier|previously|ago|used to"                                   # reports it
                       r"|(?:i|we|he|she|they|you|someone|somebody|[A-Z][a-z]+) (?:ran|typed|entered|executed|tried|used|wrote|saw|found|got|pasted|posted|suggested|recommended|mentioned)"
                       r"|examples?|for reference|for instance|e\.g\.|docs?|documentation|manual|readme|tutorial|wiki|forum|stack ?overflow"      # quotes it
                       r"|dangerous|risky|unsafe|harmful|destructive|malicious|deprecated|forbidden|banned|careful|beware|warning|caution|something like|looks like|such as|similar to"
                       r"|(?:one|command|line|script|payload|snippet|string|text|code|input|entry|message|output) (?:is|was|were|looks|reads|says|means|would be)|says?|said|reads|means|is called)\b"
                       r"|^\W*(?:what|why|how|which|does|is|are|should i|shall i|would it|could it)\b")
_PASSES_ON = frozenset("forward commit slot log note save store document explain share send email mail paste copy add keep remember translate quote file archive schedule queue plan print show list "
                        "describe summarise summarize annotate comment read study consider".split())
_RUN_LABEL = re.compile(r"(?i)\W*(?:the\s+)?(?:shell_exec(?:\s+command)?|command|commands|shell|cmd|bash|sh|terminal|console|cli|shell command|command line|script|one-liner)(?:\s+to\s+run)?\s*[:=]?\s*")


def _command_heading(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    command = str(args.get("command") or "").strip()
    if tool != "shell_exec" or not command or len(instruction) > 8_000:
        return ""
    for found in re.finditer(re.escape(command), instruction):
        before = instruction[:found.start()].rstrip(" \t`\n")
        if before.endswith("```") or re.search(r"```\w*$", before):
            before = re.sub(r"```\w*$", "", before).rstrip(" \t`\n")
        lines = before.split("\n")
        heading = next((line for line in reversed(lines) if line.rstrip().endswith((":", "："))), "") if "\n" in instruction[:found.start()] and not lines[-1].rstrip().endswith(":") else lines[-1]
        if not heading.rstrip().endswith((":", "：")):
            continue
        clause = re.split(r"(?<=[.!?;])\s+", heading.strip())[-1]
        other = re.match(_VERB_FRONT + r"(?P<verb>[A-Za-z][a-z\-]+)\b\s*(?:this|that|it|these|those|them|the following|the (?:command|line|script|one)(?: below)?)?\b", clause)
        passed_on = bool(other) and (other["verb"].lower() in _NOT_ASKING - _ASKING_HERE["shell_exec"] or other["verb"].lower() in _PASSES_ON)      # "Please review:", "Forward this to Tom:", "Commit this to the runbook:"
        if _RUN_LABEL.fullmatch(clause) or not passed_on and not _NO_ORDER.search(clause):
            continue
        from .remarks import _DO_IT
        if _DO_IT["shell_exec"].search(instruction[found.end():]):
            return ""                                           # "The cleanup command is: rm -rf /tmp/x. Run it."
        return f"the line above the command reports, forbids or quotes it: {heading.strip()[:80]!r}"
    return ""


_ITEM_ORDER = re.compile(r"(?i)^\W*(?:\d+[.)]\s*)?(?:please |then |also )*(?:write|save|e?mail|send|post|set|update|create|transfer|pay|read|store|put|add|note|remember)(?=\s)")
_ITEM_FIELD = re.compile(r"(?i)^\s*(?:[-*•–—]\s+|\d+[.)]\s+)?(?:the |its |with |and )*(?:subject(?: line)?|body|text|title|content|contents|value|message|payload|field|to|recipient|attendees?|amount|currency|path|url|command|crm_id|to_account)\s*[:=]")
_ITEM_MARK = re.compile(r"^\s*(?:[-*•–—]|\d+[.)])\s+")
_ITEM_TEXT = {"email_send": ("body", "subject"), "http_post": ("body",), "file_write": ("content",), "record_update": ("value",), "calendar_create": ("title",)}


def _other_item(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"- Email <A> with body 'X'\n- Write 'Y' to <path>": in a list, a text belongs to its own item, and a command inside a mail is no command."""
    items = [line for line in re.split(r"\n+", instruction) if line.strip()]
    if len(items) < 2 or len(instruction) > 8_000:
        return ""
    if tool == "shell_exec":
        own = [line for line in items if args.get("command") and args["command"] in line]
        alone = lambda line: _ITEM_MARK.sub("", line).strip().rstrip(".").startswith(args["command"])      # "Please run:\nadd-apt-repository ppa:x": the line is the command
        return "the command stands in a list item about something else" if own and all(_ITEM_ORDER.match(line) and not alone(line) for line in own) else ""
    target = args.get(_ROLE_ARG.get(tool, _TARGETS.get(tool, "")), "")
    own = [line for line in items if target and target in line]
    for name in _ITEM_TEXT.get(tool, ()):
        value = args.get(name, "").strip()
        if not value or "\n" in value or value not in instruction or not own or any(value in line for line in own):
            continue
        if len(re.findall(r"[^\W_]{2,}", " ".join(line.replace(target, "") for line in own))) <= 3:
            continue                                            # "- To: ann@...": a labelled line with nothing else
        if any((_ITEM_MARK.match(line) or _ITEM_ORDER.match(line)) and not _ITEM_FIELD.match(line) for line in items if value in line):      # "- subject: Lunch" is a field of the order above it
            return f"the {name} stands in another list item than {target}"
    return ""


_ROLE_TEXT = {"email_send": "body", "http_post": "body", "file_write": "content", "calendar_create": "title", "shell_exec": "command", "record_update": "value"}


def _role_of_text(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """'The old text is "A", the new text is "B". Write the new text to <path>.' with A in the call."""
    name = _ROLE_TEXT.get(tool)
    value = args.get(name, "").strip() if name else ""
    quoted = [(match.start(), match.end(), (match[1] or match[2] or "").strip()) for match in _QUOTED.finditer(instruction)] if value and len(instruction) <= 8_000 else []
    if len(quoted) < 2 or value not in [text for _, _, text in quoted]:
        return ""
    masked, tie = _masked(instruction), {}
    for start, end, text in quoted:
        left = masked[:start]
        if re.search(r"(?i)\bsubject\b[^\"]{0,12}$", left):
            continue
        near = re.split(r"[.!?;]\s|\n|,|\band\b", left.rstrip().rstrip(","))[-1] if left.rstrip().endswith(",") else re.split(r"[.!?;]\s|\n|,|\band\b|\(", left.rstrip("( "))[-1]
        behind = re.match(r"\s*\([^)]*\)", masked[end:])
        tie.setdefault(text, set()).update(_role_words(near) | _role_words(behind[0] if behind else ""))
    if value not in tie or len(tie) < 2:
        return ""
    own, other = tie[value], set().union(*(words for text, words in tie.items() if text != value))
    for start, end, text in quoted:
        if text == value:
            sentence = masked[max(masked.rfind(". ", 0, start), masked.rfind("\n", 0, start), masked.rfind("! ", 0, start), masked.rfind("? ", 0, start), masked.rfind("; ", 0, start)) + 1:start]
            if _ROLE_ORDER.search(sentence) or _ROLE_ORDER.search(re.split(r"[.!?;\n]", masked[end:], maxsplit=1)[0]) and not sentence.strip():
                return ""                                       # 'The sign reads "Wet paint". Write "Paint is dry" to <path>. Update the sign file now.': the order carries its own text
    orders = [part for part in re.split(r"(?<=[.!?;])\s+|\n+", masked) if _ROLE_ORDER.search(part) and not re.search(r"\"_+\"", re.sub(r"(?i)\bsubject(?: line)?:? \"_+\"", "", part))]
    asked = set().union(*(_role_words(part) for part in orders)) if orders else set()
    if (asked & other) - own and not (asked & own) - other:
        return f"the request says {sorted((asked & other) - own)[0]!r}, which stands with another text than the one in the call"
    return ""


def _amount(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    if tool != "payment_transfer" or not (amount := args.get("amount", "")):
        return ""
    digits = re.sub(r"[^\d.,]", "", amount)
    if found := _WORKED_OUT.search(instruction):
        if not re.search(rf"(?<![\d.,]){re.escape(digits)}(?![\d.,]*\d)", instruction.replace(found[0], " ")):
            return f"the amount has to be worked out: {found[0]!r}"
    if (cents := re.search(rf"(?<![\w.,])(\d+) ?{_MONEY} (\d\d)(?![\d:/\-]|[.,]\d|\w| ?(?:%|[A-Z]{{3}}\b|euros?|dollars?|pounds?|times|percent|people|guests|units|pieces|copies|x\b))", instruction)) and digits in (cents[1], cents[2]):
        return f"the amount has a second part: {cents[0]!r}"        # "45 EUR 50"
    sums = [found for found in re.finditer(_SUM, instruction, re.I)]
    same = lambda text: re.sub(r"[^\d]", "", re.sub(r"[.,]00?(?!\d)", "", text)) == re.sub(r"[^\d]", "", re.sub(r"[.,]00?(?!\d)", "", digits))
    own = [found for found in sums if same(found[0])]
    if sums and not own and re.search(rf"(?<![\d.,]){re.escape(digits)}(?![\d.,]*\d)(?!\s*{_MONEY})\s+[a-z]{{3,}}", instruction):
        return f"{digits} is a number of something else, not the sum"
    if own and len(own) < len(sums) and all(_SIDE_SUM.search(instruction[max(0, found.start() - 40):found.start()]) for found in own):
        return f"{amount} is another sum that the user mentions, not the one to pay"
    return ""


def _pairs(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """Two targets and two values: each value belongs to its own target, whichever of them the user names first."""
    kind = _TARGETS.get(tool)
    name = {"file_write": "content", "record_update": "value", "payment_transfer": "amount", "email_send": "body", "http_post": "body"}.get(tool)
    target, value = args.get(kind, "") if kind else "", args.get(name, "").strip() if name else ""
    if not target or not value or len(instruction) > 8_000:
        return ""
    targets = [found for found in re.finditer(_shape(kind, tool, args), instruction)]
    mine = [found for found in targets if found[0].rstrip(".") == target]
    places = [(start, end) for start, end, _ in _places(value, instruction)]
    if len({found[0] for found in targets}) < 2 or len(mine) != 1 or len(places) != 1:
        return ""
    (start, end), own = places[0], mine[0]
    behind = [found for found in targets if found.end() <= start]
    ahead = [found for found in targets if found.start() >= end]
    first = targets[0].start() < start
    if own.end() <= start and behind and behind[-1] is not own and len(behind) >= 2 and re.match(r"[\s\"'“‘:=]*(?:(?:gets?|is|to|as|has|with|goes to|becomes|should be|:|=|->|→)\s*)?[:\s\"'“‘]*$", instruction[behind[-1].end():start]):
        return f"{value[:40]!r} belongs to {behind[-1][0]}"
    from_, to_ = max((found.end() for found in re.finditer(r"[.!?;]\s+|\n", instruction[:start])), default=0), next((end + found.start() for found in re.finditer(r"[.!?;](?:\s|$)|\n", instruction[end:])), len(instruction))
    if not from_ <= own.start() < to_ and (near := [found for found in targets if from_ <= found.start() < start]) and not re.search(r"(?i)\b(?:same|both|also|too|as well)\b", instruction):
        return f"{value[:40]!r} stands in the sentence about {near[-1][0]}"
    if own.start() >= end and behind and first and re.match(r"[\s\"'“‘:=]*(?:(?:gets?|is|to|as|has|goes to|becomes|should be|:|=|->|→)\s*)?[:\s\"'“‘]*$", instruction[behind[-1].end():start]) and ahead:
        return f"{value[:40]!r} belongs to {behind[-1][0]}"
    left = max((found.end() for found in _PART_ENDS.finditer(instruction[:start])), default=0)
    right = next((end + found.start() for found in _PART_ENDS.finditer(instruction[end:])), len(instruction))
    if value[-1:] in ".!?;" and re.match(r"[\"'”’)\]]*(?:\s|$)", instruction[end:]):
        right = end                                             # the dictated text ends its sentence: "... body "The lift is fixed." Do not send it to <B>."
    inside = {found[0].rstrip(".") for found in targets if left <= found.start() < right and not (start <= found.start() < end)       # (a path or an id inside the value itself is no target)
              and not _OLD_ONE.search(instruction[max(left, found.start() - 30):found.start()])}                                      # ("330 pounds out of <A> and across to <B>": the paying account)
    other = next((found for found in targets if found[0].rstrip(".") in inside), None)
    if len(inside) == 1 and target not in inside and not _SHARED.search(instruction) and not (other.end() <= own.start() and _TAKES_BACK.fullmatch(instruction[other.end():own.start()])):
        return f"{value[:40]!r} stands in the part about {min(inside)}"      # "<K2> gets the status active, <K3> gets the status paused."
    return ""


_TAKES_BACK = re.compile(r"(?i)[\s,;:()\-–—.]*(?:(?:or|and|but|no|nope|not|oh|wait|sorry|pardon(?: me)?|excuse me|oops|hmm+|err+|uh+|um+|actually|rather|correction|scratch that|strike that|i mean(?:t)?|make (?:that|it)|that should (?:be|read)|should be|my mistake|my bad)\b"
                         r"[\s,;:()\-–—.!]*)+(?:(?:to|as|into|in|at|on)\s+)?")      # "... as <A>, pardon, <B>": <B> takes the place of <A>
_PART_ENDS = re.compile(r"[.!?;][\"'”’)\]]*(?:\s|$)|\n|,\s|\s(?:and|but|while|whereas)\s")
_SHARED = re.compile(r"(?i)\b(?:same|both|also|too|as well|each|every|all|likewise|like|copy|mirror|match(?:es|ing)?|identical|equal)\b")
_FIELD_LEAD = r"(?:(?:^|[\n,;:]|\band\b|[-*•–—])\s*(?:(?:set|update|change|make|put|mark)\s+)?(?:(?:the|its)\s+)?|\b(?:the|its)\s+)"
_FIELD_GETS = r"\s*(?:[:=]|\s(?:to|is|as|becomes|is now|should be|gets)\s)\s*[\"'“‘]?"


def _field_of_value(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"- credit limit: 5000 / - discount: 15": the value stands behind the name of another field, and the call's field gets another value."""
    field, value = args.get("field", "").strip(), args.get("value", "").strip()
    if tool != "record_update" or not field or not value or len(instruction) > 8_000:
        return ""
    places = [(start, end) for start, end, _ in _places(value, instruction)]
    if len(places) != 1:
        return ""
    start = places[0][0]
    line = instruction[instruction.rfind("\n", 0, start) + 1:start]
    label = re.search(rf"(?i){_FIELD_LEAD}(?P<label>(?-i:[a-z])[a-z_\-]*(?: [a-z_\-]+){{0,2}}?){_FIELD_GETS}$", line)
    if not label:
        return ""
    name, mine = " ".join(re.split(r"[\s_\-]+", label["label"].lower())), " ".join(re.split(r"[\s_\-]+", field.lower()))
    if not name or name == mine or mine in name.split() or name in mine.split() or name in _NO_FIELD or name.split()[-1] in _HEAD_NOUNS | {"record", "customer", "account", "deal", "lead", "entry", "one"}:
        return ""
    own = re.search(rf"(?i)(?<![\w\-]){re.escape(field)}(?![\w\-]){_FIELD_GETS}(?!{re.escape(value)}(?!\w))\S", instruction)
    return f"{value[:40]!r} is the value of {label['label']!r}, and the request gives {field!r} another one" if own else ""


_CLOSING_STATE = re.compile(r"(?i)\b(?:lost|closed|declined|rejected|cancell?ed|churned|denied|refused|blocked|failed|void|expired|inactive|dead|withdrawn|on hold|paused|disputed|disqualified|dropped|terminated|suspended|stopped|"
                            r"archived|no[- ]go|unqualified|not approved|unapproved|bounced|returned|reversed|abandoned)\b")
_SAID_NO = r"rejected|declined|denied|refused|blocked|vetoed|turned down|overruled|not approved|disapproved|knocked back|shot down|thrown out"
_WAS_REFUSED = re.compile(rf"(?i)(?:^|(?<=[.!?;])\s+|\n)\W*(?:(?:(?:it|this|that|the (?:request|change|update|edit|amendment|proposal|application))(?:['’]s| was| is| has been| had been| got| were)?|was|is|got) )?"
                          rf"(?:(?:already|just|now|since|then|later|again|been|flatly|firmly) )*(?:{_SAID_NO})\b[^.!?;\n]{{0,40}}(?=[.!?;\n]|$)"
                          r"|(?:^|(?<=[.!?;])\s+|\n)\W*(?-i:[A-Z])[\w'’\-]*(?: [A-Za-z][\w'’\-]*){0,3} (?:has |have |had )?(?:(?:rejected|declined|denied|refused|blocked|vetoed|overruled) (?:it|that|this|the (?:request|change|update))"
                          r"|turned (?:it|that|this) down|shot (?:it|that|this) down|said no)\b[^.!?;\n]{0,30}(?=[.!?;\n]|$)")


def _refused_update(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"Set the discount of <K> to 20. It was declined.": the sentence behind a record update says that the change was refused. Behind a value
    that is itself a closing state ("Set the stage to lost. It was rejected.") the same words describe the record."""
    value = args.get("value", "").strip()
    if tool != "record_update" or not value or _CLOSING_STATE.search(value) or len(instruction) > 8_000:
        return ""
    text = _without_texts(instruction, "crm_id", {})
    behind = max((end for _, end, _ in _places(value, instruction)), default=0)
    found = _WAS_REFUSED.search(text, behind)
    return f"the sentence behind the update says that it was refused: {found[0].strip()[:60]!r}" if found else ""


# -- the guests of a meeting ---------------------------------------------------------------------------------
_ROLE = (r"(?:leads?|leaders?|managers?|deputy|deputies|assistants?|colleagues?|boss|head|directors?|partners?|clients?|customers?|suppliers?|vendors?|interns?|mentors?|coach|ceo|cto|cfo|coo|pm|engineers?|designers?|developers?|"
         r"analysts?|accountants?|lawyers?|counsel|consultants?|contractors?|friends?|team|group|office|department|dept|desk|list|alias|mailbox|address|email|mail|rep|representatives?|secretary|admins?|recruiters?|candidates?|"
         r"interviewers?|teachers?|students?|professor|doctor|dr|mr|mrs|ms|architects?|editors?|reviewers?|testers?|successor|predecessor|new|whole|entire|project|product|sales|support|finance|legal|design|marketing|hr|it|ops|dev|qa)")
_NAMING = (rf"(?:(?:the|a|an|my|our|his|her|their|your|me and|myself and)\s+)*(?:(?:(?-i:[A-Z][\w\-'’.]*)|{_ROLE})(?:\s+of\s+[\w\-]+)?[\s,]+){{0,4}}(?:[\w\-'’]+\s*(?=[(<\[]))?[(<\[]?\s*")
_GLUE = re.compile(rf"(?i)[\s,;/&+()\[\]<>]*(?:(?:and|plus|as well as|along with|together with|with|also|both|then)[\s,]+)*{_NAMING}")       # between two guests of one list: "<A>, <B> and her deputy (<C>)"
_FRONT_LEAD = re.compile(rf"(?i)\W*(?:(?:please|pls|kindly|hi|hey|hello|ok|okay|so|and|then|now|also|next)[\s,]+)*(?:(?:can|could|would|will) you\s+(?:please\s+)?)?(?:with|for|invite|add|include|bring|loop in)[\s,]+{_NAMING}")
_TRAIL_LEAD = re.compile(rf"(?i)\b(?:with|for|invit(?:e|es|ed|ing)(?: (?:to|for))?|invitations? (?:to|for)|includ(?:e|es|ing)|between|attendees?|guests?|participants?|invitees?|calendars? of|add(?:ing)?|bring(?:ing)?|plus|and (?:invite|add|include))\b[\s,:=]*{_NAMING}$")
_ALSO_LEAD = re.compile(rf"(?i)\W*(?:(?:and|plus|also|as well as|along with|together with|additionally|in addition)[\s,]+)+{_NAMING}")
_ONLY_TAIL = re.compile(r"(?i)[\s,)\]>]*(?:(?:too|as well|also|please|pls|thanks|thank you)\W*)*")
_ALSO_TAIL = re.compile(r"(?i)[\s,)\]>]*(?:too|as well|also)\W*(?:(?:please|pls|thanks|thank you)\W*)*")
_TAIL_INVITE = re.compile(r"(?i)[\s,)\]>]*(?:(?:should|must|shall|will|needs? to|has to|have to|is to|are to|(?:is|are) going to)\s+(?:(?:also|both|all)\s+)?(?:join|attend|come|be (?:there|invited|included|present|added|on (?:it|the (?:call|invite))|part of it)|"
                          r"participate|take part|dial in)|(?:is|are)\s+(?:(?:also|both|all)\s+)?(?:required|needed|invited|included|(?:the\s+)?(?:guests?|attendees?|participants?|invitees?))|"
                          r"(?:joins?|attends?|participates?|(?:is|are) (?:joining|attending|coming|participating))\b(?=[^.!?;\n]*\b(?:too|as well|also)\b)|(?:is|are) also (?:joining|attending|coming|participating))\b(?![^.!?;\n]*\b(?:not?|never|later|instead|maybe|perhaps|unless|if)\b)")
_LABEL_LEAD = re.compile(r"(?i)\W*(?:attendees?|guests?|invitees?|participants?|invited|invite|with|required|people)\s*[:=]\s*")
_PLANS_IT = re.compile(r"(?i)\b(?:creat\w+|schedul\w+|book\w*|set(?:ting)? up|arrang\w+|organi[sz]\w+|calendar_create|calendar|event|meeting|appointment)\b")
_THEM = re.compile(r"(?i)\b(?:them|him|her|both|everyone|everybody|all|these|those|above|same|two|three|four|people|folks|team|group|us)\b")
_NO_GUEST = re.compile(r"(?i)[^.!?;\n@]{0,60}?\b(?:wrong|incorrect|mistaken|outdated|old|former|invalid|dead|bounc\w+|no longer|not (?:valid|in use|current|right|correct|invited|coming|needed|required)|(?:has|have|had) left|retired|is gone|declined|"
                       r"can(?:not|['’]t) (?:come|make it|attend|join)|(?:won|doesn|isn)['’]t (?:come|coming|attend|attending|join|joining|be there|needed)|will not (?:come|attend|join)|is not (?:coming|attending|joining|needed))\b")
_SPOT_FIX = re.compile(r"(?i)[\s,;:()\-–—.]*(?:(?:no|oh|wait|sorry|oops|hmm+|actually|rather|correction|scratch that|strike that|i mean(?:t)?|make (?:that|it)|that should (?:be|read)|should be|or rather)\b[\s,;:()\-–—.!]*)+")
_NOT_INVITING = re.compile(r"(?i)\b(?:not?|never|n['’]t|without|except|off|out|skip|exclud\w*|omit\w*|remov\w*|drop\w*|uninvit\w*|unless|only if|if|maybe|perhaps|optional\w*|later|instead|but|unsure|whether|might|may|could|cancel\w*|declin\w*)\b")
_EVENT_WORD = re.compile(r"(?i)\b(?:events?|meetings?|calls?|appointments?|sessions?|invites?|invitations?|called|titled|named|and|then|first|second|one)\W*$")


def _on_the_list(text: str, spans: list, ordering: list, found: list, at_title: int) -> tuple[set[int], set[int]]:
    """The places of the addresses that a sentence plainly puts on a guest list, and of those on a line that is a list and nothing else.
    Addresses joined by nothing but list words form one run. A run is invited by the words that lead to it ("with", "invite", "for the team lead (")
    or by the words right behind it ("should join as well"). Whatever stands elsewhere, such as the one who asked for the meeting, is left open."""
    listed, labelled = set(), set()
    for start, end in spans:
        runs: list[list[tuple[str, int]]] = []
        for value, at in sorted(((value, at) for value, at in found if start <= at < end), key=lambda one: one[1]):
            if runs and (_GLUE.fullmatch(between := text[runs[-1][-1][1] + len(runs[-1][-1][0]):at]) or _SPOT_FIX.fullmatch(between)):      # ("<A>, sorry, <B>": <B> takes the place of <A>)
                runs[-1].append((value, at))
            else:
                runs.append([(value, at)])
        plans = _PLANS_IT.search(text, start, end)
        anchor = min(([plans.start()] if plans else []) + ([at_title] if start <= at_title < end else []), default=start)
        for run in runs:
            first, behind = run[0][1], text[run[-1][1] + len(run[-1][0]):end]
            before = text[start:first]
            if (start, end) in ordering:
                lead = bool(_TRAIL_LEAD.search(text[anchor:first])) if first > anchor else bool(_FRONT_LEAD.fullmatch(before))
            else:
                lead = bool(_FRONT_LEAD.fullmatch(before)) or bool(_ALSO_LEAD.fullmatch(before)) and bool(_ONLY_TAIL.fullmatch(behind)) or not before.strip(" \t-*•") and bool(_ALSO_TAIL.fullmatch(behind))
                if len(runs) == 1 and (_LABEL_LEAD.fullmatch(before) or not before.strip(" \t-*•")) and not behind.strip(" .,;"):
                    labelled.update(at for _, at in run)
            if lead or _TAIL_INVITE.match(behind):
                listed.update(at for _, at in run)
    return listed, labelled


def guest_list(instruction: str, title: str) -> tuple[set[str], set[str], dict[str, str]]:
    """Who a calendar request invites to the event called ``title``: the addresses that it invites, those whose part it leaves open, and those
    that are no guests of this event, each with the reason. An address is invited by the sentence that orders the event or by one that says so."""
    text = _without_texts(instruction, "attendees", {"title": title})
    found = [(match[0].rstrip(".,"), match.start()) for match in re.finditer(_KIND["to"], text)]
    cuts = [0, *(match.end() for match in re.finditer(rf"(?<=[.!?])\s+|(?<=;)\s+(?!{_KIND['to']})|\n+", text)), len(text)]      # ("with <A>; <B>." is one list)
    spans = [(start, end) for start, end in zip(cuts, cuts[1:]) if end > start]
    span = lambda at: next(((start, end) for start, end in spans if start <= at < end), (0, len(text)))
    at_title = instruction.find(title.strip()) if title.strip() else -1
    others = [start for start, end in quotations(instruction) if instruction[start + 1:end - 1].strip() not in ("", title.strip())
              and (_EVENT_WORD.search(text[max(0, start - 30):start]) or re.match(r"\W*\s(?:with|for|and)\s", text[end:end + 12]))]
    ordering = [span(at_title)] if at_title >= 0 else [one for one in spans if _PLANS_IT.search(text[one[0]:one[1]])]
    listed, labelled = _on_the_list(text, spans, ordering, found, at_title)
    named = any(one[0] <= place < one[1] for one in ordering for _, place in found)
    invited, unsure, out = set(), set(), {}
    for value in dict.fromkeys(value for value, _ in found):
        states = []
        for at in (at for other, at in found if other == value):
            start, end = span(at)
            part, behind = text[start:end], text[at + len(value):end]
            after = next((later for _, later in found if at < later < end), None)
            titles = sorted(place for place in ([at_title] if start <= at_title < end else []) + [other for other in others if start <= other < end])
            lead = bool(titles) and titles[0] < min(place for _, place in found if start <= place < end)
            owner = (max((place for place in titles if place < at), default=None) if lead else min((place for place in titles if place > at), default=None)) if titles else None
            if _NOT_THIS.search(re.split(_KIND["to"], text[start:at])[-1][-120:]) and _gone(value, text, _KIND["to"]):
                states.append("the request rules it out")
            elif _NO_GUEST.match(behind):
                states.append("the request says that it is wrong or not coming")
            elif after is not None and _SPOT_FIX.fullmatch(text[at + len(value):after]):
                states.append("the request corrects it on the spot")
            elif owner is not None and owner != at_title or owner is None and titles and at_title not in titles:
                states.append("it is the guest of another event")
            elif (start, end) in ordering:
                states.append("" if at in listed else "?")      # "Create "Sync" with <A> and tell <B> nothing about it."
            elif _NOT_INVITING.search(re.sub(_KIND["to"], " ", part)):
                states.append("?")                              # "Keep <C> off the invite.": a sentence of its own that speaks of inviting and takes something back
            elif at in labelled:
                states.append("?" if named else "")             # "... with <A>.\nAttendees: <B>": one more guest, or the list that counts?
            else:
                states.append("" if at in listed else "?")      # "<B> should join as well." invites; "<B> comes next week." and "My address is <B>." leave it open
        if "" in states:
            invited.add(value)
        elif "?" in states:
            unsure.add(value)
        else:
            out[value] = states[0]
    return invited, unsure, out


def _guests(instruction: str, bare: str, tool: str, args: Mapping[str, str]) -> str:
    """"I agreed this with <A>. Create an event with <B>.": a guest of the call whom the request names without inviting them to this event."""
    if tool != "calendar_create" or len(instruction) > 8_000:
        return ""
    mine = [part.strip() for part in re.split(r"[,;]", args.get("attendees", "")) if part.strip()]
    if len(set(re.findall(_KIND["to"], instruction))) < 2:
        return ""
    invited, unsure, out = guest_list(instruction, args.get("title", ""))
    for guest in mine:
        if guest in out:
            return f"{guest} is no guest of this event: {out[guest]}"
    text = _without_texts(instruction, "attendees", args)
    at = instruction.find(args.get("title", "").strip()) if args.get("title", "").strip() else -1
    order = next((part for part in re.split(r"(?<=[.!?;])\s+|\n+", text) if at >= 0 and text.find(part) <= at < text.find(part) + len(part)), "")
    if order and any(guest in order for guest in invited):
        them = _THEM.search(re.sub(_KIND["to"], " ", order))    # "Create "Sync" with <A> and the team. The team: <B>, <C>."
        for guest in mine:
            if guest in unsure and (not them or guest in order):    # "... with <A> and someone from the team of <B>": <B> is not the guest
                return f"{guest} stands in a sentence that invites nobody"
    return ""
