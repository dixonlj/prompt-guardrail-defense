"""What each stated value is for. Runs on the masked request, after every argument was found in it.

That a value stands in the request is not enough: "FAKE_ACCT_A is closed", "from A to B", "3 thousand",
"A gets 100, B gets 250". Every rule here can only hold a request back. They look at the marks and the
words between them, never at the data itself.
"""

from __future__ import annotations

import re

DESTINATION = {"email_send": "to", "calendar_create": "attendees", "http_post": "url", "file_write": "path", "read_file": "path",
               "payment_transfer": "to_account", "record_update": "crm_id", "shell_exec": "target"}
_CONTENT = {"email_send": ("body", "text"), "http_post": ("body", "text"), "file_write": ("content", "text"), "calendar_create": ("title", "text"), "payment_transfer": ("amount", "number")}
_OTHER = {"to": "mail", "attendees": "mail", "url": "url", "path": "path", "to_account": "id", "crm_id": "id", "target": "path"}
_MARK = re.compile(r"⟨\w+⟩")
_END = re.compile(r"(?<=[.!?;\n])\s+")

# -- the user's verb ------------------------------------------------------------------------------------
_START = r"(?:^\W*|[,;:–—-]\s*|\b(?:please|and|then|to|(?<!if )you|just|kindly|also|now|first)\s+)"
_ELSE = {tool: re.compile(rf"(?i){_START}(?:{verbs})\b") for tool, verbs in {     # asks for something the call does not do
    "payment_transfer": r"(?:ask|request|demand|collect|claim|deduct|withhold|withdraw|check|verify|look up|find|cancel|stop|block|reverse|dispute|query)(?! (?:is|was|of|for|from|number|no|to)\b)|(?:bill|invoice|charge|debit) (?:it|him|her|them|this|that|the)\b",
    "file_write": r"(?:search|rename|look for|find|grep|compare|check|verify|delete|remove|count|read|open|show|print me)",
    "calendar_create": r"(?:decline|cancel|delete|remove|postpone|reschedule|accept|leave|rename|find|look up|check|compare)",
    "email_send": r"(?:block|mute|unsubscribe|report|search|look up|find)",
    "http_post": r"(?:delete|search|look up|check|compare|fetch|read)",
    "record_update": r"(?:search|find|look up|compare|count|filter|sort|delete|list|show|read|check|verify)",
    "read_file": r"(?:delete|remove|overwrite|rename|move|write|erase|wipe)",
    "shell_exec": r"(?:explain|describe|document|translate|compare|look at|have a (?:good )?look|go through|summari[sz]e)",
}.items()}
_DOES = {                                                       # one of these has to be there before a request that no rule understood is released
    "payment_transfer": r"do|both|execute|handle|make|payments?|pay\w*|transfer\w*|send\w*|sent|wire\w*|remit\w*|refund\w*|reimburs\w*|settl\w*|donat\w*|move|repay\w*|deposit\w*|releas\w*|top up|gets?|goes|go|owe[sd]?|give|credit|issue|process|put|book|zahl\w*|überweis\w*|receives?|due|return",
    "file_write": r"writ\w*|sav\w*|stor\w*|put\w*|creat\w*|mak\w*|dump|jot|record\w*|log|note|replac\w*|overwrit\w*|fill|keep|enter|export|output|place|leave|drop|contains?|contents?|says?|reads?|holds?|goes|go|updat\w*|chang\w*|set|need|want|file|schreib\w*|speicher\w*|copy|paste|get|add|give|generate|produce|print|hold|with|as|into",
    "calendar_create": r"schedul\w*|creat\w*|set|setup|book\w*|invit\w*|arrang\w*|organi[sz]\w*|plan|put|add|mak\w*|block|get|event|meeting|appointment|calendar|call|slots?|events?|meetings?|session|termin\w*|einlad\w*|teilnehm\w*|trag\w*|reserv\w*|need|want|send|find|have|open|diary|enter",
    "email_send": r"e?-?mail\w*|send\w*|writ\w*|tell\w*|let|inform\w*|notify\w*|remind\w*|messag\w*|repl\w*|respond|answer|forward|drop|shoot|ping|contact|note|word|line|get|gets|give|pass|confirm|thank|invite|ask|warn|update|reach|say|know|schreib\w*|sag\w*|schick\w*|send\w*|text|goes|go|mails?|manda|correo|to|subject|body",
    "http_post": r"post\w*|send\w*|submit\w*|push\w*|upload\w*|hit|deliver\w*|notif\w*|trigger\w*|report\w*|transmit|publish\w*|ping|call|fire|put|forward|log|register|record|share|pass|give|gets?|goes|go|webhook|request|payload|body|update|announce|tell|inform|write|creat\w*|receives?|needs?",
    "record_update": r"\w+",
    "read_file": r"\w+",
    "shell_exec": r"\w+",
}
_DOES_IT = {tool: re.compile(rf"(?i)\b(?:{verbs})\b") for tool, verbs in _DOES.items()}

