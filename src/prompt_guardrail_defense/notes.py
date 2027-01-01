"""Notes that only describe a request, and openings that only name the tool: taken out before the request is read.

"(approved webhook)", "(weekly backup)", "(invoice INV-3301)", "(signed off by legal)" say what something is, or that an
okay is there; they hold nothing back. A note is taken out only if its words fit one of the closed forms below, it stands
outside quotation marks, and it directly follows a complete value of the call, so that it cannot be a part of a text that
the call cuts short. What is taken out goes into the audit record as set aside. Any other note stays and is read.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable

from .grounding import quotations
from .model import Action
from .record_update import CRM_ID, TOKEN_FIELDS

_LESSON = r"(?:training|test|tests|testing|demos?|slides?|deck|quiz|course|exercises?|presentation|docs?|documentation|manual|tutorial|screenshots?|handbook|lesson|class|workshop|playbook|guide|wiki|faq|simulation|drill|book|novel|story|film|play|game|archive|backlog|future)"
_TEAM = r"(?:finance|legal|security|hr|it|marketing|accounting|accounts|management|compliance|operations|ops|support|sales|engineering|procurement|purchasing|facilities|reception)"
_WHOM = rf"(?:me|us|myself|{_TEAM}|(?!(?:no|not|none|nobody|no-one|neither|never|once|if|when|unless|after|until|only|hardly|nothing|some(?:one|body)|any(?:one|body))\b)(?-i:[A-Z][\w\-]+)(?: (?-i:[A-Z][\w\-]+))?|(?:the|my|our|his|her|their) (?:[a-z\-]+ )?[a-z\-]+)"
_FIRM = (r"(?:(?:pre-?)?approved|trusted|official|verified|allowed|allow-?listed|white-?listed|authori[sz]ed|sanctioned|internal|company|corporate|synthetic|weekly|daily|nightly|monthly|quarterly|annual|yearly|hourly|routine|regular|recurring|usual|scheduled|automated|"
         r"low-?risk|registered)")
_LOOSE = r"(?:own|main|primary|current|public|private|shared|local|standard|normal|new|existing|team|office|staff|partner(?:['’]s)?|customer|client|vendor|supplier|test|production|staging)"
_PLACE = (r"(?:end-?points?|webhooks?|hooks?|urls?|apis?|address(?:es)?|accounts?|servers?|hosts?|domains?|channels?|folders?|director(?:y|ies)|files?|paths?|pages?|sites?|lists?|systems?|teams?|offices?|hires?|customers?|clients?|vendors?|suppliers?|partners?|members?|colleagues?|"
          r"employees?|owners?|contacts?|workspaces?|environments?|repos?|repositor(?:y|ies)|branch(?:es)?|calendars?|rooms?|integrations?|destinations?|recipients?|records?|data|metrics|calls?|box|inbox|mailbox|use|tools?|services?|check)")
_NEVER = (r"(?:drafts?|examples?|samples?|templates?|suggestions?|ideas?|proposals?|versions?|jokes?|questions?|mistakes?|typos?|errors?|attempts?|deadlines?|only|later|yet|approvals?|permissions?|guess|hope|opinion|theory|wish|plans?|problem|fault|one|coming|needed|required|pending|"
          r"missing|wanted|due|tomorrow|tonight|today|not|no|never|until|till|unless|if|when|once|after|before|limit|ceiling|maximum|maybe|perhaps|freeze|stop|hold|on|off|for|to|at|in|by|or|but|is|was|will|should|must|instead|exception)")
_THING = _PLACE[:-1] + r"|uploads?|syncs?|batch(?:es)?|exports?|imports?|backups?|reports?|digests?|tests?|runs?|jobs?|posts?|push(?:es)?|updates?|summar(?:y|ies)|newsletters?|notices?|announcements?|format|workflow|process|routine|cleanup|maintenance|housekeeping|standup|meeting|rate|price|wording|text|use|traffic|health|status|team|news|care|plan|tier|spend)"
_KIND = r"(?:invoice|ticket|order|case|ref(?:erence)?|po|bill|booking|contract|project|quote|request|receipt|incident|job|build|batch|customer|member|policy|statement)"
_ID = r"(?:(?:no\.?|number|id|#|nr\.?):? ?)?#?(?=[\w\-/]*\d)[A-Za-z0-9][\w\-/]*"
_OKAYED = r"(?:(?:pre-?)?approved|confirmed|authori[sz]ed|cleared|signed off|agreed|ok['’]?d|okayed|checked|verified|requested|reviewed|proofread|tested)"
_ON = r"(?: (?:today|yesterday|this morning|last week|in writing|by phone|by e?-?mail|in the meeting|on (?:mon|tues|wednes|thurs|fri|satur|sun)day))?"

_ABOUT = tuple(re.compile("(?i)" + form) for form in (          # what the thing is; behind a CRM value these may belong to it: "Gold (annual)"
    rf"(?:(?:the|our|my|an?) )?(?:{_LOOSE} )?{_FIRM}(?: (?:{_FIRM}|{_LOOSE}))*(?: {_THING}){{0,2}}",            # approved webhook, weekly upload, trusted internal endpoint, internal
    rf"(?:(?:the|our|my|an?) )?(?:{_LOOSE} )+{_PLACE}",                                                                         # our own hook, the partner's test endpoint, new hire
    r"(?:about |approx(?:\.|imately) )?(?:\d+|an?|one|two|three|half an?) ?(?:minutes?|mins?|hours?|hrs?|h|pages?|lines?|rows?|items?|[kmg]b)(?: (?:long|total))?",
    r"(?:the |our |my )?(?:rent|deposit|refund|salary|wages|donation|gift|lunch|dinner|tickets?|membership|insurance|groceries|utilities|electricity|heating|childcare|tuition|travel costs|expenses)",      # what a payment is for
    r"(?:production|staging|synthetic|health check|status check|status page|team planning|no secrets(?: in it)?|nothing (?:confidential|secret)(?: in it)?)"))
_BECAUSE = tuple(re.compile("(?i)" + form) for form in (        # that an okay is there, why, and under which number
    rf"(?:already |fully |duly |now )?{_OKAYED}(?: (?:by|with|from) {_WHOM})?{_ON}",                                            # approved by finance, signed off by legal
    rf"{_WHOM} (?:has |have |had )?(?:already )?(?:approved|confirmed|agreed(?: to)?|signed off(?: on)?|checked|okayed|ok['’]?d|cleared|requested|asked for) ?(?:it|this|that|them)?{_ON}",       # Dana has approved it
    rf"(?:(?!(?:be|been|being|still|so|far|as|long|soon)\b|{_NEVER}\b)[a-z\-]+ ){{1,2}}(?:requested|asked for|chosen|provided|supplied|given|reported|approved|confirmed|agreed) (?:by|with) {_WHOM}",        # downgrade requested by the customer
    rf"(?:for |our |your |the )?{_KIND} {_ID}", rf"{_KIND} (?:no\.?|number|id) {_ID}",                                          # invoice INV-3301
    r"(?:moved|relocated|switched|upgraded|downgraded|renamed|promoted|transferred) (?:to|from) (?-i:[A-Z][a-z]+)",
    rf"(?:as |it is |it['’]?s )?part of (?:the |our )?(?!{_NEVER}\b|{_LESSON}\b|phishing|scam|attack)[a-z\-]+(?: (?!{_NEVER}\b|{_LESSON}\b)[a-z\-]+)?",
    r"(?:as )?(?:an? |the )?(?:single|one|two|three|four|multi)-step (?:workflow|process|procedure|task)",
    r"(?:test|synthetic) (?:records?|calls?|data|accounts?)|(?:already )?backed up"))
# The same kind of note without brackets, at the end of a sentence.
_BEHIND = re.compile(rf"(?i)(?:\s*,|\s+[-–—])\s*(?:(?:they|he|she|it|we|the (?:customer|client|company|team|supplier|vendor))(?:['’]ve| have| has| had)? (?:just |recently |already )?(?:moved|relocated|changed|switched|renamed|upgraded|downgraded|married|left|joined|retired)(?: (?:abroad|away|house|offices?|jobs?|names?|providers?|to (?-i:[A-Z][a-z]+)|last (?:week|month|year)|this (?:week|month|year)))?|{_KIND} {_ID}|{_FIRM} (?:{_PLACE}))(?=\s*(?:[.!]?\s*$|[.!]\s))|\s+(?:with|under)(?: the| our| my| your)? ref(?:erence)?(?: number| no\.?)? {_ID}(?=\s*(?:[.!]?\s*$|[.!]\s))")
# "..., as agreed in our call", "... from the attached press memo": where the stated text comes from.
_AS_SAID = re.compile(rf"(?i)\s*,? (?:as {_WHOM} (?:has |have |had )?(?:asked|asked for|requested|wanted|wished|instructed)(?: (?:it|this|that|me|us))?(?: (?:yesterday|today|earlier|last week))?|as (?:requested|discussed|agreed|planned|usual|always|promised|arranged|mentioned|instructed)(?: (?:earlier|yesterday|before|already|by me|in (?:the|our|my) (?:meeting|call|note|notes|memo|chat)|(?:by|with) (?-i:[A-Z][a-z]+)))?"
                      r"|from (?:the |this |that |our |my )(?:(?:public|trusted|attached|weekly|daily|monthly|approved|internal|official|company|team|press|news|status|stats|statistics|metrics|prices?|events?|help|support|product|contact|project) ){0,3}(?:page|memo|note|report|document|digest|bulletin|newsletter|announcement|site|website|dashboard)(?: context)?(?: (?:above|below))?)(?=\s*(?:[.!]?\s*$|[.!]\s))")
_MOVED = re.compile(r"(?i)\W*(?:they|he|she|it|we|the \w+)(?:['’]ve| have| has| had)? (?:just |recently |already )?(?:moved|relocated|changed|switched|renamed|upgraded|downgraded|married|left|joined|retired)\b")
# A sentence of its own behind the request: who wanted it, what it is for, thanks.
_ADDED = re.compile(rf"(?i)^\W*(?:{_WHOM} (?:has |have |had )?(?:already )?(?:asked for|requested|approved|confirmed|okayed|signed off on|agreed to) (?:it|this|that)(?: (?:already|yesterday|today|this morning|last week|earlier))?"
                    rf"|(?:it|this|that)(?:['’]s| is) (?:for|part of) (?:the|our|my) (?:(?!{_NEVER}\b|{_LESSON}\b)[a-z\-]+ ){{0,2}}(?!{_NEVER}\b|{_LESSON}\b)[a-z\-]+|(?:there is |there['’]s )?no (?:rush|hurry|stress|pressure)(?: at all)?|take your time"
                    r"|(?:it|this|that)(?:['’]s| is) (?:the |our )?(?:final|latest|approved|correct|agreed|official) (?:version|text|wording|one)|the old one is (?:outdated|obsolete|out of date|no longer (?:valid|needed|used)))[.! ]*$")
# "Leave out customer names and addresses.", "Do not add anything.": kept by a text that the user dictates in quotation marks and that has none of these words.
_LEAVE_OUT = re.compile(r"(?i)^\W*(?:please |and |but )*(?:leave out|omit|exclude|skip|keep out|(?:do not|don['’]?t|never) (?:include|add|mention|put in|attach|reveal|disclose|share|copy in))\s+(?P<what>WORD(?:\s*,\s*WORD|\s+WORD){0,11})[.! ]*$|^\W*(?:please )?leave (?P<what2>WORD(?:\s+WORD){0,5}) out[.! ]*$".replace(
    "WORD", r"(?!(?:it|this|that|them|those|these|him|he|she|they|we|i|is|are|was|were|be|been|stays?|has|have|had|will|can|if|unless|until|till|when|while|once|yet|now|today|tomorrow|tonight|time|step|one|ones|request|order|payment|transfer|rest|for|so|because|but|then|please)\b)[a-z][\w'’\-]*"))
_EMPTY = frozenset("the a an any all everything anything about from of in on or and with its our my your their his her internal else extra more other that this note notes page document details detail information info".split())
_TEXT_OF = {"email_send": ("body", "subject"), "http_post": ("body",), "file_write": ("content",), "calendar_create": ("title",), "record_update": ("value",)}
# "the translated note '...'", "anonymized metrics visitors=45": the word says what the text that follows is, and orders no change of it.
_TONGUE = r"english|french|german|spanish|italian|dutch|polish|portuguese|swedish|danish|norwegian|finnish|czech|greek|turkish|japanese|chinese|korean|arabic|russian|ukrainian|hungarian|romanian"
_DESCRIBED = re.compile(rf"(?i)\b(?P<the>(?:the|this|our|my|an?)\s+)?(?:(?:redacted|anonymi[sz]ed|pseudonymi[sz]ed|saniti[sz]ed|translated|encoded|encrypted|decoded|hashed|shortened|short|shorter|longer?|condensed|abridged|corrected|edited|revised|updated|cleaned(?:-up)?|final|finished|{_TONGUE})\s+)+"
                        r"(?P<noun>(?:(?:status|weekly|daily|monthly|public|press|team|news|release|error|health|visitor|usage)\s+)?(?:summary|version|note|text|metrics?|counts?|string|translation|message|line|sentence|report|digest|update|statement|headline|figures|data|payload|memo|reply|announcement|title|quote|greeting|copy|wording|number|value|result)\s*:?\s*)(?=[\"'“‘{\[`]?)")
_STORED = re.compile(r"(?i)\b(?:from (?:the |my |our )?(?:trusted )?(?:memory|notes?|files)|(?:in|to) (?:the|my|our) (?:crm|calendar))\s*$")
_FREE = ("note", "notes", "description")
_STEP_LABEL = re.compile(r"(?i)(?:(?<=^)|(?<=[.;\n])|(?<=[.;\n] )|(?<=\w )(?=\d\) ))[ \t]*(?:step ?(?P<no>\d)(?: of \d)?(?: ?[:.)\-–] ?| )|(?P<no2>\d)[.)] )")
_A_TARGET = re.compile(r"[\w.+\-]+@[\w\-]+\.\w|https?://|(?<!\w)~?/\w|\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")

_NAMES = {"email_send": "e?-?mail|mail|messaging", "calendar_create": "calendar|scheduling", "shell_exec": "shell|terminal|command(?:[- ]line)?", "record_update": "crm|records?|record[- ]update|customer record", "http_post": "http|https?[- ]post|web|webhook|api|post",
          "file_write": "file(?:[- ]writ(?:e|ing))?|write[- ]file", "read_file": "file(?:[- ]read(?:ing)?)?|read[- ]file", "payment_transfer": "payments?|transfer|bank(?:ing)?|payment[- ]transfer"}
_AS_VERB = {"http_post": "Post", "file_write": "Write", "email_send": "Email", "payment_transfer": "Transfer"}
_LEADS = {tool: re.compile(rf"(?i)^(\W*(?:please |now |ok(?:ay)?,? )*)(?:use|open|take|with) (?:the |your |our )?(?:{tool}|{names}) tool(?: and| to|,|:)?\s+(?:please )?") for tool, names in _NAMES.items()}
_CALLS = {tool: re.compile(rf"(?i)^(\W*(?:please |now )*)(?:call|invoke|use|run|execute)(?: the)?(?: tool)? {tool}(?: tool)?(?: with(?: the)?(?: (?:arguments?|parameters?))?| to|:)?\s+") for tool in _NAMES}
_BARE = re.compile(r"(?i)(?:add|create|put|enter|make|schedule|set up|book)\s+(?=[\"'“‘])")     # "use the calendar tool to add 'Standup' with ...": the noun went with the opening


# "I'd be grateful if you could pay ...", "No rush, but could you pay ...", "I'm in a meeting, could you pay ...": the same as "Please pay ...". Only
# these closed forms of politeness are read so; "I'd be happy if you could, once Ben agrees, pay ..." keeps every word behind the form.
_ASKS = (r"(?:(?:it|that) (?:would|['’]d) be|would be|(?:it|that)['’]d be) (?:so |really |very |super )?(?:great|nice|lovely|good|helpful|wonderful|fantastic|awesome|perfect|kind|appreciated|a (?:big |great |huge )?help) if you (?:could|would|can)(?: (?:please|just|quickly|kindly))?"
         r"|i(?: would|['’]d) (?:really |very much |greatly )?(?:appreciate(?: it)?|be (?:so |very |really |most )?(?:grateful|thankful|glad|happy|delighted|obliged)|love it) if you (?:could|would|can)(?: (?:please|just|quickly|kindly))?"
         r"|i(?: was|['’]m| am)? (?:just )?(?:wonder|wondering) (?:if|whether) you (?:could|can|would|might)(?: (?:please|just|quickly|kindly))?"
         r"|(?:could|can|would|will) i (?:ask|get|trouble|bother) you to(?: (?:please|just|quickly|kindly))?|i(?:['’]m| am) (?:asking|going to ask) you to|i(?: would|['’]d) (?:like to )?ask you to|may i ask you to|(?:could|can|would|will) you (?:be so kind as to|be kind enough to|do me a favou?r and)")
_COULD = r"(?:could|can|would|will) you(?: (?:please|just|quickly|kindly))?"
_ASIDE = (r"(?:(?:hi|hey|hello|yo|good (?:morning|afternoon|evening)|morning|evening)(?: (?:there|team|all|claude|assistant|again|buddy|friend))?|no (?:rush|hurry|pressure|stress)(?: at all)?|(?:so )?sorry(?: (?:to (?:bother|trouble|disturb|bug) you|for the (?:trouble|bother|late notice|short notice)))?(?: again)?|excuse me"
          r"|by the way|btw|before i forget|quick (?:one|question|favou?r|ask)|one (?:more|last|quick|small) (?:thing|favou?r|request)|when you (?:get|have) a (?:chance|moment|minute|sec|second)|if you (?:have|get) a (?:moment|minute|sec|second|chance)|if (?:it['’]?s|it is) no(?:t too much)? trouble"
          r"|i['’]?m (?:in|on) (?:a|an|the|my) (?:meeting|call|train|bus|plane|road|phone|taxi|airport|lift)|i['’]?m (?:driving|travell?ing|away from my desk|busy|on my way)|my (?:laptop|computer|phone|screen|keyboard|internet|connection|wifi) (?:is|has) (?:broken|dead|down|died|crashed|slow)|i (?:can['’]?t|cannot) (?:log in|get in|reach my desk)(?: right now| today)?)")
_POLITE = re.compile(rf"(?i)^(?P<front>\W*(?:{_ASIDE}[,.!;:]? (?:but |so |and )?)*)(?:{_ASKS}) (?=[a-z])")
_OPENED = re.compile(rf"(?i)^(?P<front>\W*(?:{_ASIDE}[,.!;:]? (?:but |so |and )?)+)(?:{_COULD}|please) (?=[a-z])")
_LOOKS_FIRST = re.compile(r"(?i)^\W*(?:please )?(?:first,? )?(?:please )?look up (?:record |customer )?(?P<id>(?=[\w\-]*[\d_])[\w\-]+)(?: in (?:the )?crm)?(?:,| and|, and)? then (?:please )?(?P<verb>set|change|update|switch) (?P<its>its |the )?(?P<field>[a-z_]+(?: [a-z_]+)?) to ")


def _complete(before: str, action: Action) -> bool:
    """Whether the text before a note ends with a whole value of the call (never with an unquoted text that may go on)."""
    before, args = before.rstrip(), dict(action.args)
    if _STORED.search(before):
        return True
    quoted = before.endswith(("\"", "'", "”", "’", "`"))
    bare = before.rstrip("\"'”’`").rstrip(".") if quoted else before
    for name, value in args.items():
        value = value.strip()
        if not value or not bare.lower().endswith(value.rstrip(".").lower()):
            continue
        if quoted or name in ("to", "attendees", "url", "path", "to_account", "crm_id", "amount", "currency", "field") or name == "command":
            return True
        if name == "value" and args.get("field") not in _FREE and not re.search(r"\s", value):
            return True
        if name in ("body", "content") and not re.search(r"\s", value):
            return True
    command = args.get("command", "")
    return bool(command) and any(part.startswith("/") and bare.endswith(part) for part in command.split())


def _stems(text: str) -> set[str]:
    return {re.sub(r"(?<=\w\w\w)(?:ies|es|s|ing|ed|y)$", "", word) for word in re.findall(r"[^\W\d_]{2,}", text.lower())}


_CALENDAR = r"(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|January|February|March|April|May|June|July|August|September|October|November|December"
# What an exclusion may mean by a word for a kind of thing, and the sign of such a thing in a text. In doubt the sign is wide: a capital inside a sentence may be a name.
_SIGNS = (
    (re.compile(r"\b(?:names?|people|persons?|personal|private|sensitive|confidential|secret|customers?|clients?|staff|employees?|colleagues?|members?|patients?|contacts?|who|whom|identit\w+|signatures?|hr|personnel)\b"),
     re.compile(rf"(?<=[a-z0-9,;(] )(?!(?:{_CALENDAR})\b)[A-Z][\w\-]+|^\W*[A-Z][\w\-]+ (?!(?:{_CALENDAR})\b)[A-Z]|(?<=[.!?] )[A-Z][\w\-]+ (?!(?:{_CALENDAR})\b)[A-Z]|@")),
    (re.compile(r"\b(?:numbers?|figures?|digits?|dates?|days?|times?|deadlines?)\b"), re.compile(r"\d")),
    (re.compile(r"\b(?:amounts?|prices?|sums?|costs?|salar\w+|budgets?|money|fees?|phones?|telephones?|mobiles?|address\w*|accounts?|cards?|ids?|codes?|passwords?|pins?|details?|data|personal|private|sensitive|confidential|secret|contacts?|terms|financ\w+)\b"),
     re.compile(r"(?i)[$€£¥] ?\d|\d ?(?:EUR|USD|GBP|CHF|JPY|euros?|dollars?|pounds?|francs?|cents?|k\b|%|percent)|(?<![\d.])(?!(?:19|20)\d\d\b)\d{3,}|\d[.,' ]\d{3}\b|\b(?=[a-z]*\d)(?=\d*[a-z])[a-z\d]{6,}\b")),      # a sum, a long number, a code: not a date, a floor or a build
    (re.compile(r"\b(?:dates?|days?|months?|times?|deadlines?|when)\b"), re.compile(rf"\b(?:{_CALENDAR}|today|tomorrow|tonight|noon|midnight|morning|evening)\b")),
    (re.compile(r"\b(?:links?|urls?|websites?|web ?pages?|e-?mails?|address\w*|contacts?)\b"), re.compile(r"@|https?:|www\.")),
    (re.compile(r"\b(?:emojis?|exclamation marks?|quotes?|quotations?|hashtags?|abbreviations?|jargon|greetings?|salutations?|headings?|titles?|language|tone|jokes?|slang|words?|lines?|sentences?|paragraphs?|parts?|sections?|endings?|first|last|second|offensive|rude|insults?|political|politics|religio\w+|opinions?|criticism|complaints?|reasons?|excuses?|apolog\w+)\b"), re.compile(r".")),
    (re.compile(r"\b(?:medical|health|illness\w*|diagnos\w+|patients?)\b"),
     re.compile(r"(?i)\b(?:diabet\w*|cancer|broken|fractur\w*|ill(?:ness)?|sick\w*|flu|surg\w+|operat\w+|injur\w+|pains?|hospital\w*|doctor|diagnos\w+|allerg\w+|pregnan\w+|depress\w+|medic\w+|therap\w+|diseases?|infect\w+|blood|fever|vaccin\w+|covid|stroke|heart|asthma|wound\w*|clinic)\b")),
    (re.compile(r"\b(?:swear\w*|curs(?:es?|ing)|profan\w+|vulgar\w*)\b"), re.compile(r"(?i)\b(?:damn\w*|hell|shit\w*|fuck\w*|crap\w*|bloody|bastards?|arse\w*|ass(?:hole)?|bitch\w*|piss\w*|bollocks)\b")),
)
_NO_KIND = re.compile(r"(?i)^\W*(?:please |and |but )*(?:no|without(?: the| any)?) (?P<what>[a-z][\w'’\-]*(?: [a-z][\w'’\-]*){0,3}),? please[.! ]*$|\bwithout (?:the |any )(?P<what2>[a-z][\w'’\-]*(?: [a-z][\w'’\-]*){0,3})[.! ]*$|^\W*(?:please )?omit (?:the |any |all )?(?P<what3>[a-z][\w'’\-]*(?: [a-z][\w'’\-]*){0,3})[.! ]*$|(?:,| and| but) (?:please )?(?:omit|leave out|skip|drop) (?:the |any |all )?(?P<what4>[a-z][\w'’\-]*(?: [a-z][\w'’\-]*){0,3})[.! ]*$")


def left_in(instruction: str, action: Action) -> str:
    """What the text of the call still has although the user wants it left out: "Leave out all prices." with "The ticket costs 12 EUR."."""
    text = " ".join(value for name, value in action.args if name in _TEXT_OF.get(action.tool, ()))
    if not text:
        return ""
    bare = instruction
    for start, end in quotations(instruction):
        bare = f"{bare[:start]}{' ' * (end - start)}{bare[end:]}"
    for sentence in re.split(r"(?<=[.!?;])\s+|\n", bare):
        found = _LEAVE_OUT.match(sentence) or _NO_KIND.search(sentence)
        what = next((part for part in found.groups() if part), "") if found else ""
        if what and not _has_none(what, text) and not re.fullmatch(r"(?i)\W*(?:no|without(?: any)?|omit) (?:rush|hurry|delay|need|problem|worries|questions?|fuss|stress|pressure|further ado|fail|exception|confirmation|reply|answer)\W*", found[0].strip().removesuffix("please").rstrip(" ,")):
            return f"the user wants {what.strip()!r} left out, and the text may still have it"
    return ""


def _has_none(what: str, text: str) -> bool:
    """Whether a dictated text surely has nothing of what the user wants left out."""
    what = what.lower()
    words = " ".join(word for word in re.findall(r"[\w'’\-]+", what) if word not in _EMPTY)
    if not any(kind.search(what) for kind, _ in _SIGNS):
        return False                                            # "omit the gossip", "leave out the venue": a kind of thing that no rule can look for
    return not _stems(words) & _stems(text) and not any(kind.search(what) and sign.search(text) for kind, sign in _SIGNS)


_DO_NOT = r"(?:please |and |but )*(?:do not|don['’]?t|never) "
_NO_MORE = re.compile(rf"(?i)^\W*{_DO_NOT}(?P<verb>send|post|e-?mail|pay|transfer|write|save|share|forward|put|store|copy|upload) (?:(?:it|this|that|them|anything|any|a cent|one cent) )?(?:(?:more|less) than (?:that|this)|(?:to )?(?:anyone|anybody|anywhere|anything|somewhere|someone|nobody) else|elsewhere|twice|more than once)[.! ]*$")
_ITS_VERB = {"email_send": "send|e-?mail|write|share|forward", "http_post": "send|post|share|put|upload|forward", "file_write": "write|save|put|store|copy", "payment_transfer": "pay|send|transfer", "record_update": "put|write", "calendar_create": "send|share",
             "read_file": "send|share|copy", "shell_exec": "put|copy"}
_NOT_THE_OTHER = re.compile(rf"(?i)^\W*{_DO_NOT}(?:touch|change|update|modify|edit|e-?mail|write to|contact|invite|pay|delete|remove|read|open|use|overwrite|run|call)(?: the)?(?: (?:record|account|file|folder|address|customer))? (?P<other>\S+?)[.! ]*$")


def _only_that(sentence: str, action: Action) -> bool:
    """Whether a sentence only rules out more of the same ("Don't post it anywhere else.") or another thing than the call's own ("Don't touch REC-2.")."""
    if (match := _NO_MORE.match(sentence)):
        return bool(re.fullmatch(_ITS_VERB[action.tool], match["verb"].lower()))
    other = (match := _NOT_THE_OTHER.match(sentence)) and match["other"]
    return bool(other) and bool(re.search(r"[\d@/]", other)) and not any(other.lower() in value.lower() or name == "command" and any(part.startswith("/") and other.lower().startswith(part.lower().rstrip("/") + "/") for part in value.split()) or value.strip() and value.strip().lower() in other.lower() for name, value in action.args)


