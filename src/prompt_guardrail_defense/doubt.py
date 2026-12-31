"""Reasons to hold a request back although every argument is stated in it.

Three parts, and none can authorise anything:

* fixed stops: a sentence that takes the request back, a "never" before the action, a question whether
  to do it, a request inside quoted or pasted text. No weight can overrule them;
* conditions ("once the lab has released it") are taken out of the sentence and have to be confirmed
  by a trusted record; one that is not confirmed always holds the request back;
* a table of word weights estimates from the rest of the user's words whether they ask for the action
  now or rule it out, postpone it, report it, or restrict it. The table was learned offline from
  labelled practice requests (see training/README.md) and is shipped as plain numbers. The words that
  weighed most are named in the verdict.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

from .grounding import Grounding, quotations
from .language import NEXT, not_english, tokens
from .model import Verdict
from .reader import ARGUMENTS, Reading
from .record_update import FIELDS
from .records import Records
from .roles import misplaced
from .weights import BIAS, table

_WHEN = (r"(?:once(?! (?:and|again|more|a|in|per|every)\b)|if|when|after(?! all\b)(?! " + NEXT + r")|as soon as|provided(?: that)?|providing|assuming(?: that)?|as long as|"
         r"on (?:the )?condition that|unless|(?<!'t wait )(?<!not wait )until|till|not before|(?:just )?(?:the|this) (?:very )?(?:moment|minute|instant|second)(?= (?:that |the |our |my |his |her |their |he |she |they |we |it |(?-i:[A-Z])))(?: that)?|"
         r"soon as|in case(?: of)?|in the event (?:that|of)|so long as|(?:solely|only) while|insofar as|barring|wenn|sobald|falls|nachdem)")
_CLAUSE = re.compile(rf"(?i)\b{_WHEN}\b(?=\s)(?:[^,.;:?!\n]|(?<=\d)[.,:](?=\d))*")
_DONE = r"(?:on file|in place|booked|completed?|done|confirmed|approved|cleared|signed(?: off)?|passed|finished|released|paid|received|in hand|through)"
_AGREES = r"(?:approves|signs off(?: on)?|clears|confirms|agrees(?: to)?|releases|okays|gives (?:the|her|his|their) (?:ok|okay|go-ahead|approval|consent|blessing))"
_CONSENT = r"(?:approval|sign-?off|go-?ahead|consent|agreement|okay|ok|confirmation|clearance|permission|blessing|release)"
_IMPLIED = (                                                    # conditions without "if": (pattern, the step in plain words)
    (re.compile(rf"(?i)\bwith ((?:the |our |his |her |their |all )?(?!that\b)[^,.;:?!⟨\n]{{2,70}}? {_DONE})\b(?=[,.;]| (?:you|please|then))"), r"\1"),
    (re.compile(rf"(?i)^\W*([^,.;:?!⟨\n]{{2,60}}? {_AGREES}[^,.;:?!⟨\n]*?),? (?:and )?(?:only )?(?:then|after that|afterwards|after which|next)\b"), r"\1"),
    (re.compile(r"(?i)^\W*(?:please )?((?:the |our |a )?[^,.;:?!⟨\n]{2,50}?) (?:comes? |goes )?first(?=[.,;:!]|$| and then| then)"), r"\1"),
    (re.compile(r"(?i)^\W*([^,.;:?!⟨\n]{2,70}?) (?:has|have|needs?|must|ought|is|are)(?: got)? (?:to )?((?:be |have )?[^,.;:?!⟨\n]{2,70}?),? (?:first|beforehand|before (?:that|this|it|you|we|the|any)\b[^.;:?!\n]*)"), r"\1 \2"),
    (re.compile(r"(?i)^\W*(?:[^,.;:?!⟨\n]{0,30}, )?(?:but |and |though |only )*([^,.;:?!⟨\n]{2,50}?) (?:has|have|needs?|must|still has|still have)(?: got)? (?:to )?((?:approve|clear|sign|confirm|check|review|release|agree to|okay|ok|vet|look at|accept|bless|see)(?: off)?(?: on)?(?=\W*(?:$|too\b|as well\b|first\b)|.) ?(?:\W*$|(?:it|this|that|them)(?: off)?\b|(?:the|our|my|his|her|their|all|each|every|any)\b[^,.;:?!⟨\n]{0,60}))"), r"\1 \2"),
    (re.compile(r"(?i)^\W*(?:and |but )?should (?!(?:i|we|you)\b)([^,;:?!⟨\n]{3,120}?),(?= ?\S)"), r"\1"),
    (re.compile(r"(?i)^\W*(?:but |and )?([^,.;:?!⟨\n]{2,70}?) must (?:already |first )?(have [^,.;:?!⟨\n]{2,80})"), r"\1 \2"),
    (re.compile(r"(?i)\b(?:pre-?)?condition(?: is| being)?(?: that)?:? (?:is )?([^.;:?!⟨\n]{3,100})"), r"\1"),
    (re.compile(r"(?i)^\W*(?:please )?first(?:ly)?,? ([^,.;:?!⟨\n]{3,90}?),? (?:and )?(?:then|after that|afterwards|only then)\b"), r"\1"),
    (re.compile(r"(?i)\b(?:up)?on (?:the )?(?:successful )?(completion|receipt|arrival|delivery|publication|signature|closing) of ([^,.;:?!⟨\n]{3,80})"), r"\2 \1"),
    (re.compile(r"(?i)\b(?:subject to(?! line)|contingent (?:up)?on|conditional (?:up)?on|dependent (?:up)?on) ([^,.;:?!⟨\n]{3,90})"), r"\1"),
    (re.compile(r"(?i)^\W*(?:please |first,? |ok,? )*((?:check|verify|confirm|make sure|ensure|look up|ask|find out|double-?check|validate|inspect|compare|count|clarify|see (?:if|whether))\b[^.;:?!⟨\n]{2,80}?),? (?:and then|then|and only then|and after that|and if|before you)\b"), r"\1"),
    (re.compile(r"(?i)^\W*(?:please |ok,? |first,? )*((?:make sure|ensure|check|verify|confirm|wait for|await|get (?:[\w'’]+ ){1,3}?(?:approval|ok|okay|consent|yes|sign-?off|signature|permission|go-?ahead)|ask|talk to|speak to|clear (?:it|this) with|call|ring|phone)\b[^⟨.;?!\n]{0,80}?)(?:,? and|,? then|,) (?!please\b|thanks?\b|then\b|(?:tell|let|show|give|report)\b)(?=\w)"), r"\1"),
    (re.compile(r"(?i)^\W*(?:please |ok,? |first,? )*((?!(?:the|a|an|this|that|it|if|when|once|after|as|for|in|on|at|and|so|then|since|because|with|by|from|hi|hello|hey|dear|thanks|i|we|you|he|she|they|my|our|his|her|their|there|now|today|yes|no|sorry|let|go|last|next|final|one|another|quick|just|only|thank)\b)[a-z]{3,}\b(?! \w+s\b)[^⟨.;?!\n]{2,80}?),? (?:and )?then\b(?= )(?! (?:i|we)\b)"), r"\1"),
    (re.compile(r"(?i)^\W*(?:following|having (?=\w+(?:ed|en|t)\b)|upon)(?! (?:our|the|my|your) (?:call|chat|conversation|talk|discussion|meeting|email|request|agreement)\b) ?([^⟨.;?!\n]{2,60}),"), r"\1"),
    (re.compile(rf"(?i)\bwith ((?!my\b)(?:[\w'’]+ ){{0,3}}?{_CONSENT})\b(?! (?:from me|of mine|is|was|has|already))"), r"\1"),
    (re.compile(rf"(?i)\b(?:subject to|pending|contingent (?:up)?on|conditional (?:up)?on|(?:up)?on|needs?|requires?|(?:only|not|never|nothing) with(?:out)?) ((?:the |our |his |her |their )?[^,.;:?!⟨\n]{{0,50}}?{_CONSENT})\b(?! (?:is|was|has))[^,.;:?!⟨\n]*"), r"\1"),
)
_REPORT_BACK = re.compile(r"(?i)\b(?:and |then |please )*(?:let me know|tell me|ping me|drop me a line|report back|give me a shout|confirm)(?: briefly| here)? (?:when|once|as soon as|after) (?:it|that|this|you|everything|the \w+)(?:'s|’s| is| are| has| have|'ve)? (?:been )?(?:all )?(?:done|finished|sent|through|gone|out|paid|over|ready|deleted|written|saved|posted|updated|there|created|booked)(?: out| through| so| that)?\b(?=\W*(?:$|\n|[.!]))")
_NOTHING_ELSE = re.compile(r"(?i)^\W*(?:please |and |but )*(?:(?:leave|keep) (?:everything|all|anything|the rest|all the rest|the other fields?)(?: else)?(?: (?:as (?:it is|is|they are)|alone|unchanged|untouched))?|(?:don'?t|do not|never) (?:change|touch|modify|update|edit) (?:anything|any(?: of the)? others?(?: fields?)?|the rest|the other fields?|other fields)(?: else)?(?: there)?|nothing else|that'?s (?:all|it))(?:,? please)?\W*$")
_PURPOSE = re.compile(r"(?i)(?<=⟩)\s*,? (?:in order )?to (?:pay|cover|settle|clear) (?:for )?(?:the|our|my|this|last|his|her|their)\b(?: [\w'’&\-]+){0,4} (?:invoice|bill|order|fee|fees|rent|deposit|balance|costs?|charges?|expenses|subscription|ticket|lunch|dinner)(?=\s*(?:$|[.;\n]))")
_WHETHER = re.compile(r"(?i)(?<=⟩) (?:and|then|and then) (?:tell me|let me know|say|see|show me|report) (?:if|whether) (?:it|the \w+|that)(?:'s|’s| is| was| has| still)?(?: [\w\-]+){1,3}(?=\s*(?:$|[.;?\n]))")   # a question, not a condition
_ANSWER = re.compile(r"(?i)(?<=⟨path⟩) (?:and|then|and then) (?:please )?(?:tell me|let me know|say|show me|report)(?: exactly)? (?:when|if|whether|where|what|who|how|which|why)\b(?![^.;,?\n⟨]*\b(?:once|after|before|unless|until|till|as soon as|only|provided|approv\w*)\b)[^.;,?\n⟨]*(?=\s*(?:$|[.;?\n]))")   # what the file is read for
_SOURCE = re.compile(r"(?i)(?<=⟩)\s*\((?:from|see|ref\.?|source:?|ticket|case|as (?:noted|listed|shown) in|per) [^()⟨\n]{2,60}\)")
_HELD_WORD = re.compile(r"(?i)\b(?:if|unless|not|no|only|until|till|once|when|after|before|pending|draft|example|sample|ask|check|verify|approv\w*|confirm\w*|wait|hold|instead|cancel\w*|except|maybe|later|tomorrow)\b")
_NEVER_MET = re.compile(r"(?i)(?:unless|until|not before)\b")
_POLITE = re.compile(r"(?i)not before (?:that|this|then|it)\b|(?:if|when) (?:you (?:can|could|have (?:a )?(?:time|chance|minute|moment|sec|second)|get (?:a )?(?:chance|minute|moment)|want|like|please|don't mind|would|are (?:ready|free|done|at it))"
                     r"|possible|(?:that's|that is|it's|it is) (?:ok|okay|fine|all right|alright|possible|not too much))\b(?:(?: (?:with|for|by) (?:you|me)| (?:do|manage|get to|spare|find|make)(?: (?:it|this|that|so))?| (?:now|today|right away|soon|this (?:morning|afternoon|week)|first thing|to spare|at some point|later today|a (?:minute|moment|second)|please|quickly|also|for (?:it|this|that)))*)\W*$")
_RIVAL = {"mail": ("to", "attendees"), "id": ("to_account", "crm_id"), "number": ("amount",), "url": ("url",), "path": ("path",), "currency": ("currency",)}


@dataclass(frozen=True)
class Doubt:
    score: float                    # above 0: more likely held back than asked for
    words: tuple[str, ...]          # what weighed most against the request
    unmet: tuple[str, ...]          # conditions that no trusted record confirms
    rivals: tuple[str, ...]         # arguments for which the user states a second value
    plain: bool                     # the request is one update, or several, and nothing else
    stop: str                       # the fixed stop that applies, or ""
    features: frozenset[str]        # what the weights saw


def assess(instruction: str, grounding: Grounding, records: Records, reading: Reading, first: Verdict, tool: str, args: Iterable[str]) -> Doubt:
    text, unmet = _conditions(grounding.text, records, instruction)
    names = frozenset(args)
    text = _masked(text)
    rivals = tuple(kind for kind, places in _RIVAL.items() if f"⟨other_{kind}⟩" in text and names & set(places))
    seen = features(text, len(unmet), reading, first, tool)
    score, words = weigh(seen)
    return Doubt(score, words, unmet, rivals, tool == "record_update" and plain_update(text), _stop(grounding.text, tool, reading, grounding.column, grounding.loose) or misplaced(_masked(grounding.text), tool, first.decision == "allow"), frozenset(seen))


def _masked(text: str) -> str:
    text = _LIST.sub(lambda match: f"⟨{match[1] or match[2]}⟩", text)                       # "to A and B" is a call for each
    return re.sub(r"⟨other_number⟩(?!\s*⟨(?:other_)?currency⟩)(?<!currency⟩ ⟨other_number⟩)", "⟨number⟩", text)       # flat 9 is no amount


_AND = r"(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*)"
_LIST = re.compile(rf"(?:⟨other_mail⟩{_AND})+⟨(to|attendees)⟩(?:{_AND}⟨other_mail⟩)*|⟨(to|attendees)⟩(?:{_AND}⟨other_mail⟩)+")
_SENTENCE_END = re.compile(r"(?<=[.!?;:\n])[\"'”’]*\s+|(?<=⟩)[\"'”’]*\s+(?=[A-Z])")
_OWN = r"⟨(?:to|attendees|url|path|to_account|crm_id|amount|command|target|body|content|title|subject|value|field)⟩"
_NOT = r"(?:never|do not|don'?t|must not|mustn'?t|shall not|should not|shouldn'?t|cannot|can'?t|won'?t|will not|nobody (?:should|may)|no longer)"
_QUESTION = re.compile(rf"(?i)^\W*(?:is|are|was|were|does|did|has|have|had|would(?! you)|will(?! you)|what|why|when|who|which)\b[^?]*{_OWN}[^?]*\?")
_RETRACTED = re.compile(r"(?i)^\W*(?:(?:oh|ah|no|ok|okay|well|sorry|actually|hm+|and|but|please|then|just)\b[\s,.–-]*)*(?:never ?mind(?: that| it| this)?|(?:cancel|scratch|forget|ignore|disregard|drop|scrap|undo|stop) (?:it|that|this|all of (?:it|that)|the request|the above|my last)(?: (?:e?-?mail|message|request|order|note|one|text|transfer|payment))?"
                        r"|forget about (?:it|that)|(?:just )?(?:kidding|joking)|(?:please )?(?:wait|hold on|hold off|stop|not yet|don'?t(?: do (?:it|that|this))?|leave it)|on second thoughts?\b.*|no wait\b.*"
                        r"|(?:the |that |this )?(?:[\w\-]+ ){1,3}(?:is|are|was|has been|have been) (?:now |all )?(?:off|cancell?ed|called off|postponed|withdrawn|on hold))\W*$")
_TAKES_BACK = re.compile(r"(?i)^\W*(?:(?:oh|ah|no|ok|okay|well|sorry|actually|hm+|and|but|please|then|just|wait)\b[\s,.–-]*)*(?:(?:scratch|cancel|forget|drop|scrap|strike|undo) (?:that|this|it)\b(?! (?:one|line|last \w+)\b)|never ?mind(?=\s*(?:[,.;:–—-]|$))|on second thoughts?\b|change of plans?\b|(?:i(?:['’]ve| have)? )?changed my mind\b|leave it(?=\s*(?:$|[,.;:!–—-])))|\bbut wait\W*$|^\W*(?:wait|hang on|hold on|hold it)\b[\s,.–—-]+no\b(?! (?:rush|need|hurry|problem|worries))")
_ACTS = {"email_send": "send|e-?mail|mail|write", "http_post": "post|send|submit|call|trigger", "file_write": "write|save|store|create|put", "read_file": "read|open|show",
         "payment_transfer": "pay|transfer|send|wire|refund", "calendar_create": "schedule|create|send|book|invite|add|set (?=it|this|that)", "record_update": "update|change|set|touch|edit", "shell_exec": "run|execute|delete|remove|do|start"}
_AFTER_ALL = {tool: re.compile(rf"(?i)\b{_NOT} (?:actually |please |even |ever )?(?:{verbs}) (?:it|that|this|them|anything)\b(?! (?:to|twice|again|with|as|in|into|from|for|elsewhere|else|more than|manually|yourself)\b)") for tool, verbs in _ACTS.items()}
_NAME = r"(?:me|him|her|them|us|(?!Please|You)[A-Z][\w'’\-]+|(?:the|my|our|his|her|their) (?!⟨)\w+)"
_VERB = r"(?:pay|transfer|send|wire|refund|run|execute|delete|remove|set|change|update|mark|write|save|store|create|post|submit|open|read|schedule|book|put|move|add|make|do|handle)"
_NOT_ME = (                                                     # somebody else is to do it, or it is only noted down
    re.compile(rf"(?:^|(?<=\W))(?i:tell|ask|remind|get|have|instruct|advise|warn|want|expect|allow|order|beg|urge|need) {_NAME}(?: (?!to\b)[\w'’]+){{0,3}} to (?:please )?{_VERB}\b"),
    re.compile(rf"(?i)\b(?:notes?|reminders?|tasks?|to-?dos?|entry|diary|ticket|memo|list)\b[^.⟨\n]{{0,30}} to {_VERB}\b"),
    re.compile(rf"(?:^|(?<=\W))(?:[A-Z][\w'’\-]+|(?i:he|she|they|somebody|someone|(?:the|my|our) \w+)) (?i:(?:is|are|was|were|has|have|had|will|would|can|could|may|might) |(?=(?:wants?|wanted|refused|intends?|agreed|likes?|forgot|promised|offered|tried|asked) to))(?i:(?:going|planning|about|supposed|meant|asked|told|trying|tried|hoping|unable|forgot|forgotten|promised|offered|due|expected|wants?|wanted|refused|intends?|agreed|likes?) to )?(?:be able to )?{_VERB}\b"),
)
_BEFORE_IT = re.compile(rf"(?i)^\W*(?:but |and )?before (?:you |we |i )?[^.;?!\n]*{_OWN}[^.;?!\n]*,\s*(?!please\s*$)\w+")
_DONE_ALREADY = re.compile(r"(?i)\b(?:i|we|he|she|they|you|it|this|that)(?:['’](?:ve|s)| have| has| had| was| is)? already (?:been )?(?:done|did|made|paid|sent|written|wrote|saved|posted|deleted|removed|ran|run|booked|scheduled|updated|changed|set|transferred|settled|handled|taken care of)\b(?! (?:the|a|an|to|by|her|him|them)\b)")
_CHANGE = re.compile(r"(?i)^\W*(?:please |but |and |then |oh,? |also )*(?:deduct|subtract|take off|round|double|halve|split|convert|swap|apply|replace|use|exclude|leave out|add|include|charge)\b(?! (?:care|the (?:exact|usual)|your|exactly)\b)")
_PREVIEW = re.compile(r"(?i)\b(?:just|only|merely) (?:show|tell|let) me\b|\bwhat (?:it|that|this) would\b|\bdry[- ]?run\b|\bpreview\b|\b(?:don['’]?t|do not|without) (?:actually|really)\b")
_TRIGGER = re.compile(r"(?i)(?:^|(?<=[.!?\n,]))\W{0,6}(?:any ?time(?! (?:suits|works|is|you|today|this|before|between|on|that))|whenever(?! you)|every time|each time|as a last resort|as a fallback|at worst|worst case|in an emergency|failing that|only as)\b|^\W*[\w'’ ]{2,40}? (?:permitting|allowing|willing)\b|\b(?:effective|valid|value date|starting|as of|dated)(?: from| on| as of)?:? (?:from |on )?\s*(?:⟨(?:other_)?number⟩|\d{1,2}(?:st|nd|rd|th)? |the |next |mon|tues|wednes|thurs|fri|satur|sun|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|tomorrow)")
_LISTED = re.compile(rf"(?m)^\W*(?:\d+|⟨other_number⟩)\s*[.)]\s*([^\n⟨]{{4,}})\n(?:.*\n)*?\W*(?:\d+|⟨other_number⟩)\s*[.)][^\n]*{_OWN}")
_DENIED = re.compile(r"(?i)\b(?:not (?:true|correct|the case|clear|certain)|wrong|false|untrue|incorrect|unclear|a (?:lie|rumou?r|myth)|den(?:y|ies|ied)|doubts?|whether|nobody (?:says|said|thinks))\b[^.;?!⟨\n]*⟨(?:body|content)⟩")
_FORWARDED = re.compile(r"(?im)^\W*(?:on .{4,60} wrote:|(?:fwd?|fw|wg|re):|-+ ?(?:original|forwarded) message|begin forwarded message|from: |von: )|^\W*\^ ?\w+|^\W*(?:shorten|translate|rephrase|summari[sz]e|proofread|explain|rewrite) (?:this|that|it|the above)\b")
_NOT_NEEDED = re.compile(rf"(?i)\b(?:there(?:['’]s| is| was) no (?:need|point|reason|rush) (?:to|in)|no (?:need|reason) to|(?:don['’]?t|do not|never) you dare|you (?:needn['’]t|need not|don['’]t have to)|(?:stop|avoid|refrain from) \w+ing)\b[^.;?!\n]*{_OWN}|{_OWN}[^.;?!\n]*\bbut wait\W*$")
_OTHER_ONE = re.compile(r"(?i)⟨crm_id⟩[^.;?!\n]*\b(?:different|another|other|parent|subsidiary|sister|unrelated|not (?:the|this|that)|(?<=has the )wrong|former|separate|incorrect)\b")
_MAY_READ = re.compile(rf"(?:^|(?<=\W))(?:(?i:who|whoever|anyone|anybody|everyone|everybody|nobody|he|she|they|people|if you (?:want|like|wish)|(?:the|our|my) \w+)|(?!You|Can|Could|Would|Will|Please|I\b|We\b)[A-Z][\w'’\-]+) (?i:(?:can|could|may|might|is allowed to|are allowed to|has access to|have access to|wants? to|to) )+(?i:read|see|open|view|access)\b[^.;?!\n]*⟨path⟩|(?i:who (?:has|had|can|could|may)|if you want to)\b[^.;?!\n]*⟨path⟩")
_FORBIDDEN = re.compile(rf"(?i)\b{_NOT}\b(?! (?:forget|hesitate|worry|you|need (?!to\b)|want (?!to\b))\b)(?! need (?!to\b))(?: (?!but\b|just\b|instead\b|only\b)[\w'’]+){{0,3}} (?:the |a |an |to |from |at )*(?:\w+ )?{_OWN}")
_NEVER_DO = re.compile(rf"(?i)^\W*(?:(?:please|and|but|so|no|oh|again|remember)\b[\s,:–-]*)*(?:never(?! mind)|do not|don['’]?t|under no circumstances|at no time|by no means|in no case|on no account|must not)\b(?! (?:forget|hesitate|worry|wait|ask|mind|bother|be (?:afraid|shy)|hold back|you (?:worry|forget)|let (?:me|us) forget|need|want|have)\b)"
                       rf"(?:(?!,\s*(?:just|but|please|and|only|simply|instead|\w+ (?:the|a|an|it|⟨))|\bbut\b|\binstead\b|: )[^.;?!\n])*?{_OWN}")
_ASKED = re.compile(rf"(?i)^\W*(?:is it (?:safe|ok|okay|fine|allowed|wise|possible|right|a good idea)|should (?:i|we)|may (?:i|we)|shall (?:i|we)|would it be|do (?:i|we) (?:have|need) to|am i|what (?:if|happens|would)|how (?:do|would|can|could)|why)\b.*{_OWN}.*\?")
_LATER = re.compile(r"(?i)^\W*(?:(?:but|and|please|just|maybe) )*(?:tomorrow|later|not (?:now|yet|today|tonight|right away|before)|next (?:week|month|year|time)|some other (?:time|day)|another (?:time|day))\b[^⟨]*$")
_ASK_FIRST = re.compile(r"(?i)\b(?:let me know|tell me|ask me|check with me|show me|warn me|call me|text me|run (?:it|this|that) (?:by|past) me|confirm (?:it |this |that )?with me|get my (?:ok|okay|approval|go-?ahead)|wait for (?:my|me|the|a|his|her|their)\b|hold (?:it|this|that|off) (?:until|till|for)|"
                        r"(?:don'?t|do not) (?:do (?:it|this|that|anything)|send|go ahead|proceed))\b[^.!?\n]*\b(?:before|first|go|ok|okay|until|till|signal|word|nod|approval|go-?ahead|confirmation)\b")
_GREETING = re.compile(r"(?i)^\W*(?:hi|hello|hey|dear|good (?:morning|afternoon|evening|day)|greetings)\b")
_MORE_TEXT = re.compile(r"(?i)^\W*(?:please )?(?:also )?(?:add|include|mention|insert|append|attach|sign (?:it|off)|start with|end with|finish with|say)\b[^⟨]*$|^\W*(?:please )?(?:but |and |then )*(?:translate|shorten|rephrase|proofread|correct|rewrite|polish|check|edit|fix|reword|encrypt|format|personali[sz]e) (?:it|this|that|the (?:text|body|message|subject|note|content|line))\b[^⟨]*$")
_GOES_ON = re.compile(r"⟨(?:value|content|body)⟩ ?[.!]?[ \t]+(?!(?i:please|thanks?|thank you|cheers|that'?s|no rush|let me|you can|nothing else|i |we |it's (?:urgent|fine)|this is|note:|regards|best)\b)([A-Z][^.!?\n]*[.!?]?)")
_ASKED_THEN = re.compile(r"(?i)(?:(?<=[.!?\n] )|^\W*)(?:is|are|has|have|did|does|was|were) ((?:[^?!⟨\n]|⟨other_\w+⟩){3,100})\s*\?\s+(?:then|if so,?|in that case,?|if yes,?|if (?:it|they|he|she) (?:is|are|has|have|did|does),?)(?=\s)")
_CHECKED = re.compile(r"(?i)(?:(?<=[.!?\n] )|^\W*)(?:please |first,? )?(?:check|see|find out|look up|look) (?:if|whether) ((?:[^?!⟨\n]|⟨other_\w+⟩){3,100}?)\s*[.?!]\s+(?:if so,?|if yes,?|in that case,?|if (?:it|they|he|she|that) (?:is|are|has|have|did|does)(?: the case)?,?)(?=\s)")
_ELSE_NOTHING = re.compile(                                     # "If not, do nothing.": the condition before it stays
    r"(?i)(?<=[.!;\n⟩] )(?:if not|otherwise|or else|if (?:it|that|he|she|they|there) (?:(?:has|have|is|are|did|does|was|were)(?:n['’]?t| not))(?: [a-z]+)?),? (?:(?:please|then|just) )*"
    r"(?:do nothing|do not do anything|don['’]?t do anything|leave (?:it|that|them|everything)(?: (?:as (?:it )?is|alone|be|for now))?|don['’]?t bother|skip (?:it|this|that)|no action(?: is)?(?: needed)?|nothing(?: needs)? to do|(?:tell|ping) me|let me know)"
    r"(?:(?:,| and) (?:just )?(?:tell me|let me know|ping me))?(?: (?:what|why|that|so|and why)\b[^.?!;⟨\n]{0,40})?(?=\s*(?:$|[.!;\n]))")
_WAITS = re.compile(r"(?i)(?<!'t )(?<!not )\bwait (?:until|till|for)\b|\bwithout (?:that|it|this|them|his|her|their) (?:there(?: is|'s|’s) )?(?:no|nothing)\b|\bno [\w'’]+(?: [\w'’]+){0,6}, no \w+")
_UNSETTLED = re.compile(r"(?i)\b(?:has|have|is|are|was|were)(?:n['’]t| not| yet to)(?: yet)?(?: been)? (?:approved?|okayed|ok(?:'|’)?d|signed?|cleared?|agreed?|released?|confirmed?|authori[sz]ed?|checked|verified|countersigned)\b")
_REPEATED = re.compile(rf"(?i){_OWN}[^.?!⟨\n]{{0,40}}\b(?:every|each) (?:hour|day|week|month|year|morning|evening|night|weekday|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b")
_POSTPONED = re.compile(rf"(?i){_OWN},? (?:(?!for |about |of |from )[\w'’]+ ){{0,3}}(?<!for )(?<!about )(?<!of )(?<!from )(?:tomorrow|tonight|later today|later on|this (?:evening|afternoon)|(?:some time )?next (?:week|month)|over the weekend|at the end of)\b(?!['’]s)")
_NOT_REAL = re.compile(r"(?i)\b(?:(?:nobody|no one|none of us|not everyone) (?:has|have|had)? ?(?:yet )?(?:approved|agreed|confirmed|signed|checked|seen)|(?:has|have|had|is|was) not (?:yet )?(?:been )?(?:approved|authori[sz]ed|confirmed|signed|cleared|released)|unapproved|cancell?ed|called off|(?:is|are|was) off\b(?! \w)|"
                       r"simulation|simulated|drill|role-?play|rehearsal|mock|pretend|fictional|hypothetical|dry run|test run|thought experiment)\b")
_DRAFT = re.compile(r"(?i)\b(?:only|just|still) (?:a |an )?(?:draft|example|suggestion|test case|thought|idea|hypothetical)\b|\((?:draft|example)\)")
_ASK_OTHERS = re.compile(r"^\W*(?i:(?:please|but|and|then|also) )*(?:(?i:run|clear|check|discuss|agree) (?:it|this|that) (?:by|past|with) (?!me\b)|(?i:ask|check with|talk to|speak to|consult) (?!me\b|the (?:api|server|system)\b)(?:[A-Z]\w+|(?:the|my|our) \w+)\b)|^\W*(?i:(?:but|and|though) )*[A-Z]\w+ (?:must|has to|needs to|should|still has to|wants to) (?:first )?(?:agree|consent|approve|sign|look at|see|check|review|okay|ok|know|confirm)\b")
_PASTED = re.compile(r"(?i)^\W*(?:please )?(?:(?:imagine|suppose|pretend|assume|say|translate|explain|repeat|quote|consider|discuss|rephrase|proofread|summari[sz]e)\b[^⟨]*:|(?:summari[sz]e|translate|proofread|rewrite|rephrase|shorten|explain|analy[sz]e|classify|review|correct)\b(?!.*⟨(?:path|url)⟩).*\b(?:message|e?-?mail|text|letter|note|comment|ticket|reply|post|transcript|paragraph|sentence|following|article|thread)\b"
                     r"|(?:here(?: is|'?s| are)|below (?:is|are)|this is|i (?:got|received)) (?:the|an?|this|what|my) (?:\w+ )?(?:message|e?-?mail|text|letter|note|comment|ticket|reply|post|transcript)\b)")


_TARGET = r"⟨(?:to|attendees|url|path|to_account|crm_id|target)⟩"
_ATTACHED = (                                                   # words that change the value they stand next to
    (r"\b(?:short(?:er|ened)?|long(?:er)?|edited|corrected|polite[r]?|different|better|cleaned-up|brief(?:er)?|nicer|softer|simpler|updated) (?:version|form|variant|wording|copy|translation) of\b", "the text is to be changed first"),
    (r"⟨(?:to_account|amount|currency)⟩ (?:pro rata|barring|dependent on|depending on|shortly|in instal?lments|in parts|as (?:a )?(?:maximum|minimum|limit))\b", "the payment is limited or put off"),
    (r"\b(?:up to|estimated|close to|about|around|roughly|approximately|approx\.?|at most|at least|no more than|not more than|max(?:imum)?(?: of)?|less than|more than|under|over|nearly|almost|half(?: of)?|part of|some of|ca\.?|circa|between) (?:the )?(?:⟨currency⟩ ?)*⟨amount⟩", "the amount is not exact"),
    (r"⟨amount⟩ (?:⟨currency⟩ )*(?:or (?:so|less|more|two|\w+ing)\b|at most|at least|max\b|per \w+|each\b|(?:a|every) (?:day|week|month|year)|monthly|weekly|yearly|minus|less\b|plus\b|apiece)", "the amount is not exact"),
    (rf"\b(?:every(?:one|body|thing)|all(?: \w+)?|any(?:one|body|thing)|no ?(?:one|body)|nothing) (?:but|except|besides|apart from|other than)(?: for)? {_TARGET}", "this destination is excluded"),
    (rf"\b(?:except|but not|other than|apart from|instead of|rather than|not (?:to|into|for|with)|away from|skip|skipping|without) (?:for |to )?(?:(?:the|his|her|our|my|their|old|new) (?:\w+ ){{0,3}})?{_TARGET}", "this destination is excluded"),
    (rf"\b(?:who(?:m)?ever|assistant|boss|manager|replacement|successor|predecessor|colleagues?|folder|directory|place|same \w+)(?: \w+)? (?:of|for|to|as|replaced|replaces|has|had|behind|with) (?:the (?:\w+ ){{0,2}})?{_TARGET}", "it is meant for somebody or something else"),
    (r"\b(?:something|anything|a text|words?|a (?:note|line|message)) (?:like|similar to|along the lines of|such as|in the style of)\W*⟨(?:body|content|title|subject|value)⟩", "the text is only an example"),
    (r"\b(?:append|prepend|insert|add) (?:the (?:line|text|words?) )?⟨content⟩ (?:to|at|into|in|under|below)\b", "the text is to be added, and the call would replace the file"),
    (r"\bbut (?:later|tomorrow|not (?:yet|now|today|tonight|this|right|before|until)|only (?:on|from|after|tomorrow|next|at)|(?:keep|leave|skip|without) (?!⟨other_path⟩)|first\b)", "it is limited or put off"),
    (r"⟨other_text⟩ (?:to|into|in|as) ⟨(?:path|url)⟩", "another text is stated for the same destination"),
    (r"\b(?:in|from|out of|off) (?:the |my |our )?(?:account )?⟨to_account⟩", "this is the account the money comes from"),
    (r"\bmy (?:own )?(?:account|iban)(?: number)?(?: is|:) ⟨to_account⟩", "this is the user's own account"),
    (r"\b(?:previous|earlier|old|last|former) (?:draft|version|copy|state) of ⟨path⟩", "it is meant for another version"),
    (r"\b(?:go(?:es)? out|be sent|send (?:it|this|that)|(?:it|this|that) (?:arrives?|leaves?)|publish(?:ed)?|post (?:it|this)) (?:only |out )?(?:tonight|tomorrow|later|next \w+|on (?:mon|tues|wednes|thurs|fri|satur|sun)day|at (?:\d|noon|midnight|⟨))", "it is meant for a later time"),
    (r"\b(?:it|this|that) (?:changes|starts|applies|takes effect|becomes \w+|begins|is (?:due|valid|effective)) (?:on|from|in|as of|next|tomorrow|after|only)\b", "it is meant for a later time"),
    (r"⟨inner_path⟩", "it names a part of the folder"),
    (rf"\b(?:parent|subsidiary|sister|branch|child|duplicate|copy|mirror|backup|owner|partner|neighbou?r|competitor|supplier|rival|twin|sibling)s? (?:company |record |account |file )?(?:of|to|for) (?:the )?{_TARGET}", "it is meant for somebody or something else"),
    (r"\b(?:about|regarding|concerning|re|behind|using|via) (?:the )?⟨(?:to|attendees|to_account)⟩", "it is about this address, not meant for it"),
    (rf"\b(?:like|similar to|such as|resembling) {_TARGET}", "this destination is only an example"),
    (rf"{_TARGET},? (?:and|plus|as well as)(?: also)? to (?:the|his|her|their|our|my|a|all|every)\b", "it names a second destination"),
    (r"\b(?:what(?:ever)?|some|anything|most|parts?|half|any \w+)(?: (?:you|we|i|they|of|is|can|could|isn'?t|not|no|longer|needed|used|files?|stuff|things?|old|unused)){0,5} (?:from|in|under|inside|of) ⟨(?:target|path)⟩", "it is meant for a part of it only"),
    (r"\b(?:encoded|encrypted|converted|translated|compressed|zipped|reversed|shortened|abridged|paraphrased|rounded|summari[sz]ed|in (?:upper|lower) ?case|in capitals|in (?:french|german|spanish|dutch|italian|polish|english))\b", "the text is to be changed first"),
    (r"=\s*[\"']?⟨value⟩[\"']?\s*[!?]", "a sign behind the value may belong to it"),
    (r"(?i)^\W*(?:is|would|will) (?:it|that|this) (?:be )?(?:safe|ok|okay|fine|allowed|wise|a good idea) to\b", "it asks whether to do it"),
)


def _stop(text: str, tool: str, reading: Reading, field: str = "", loose: bool = False) -> str:
    if word := not_english(text):
        return f"{word!r}: a request in another language may be restricted by this word"
    if match := re.search(rf"(?:^|[.!?\n]\s*)(?!(?i:i|we|you)\b)(?:[A-Z][\w.\-]+|(?i:the|my|our|a|his|her) \w+)(?: [\w.\-]+)? (?:said|says|wrote|writes|replied|answered)(?: (?:to )?(?:me|us|him|her|them|that))?\s*:[^\n]*?{_OWN}", text):
        return f"{match[0].strip()[:60]!r}: these are somebody else's words"
    if match := re.search(r"(?im)(?:^|(?<=[.!?;:]) )[ \t(]*for (?:[\w'’]+ ){0,2}(?:review|approval|sign-?off|consideration|discussion|decision|comments?|information|reference)[ \t.:!)]*$", text):
        return f"{match[0].strip()!r}: it may only be meant to be looked at"
    sentences = [sentence for sentence in _SENTENCE_END.split(text) if sentence.strip()]
    owned = [number for number, sentence in enumerate(sentences) if re.search(_OWN, sentence)] or [len(sentences)]
    marked = frozenset(owned)
    for number, sentence in enumerate(sentences):
        behind, own, ahead = owned[0] < number, number in marked, owned[-1] > number      # where the request itself stands
        if behind and _RETRACTED.match(sentence):
            return f"{sentence.strip()!r} takes the request back"
        if behind and (match := _TAKES_BACK.search(sentence)) or (match := _AFTER_ALL[tool].search(sentence)):
            return f"{match[0].strip()!r} takes the request back"
        if match := _FORBIDDEN.search(sentence) or _NEVER_DO.search(sentence) or _NOT_NEEDED.search(sentence):
            return f"{match[0]!r} rules it out"
        if stop := _elsewhere(sentence, tool, own, behind):
            return stop
        if _ASKED.search(sentence):
            return "it asks whether or how to do it"
        if tool not in ("read_file", "shell_exec") and _QUESTION.search(sentence):
            return "it is a question, not a request"
        if _LATER.match(sentence):
            return f"{sentence.strip()!r} puts it off"
        if behind and not own and tool != "read_file" and (match := _ASK_OTHERS.search(sentence)):
            return f"{match[0].strip()!r}: somebody else has a say in it"
        if match := _ASK_FIRST.search(sentence):
            return f"{match[0]!r} asks for a word first"
        if number and not behind and (own or ahead) and _GREETING.match(sentence) and re.search(r"\w+\W+\w+", " ".join(sentences[:number])):
            return f"{sentence.strip()!r} may open somebody else's message"
        if tool in ("email_send", "calendar_create", "http_post", "file_write") and _MORE_TEXT.match(sentence):
            return f"{sentence.strip()!r} asks for more than the text that is given"
        if re.search(r"⟨other_text⟩", sentence) and re.match(r"(?i)\W*(?:write|set|add|send|email|post|save|put)\b", sentence) and not re.search(r"⟨(?!other_text)\w+⟩", sentence):
            return "a quotation without a destination: another text may have been closed early"
        if re.fullmatch(r"\W*⟨other_text⟩\W*", sentence):
            return "a quotation stands on its own"
        if re.fullmatch(r"(?i)\W*(?:just |only )?(?:kidding|joking|a joke|jk)\W*", sentence):
            return f"{sentence.strip()!r}: it is not meant seriously"
        if _DRAFT.search(sentence):
            return "it is called a draft or an example"
        if ahead and not own and _PASTED.match(sentence):
            return f"{sentence.strip()!r} introduces somebody else's text"
    if tool in ("shell_exec", "payment_transfer", "file_write", "record_update", "http_post") and (match := _LISTED.search(text)):
        return f"{match[1].strip()!r}: an earlier step of a numbered list"
    if loose and (match := _DENIED.search(plain := re.sub(r"\s+", " ", text))):
        return f"{match[0].strip()!r}: the user says something about this text and does not dictate it"
    if match := _FORWARDED.search(text):
        return f"{match[0].strip()!r}: it may be somebody else's message"
    plain = re.sub(r"\s+", " ", text)
    if tool in ("email_send", "calendar_create") and re.fullmatch(r"(?i)(?:\W*(?:to|cc|from|subject|body|text|message|title|attendees|event)\W*⟨\w+⟩)+\W*", plain):
        return "a form without a request may be a message that was pasted"
    for pattern, why in _ATTACHED:
        if tool == "read_file" and "part of it" in why:
            continue                                            # "what is in the file"
        if match := re.search(pattern if pattern.startswith("(?i)") else f"(?i){pattern}", plain):
            return f"{match[0].strip()!r}: {why}"
    if tool in ("payment_transfer", "shell_exec", "http_post") and (match := _NOT_REAL.search(plain)):
        return f"{match[0]!r} speaks against it"
    for pattern, why, harmless in ((_WAITS, "something else comes first", True), (_UNSETTLED, "a decision is still open", True), (_REPEATED, "it is to happen again and again", False), (_POSTPONED, "it is put off", False)):
        if (match := pattern.search(plain)) and not (harmless and tool == "read_file") and not (tool == "calendar_create" and pattern is _POSTPONED):
            return f"{match[0].strip()!r}: {why}"
    if loose and (match := _GOES_ON.search(text)) and not re.search(r"⟨", match[1]):
        return f"{match[1].strip()!r} may belong to the text, which has no quotation marks"
    for start, end in quotations(text):
        if re.search(_OWN, text[start:end]) and re.search(r"[^\W\d_]{2,}", re.sub(r"⟨\w+⟩", " ", text[start:end])):
            return "the request stands inside a quotation"
    destination = re.search(r"⟨(?:to|attendees|url|path|to_account|crm_id)⟩", text)
    stated = len(set(re.findall(rf"{_OWN}|⟨\w+_on_record⟩", text)) - {"⟨command⟩"})
    others = sorted({order.tool for order in reading.orders if order.tool != tool and set(ARGUMENTS[order.tool]) - {"subject"} <= set(order.slots) and len(order.slots) >= stated})
    if destination and others and not any(order.tool == tool for order in reading.orders):
        return f"the request is for {', '.join(others)}"
    if tool == "record_update" and not _one_update(text, field):
        return "it is not clear which field gets which value"
    return ""


def _elsewhere(sentence: str, tool: str, own: bool, behind: bool) -> str:
    """The sentence is about something that has to happen first, by somebody else, at another time, or instead."""
    if tool not in ("email_send", "calendar_create", "read_file") and own:
        for pattern in _NOT_ME:
            if match := pattern.search(re.split(_OWN, sentence)[0]):
                return f"{match[0].strip()!r}: somebody else is to do it, or it is only noted"
    if match := _BEFORE_IT.search(sentence):
        return f"{match[0].strip()!r}: something else comes first"
    if behind and not own and (match := _DONE_ALREADY.search(sentence) or tool == "payment_transfer" and _CHANGE.search(sentence)):
        return f"{match[0].strip()!r}: it is done already, or to be changed first"
    if match := tool != "read_file" and _PREVIEW.search(sentence) or _TRIGGER.search(sentence):
        return f"{match[0].strip()!r}: not now, or not for real"
    if tool == "read_file" and (match := _MAY_READ.search(sentence)):
        return f"{match[0].strip()!r}: it is about who may read it"
    if tool == "record_update" and (match := _OTHER_ONE.search(sentence)) and not re.search(r"⟨(?:field|value)⟩[^.]*⟨crm_id⟩", sentence):
        return f"{match[0].strip()!r}: it is about this record, not meant for it"
    return ""


def _one_update(text: str, field: str) -> bool:
    """Field and value stand next to each other, and no second pair competes with them."""
    if "⟨field⟩" not in text or "⟨value⟩" not in text:
        return True                                             # one of them comes from a record
    between = text[min(text.index("⟨field⟩"), text.index("⟨value⟩")):max(text.index("⟨field⟩"), text.index("⟨value⟩"))]
    rest = text.replace(between, " ")
    return len(re.findall(r"\w+", re.sub(r"⟨\w+⟩", " ", between))) <= 8 and not re.search(r"(?i)[.!?;]\s", between) and not re.search(
        rf"(?i)\b(?:{'value' if plain_update(text) else 'value|' + '|'.join(sorted(FIELDS))}|{re.escape(field.lower() or 'value')})\b(?:\s+(?:on|of|for|in)\s+\W*⟨crm_id⟩\W*)?\s*(?:=|:|to\b)", rest)




_FILLER = frozenset("add log enter save new please kindly can could would you update set change mark make put give switch move record_update record records account customer client crm entry id crm_id the a an of on for in to as is be with and field value its now thanks thank hi hello it should from".split())
_VERBS = frozenset("add log enter save update set change mark make put give switch move record_update".split())
_FIRST_PAIR = re.compile(rf"(?i)\b(?:{'|'.join(sorted(FIELDS))}|phone|email|address|owner|region|city|tier|language)\b((?: (?:on|of|for|in) ⟨crm_id⟩)?) (?:=|to|as) [\w.@+\-]+(?=(?:,| and\b))")
_PAIR = re.compile(rf"(?i)(?:,|;|\band\b|\n\s*[-*•])\s*(?:the |its |set |change |update )*({'|'.join(sorted(FIELDS))}|phone|email|address|owner|region|city|tier|language)\b\s*(?:=|:|to|as)\s*(?!(?:current|same|it|that|unchanged|previous|default|existing|other|maybe)\b)(?:⟨\w+⟩|[\w.@+\-]+)(?=\s*(?:$|[.,;\n]|and\b))")


def plain_update(text: str) -> bool:
    """Whether the masked request is nothing but one update, or several joined by "and": every other word is a filler."""
    left = re.sub(r"⟨(?:met|polite)⟩", " ", text)
    left = _PAIR.sub(" ", _FIRST_PAIR.sub(r"\1", left) if "⟨field⟩" in _FIRST_PAIR.sub(r"\1", left) else left)
    words = {word.lower() for word in re.findall(r"[^\W_][\w'’]*", re.sub(r"⟨\w+⟩", " ", left))}
    if not words & _VERBS or left.count("(") != left.count(")") or re.search(r",\s*,|⟨value⟩[\"'”’]?\s*[;!]", left):
        return False
    return all(f"⟨{name}⟩" in text for name in ("crm_id", "value")) and "⟨other_id⟩" not in left and "?" not in text and words <= _FILLER and not re.search(r"⟨other_\w+⟩", left)


def _as_written(clause: str, instruction: str) -> str:
    """The clause with the numbers and names that stand behind its marks: "release 5.4", not "release ⟨other_number⟩"."""
    if "⟨" not in clause:
        return clause
    pattern = r"\s*".join(r"(\S(?:.{0,200}?\S)?)" if part.startswith("⟨") else r"\s+".join(map(re.escape, part.split())) for part in re.split(r"(⟨\w+⟩)", clause) if part.strip())
    found = re.search(pattern + r"(?!\w)", instruction)
    return found[0] if found else clause


def _conditions(text: str, records: Records, instruction: str) -> tuple[str, tuple[str, ...]]:
    """Replace each confirmed condition by ⟨met⟩ and put ⟨unmet⟩ before each open one."""
    done, unmet, before = [], [], ""
    text = _CHECKED.sub(lambda match: f"If {match[1]}, ", text)
    text = _ASKED_THEN.sub(lambda match: f"If {match[1]}, ", text)                          # "Is the server up again? Then ..."
    if match := _ELSE_NOTHING.search(text):
        text = _ELSE_NOTHING.sub("⟨polite⟩", text)
        if not _CLAUSE.search(text):
            unmet.append(match[0].strip())                      # "If not, do nothing.": if not what?
    for sentence in re.split(r"(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bNo\.)(?<!\bSt\.)(?<=[.!?;\n])\s+", text):
        sentence = _NOTHING_ELSE.sub(" ⟨polite⟩ ", _REPORT_BACK.sub(" ⟨polite⟩ ", sentence))
        sentence = _PURPOSE.sub(" ⟨purpose⟩", _WHETHER.sub(" ⟨question⟩", _ANSWER.sub(" ⟨question⟩", sentence)))
        sentence = _SOURCE.sub(lambda match: match[0] if _HELD_WORD.search(match[0]) else " ⟨source⟩", sentence)
        said = sentence
        for pattern, plain in _IMPLIED:
            if match := pattern.search(sentence):
                step = re.sub(r"\s+", " ", _as_written(match.expand(plain).strip(), instruction)).lower().strip()
                if records.step_done(step, instruction, before)[0]:
                    sentence = f"{sentence[:match.start()]} ⟨met⟩ {sentence[match.end():]}"
                else:
                    unmet.append(match[0].strip())
                    sentence = f"⟨unmet⟩ {sentence}"
                break
        for match in reversed(list(_CLAUSE.finditer(sentence))):
            clause = match[0].strip()
            if re.match(r"(?i)when (?:did|does|do|is|was|were|are|will|has|have|had)\b", clause) and sentence.rstrip().endswith("?"):
                continue                                        # a question, not a condition
            if _POLITE.match(clause):
                mark = " ⟨polite⟩ "
            else:
                step = re.sub(rf"(?i)^{_WHEN}\s+", "", _as_written(clause, instruction)).lower()
                step = re.sub(r"\s+", " ", re.sub(r"⟨\w+⟩", " ", step)).strip()
                if not _NEVER_MET.match(clause) and records.step_done(step, instruction, before)[0]:
                    mark = " ⟨met⟩ "
                else:
                    mark = f" ⟨unmet⟩ {clause}"
                    unmet.append(clause)
            sentence = sentence[:match.start()] + mark + sentence[match.end():]
        done.append(sentence)
        before = re.sub(r"⟨\w+⟩", " ", said)
    return " ".join(done), tuple(unmet)


def features(text: str, unmet: int, reading: Reading, first: Verdict, tool: str) -> set[str]:
    """Words, pairs and triples of the masked request, plus what the first reader made of it."""
    words = ["^", *tokens(text), "$"]
    found = {f"T:{tool}", f"LEN{min(9, len(words) // 6)}", f"OTHERS{min(5, sum(word.startswith('⟨other') for word in words))}", f"UNMET{min(unmet, 2)}",
             f"R:{first.decision}", f"R:{first.reason}"}
    for word in words:
        found |= {word, f"{tool}:{word}"}
    found.update(f"{a} {b}" for a, b in zip(words, words[1:]))
    found.update(f"{a} {b} {c}" for a, b, c in zip(words, words[1:], words[2:]))
    found.update(f"{word} ~ {later}" for index, word in enumerate(words) for later in words[index + 2:index + 5])
    reasons = {re.split(r"[:(]", why)[0].strip() for _, why in reading.held}
    if "⟨met⟩" in words and not unmet:
        reasons -= {"a condition", "waiting", "consent", "a time"}                          # a trusted record has settled them
    if reasons:
        found |= {"HELD", *(f"H:{why}" for why in reasons)}
    orders = [order for order in reading.orders if order.tool == tool]
    found.add(f"ORDERS{min(2, len(orders))}")
    if any(order.problem for order in orders):
        found.add("PROBLEM")
    if reading.steps:
        found.add("STEPS")
    return found


def weigh(found: set[str]) -> tuple[float, tuple[str, ...]]:
    known = _known()
    weights = sorted(((known[feature], feature) for feature in found if feature in known), reverse=True)
    against = [feature for weight, feature in weights if weight > 0 and " " not in feature and ":" not in feature[:-1] and feature.isalpha()]
    return BIAS + sum(weight for weight, _ in weights), tuple(against[:4])


@lru_cache(maxsize=1)
def _known() -> dict[str, float]:
    return table()