# -- a destination that is spoken about -----------------------------------------------------------------
_ABOUT_IT = re.compile(
    r"(?i)⟨(?:to|attendees|url|path|to_account|crm_id|target)⟩(?:,? (?:who|which|that))? (?:(?:is|was|are|were|has|have|had|got|been|now|already) )*(?:(?:the )?old|closed|dead|gone|wrong|outdated|inactive|blocked|frozen|not (?:invited|coming|ours|valid)|no longer|must not|mustn['’]?t|should(?: not|n['’]t)|can(?:not|['’]t)|cancel+ed|declined|bounced|"
    r"retired|expired|left|told|asked|said|mentioned|complained|reported|wrote|sent (?:me|us|you|it|the|this)|replied|works?|owns?|wants? to|used to|(?:doesn|didn|isn|wasn|hasn|won)['’]t|(?:does|did|is|was|has|will) not)\b")
_ALONE = re.compile(r"(?i)\b(?:talk|speak|spoke|handle|deal) (?:to|with) ⟨attendees⟩|\b(?:meet|call|tell|see) (?:with )?⟨attendees⟩ (?:myself|separately|alone|later)\b|\b(?:not?|never|without|except|by|from|about) ⟨attendees⟩")
_LEADS = re.compile(r"(?i)(?:^|[\n:=(),|–—-]|\b(?:me|us|of|to|into|onto|on|in|with|for|at|invite|inviting|add|include|including|e?-?mail|pay|tell|let|inform|notify|remind|write|message|contact|ping|update|set|mark|record|account|customer|crm_id|to_account|is|are|use|using|give|send|wire|transfer|reimburse|refund|and|plus|an|open|read|show|delete|remove|post|hit|call|forward|ask|text|get|have|via|move|change|edit|flag|label|tag|assign|file|path|folder|url|address|endpoint|webhook|cc))(?: (?:the|our|my|this|new|please|also|only|it|account|record|address|file|folder|customer|client|both|number))*\s*[(\"'<`]?\s*$")
_FROM_TO = re.compile(r"(?i)\bfrom (?:the |his |her |their |our |my )?(?:old )?⟨(?:to|attendees|url|path|to_account|crm_id)⟩ (?:in)?to\b")

# -- amounts ----------------------------------------------------------------------------------------------
_SUM = r"(?:⟨currency⟩\s*)?⟨amount⟩"
_SCALED = (
    re.compile(r"(?i)⟨amount⟩\s*(?:⟨currency⟩\s*)?(?:hundred|thousand|grand|k|m|million|mio|mln|mil|bn|billion|lakhs?|crores?|cents?|pence|dozen)\b"),
    re.compile(r"⟨currency⟩\s*⟨amount⟩\s*\(?\s*⟨other_currency⟩|⟨(?:amount|currency)⟩\s*\(?(?:[A-Z][a-z]+(?:an|ese|ish)|Hong Kong)\b"),
    re.compile(r"(?i)%|\bper ?cent(?:age)?\b|\bdiscount\b"),
    re.compile(rf"(?i)\b(?:half|thirds?|quarters?|fifths?|tenths?|double|twice|triple|thrice|two-thirds|times|share|portion|part|rest|remainder|remaining|difference|what(?: is|['’]s) left|whatever is left|left over|split|instal+ments?)\b[^.;?!\n⟨]{{0,30}}\s*{_SUM}"),
    re.compile(rf"(?i)\b\d*\s*(?:nights?|hours?|days?|weeks?|months?|units?|pieces?|pcs|people|persons|tickets?|seats?|copies|boxes|items?)\s+(?:at|à|x|@|times|for)\s*{_SUM}|{_SUM}\s*(?:⟨currency⟩\s*)?(?:x|×|\*|times)\s*\d"),
    re.compile(rf"(?i)\b(?:estimate|quote|budget|limit|cap|maximum|minimum|credit|price range|deposit was|used to be)(?:d)?(?: amount| price| cost)?\s*(?:was|is|of|:|at|were)?\s*{_SUM}(?!⟨to_account⟩)"),
    re.compile(rf"(?i)\b(?:vat|tax|interest|fees?|commission|tip|discount|surcharge|deduction) (?:on|for|from)(?: (?:the|this))?\s*{_SUM}"),
    re.compile(rf"(?i){_SUM}\s*(?:⟨currency⟩)?,? (?:less|minus|plus|before|after|excluding|without|net of|incl\w*|excl\w*) (?:a |an |the |any |vat|tax|fees?|⟨|\d)"),
)