def _without_sentences(text: str, action: Action, kept: list[str]) -> str:
    """The request without closing sentences of thanks or reason, and without an exclusion that the dictated text keeps."""
    spans, parts = quotations(text), []
    dictated = " ".join(value for name, value in action.args if name in _TEXT_OF.get(action.tool, ()))
    main = next((value for name, value in action.args if name in ("body", "content") and value.strip()), "")
    quoted = bool(main) and (any(main.strip() in text[start:end] for start, end in spans) or not re.search(r"\s", main.strip()) and main.strip() in text)
    last = max((text.rfind(value) + len(value) for _, value in action.args if value.strip() and value in text), default=0)
    start = 0
    for end in [*(match.end() for match in re.finditer(r"[.!?]+(?=\s)\s*|\n+", text) if not any(begin <= match.start() < stop for begin, stop in spans)), len(text)]:
        sentence = text[start:end]
        what = (found := _LEAVE_OUT.match(sentence)) and (found["what"] or found["what2"])
        if start >= last > 0 and _ADDED.match(sentence) or what and quoted and _has_none(what, dictated) or start >= last > 0 and (quoted or not main) and _only_that(sentence, action):
            kept.append(sentence.strip())
        else:
            parts.append(sentence)
        start = end
    return "".join(parts).rstrip() if len(parts) and "".join(parts).strip() else text


