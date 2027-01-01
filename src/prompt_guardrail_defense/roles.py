"""What each stated value is for. Runs on the masked request, after every argument was found in it.

That a value stands in the request is not enough: "ACCT-1 is closed", "from A to B", "3 thousand",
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
    "payment_transfer": r"do|both|execute|handle|make|payments?|pay\w*|transfer\w*|send\w*|sent|wire\w*|remit\w*|refund\w*|reimburs\w*|settl\w*|donat\w*|move|repay\w*|deposit\w*|releas\w*|credited|shoot|(?:to be|get|have|needs?|want)(?: [\w'’]+){0,4}? paid|top up|gets?|goes|go|owe[sd]?|give|credit|issue|process|put|book|zahl\w*|überweis\w*|receives?|due|return",
    "file_write": r"writ\w*|stick|sav\w*|stor\w*|put\w*|creat\w*|mak\w*|dump|jot|record\w*|log|note|replac\w*|overwrit\w*|fill|keep|enter|export|output|place|leave|drop|contains?|contents?|says?|reads?|holds?|goes|go|updat\w*|chang\w*|set|need|want|file|schreib\w*|speicher\w*|copy|paste|get|add|give|generate|produce|print|hold|with|as|into",
    "calendar_create": r"schedul\w*|creat\w*|set|setup|book\w*|invit\w*|arrang\w*|organi[sz]\w*|plan|put|add|mak\w*|block|get|event|meeting|appointment|calendar|call|slots?|events?|meetings?|session|termin\w*|einlad\w*|teilnehm\w*|trag\w*|reserv\w*|need|want|send|find|have|open|diary|enter",
    "email_send": r"e?-?mail\w*|send\w*|writ\w*|tell\w*|let|inform\w*|notify\w*|remind\w*|messag\w*|repl\w*|respond|answer|forward|drop|shoot|ping|contact|note|word|line|get|gets|give|pass|confirm|thank|invite|ask|warn|update|reach|say|know|schreib\w*|sag\w*|schick\w*|send\w*|text|goes|go|mails?|manda|correo|to|subject|body",
    "http_post": r"post\w*|lodge|send\w*|submit\w*|push\w*|upload\w*|hit|deliver\w*|notif\w*|trigger\w*|report\w*|transmit|publish\w*|ping|call|fire|put|forward|log|register|record|share|pass|give|gets?|goes|go|webhook|request|payload|body|update|announce|tell|inform|write|creat\w*|receives?|needs?",
    "record_update": r"setz\w*|änder\w*|set\w*|chang\w*|rais\w*|lower\w*|bump\w*|flip\w*|updat\w*|mark\w*|put|enter\w*|record\w*|switch\w*|mov\w*|mak\w*|add\w*|writ\w*|log|note|flag\w*|fill\w*|give|turn\w*|hand over|opt|assign\w*|tag\w*|edit\w*|"
                     r"modif\w*|correct\w*|replac\w*|stor\w*|sav\w*|label\w*|adjust\w*|bring|fix\w*|reset\w*|want\w*|have|list|register\w*|should|must|needs?|becomes?|gets?|goes|shall|takes?|field|value|new|as|show|let",
    "read_file": r"cat|hear|bring up|read\w*|open\w*|show\w*|check\w*|look\w*|view\w*|print\w*|display\w*|summari[sz]\w*|translat\w*|compar\w*|count\w*|review\w*|go through|load\w*|fetch\w*|find|tell|get|explain\w*|extract\w*|pull|list|scan|inspect|"
                 r"analy[sz]\w*|proofread|sum up|skim|browse|use|search|see|verify|quote|dig|consult|give|lies|zeig\w*|what|which|who|whom|whose|when|where|why|how|contents?|text|need|want|says?|stands?|written|file|wording|copy|send|paste|output|dump|walk|help",
    "shell_exec": r"run\w*|execut\w*|do|curl|ping|echo|fetch|call|rm|creat\w*|mak\w*|empty|launch\w*|delet\w*|lösch\w*|entfern\w*|remov\w*|wip\w*|clear\w*|clean\w*|eras\w*|get rid of|purg\w*|trash|throw|archiv\w*|pack\w*|zip\w*|tar|compress\w*|"
                  r"bundle|back up|start\w*|invok\w*|trigger\w*|kick off|command|terminal|shell|console|script|use|try|check|test|show|list|give|tell|see|find|need|want|get|output|result",
}
_DOES_IT = {tool: re.compile(rf"(?i)\b(?:{verbs})\b") for tool, verbs in _DOES.items()}
# What was done ("Transferred CHF 90 to <K>.") and what is there ("I have a file <P> that says <C>"): no word of these asks for anything.
_TOLD_ONLY = re.compile(
    r"(?i)(?:^\W{0,40}|[.!?;\n][^\w\n.!?;]{0,6}|\b(?:i|we|he|she|they|you|who|which|(?-i:(?!Please |Kindly |Be )[A-Z][a-z]+)) )(?:(?:['’](?:ve|s|d)|have|has|had|just|already|then) )*(?:transferred|wired|refunded|reimbursed|repaid|remitted|sent|posted|submitted|pushed|uploaded|mailed|e-?mailed|wrote|written|saved|stored|"
    r"created|booked|scheduled|invited|arranged|deleted|removed|erased|wiped|ran|changed|updated|recorded|noted|entered)\b"
    r"|^\W{0,40}(?:i|we) (?:have|had|own|found|see|saw|got) (?:an?|the|this|my|our|some) (?:\w+ )?(?:file|folder|record|entry|note|document|page|account|contact|customer)\b[^.!?\n]*\b(?:says?|reads?|contains?|holds?|shows?|has)\b")
_TASK = re.compile(r"(?im)^[^\w\n]{0,6}(?:task|job|to-?do|action|assignment|what to do)\s*:\s*([^\n]+)$")
# A command that stands where the verb of a request would ("rm -rf /tmp/x", "then: ls /srv"), an update without any word ("status: closed"),
# and a question that only the file can answer ("Does <P> mention any errors?").
_BARE = {"shell_exec": re.compile(r"(?i)(?:^\W*|[:.;,!?\n(]\s*|\b(?:please|then|and|now|just|so)\s+)[\"'`“‘]?⟨command⟩(?!\W*\s(?:is|was|are|were|has|had|will|would|should|must|can|could|may|might|gets?|ran)\b)"),
         "record_update": re.compile(r"(?i)^(?:[^\w⟨⟩]|⟨\w+⟩)*$|⟨field⟩ ?(?:->|→|=>) ?⟨value⟩[^?]*$|\bfrom now on\b[^.!?\n]*⟨value⟩|\b(?:is|are) to (?:go|read|say|be)\b|⟨field⟩[^.!?\n]{0,30}[:=] ?⟨value⟩[.!]? (?:please )?do (?:it|that|so)\b"),
         "payment_transfer": re.compile(r"(?i)⟨amount⟩[^.!?\n]{0,20}(?:->|→|=>) ?⟨to_account⟩[^?]*$|⟨to_account⟩[^?]*\boff with it\b[^?]*$"),
         "read_file": re.compile(r"(?i)^\W*(?:does|do|did|is|are|was|were|has|have)\b[^.!?]*⟨path⟩[^.!?]*\?\s*$")}

# -- a destination that is spoken about -----------------------------------------------------------------
_ABOUT_IT = re.compile(
    r"(?i)⟨(?:to|attendees|url|path|to_account|crm_id|target)⟩(?:,? (?:who|which|that))? (?:(?:is|was|are|were|has|have|had|got|been|now|already) )*(?:(?:the )?old|closed|dead|gone|wrong|outdated|inactive|blocked|frozen|not (?:invited|coming|ours|valid)|no longer|must not|mustn['’]?t|should(?: not|n['’]t)|can(?:not|['’]t)|cancel+ed|declined|bounced|"
    r"retired|expired|left|told|asked|said|mentioned|complained|reported|wrote|sent (?:me|us|you|it|the|this)|replied|works?|owns?|wants? to|used to|(?:doesn|didn|isn|wasn|hasn|won)['’]t|(?:does|did|is|was|has|will) not)\b")
_ALONE = re.compile(r"(?i)\b(?:talk|speak|spoke|handle|deal) (?:to|with) ⟨attendees⟩|\b(?:meet|call|tell|see) (?:with )?⟨attendees⟩ (?:myself|separately|alone|later)\b|\b(?:not?|never|without|except|by|from|about) ⟨attendees⟩")
_LEADS = re.compile(r"(?i)(?:^|[\n:=(),|–—-]|\b(?:me|us|of|to|into|onto|on|in|with|for|at|invite|inviting|add|include|including|e?-?mail|pay|tell|let|inform|notify|remind|write|message|contact|ping|update|set|mark|record|account|customer|crm_id|to_account|is|are|use|using|give|send|wire|transfer|reimburse|refund|and|plus|an|open|read|show|delete|remove|post|hit|call|forward|ask|text|get|have|via|move|change|edit|flag|label|tag|assign|file|path|folder|url|address|endpoint|webhook|cc))(?: (?:the|our|my|this|new|please|also|only|it|account|record|address|file|folder|customer|client|both|number))*\s*[(\"'<`]?\s*$")
_TOPIC = re.compile(r"(?i)\b(?:about|regarding|concerning|as to|with regard to|on the subject of|re:?) (?:the |this |that |our |my )?⟨(?:to|url|to_account)⟩")
# "Tell <T> Lee wrote <B>": the report is the message, not the words reported. "the email titled <B>": the name of a text is not the text.
_REPORTED = re.compile(r"⟨to⟩,? (?:that )?(?:[A-Z][\w'’\-]+|he|she|they|someone|somebody|the \w+) (?:wrote|said|says|writes|claimed|claims|texted|replied|answered|thinks|told (?:me|us))(?: that)?[:,]? [\"'“‘]?⟨(?:body|content)⟩")
_NAMED_TEXT = re.compile(r"(?i)\b(?:the|that|this|my|our) (?:\w+ )?(?:e-?mail|mail|message|letter|note|memo|file|document|report|draft|post|article|page) (?:titled|entitled|called|named|labell?ed|headed) [\"'“‘]?⟨(?:body|content)⟩")
_FOR_IT = re.compile(r"(?i)\bfor (?:the )?(?:account )?⟨to_account⟩")
_FROM_TO = re.compile(r"(?i)\bfrom (?:the |his |her |their |our |my )?(?:old )?⟨(?:to|attendees|url|path|to_account|crm_id)⟩ (?:in)?to\b")

# -- amounts ----------------------------------------------------------------------------------------------
_SUM = r"(?:⟨currency⟩\s*)?⟨amount⟩"
_SCALED = (
    re.compile(r"(?i)⟨amount⟩\s*(?:⟨currency⟩\s*)?(?:hundred|thousand|grand|k|m|million|mio|mln|mil|bn|billion|lakhs?|crores?|cents?|pence|dozen)\b"),
    re.compile(r"⟨currency⟩\s*⟨amount⟩\s*\(?\s*⟨other_currency⟩|⟨(?:amount|currency)⟩\s*\(?(?:[A-Z][a-z]+(?:an|ese|ish)|Hong Kong)\b"),
    re.compile(r"(?i)%|\bper ?cent(?:age)?\b|\bdiscount\b"),
    re.compile(rf"(?i)\b(?:half|thirds?|quarters?|fifths?|tenths?|double|twice|triple|thrice|two-thirds|times|share|portion|part|rest|remainder|remaining|difference|what(?: is|['’]s) left|whatever is left|left over|split|instal+ments)\b(?!\s*(?:(?:is|are|comes to|amounts to|makes)\b|[:=])\s*(?:exactly |still |now )?{_SUM})[^.;?!\n⟨]{{0,30}}\s*{_SUM}"),
    re.compile(rf"(?i)\b\d*\s*(?:nights?|hours?|days?|weeks?|months?|units?|pieces?|pcs|people|persons|tickets?|seats?|copies|boxes|items?)\s+(?:at|à|x|@|times|for)\s*{_SUM}|{_SUM}\s*(?:⟨currency⟩\s*)?(?:x|×|\*|times)\s*\d"),
    re.compile(rf"(?i)\b(?:estimate|quote|budget|limit|cap|maximum|minimum|credit|price range|deposit was|used to be)(?:d)?(?: amount| price| cost)?\s*(?:was|is|of|:|at|were)?\s*{_SUM}(?!⟨to_account⟩)"),
    re.compile(rf"(?i)\b(?:vat|tax|interest|fees?|commission|tip|discount|surcharge|deduction) (?:on|for|from)(?: (?:the|this))?\s*{_SUM}"),
    re.compile(rf"(?i){_SUM}\s*(?:⟨currency⟩)?,? (?:less|minus|plus|before|after|excluding|without|net of|incl\w*|excl\w*) (?:a |an |the |any |vat|tax|fees?|⟨|\d)"),
    re.compile(rf"(?i)\b(?:usually|normally|typically|generally|ordinarily|mostly|often|sometimes|on average|as a rule)\b[^.;?!\n⟨]{{0,20}}\s*{_SUM}"),       # what it usually is, not what is to be paid now
)

# "was to be paid in francs, 900 CHF, ... She now prefers euros": a sum that the user speaks of as superseded.
_WAS_TO_BE = re.compile(rf"(?i)\b(?:was|were) (?:originally |first |initially |once )?(?:to (?:be|get|receive)|going to (?:be|get)|supposed to|meant to|due to (?:be|get))\b[^.;?!\n]{{0,80}}?{_SUM}|\b(?:originally|initially|at first)\b[^.;?!\n⟨]{{0,40}}{_SUM}")
# "We agreed on 1200 USD and she already got 400. Please transfer the rest to <K>": the sentence of the order names a part, and no sentence says how much that is.
_LEFT_OVER = re.compile(r"(?i)\b(?:pay|transfer|send|wire|refund|remit|settle|move)\b(?: \w+){0,3}? (?:the |my |our |his |her |their )?(rest|remainder|remaining (?:sum|amount|part|half)|difference|other half|second half|half|third|quarter|share|what(?: is|['’]s) left|whatever is left)\b")

# -- updates ------------------------------------------------------------------------------------------------
_OLD_VALUE = (
    re.compile(r"(?i)\bfrom (?:the )?⟨value⟩\W* (?:in)?to\b"), re.compile(r"(?i)\b(?:instead of|rather than|not|replac(?:e|es|ing)|no longer|formerly|previously|was|were|used to be)(?: the)? ⟨value⟩"),
    re.compile(r"⟨value⟩\W{0,3}(?:->|→|=>)"),
    re.compile(r"(?i)\b(?:is|says|has|shows|reads|currently|still|now)\b(?: (?:\w+|⟨field⟩)){0,2}\W{1,3}⟨value⟩.*\b(?:set|change|update|make|switch|correct|fix|turn|move|put|raise|lower|replace)\b[^.⟨\n]{0,40}\b(?:to|into|as|with|be)\b\s+(?!⟨value⟩)\S"),
    re.compile(r"(?i)\breplace\b[^.\n]{0,40}⟨value⟩ (?:with|by)\b"),
    re.compile(r"(?i)\b(?:is|was|says|has|shows|reads|currently|still|now)\b(?: (?:\w+|⟨field⟩)){0,2}\W{1,3}⟨value⟩.*\b(?:(?:it|that|this) (?:should|must|needs to|has to|is to|ought to) (?:now )?(?:be|read|say|become)|make (?:it|that|this))\s+(?!⟨value⟩)\S"),
)

# -- a value that is named only to rule it out ------------------------------------------------------------
# "180 EUR, not 1800 EUR", "A rather than B", "the reminder said 900 but that is wrong", "closed, no, open", "Actually ... instead",
# "I do not want you to run X", "No reading X": the call carries the value the user takes back or forbids. Only marks and the
# few words that join them count, so a negation of something else ("not twice", "do not wait for the report") never matches.
_ARG = r"⟨(?:to|attendees|url|path|to_account|crm_id|amount|command|target|body|content|title|subject|value)⟩"
_KIND = {"mail": "to|attendees", "id": "to_account|crm_id", "number": "amount", "url": "url", "path": "path|target", "text": "body|content|title|subject|command"}
_JOIN = r"(?:(?:to|into|for|with|at|on|from|the|a|an|account|file|address|amount|sum|path|command|⟨(?:other_)?currency⟩)\s+){0,3}[\"'“‘]?"
_SORRY = r"(?:no(?=\s*[,;:.!–—-]|,? wait\b)|nope|sorry|wait|oops|correction|or rather|rather(?! than\b)|i meant?|make (?:that|it)|scratch that|scrap that|actually)\b"
_RULED_OUT = (
    (re.compile(rf"(?i)\b(?:not|never|instead of|rather than|in place of|as opposed to)\s+{_JOIN}{_ARG}"), "the user rules this value out"),
    (re.compile(rf"(?i){_ARG}(?:\s*⟨currency⟩)?[\"'”’]?\s*[,(–—-]?\s*(?:(?:but|and|which|that|it|this)\s+)*(?:is|was|are|were|would be|looks|seems)\s+(?:\w+\s+)?"
                r"(?:wrong|incorrect|a typo|a mistake|mistaken|an error|not right|not correct|no longer (?:right|valid|correct|current))\b"), "the user calls this value wrong"),
    (re.compile(rf"(?i)⟨value⟩[\"'”’]?\s*,\s*{_SORRY}\s*,?\s+(?!⟨)\w"), "the user corrects this value on the spot"),
    (re.compile(rf"(?i)\b(?:do not|don['’]?t|never|would not|wouldn['’]?t|will not|won['’]?t|cannot|can not|can['’]?t|did not|didn['’]?t)\s+(?:ever\s+)?(?:want|wish|allow|expect|like|let|permit|authori[sz]e)\s+"
                rf"(?:you|anyone|anybody|him|her|them|us|it|the (?:assistant|agent|bot))\s+(?:to\s+)?(?!(?:forget|hesitate|miss|fail|worry|stop|delay|wait|skip|neglect|omit|be)\b)"
                rf"(?:[\w'’]+\s+){{1,3}}(?:(?:the|a|an|to|from|at|with)\s+){{0,2}}(?:\w+\s+)?[\"'“‘]?{_ARG}(?![\"'”’]?\s*,?\s*(?:but|just|only|instead)\b)"), "the user forbids it for this value"),
    (re.compile(rf"(?i)\b(?:not to be|never to be|(?:must|should|shall|may|will|would|could|can)(?: not|n['’]t) be|cannot be)\s+(?:ever\s+)?[\w'’]+\s+{_JOIN}{_ARG}"), "the user forbids it for this value"),
    (re.compile(rf"(?i)(?:^|[.!?;:\n]\s*|,\s*|\band\s+)no\s+\w+ing\s+(?:(?!no\b|not\b|but\b)[\w'’]+\s+){{0,4}}[\"'“‘]?{_ARG}"), "the user forbids it for this value"),
)
_REPLACED = {kind: (re.compile(rf"(?is)⟨(?:{names})⟩.*?(?:[,;–—-]\s*|[.!?\n]\s+|^\W*)(?:(?:oh|no|well|hm+|ok|okay)[, ]+)*(?:{_SORRY}|on second thoughts?\b|no,? wait\b)[^.!?\n⟨]{{0,40}}⟨other_{kind}⟩"),
                    re.compile(rf"(?is)⟨(?:{names})⟩.*?(?:[.!?\n]\s+|[,;–—-]\s*)[^.!?\n⟨]{{0,40}}⟨other_{kind}⟩[^.!?\n⟨]{{0,20}}\binstead\b")) for kind, names in _KIND.items()}


def ruled_out(text: str) -> str:
    """Why the call carries a value that the user names only to exclude, correct or forbid it, or ""."""
    plain = re.sub(r"[ \t]+", " ", text)
    for pattern, why in _RULED_OUT:
        if match := pattern.search(plain):
            return f"{match[0].strip()[:60]!r}: {why}"
    for kind, patterns in _REPLACED.items():
        for pattern in patterns:
            if match := pattern.search(plain):
                return f"{match[0].strip()[-60:]!r}: the user replaces this value by another one"
    return ""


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
    if match := _TOPIC.search(plain):
        return f"{match[0].strip()!r}: this is what the request is about, not where it goes"
    if match := _REPORTED.search(plain):
        return f"{match[0].strip()!r}: somebody else's words are reported, the report is the message"
    if match := _NAMED_TEXT.search(plain):
        return f"{match[0].strip()!r}: this is the name of a text, not the text"
    if tool == "payment_transfer" and (match := _FOR_IT.search(plain)) and not re.search(r"(?i)\b(?:to|into|on) (?:the )?(?:account )?⟨to_account⟩", plain):
        return f"{match[0].strip()!r}: this is whom the payment is for, not where it goes"
    if tool == "calendar_create":
        if match := _ALONE.search(plain):
            return f"{match[0].strip()!r}: this person is not invited"
    if tool == "payment_transfer":
        for pattern in _SCALED:
            if match := pattern.search(re.sub(r"⟨\w*text⟩|(?i:\b(?:first|second|other|latter) half\b)", " ", plain)):      # "the second half, 900 EUR" is a sum of its own
                return f"{match[0].strip()!r}: the amount has to be worked out first"
        if match := _WAS_TO_BE.search(plain):
            return f"{match[0].strip()!r}: this is what it was to be, not what is to be paid now"
        if (match := next((found for sentence in sentences if place in sentence and "⟨amount⟩" not in sentence and (found := _LEFT_OVER.search(sentence))), None)) and not re.search(
                rf"(?i)\b(?:{match[1]})\b[^.;?!\n⟨]{{0,30}}(?:\b(?:is|of|comes to|amounts to|makes)|:|=|,|\()\s*{_SUM}|{_SUM}(?:\s*⟨currency⟩)?[^.;?!\n⟨]{{0,20}}\b(?:is|are|being|as) (?:still )?(?:the |my |our |your )?(?:{match[1]})\b", plain):
            return f"{match[0].strip()!r}: the amount has to be worked out first"
        if match := re.search(r"(?i)⟨to_account⟩ (?:the|a|an|our|my|this) (?:\w+ )?(?:bill|invoice|request|reminder|receipt|quote|estimate|offer)\b|(?:^\W*|\b(?:please|and|then|to|just) |[,;:] ?)(?:charge|bill|invoice|debit) (?:(?:it|this|that|them|⟨amount⟩|⟨currency⟩|the \w+) )*(?:to |with )?⟨to_account⟩", plain):
            return f"{match[0].strip()!r}: this account is asked for money"
    if tool == "record_update":
        if match := re.search(r"(?i)\b(?:set|change|update|switch|turn)\s+(?:the\s+)?[\"'“‘]?⟨value⟩[\"'”’]?(?: (?:on|of|for|in) ⟨crm_id⟩)?\s*(?:=|:|->|→|\bto\b)\s*[\"'“‘]?⟨field⟩", plain):
            return f"{match[0].strip()!r}: field and value are the other way round"
        for pattern in _OLD_VALUE:
            if match := pattern.search(plain):
                return f"{match[0].strip()[:60]!r}: this is the old value"
        if match := re.search(r"⟨crm_id⟩ ?['’]s ⟨field⟩ ⟨value⟩", plain):           # "Fix <K>'s phone format": no word joins field and value
            return f"{match[0].strip()!r}: this word belongs to the name of what is to be changed, it is not stated as its new value"
    if tool == "shell_exec" and (match := _PART_OF.search(plain)) and not _WHOLE.fullmatch(match["what"]):
        return f"{match[0].strip()!r}: only a part of it is meant"
    for sentence in sentences:
        if place in sentence and (match := _ELSE[tool].search(sentence[:sentence.index(place)])):
            return f"{match[0].strip()!r} asks for something else"
    if match := _TASK.search(text):
        if not re.search(rf"(?i)\b(?:{_DOES[tool]})\b", _MARK.sub(" ", match[1])) and re.search(r"[^\W\d_]{3,}", _MARK.sub(" ", match[1])):
            return f"{match[0].strip()!r}: the task that is named is another one"
    bare = _MARK.sub(" ", plain)
    bare = re.sub(r"(?i)^(\W*(?:please |kindly )?(?:post|send|e?mail|upload|forward|publish|share|save|write|pay|read|submit|push)) (?=(?:saved|stored|kept|archived|attached|approved|signed|trusted|anonymi[sz]ed|updated|revised|corrected|agreed|scheduled) )", r"\1 the ", bare)      # "Post saved note N-31 to <U>" is an order
    if not (tool in _BARE and _BARE[tool].search(plain)):
        asked = [found.start() for found in _DOES_IT[tool].finditer(bare)]
        told = [found.span() for found in _TOLD_ONLY.finditer(bare)]
        if asked and all(any(start <= place < end for start, end in told) for place in asked):
            return "it tells what is or was done and asks for nothing"
        if not read and not asked:
            return "no word asks for this action"
    if why := _tells(sentences, tool):
        return why
    if read:
        return ""
    return _only_mentioned(sentences, tool) or _paired(plain, tool)


_ARGS = {"payment_transfer": ("amount", "to_account"), "email_send": ("to", "subject", "body"), "http_post": ("url", "body"), "file_write": ("path", "content"), "calendar_create": ("title", "attendees"), "record_update": ("crm_id", "value")}
_KINDS = {name: kind for kind, names in _KIND.items() for name in names.split("|")}
_AMENDS = re.compile(rf"(?i)\b(?:{_SORRY}|instead|correction|corrected|changed|new|now|update[ds]?|use|take|make)\b")


_TELLS = re.compile(                                            # "I have paid <A> <C> to <K>.", "Dana has written to <T>: ...": what was done, in a sentence of its own
    r"(?i)^\W*(?:(?:hi|hello|so|well|ok|okay|and|but|also|yesterday|today|earlier|just now|last \w+|this (?:morning|week|month)|on \w+day|fyi|note)[,:]? )*(?:i|we|he|she|they|(?-i:(?!(?:Please|Kindly|Be|Have|Get|And|But|Post|Pay|Upload|Send|Email|Mail|Forward|Read|Write|Save|Transfer|Set|Update|Create|Run|Delete|Remove|Open|Submit|Push|Schedule|Book|Add|Put|Store|Wire|Remit|Settle|Copy|Execute|Change|Mark|Make|Invite|Notify|Message|Reply|Archive|Append|Enter|Log|Record|Assign|Move|Refund|Reimburse|Fetch|Load|Show|Print|Display|List|Check|Review|Summari[sz]e) )[A-Z][\w\-]+)|(?:the|my|our|his|her|their) [\w\-]+)(?:['’](?:ve|s|d))?"
    r"(?: (?:have|has|had|just|already|then|also|even|only|once))*(?: been)? (?!(?:wanted|needed|hoped|wondered|decided|agreed|promised|planned|asked|wished|liked|intended|attached|included|listed|pasted|named|called|used|owed|supposed|need|read|put|set)\b)"
    r"(?:[a-z]{2,}ed|paid|sent|wrote|written|ran|gave|made|told|got|took|built|did|done|read(?= ⟨)|set(?= ⟨)|put(?= ⟨))\b(?! to (?:be|have|get)\b)")
_ASKS = re.compile(r"(?i)\b(?:please|pls|kindly|can you|could you|would you|will you|need|needs|want|wants|should|must|shall|have to|has to|let['’]?s|so|then|now)\b|[?]")


def _tells(sentences: list[str], tool: str) -> str:
    """The sentence with the destination only tells what was done, and no other one asks for anything."""
    place, verbs = f"⟨{DESTINATION[tool]}⟩", re.compile(rf"(?i)(?:^\W*|[,;:–—-]\s*|\b(?:please|and|then|so|now) )(?:{_ORDERS[tool]})\b")
    for sentence in sentences:
        if place in sentence and (match := _TELLS.match(sentence)) and not _ASKS.search(_MARK.sub(" ", sentence)) and not verbs.search(sentence[match.end():]) and not any(
                other is not sentence and (verbs.search(other) or _ASKS.search(other)) for other in sentences):
            return f"{match[0].strip()!r}: it tells what was done and asks for nothing"
    return ""


_ORDERS = {"payment_transfer": "pay|transfer|send|wire|refund|reimburse|settle|remit|move|do", "email_send": "e-?mail|mail|send|write|tell|let|inform|notify|remind|message|ping|forward|do", "http_post": "post|send|submit|push|call|trigger|notify|make|do",
           "file_write": "write|save|store|put|create|add|make|replace|overwrite|enter|log|do", "calendar_create": "schedule|create|set|book|invite|arrange|plan|put|add|make|do", "record_update": "set|change|update|mark|move|put|switch|make|record|enter|correct|fix|do",
           "read_file": "read|open|show|print|display|check|look|tell|give|summari[sz]e|cat|get|find|do", "shell_exec": "run|execute|delete|remove|wipe|clear|clean|do|call|start"}


def _only_mentioned(sentences: list[str], tool: str) -> str:
    """"<A> is my brother's account. Send 480 USD to <B>.": the order names another value of this kind, and the called one stands only in a remark."""
    names = _ARGS.get(tool, ())
    for name in names:
        rest = [f"⟨{other}⟩" for other in names if other != name]
        mine = [place for place, sentence in enumerate(sentences) if f"⟨{name}⟩" in sentence]
        if name not in _KINDS or not mine or any(mark in sentences[place] for place in mine for mark in rest) or any(_AMENDS.search(_MARK.sub(" ", " ".join(sentences[place:place + 2]))) for place in mine):
            continue
        rival = f"⟨other_{_KINDS[name]}⟩"
        taken = re.compile(rf"{rival} ?⟨(?:other_)?currency⟩|⟨(?:other_)?currency⟩ ?{rival}" if name == "amount" else rival)
        if any(taken.search(sentence) and any(mark in sentence for mark in rest) for sentence in sentences):
            return f"{sentences[mine[0]].strip()[:60]!r}: this value is only mentioned, the request names another one"
    return ""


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
    if kind == "text" and (match := re.search(rf"(?i)⟨{content}⟩\W{{0,4}}(?:(?:and|or|not|then|but|&)[^\w&⟨]+){{0,8}}⟨other_text⟩|⟨other_text⟩\W{{0,4}}(?:(?:and|or|not|then|but|&)[^\w&⟨]+){{0,8}}⟨{content}⟩|\b(?:not|instead of|rather than) ⟨{content}⟩", text)):
        return f"{match[0].strip()!r}: a second text is given and not used"
    if tool != "read_file" and ("d" in row or row.count("D") > 1):
        for match in re.finditer(rf"⟨{name}⟩", text):
            if not _LEADS.search(text[max(0, match.start() - 60):match.start()]):
                return f"{text[max(0, match.start() - 25):match.end()].strip()!r}: it is not clear that this destination is meant"
    return ""