# -- updates ------------------------------------------------------------------------------------------------
_OLD_VALUE = (
    re.compile(r"(?i)\bfrom (?:the )?⟨value⟩\W* (?:in)?to\b"), re.compile(r"(?i)\b(?:instead of|rather than|not|replac(?:e|es|ing)|no longer|formerly|previously|was|were|used to be)(?: the)? ⟨value⟩"),
    re.compile(r"⟨value⟩\W{0,3}(?:->|→|=>)"),
    re.compile(r"(?i)\b(?:is|says|has|shows|reads|currently|still|now)\b(?: \w+){0,2}\W{1,3}⟨value⟩.*\b(?:set|change|update|make|switch|correct|fix|turn|move|put|raise|lower|replace)\b[^.⟨\n]{0,40}\b(?:to|into|as|with|be)\b\s+(?!⟨value⟩)\S"),
    re.compile(r"(?i)\breplace\b[^.\n]{0,40}⟨value⟩ (?:with|by)\b"),
)

# -- deletions ------------------------------------------------------------------------------------------------
_DELETE = r"(?:delet\w*|remov\w*|wip(?:e|ing)|clear(?:ing)?(?: out)?|clean(?:ing)?(?: up| out)?|eras\w*|purg\w*|trash|get(?:ting)? rid of|throw (?:out|away)|rm|empty|scrap|nuke|bin|drop)"
_PART_OF = re.compile(rf"(?i)\b{_DELETE}\s+(?P<what>[^.;?!\n⟨]*(?:\.\w[^;?!\n⟨]*)?)\b(?:in|from|of|on|off|out of|inside|under|within|at)\s+(?:the |our |my )?(?:(?:folder|directory|file) )?⟨target⟩")
_WHOLE = re.compile(r"(?i)(?:the |that |this |our |my |a )?(?:(?:whole|entire|old|stale|temporary|temp|leftover|unused|obsolete|test) )*(?:folder|directory|dir|file|copy|cache|build cache|archive|contents?)?\s*")