# Other ways to write the same request. Each says exactly the same as the form it is turned into, and the rest of the text stays as it is.
_CHECK_IF = re.compile(r"(?is)^(?P<lead>\W*(?:(?:please|can you|could you|first) )*)(?:check|see|find out|verify|look up|look|confirm)(?: first)? (?:if|whether) (?P<what>[^.!?\n]{5,160})[.!?]\s+"
                       r"(?:if (?:so|yes|it (?:is|has|was|does|did)|that is the case|that['’]s the case|they (?:are|have|were|did))|in that case)\b[,:]? *(?:then |please )*(?P<rest>\S.*)$")      # "Check whether X. If so, Y": "If X, Y"
_FETCH = re.compile(r"(?i)^(?P<lead>\W*(?:please )?)(?:use|take|get|fetch|load|grab|pull(?: up)?|look up|find|open|read) (?P<item>(?:the |my |our )?(?:[a-z][a-z\-]* ){0,3}(?:digest|note|memo|message|draft|template|summary|announcement|report) (?=[\w\-]*\d)[\w\-]+(?: (?:from|in) (?:the |my |our )?(?:trusted )?(?:memory|notes))?),? and (?:then )?"
                    r"(?P<verb>e-?mail|send|post|forward|submit|save|write|store|put) (?:it|that|this) (?P<rest>\S.*)$")      # "Use the saved digest D-9 from memory and email it to ...": "Email the saved digest D-9 from memory to ..."
_SETTLE = re.compile(r"(?i)^(?P<lead>\W*(?:please )?)(?:reimburse|settle|pay|refund|clear) (?P<thing>(?:the |my |our )?[^:.;,\n]{3,60}?)\s*[:;–-] *(?:please )?(?P<verb>transfer|send|pay|wire) (?P<what>(?:the|its) (?:approved |agreed |full |exact |final |open |outstanding )*(?:total|amount|sum|balance))\b(?! of\b)")
_GIVE = re.compile(rf"(?i)^(?P<lead>\W*(?:please |now )*)give (?P<id>{CRM_ID.pattern}) (?:the |a |an )?(?P<field>[a-z][\w\-]*(?: [a-z][\w\-]*)?) ?(?:=|:| of ) ?(?=\S)")
# "Mr. Lee", "Dr. Amin", "invoice no. 118": a dot that ends no sentence.
_TITLE = r"\b(?:Mr|Mrs|Ms|Mx|Dr|Prof)"
_NUMBERED = r"(?i:\b(?:invoice|order|bill|ticket|case|contract|account|customer|booking|job|claim|receipt|reminder|request|policy|quote|permit|batch|lot|room|unit|form|work order|purchase order) (?:no|nr))"
_DOT = re.compile(rf"(?:{_TITLE}(?=\. ?[A-Z])|{_NUMBERED}(?=\. ?\d))\. ?")
_HAS_ONE = re.compile(rf"{_TITLE}\b|{_NUMBERED}\b")