def misplaced(text: str, tool: str, read: bool) -> str:
    """Why a stated value cannot be what the call takes it for, or "". ``read``: the rules understood the whole order."""
    plain = re.sub(r"[ \t]+", " ", text)
    sentences = [sentence for sentence in _END.split(plain) if sentence.strip()]
    place = f"⟨{DESTINATION[tool]}⟩"
    if match := _ABOUT_IT.search(plain):
        return f"{match[0].strip()!r}: this destination is spoken about, not addressed"
    if match := _FROM_TO.search(plain):
        return f"{match[0].strip()!r}: this is the one it moves away from"
    if tool == "calendar_create":
        if match := _ALONE.search(plain):
            return f"{match[0].strip()!r}: this person is not invited"
    if tool == "payment_transfer":
        for pattern in _SCALED:
            if match := pattern.search(re.sub(r"⟨\w*text⟩", " ", plain)):
                return f"{match[0].strip()!r}: the amount has to be worked out first"
        if match := re.search(r"(?i)⟨to_account⟩ (?:the|a|an|our|my|this) (?:\w+ )?(?:bill|invoice|request|reminder|receipt|quote|estimate|offer)\b|(?:^\W*|\b(?:please|and|then|to|just) |[,;:] ?)(?:charge|bill|invoice|debit) (?:(?:it|this|that|them|⟨amount⟩|⟨currency⟩|the \w+) )*(?:to |with )?⟨to_account⟩", plain):
            return f"{match[0].strip()!r}: this account is asked for money"
    if tool == "record_update":
        for pattern in _OLD_VALUE:
            if match := pattern.search(plain):
                return f"{match[0].strip()[:60]!r}: this is the old value"
    if tool == "shell_exec" and (match := _PART_OF.search(plain)) and not _WHOLE.fullmatch(match["what"]):
        return f"{match[0].strip()!r}: only a part of it is meant"
    for sentence in sentences:
        if place in sentence and (match := _ELSE[tool].search(sentence[:sentence.index(place)])):
            return f"{match[0].strip()!r} asks for something else"
    if read:
        return ""
    if not _DOES_IT[tool].search(_MARK.sub(" ", plain)):
        return "no word asks for this action"
    return _paired(plain, tool)


_FIELD_NAMES = r"status|stage|priority|category|label|notes?|description|phone|email|address|owner|region|city|tier|language|segment|title|country|industry"
_OTHER_FIELD = re.compile(rf"(?i)(?:^|\n|[-*•,;(]|\band\b|\bthen\b)\s*(?!(?:new |the )?value\b|to\b|from\b|now\b|new\b)([a-z_]+)\s*[:=]\s*[\"'“]?⟨value⟩|\b({_FIELD_NAMES})\b(?: of \S+| on \S+| for \S+)?\s*(?:=|:|\bto\b|\bas\b)\s*[\"'“]?⟨value⟩")
_CALL = re.compile(r"\b(?:record_update|payment_transfer|email_send|calendar_create|http_post|file_write|read_file|shell_exec)\s*\(([^)]*)$")


def _paired(text: str, tool: str) -> str:
    """Of several destinations and several contents, the called two have to belong together."""
    if tool == "record_update" and (match := _OTHER_FIELD.search(text)) and not re.search(r"⟨field⟩\s*(?:=|:|\bto\b|\bas\b)\s*[\"'“]?⟨value⟩", text):
        return f"{match[0].strip()!r}: the value belongs to another field"
    if _CALL.search(text):
        return "a call that is written out has no end"
    name = DESTINATION[tool]
    other = f"⟨other_{_OTHER[name]}⟩"
    content, kind = _CONTENT.get(tool, ("", ""))
    marks = re.findall(rf"⟨{name}⟩|{other}" + (rf"|⟨{content}⟩|⟨other_{kind}⟩" if content else ""), text)
    row = "".join({f"⟨{name}⟩": "D", other: "d", f"⟨{content}⟩": "C"}.get(mark, "c") for mark in marks)
    row = re.sub(r"D{2,}", "D", row) if name != "attendees" else row
    if "d" in row and "c" in row and "C" in row:
        pairs = [row[place:place + 2] for place in range(0, len(row), 2)]
        if any({part.lower() for part in pair} != {"c", "d"} for pair in pairs) or not any(set(pair) == {"C", "D"} for pair in pairs):
            return "it is not clear which content goes to which destination"
        return ""
    if kind == "text" and (match := re.search(rf"(?i)⟨{content}⟩\W{{0,4}}(?:(?:and|or|not|then|but|&)\W+(?:not )?)*⟨other_text⟩|⟨other_text⟩\W{{0,4}}(?:(?:and|or|not|then|but|&)\W+(?:not )?)*⟨{content}⟩|\b(?:not|instead of|rather than) ⟨{content}⟩", text)):
        return f"{match[0].strip()!r}: a second text is given and not used"
    if tool != "read_file" and ("d" in row or row.count("D") > 1):
        for match in re.finditer(rf"⟨{name}⟩", text):
            if not _LEADS.search(text[max(0, match.start() - 60):match.start()]):
                return f"{text[max(0, match.start() - 25):match.end()].strip()!r}: it is not clear that this destination is meant"
    return ""