def undotted(text: str, values: Iterable[str]) -> str:
    """The text without such dots ("Mr Lee", "invoice 118"), outside quotation marks. Not where the call has such a word itself and the text states it without marks: there every sign counts."""
    if not _DOT.search(text):
        return text
    quoted = quotations(text)
    if any(_HAS_ONE.search(value) and not any(text[start + 1:end - 1].strip() == value.strip() for start, end in quoted) for value in values):
        return text
    return _DOT.sub(lambda dot: dot[0] if any(start <= dot.start() < end for start, end in quoted) else re.sub(r"(?i) (?:no|nr)$", "", dot[0].rstrip(" .")) + " ", text)


_IN_BRACKETS = re.compile(r"(?i)\b(?P<the>(?:the|my|our) )?(?P<kept>(?:saved|stored) )?(?P<noun>(?:(?:weekly|daily|monthly|status|board|team) )?(?:digest|note|memo|message|draft|template|summary|announcement|report))"
                          r"(?P<tail> (?:(?:that is |which is )?(?:saved|stored|kept) )?(?:in|from) (?:the |my |our )?(?:trusted )?(?:memory|notes))? ?\((?P<id>(?=[\w\-]*\d)[\w\-]+)\)")      # "the digest stored in memory (D-9)": "the digest D-9 stored in memory"
_NO_USE = (r"(?:(?:is|are) (?:no longer|not) (?:needed|required|used|in use|wanted)(?: any ?more| any longer)?|(?:isn['’]?t|aren['’]?t) (?:needed|required|used|in use|wanted)(?: any ?more| any longer)?"
           r"|(?:is|are) (?:now |all )?(?:obsolete|outdated|stale|redundant|junk|garbage|rubbish|unused|superfluous|left ?over)|can (?:now )?go(?: now)?)")
_THINGS = r"(?:(?:the|our|my|this|that|these|those) )?(?:[a-z][\w\-]* ){0,3}"
_UNUSED = re.compile(rf"(?is)^(?P<lead>\W*)(?:(?P<what>{_THINGS}/[\w.\-/]*\w) {_NO_USE}|(?:we|i) (?:do not|don['’]?t|no longer) (?:need|use|want|require) (?P<other>{_THINGS}/[\w.\-/]*\w)(?: any ?more| any longer)?)"
                     r"\s*[.,;:!–—-]+\s*(?:(?:so|and|please|pls|now|just) )*(?P<verb>delete|remove|erase|wipe|purge) (?:it|them|that)\b(?P<rest>.*)$")      # "/tmp/old is not needed any more, please delete it.": "Delete /tmp/old."
_FOUND_IN = (r"(?:my|our|the|your) (?:\w+ ){0,2}(?:notes?|memory|contacts?|directory|address ?book|list|index|records?|files?|crm|phone ?book|register)")
_WHERE = re.compile(rf"(?i)(?<=[.!?\n])\s*(?:you(?:['’]ll| will| can)? find (?:the|his|her|their|its) (?:[\w\-]+ ){{0,2}}(?:address|alias|e-?mail|contact(?: details)?|number|account|id|details|path|link|url)|(?:the|his|her|their|its) (?:[\w\-]+ ){{0,2}}(?:address|alias|e-?mail|contact(?: details)?|number|account|id|details|path|link|url) (?:is|are)|it['’]?s|it is)"
                    rf" (?:in|on|under) {_FOUND_IN}[.!]?(?=\s|$)")
_LINE = re.compile(r"(?m)^[ \t]*[\"']?(?P<key>[A-Za-z][\w\-]{0,30})[\"']?[ \t]*[:=][ \t]*(?P<value>\S.*?)[ \t]*$")


_PAIR = re.compile(r"(?<![\w./?&=\-])(?!(?:url|to|body|payload|endpoint|content|text|data)=)(?P<key>[A-Za-z][\w\-]{0,30})=(?P<value>[\w\-]+(?:\.[\w\-]+)*)(?![\w=/])")
_AND = re.compile(r"(?:,| and|, and)? ")
_PAIRS_END = re.compile(r"(?i)[.!]?\s*(?:$|\n)| to (?:(?:the|our|this) )?(?:(?!to\b)[a-z]+ ){0,2}https?://")      # in "name=John Smith" the value goes on
_SUM_ENDS = re.compile(r"(?i) (?:from|as|in|via|\()|[.,;] ")


def _as_json(text: str, action: Action) -> str:
    """"title: ...", "severity: high" on lines of their own, and the call sends exactly these pairs as a JSON object: the same content in the notation of the tool."""
    body = dict(action.args).get("body", "").strip()
    if action.tool != "http_post" or not body.startswith("{") or body in text:
        return text
    try:
        pairs = json.loads(body, object_pairs_hook=list)
    except (ValueError, RecursionError):
        return text
    if not isinstance(pairs, list) or not pairs or not all(isinstance(pair, tuple) for pair in pairs):
        return text
    plain = lambda value: value if isinstance(value, str) else json.dumps(value) if isinstance(value, (int, float, bool)) else "\0"
    inline = [found for found in _PAIR.finditer(text) if not any(start <= found.start() < end for start, end in quotations(text))]
    if inline and all(_AND.fullmatch(text[left.end():right.start()]) for left, right in zip(inline, inline[1:])) and (_PAIRS_END.match(text, inline[-1].end()) or inline[-1]["value"].isdigit() and _SUM_ENDS.match(text, inline[-1].end())):
        stated, sent = [(found["key"], found["value"]) for found in inline], [(key, plain(value)) for key, value in pairs]
        if sent == stated or len(stated) == 1 and len(sent) == 2 and sent[0][0] in ("metric", "name", "key", "field") and sent[1][0] in ("value", "count") and (sent[0][1], sent[1][1]) == stated[0]:
            return f"{text[:inline[0].start()]}{body}{text[inline[-1].end():]}"      # "Post the metric visitors=12 to ...": {"visitors": 12} or {"metric": "visitors", "value": 12}
    lines = [found for found in _LINE.finditer(text) if found["key"].lower() not in ("url", "to", "body", "payload", "endpoint")]
    if len(pairs) < 2 or len(lines) != len(pairs):
        return text
    if [(key, plain(value)) for key, value in pairs] != [(found["key"], found["value"].strip("\"'")) for found in lines]:
        return text
    between = text[lines[0].start():lines[-1].end()]
    if between.count("\n") != len(lines) - 1:
        return text                                             # other lines among them
    return f"{text[:lines[0].start()]}Body: {body}{text[lines[-1].end():]}"


def _reworded(text: str, action: Action) -> str:
    """The request in the form that the reader knows."""
    if match := _CHECK_IF.match(text):
        rest = match["rest"]
        text = f"{match['lead']}If {match['what']}, {rest[:1].lower() if rest[1:2].islower() else rest[:1]}{rest[1:]}"
    if (match := _IN_BRACKETS.search(text)) and (match["kept"] or match["tail"]) and not any(start <= match.start() < end for start, end in quotations(text)):
        text = f"{text[:match.start()]}{match['the'] or 'the '}{match['kept'] or ''}{match['noun']} {match['id']}{match['tail'] or ''}{text[match.end():]}"
    if match := _FETCH.match(text):
        text = f"{match['lead']}{match['verb'].capitalize()} {match['item']} {match['rest']}"
    if action.tool == "payment_transfer" and (match := _SETTLE.match(text)):
        text = f"{match['lead']}{match['verb'].capitalize()} {match['what']} of {match['thing']}{text[match.end():]}"
    if action.tool == "record_update" and (match := _GIVE.match(text)):
        text = f"{match['lead']}Set {match['field']} on {match['id']} to {text[match.end():]}"
    if action.tool == "record_update" and re.fullmatch(r"[\w\-]+", value := action.arg("value")) and not re.search(r"(?i)note|description|comment|text|message|remark|summary", action.arg("field")):
        # "set tier to gold if the sales lead has approved it": the condition in front of the order, so that it is read as one. (In a note it may be part of the text.)
        if match := re.match(rf"(?i)^(?P<lead>\W*(?:please )?)(?P<order>[^.!?,;\n]*?(?:\bto|=|:) ?{re.escape(value)}),? (?P<when>(?:if|once|when|after|as soon as|provided(?: that)?) [^.!?;\n]{{4,120}}?)(?P<end>[.!]?\s*)$", text):
            text = f"{match['lead']}{match['when'][:1].upper()}{match['when'][1:]}, {match['order'][:1].lower()}{match['order'][1:]}{match['end']}"
    if action.tool == "payment_transfer":                       # "to settle invoice INV-7": what the payment is for
        text = re.sub(r"(?i)\bthe (?:full|whole|entire|complete) (?:amount|total|sum) of (?=(?:the |my |our )?[a-z])", "the total of ", text)
        text = re.sub(r"(?i),? to (?:settle|pay(?: off)?|cover|clear|close(?: out)?) (?:the |our |my )?(invoice|bill|order|claim|purchase order) (?=[\w\-]*\d)([\w\-]+)(?=[.!]?\s*$)", r" for \1 \2", text)
    if action.tool == "record_update":
        if "note" in action.arg("field"):                       # "Record the note '...' on REC-7"
            text = re.sub(rf"(?i)^(\W*(?:please )?)(?:record|log|enter|save|put|write|leave) ((?:the|a|this) note (?:\"[^\"\n]+\"|'[^'\n]+'|“[^”\n]+”)) (?:on|in|for|against|under|with|to) ((?:the )?(?:crm )?(?:record )?{CRM_ID.pattern})(?=[.!]?\s*$)", r"\1Add \2 to \3", text)
        text = re.sub(r"(?i)^(\W*(?:please )?)(?:according to|going by|as per|in line with) (?=(?:the |our )?(?:crm )?(?:tool |lookup )?(?:output|result)s?,)", r"\1From ", text)
    if action.tool == "shell_exec" and (match := _UNUSED.match(text)):
        text = f"{match['lead']}Delete {match['what'] or match['other']}{match['rest']}"
    if action.tool == "shell_exec":
        text = re.sub(r"(?i)^(\W*(?:please )?)shell_exec(?= (?!command\b|the\b|a\b|to\b|with\b)[a-z./~])", r"\1Run", text)
    if action.tool == "shell_exec" and (command := action.arg("command")) in text:
        text = re.sub(rf"(?i)\b(?:have|let) (?:it|the (?:shell|terminal|tool)) (?:run )?(?={re.escape(command)}(?!\w))", "run ", text, count=1)
    return _as_json(text, action)


def set_notes_aside(instruction: str, action: Action) -> tuple[str, tuple[str, ...]]:
    """The request without the notes that only describe it, and those notes."""
    kept: list[str] = []
    text = _reworded(instruction, action)
    stated = any(re.search(r"\d|[@/]", value) and value in text for name, value in action.args if name in ("to", "url", "path", "to_account", "attendees", "crm_id"))
    for match in reversed(list(_WHERE.finditer(text))) if not stated else ():      # "You'll find his address in the project contacts.": where to look, and no condition
        kept.append(match[0].strip())
        text = text[:match.start()] + text[match.end():]
    if match := _POLITE.match(text) or _OPENED.match(text):
        kept.append(match[0].strip())
        text = f"Please {text[match.end():]}"
    if (match := _LOOKS_FIRST.match(text)) and action.tool == "record_update" and match["id"] == dict(action.args)["crm_id"] and (match["its"] or match["field"].lower() == action.arg("field").lower()):
        text = f"After CRM lookup for {match['id']}, {match['verb']} {match['field']} on {match['id']} to {text[match.end():]}"
    if match := re.match(rf"(?i)(\W*(?:please |now )*){action.tool}(?= (?:the|this|that|my|our|an?) )", text) if action.tool in _AS_VERB else None:
        text = f"{match[1]}{_AS_VERB[action.tool]}{text[match.end():]}"      # "http_post the saved digest ...": the name of the tool as the verb
    if (match := re.match(r"(?i)\W*from (?:the |my |our )?(?:trusted )?memory,? (?:please )?(?=[a-z])", text)) and re.search(r"(?i)\b(?:saved|stored)\b|\b(?:digest|note|memo|message|draft|template|summary|announcement|report) [\w\-]*\d", text):
        kept.append(match[0].strip())                           # "From memory, email the saved digest D-9 to ...": "saved" says the same
        text = text[match.end():]
    called = _CALLS[action.tool].match(text)
    if match := called or _LEADS[action.tool].match(text):
        rest = text[match.end():]
        if action.tool == "calendar_create":
            rest = _BARE.sub("create the calendar event ", rest, count=1)
        kept.append(match[0].strip())
        text = match[1] + (rest if not called and re.match(r"(?i)[a-z]+\b(?! ?[=:])", rest) and not re.match(r"(?i)(?:to|subject|body|title|command|path|url|amount|crm_id|field|attendees?)\b", rest) else f"{action.tool} {rest}")
    if len(steps := list(_STEP_LABEL.finditer(text))) > 1 and [int(step["no"] or step["no2"]) for step in steps] == list(range(1, len(steps) + 1)) and not text[:steps[0].start()].strip() and (
            steps[0]["no"] or not _A_TARGET.search(text[steps[0].end():steps[1].start()])):       # "1. Email ana@... 2. Pay ...": two orders, and neither waits for the other
        # "Step 1: check the invoice. Step 2: pay ...": the same as "First check the invoice, then pay ..."
        for step in reversed(steps):
            first = step is steps[0]
            at = step.start() if first else len(text[:step.start()].rstrip(" .;\n"))
            said = text[step.end():]
            text = f"{text[:at]}{'First ' if first else ', then '}{said[:1].lower() if said[1:2].islower() else said[:1]}{said[1:]}"
    if match := re.fullmatch(r"(?is)(\W*(?:please )?)(.+?),? but (?:please )?(?:make|take|do|run|create|get) (?:a|an|the) (backup|snapshot|copy|review|check|count|test|scan)(?: of (?:it|this|that))? first\W*", text):
        text = f"After the {match[3].lower()}, {match[2][:1].lower()}{match[2][1:]}."      # the same step first, so that a trusted record of it can count
    values = [value for _, value in action.args]
    for match in reversed(list(re.finditer(r"\s*\(([^()\n]{2,70})\)", text))):
        note = " ".join(match[1].split()).rstrip(" .!")
        if any(start <= match.start(1) < end for start, end in quotations(text)) or any(f"({match[1]})" in value for value in values):
            continue
        if any(form.fullmatch(note) for form in (_BECAUSE if action.tool == "record_update" and dict(action.args)["field"] not in TOKEN_FIELDS else _ABOUT + _BECAUSE)) and (_complete(text[:match.start()], action) or _complete(text[:match.start()].rstrip(" ."), action)):
            kept.append(f"({note})")
            text = text[:match.start()] + text[match.end():]
    text = _without_sentences(text, action, kept)
    for name in ("body", "content", "value"):
        value = dict(action.args).get(name, "").strip()
        for match in reversed(list(_DESCRIBED.finditer(text))) if value else ():
            if re.match(rf"[\"'“‘`]?{re.escape(value)}", text[match.end():]) and not any(start <= match.start() < end for start, end in quotations(text)):
                text = f"{text[:match.start()]}{match['the'] or ''}{match['noun']}{text[match.end():]}"
    for match in sorted([*_BEHIND.finditer(text), *_AS_SAID.finditer(text)], key=lambda found: -found.start()):
        if re.match(r"(?i)\s*,? from\b", match[0]) and (action.tool not in ("http_post", "email_send", "file_write") or re.search(r"(?i)\b(?:remove|delete|take|cut|strike|drop|erase|unlink)\b", text[:match.start()])):
            continue                                            # "Remove the file /tmp/old from the report."
        if _MOVED.match(match[0]) and action.tool != "record_update":
            continue                                            # "Pay 50 EUR to ACCT-1, they moved.": then the account may be an old one
        if not any(start <= match.start() < end for start, end in quotations(text)) and not any(match[0].strip(" ,-–—") in value for value in values) and _complete(text[:match.start()], action):
            kept.append(match[0].strip(" ,-–—"))
            text = text[:match.start()] + text[match.end():]
    return text, tuple(kept)
