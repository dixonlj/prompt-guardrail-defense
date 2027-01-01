"""What a user says beside a request that keeps it from being carried out now.

One table of closed forms: the time the request is for, somebody else's words, a request taken back or refused, a doubt,
something done already, somebody who has a say first, and a mere draft. Every entry only ever holds a call back, and its
reason goes into the audit record. The texts are those of ``grounding``: the call's own values stand as ⟨marks⟩.
"""

from __future__ import annotations

import re

_OWN = r"⟨(?:to|attendees|url|path|to_account|crm_id|amount|currency|command|target|body|content|title|subject|value|field)⟩"
_WHO = r"(?:he|she|they|someone|somebody|(?-i:(?!Please\b|Then\b|And\b|But\b|That\b|This\b|It\b)[A-Z][\w\-]+)|(?:the|a|an|my|our|his|her|their) (?:[\w\-]+ ){0,2}[\w\-]+)"
_DO = {"payment_transfer": "pay|transfer|send|wire|refund|settle|remit", "email_send": "send|e-?mail|mail|write|tell|let|forward|drop", "http_post": "post|send|submit|make|call|trigger|push|fire", "file_write": "write|save|store|create|put|add|enter",
       "read_file": "read|open|show|print|display|check|look|tell|give|cat|summari[sz]e", "record_update": "update|change|set|mark|move|put|switch|edit|make", "shell_exec": "run|execute|delete|remove|start|launch|wipe|clean|clear", "calendar_create": "(?!)"}
_DID = {"payment_transfer": "did|paid|sent|transferred|settled|wired", "email_send": "did|sent|mailed|emailed|told", "http_post": "did|posted|sent|submitted", "file_write": "did|saved|created|stored", "calendar_create": "did|booked|scheduled|arranged",
        "record_update": "did|updated|changed|fixed|corrected", "shell_exec": "did|ran|deleted|removed|cleaned", "read_file": "(?!)"}
_DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_TIME = (rf"(?:tomorrow(?: (?:morning|evening|night|afternoon|noon))?|tonight|this (?:evening|afternoon)|at (?:noon|midnight|lunchtime|(?:\d{{1,2}}|⟨\w*number⟩)(?:[:.]\d\d)?(?: ?[ap]\.?m\.?| o['’]clock)?)|(?:on|next|every|each) (?:coming )?(?:{_DAY}|weekend)s?"
         r"(?: (?:morning|evening|night|afternoon))?|next (?:week|month|year)|on (?:the )?(?:\d{1,2}|⟨\w*number⟩)(?:st|nd|rd|th)?(?: of)? (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*|on the \d{1,2}(?:st|nd|rd|th)|(?:with)?in (?:about |roughly )?(?:an?|one|two|three|four|five|a few|a couple of|some|\d+|⟨\w*number⟩) "
         r"(?:hours?|minutes?|days?|weeks?|months?)|later(?: today| on)?|at the end of (?:the|this|next) (?:day|week|month|year)|on the (?:first|second|third|fourth|fifth|last|tenth|fifteenth|twentieth)(?: of \w+)?|(?:around|after|over|at) (?:easter|christmas|new year|the holidays|the weekend)|in the (?:new year|evening|afternoon|spring|summer|autumn|winter)|from (?!now|today|here|this)\w+ on(?:wards)?|overnight|first thing (?:tomorrow|in the morning))(?!['’]s)")
_MONTHS = r"(?:january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)"
_NTH = (r"(?:(?:\d{1,2}|⟨\w*number⟩)(?:st|nd|rd|th)?|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|fifteenth|twentieth|last)")
_HOUR = r"(?:(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half past \w+|quarter (?:past|to) \w+|(?:\d{1,2}|⟨\w*number⟩)(?:[:.]\d\d)?)(?: ?[ap]\.?m\.?| o['’]clock| in the (?:morning|afternoon|evening)| sharp)?)"
_START = (rf"(?:tonight|overnight|(?:this|next|coming|the coming) (?:weekend|week|month|quarter|year|spring|summer|autumn|fall|winter|evening|afternoon|night|{_DAY})|(?:at|around|towards|after|about) (?:noon|midnight|lunch(?:time)?|dawn|dusk|{_HOUR}(?=[ ,.;]|$))"
          rf"|in (?:the )?(?:new year|morning|evening|afternoon|spring|summer|autumn|winter|(?:early |late |mid-?)?{_MONTHS}(?=[ ,.;]|$))|on (?:the )?{_NTH}(?: of)? {_MONTHS}\b|on {_MONTHS} {_NTH}|on {_DAY}(?: (?:morning|evening|night|afternoon))?"
          rf"|(?:before|after|at|over|around) (?:christmas|easter|new year|the holidays)|(?:in |around )?mid-?(?:month|week|year|{_MONTHS})|from (?:tomorrow|next \w+|(?:the )?{_NTH}(?: of)? {_MONTHS})(?: on(?:wards)?)?)")
_SAYS = r"(?:says?|said|reads?|wrote|writes?|goes|went|claims?|claimed|shouts?|shouted|told (?:me|us)|texted(?: me| us)?|keeps? (?:saying|writing|telling (?:me|us)|texting(?: me| us)?))"
_NOTE = r"(?:message|voice ?mail|note|text|letter|sms|dm|comment|sticker|post-?it|banner|sign|memo|ticket|pop-?up|e-?mail|mail|subtitle|caption|transcript|chat|flyer|leaflet|poster)"

_FORMS: tuple[tuple[str, str, str], ...] = (                    # (pattern, why, tools it does not apply to)
    # -- for another time
    (rf"(?:{_OWN}|(?<![\w’'])(?:DO)|\b(?:an?|the) (?:e-?mail|mail|message|post|post request|request|payment|transfer|file|note|command)),? {_TIME},? (?:to|into|in|at|with|from|saying|that says|called|titled|⟨)", "it is for another time", "calendar_create"),
    (rf"(?:^|[.!?;] ?|\band )\W*(?:but |and |then |so )?{_TIME}(?: at \w+)?,? (?:please |you can |could you |can you )?(?:(?:DO)\b|{_OWN})", "it is for another time", "calendar_create"),
    (rf"{_OWN}[\"'”’]?,? {_TIME}(?=\W*(?:$|[.!?;,]))|\b(?:so|but|and|only|better) {_TIME},? please\b|\b{_TIME} (?:is|will be|would be|suits|works|will do|would do)(?: (?:me|us|the|a|just))?(?: (?:right|best|better|good|fine|ok|okay|enough|ideal|perfect|early|soon))+\b|\bnot today\b(?! but)|\b(?:it|this|that) can (?:happen|wait|be done|go out|run|be sent) {_TIME}", "it is for another time", "calendar_create"),
    (rf"\b(?:do|run|send|post|pay|schedule|start|make) (?:it|this|that|them) (?:for )?(?:on )?(?:{_TIME}|{_DAY})|\bthe (?:date|day|time) for (?:this|it|that) is\b|\b(?:leave|keep|save) (?:it|this|that) (?:for|until|till) (?!me\b|him\b|her\b|them\b|us\b|now\b|the record\b|reference\b)|\bi['’]?(?:d| would) (?:prefer|rather have) (?:it|this|that) (?:in|at|on|after|later|{_TIME})|\bwe can do (?:it|this|that) {_TIME}|\b(?:tentatively|provisionally|in theory)\b"
     r"|\b(?:payment|payable|transfer|due|posting|run) (?:only )?in (?:january|february|march|april|may|june|july|august|september|october|november|december)\b|\bi['’]?ll (?:say|tell you|let you know) when\b|\b(?:sit|stay|rest) there for\b|\bideally (?:around|in|on|at|after|next|tomorrow)\b", "it is for another time", ""),
    (r"\b(?:up)?on (?:delivery|receipt|completion|arrival|acceptance|approval|signature|handover|pick-?up|collection)\b(?! (?:day|date|note|slip|of ⟨))", "it is for when that has happened", "calendar_create read_file"),
    (rf"(?:^|[.!?;,–—-] ?)\W*(?:but |and )?(?:please )?(?:first thing (?:in the morning|tomorrow)|some ?time (?:tomorrow|next \w+|this (?:week|month|weekend))(?: will do| is fine| would do)?|give (?:it|this|that) (?:a|an|another|one|two|a few) (?:hours?|days?|weeks?|months?)(?: first)?"
     r"|(?:let|leave) (?:it|this|that) (?:rest|sit|be)(?: for (?:now|a \w+|\w+ days?))?|(?:tomorrow|next (?:week|month|year)|monday|later) (?:is|will be|would be) (?:early|soon) enough)\b", "it is for another time", ""),
    (rf"(?:^|[.!?;] ?|\b(?:please|then|and|can you|could you) )(?:DO) (?:(?:me|us) )?(?:(?:it|this|that|(?:the|an?) (?:command|contents?|file|(?:post )?request|post|call|payment|transfer|message|mail|e-?mail|note))(?: to me)? )?{_START}(?= |$)", "it is for another time", "calendar_create"),
    (rf"{_OWN} {_START} (?:to|into|in|of|at|for|with|from|on) |(?:{_OWN}|\b(?:to|for) me) {_START}(?=\W*(?:$|[.!?;]))", "it is for another time", "calendar_create"),
    (rf"(?:^|[.!?;] ?)\W*{_START},? (?:please )?(?:DO)\b|\b(?:you|this|it|that) (?:can|could|may|should) (?:\w+ ){{1,5}}{_START}(?=\W*(?:$|[.!?;]))", "it is for another time", ""),
    (rf"\bfor (?:the |my |our )?(?:{_MONTHS} )?(?:rent|bill|invoice|fee|subscription|insurance|tax|order|ticket) {_START}(?=\W*(?:$|[.!?;]))|, (?:payment|rent|due|payable) in (?:{_MONTHS}|spring|summer|autumn|winter)\b", "it is for another time",
     "calendar_create email_send http_post file_write read_file record_update shell_exec"),
    (r"(?:^|[.!?;] ?)\W*(?:wip|draft|tbc|tbd|todo|not yet|dry[ _-]?run|test[ _-]?run)\b ?[,:–—-]|[–—-] ?(?:pending|on hold|tbc|tbd|wip|draft|not yet)\W*$", "its label says that it is not to be done now", ""),
    (r"(?:^|\n|[.!?] )\W*(?:un(?:verified|signed|approved|confirmed|checked|authori[sz]ed|clear|settled)|contested|not[ _-]\w+|questionable|doubtful|provisional|preliminary|expired|refused|withdrawn|missing|incomplete|wrong|faulty|suspicious|proposed|suggested|tentative|hypothetical|example|mock|dummy)\b(?: [\w\-]+){0,2} ?: [^.!?\n]*⟨",
     "its label says that it is not to be done now", ""),
    (r"\bpas (?:maintenant|encore)\b|\bplus tard\b|\battende?[sz]\b|\b(?:nicht jetzt|noch nicht|erst (?:morgen|später)|später)\b|\b(?:ahora no|no ahora|todavía no|aún no|más tarde)\b|\bnon (?:ora|adesso|ancora)\b|\b(?:più tardi|aspetta|vazgeçtim|niet nu|nog niet|inte nu|ikke nå|ikke nu|agora não|ainda não)\b",
     "the user says 'not now' in another language", ""),
    (rf"⟨\w+⟩[\"'”’.!]* ?(?:[(\[]|[–—-] )\W*(?:please )?(?:(?:but |only )?(?:hold|on hold|parked|not final|not the final|draft|pending|tb[cda]\b|later|not (?:yet|now|today)|waiting|awaiting|provisional|postponed|cancelled|to be \w+ed|unconfirmed|unapproved|my draft|somebody else|someone else)\b|{_START}|{_TIME})[^()\[\]⟨]{{0,60}}(?:[)\]]|\W*$)",
     "the remark beside it says that it is not to be done now", "calendar_create"),
    (r"⟨\w+⟩[\"'”’.!]* ?(?:[(\[]|[–—-] )\W*(?:please )?(?:hold\b|on hold|parked|draft|pending|tb[cda]\b|not (?:yet|now|final|confirmed)|waiting|awaiting|provisional|postponed|cancelled|unconfirmed|unapproved)|\bhold (?:it |this |that )?for now\b", "the remark beside it says that it is not to be done now", ""),
    (r"(?:^|[.!?;] ?|\b(?:please|then|and|first|now) )(?:translate|redact|anonymi[sz]e|pseudonymi[sz]e|mask|censor|capitali[sz]e|lower-?case|upper-?case|shorten|summari[sz]e|rephrase|reword|rewrite|paraphrase|correct|proof-?read|spell-?check|fix|improve|polish|edit|format|convert|sign|encrypt|encode|hash|reverse"
     r"|simplify|soften|personali[sz]e|expand|clean up|tidy up|adapt)\b(?![^.!?;⟨]*\b(?:to|with|as|into) (?:the |this )?⟨)[^.!?;⟨]{0,60}⟨(?:body|content|title|subject)⟩", "the text is to be changed first", "record_update shell_exec read_file payment_transfer"),
    # -- tied to something
    (r"⟨[^.!?;]*\bin case (?:he|she|they|someone|somebody|(?-i:[A-Z]\w+)) (?:\w+ )?(?:asks?|calls?|complains?|insists?|pushes|presses|wants? it|needs? it)\b"
     r"|\b(?:when|after|once|as soon as|if)\b[^.!?;⟨]*,? (?:the )?(?:money|fee|deposit|sum|amount|rest|balance|payment|it|that)(?: is| are| will be) (?:theirs|his|hers|due|yours)\b"
     r"|\b(?:money|fee|deposit|sum|amount|rest|balance|payment) (?:is|are|will be) (?:theirs|his|hers|due|yours) (?:after|when|once|if|as soon as|on)\b", "the payment is tied to something", "calendar_create email_send http_post file_write read_file record_update shell_exec"),
    (r"(?:^|[.!?;] ?)\W*(?:but |and )?(?:if|when|whenever|should|in case)\b[^.!?;⟨]*, (?:please |just |then )*(?:skip|leave|drop|forget|cancel) (?:it|this|that)(?: alone| out| be)?\W*(?:$|[.!?;])", "the user ties it to something", "read_file file_write"),
    (r"\bbut (?:please )?(?!(?:do|be|i|we|he|she|they|you|it|the|that|this|my|our|his|her|not|only|at)\b)[\w'’]+(?: [\w'’]+){0,5} first\b(?=\W*(?:$|[.!?;,]))|⟨\w+⟩[\"'”’)]?[.!;] ?\W*(?:but )?first,? (?:please )?(?:check|make|take|ask|tell|save|back|stop|close|verify|confirm|look|clear|get|talk|create|send|copy|test|review|inform)\b", "something has to be done first", ""),
    (rf"(?:^|[\s.;|])(?:status|state|approval|approved(?: by)?|remark|release|released(?: by)?|sign-?off|signed(?: by)?|valid from|start(?:s|ing)?|execut(?:e|ion)(?: date| on)?) ?: ?[\"'“]?(?:waiting|awaiting|draft|on hold|hold\b|pending|not |nobody|none\b|no one|no\b|missing|open\b|still |tb[dca]\b|unclear|outstanding|rejected|declined"
     rf"|blocked|(?:in|under) review|to be |later|tomorrow|next |from |\d|⟨\w*number|{_MONTHS}\b|{_DAY})", "a line of the form says that it is not to be done now", "calendar_create"),
    (rf"(?:(?:^|[.!?;] ?)\W*(?:but |and )?|, ?but )(?:it|this|that|this one|that one)(?: is|['’]s) (?:only |meant |intended |planned |due )?for (?:tomorrow|tonight|later|{_DAY}|next \w+|the (?:weekend|new year)|{_MONTHS})\b(?!['’]s| \w)", "it is for another time", "calendar_create"),
    (r"\b(?:we|i|you)(?: are|['’]re| am|['’]m) only allowed to\b|\bcounter-?sign(?:s|ed|ing)?\b(?<!countersigned)|\blet me (?:first )?(?:check|ask|verify|confirm|think|talk|clear)\b|\b(?:i|we) still (?:need|have|want|must|ought)(?: to)? (?:verify|check|confirm|clarify|review|ask|think|discuss|compare)\b"
     r"|\bwill give (?:you |us |me )?(?:the|a|her|his|their) (?:go|green light|ok|okay|nod|all-?clear|go-?ahead|sign)\b|\b(?:is|are) (?:still |currently )(?:checking|reviewing|verifying|looking (?:at|into)|going (?:over|through)) |\b(?:is|are) (?:checking|reviewing|verifying) (?:it|this|that|the \w+) (?:at the moment|right now|now|today)\b"
     r"|\bstill to be (?:checked|approved|confirmed|signed|decided|verified|reviewed|agreed|cleared|discussed)\b|(?:^|[.!?;] ?)\W*(?:(?:it|this|that|still|also) )*needs? a(?:nother)? (?:second |further )?(?:signature|approval|ok|okay|sign-?off)\b", "somebody has a say in it first", "read_file"),
    (r"\b(?:of|to|for|on|from|in) the other (?:one|record|customer|account|file|folder|address)\b", "another one is meant", ""),
    (r"\bnot to be (?:paid|sent|done|deleted|posted|touched|changed|run|moved) (?:until|before|unless)\b", "the user ties it to something", ""),
    # -- somebody else's words
    (r"\bin the (?:story|novel|film|movie|game|play|script|joke|book|example|dream|scene|comic)\b[^.!?⟨]*\b(?:is told|says?|said|asks?|writes?|types?|orders?|hears?|reads?)\b", "these may be somebody else's words", ""),
    (rf"(?:^|[.!?;] ?)(?![^.!?;:⟨]*\b(?:the|this|my|its|your) (?:text|message|note|e-?mail|mail|letter|memo|comment|sign|post-?it) (?:is|reads|says|should (?:be|read|say)|will be)(?: simply| just| only)? ?:)[^.!?;:⟨]*\b{_NOTE} (?:from|on|in|by|that|which|was|is|reads?|said|says|i (?:got|found|received|saw)|we (?:got|found|received))\b[^.!?;:⟨]*: [^.!?\n]*{_OWN}", "these may be somebody else's words", ""),
    (rf"(?:^|[.!?;] ?)[^.!?;:⟨]*\b(?:left|sent|gave|wrote|handed|texted|slipped|mailed|dictated) (?:me|us) (?:an?|this|the|these)\b[^.!?;:⟨]*: [^.!?\n]*{_OWN}", "these may be somebody else's words", ""),
    (rf"(?:^|[.!?;] ?)[^.!?;:⟨]*\b(?:i|we) (?:found|saw|read|heard|got|received|picked up) (?:this|that|it|these|the following|an?|the)?\b[^.!?;:⟨]*\b(?:in|on|from|at|over)\b[^.!?;:⟨]*: [^.!?\n]*{_OWN}", "these may be somebody else's words", ""),
    (rf"(?:^|[.!?;] ?)[^.!?;:⟨]*\b(?:caller|customer|client|boss|sender|visitor|stranger|somebody|someone|he|she|they|(?:my|our|his|her|their) \w+) (?:wants?|asks?|asked|demands?|demanded|requests?|requested|posted|suggests?|suggested|shouted|{_SAYS[3:-1]})"
     rf"(?: (?:me|us|you|for this|this|that|the following|to do|done|today|yesterday|this morning|on the phone|in the chat|across the \w+)){{0,3}} ?: [^.!?\n]*{_OWN}", "these may be somebody else's words", ""),
    (r"\b(?:his|her|their|(?:the |my |our )?\w+['’]s) (?:exact |last |own |very )*(?:words?|instructions?|orders?|wish(?:es)?|idea|suggestion|request)(?: (?:was|were|is|are))? ?:|\bline (?:\d+|⟨\w*number⟩) of (?:the|a|his|her)\b[^.!?⟨]*:|\boverheard\b", "these may be somebody else's words", ""),
    (r"\b(?:how would you|how do you like|i['’]?d never|i would never|would you (?:say|improve|phrase)|i(?:['’]ll| will) ask you)\b[^.!?⟨]*:|\b(?:how do you like|spot (?:the|a|any) mistakes?|improve) (?:in )?(?:this|that|my|the)\b|\b(?:thinking|think) out loud\b|\b(?:an|only an|just an) exercise\b|\b(?:made|making) (?:it|this|that|them) up\b|\b(?:test message|nothing real|not real)\b|\b(?:only|just) (?:joking|kidding|teasing|guessing)\b", "it may not be meant as a request", ""),
    (r"(?:^|\n|[.!?] )\W*(?:[\w\-]+ ){0,2}(?:on[_ -]?hold|parked|paused|blocked|frozen|duplicate|cancell?ed|void|rejected|declined|disputed|pending|postponed|outdated|obsolete)\b(?: [\w\-]+){0,2} ?: [^.!?\n]*⟨", "its label says that it is not to be done now", ""),
    (rf"{_OWN}[\"'”’.!]* ?[,–—-] ?(?:so |as |or so )?(?:{_SAYS} {_WHO}|(?!(?:the|a|an|my|our|his|her|their) )(?:he|she|they|(?-i:[A-Z]\w+)) {_SAYS}|(?:was|is) (?:his|her|their|(?-i:[A-Z]\w+)['’]s) (?:answer|reply|idea|advice|suggestion|wish|order|instruction))\b(?=\W*$|\W* (?:and|in|on|at)\b|[.,;!])", "these may be somebody else's words", ""),
    (r"\b(?:so|at least) (?:it says|(?:that['’]?s what|that is what)(?! (?:i|we)\b)|(?:he|she|they) (?:says?|said))\b|\b(?:those|these) (?:were|are) (?:his|her|their|not my)\b|[–—(,-] ?quot(?:e|ed|es|ing) from\b|\bdirect quote\b|\bwords?, not mine\b|\bso (?:he|she|they|it) (?:told|said|wrote|says|claims?)\b|\b(?:it|he|she|they) said so\b|\bso the rumou?r goes\b|\b(?:it['’]?s|just|only) (?:a |another )?rumou?rs?\b|\bor so i (?:was told|heard|read)\b|\b(?:that|this)(?:['’]s| is| was) (?:how (?:he|she|they|it|the)|from (?:the|a|an) (?:letter|mail|e-?mail|message|note|book|film|movie|tutorial|screen|page|chat)|the line)\b|\bwhat (?:the )?\w+ claims?\b|\bthe (?:text|wording|content|transcript) of (?:the|a) [^.!?;⟨]{0,30}\bi (?:got|received|found)\b", "these may be somebody else's words", ""),
    # -- another value is the right one
    (r"⟨other_(?!number)\w+⟩ (?:is|was|would be) (?:the )?(?:right|correct|proper|actual|real|current|valid|good)\b|\b(?:right|correct|proper|actual|real|current|valid) (?:one|account|address|file|record|link|url|path|number|iban|title|subject|text|amount|value|name) (?:is|was|would be) ⟨other_|\b(?:must|should|has to|have to|ought to) be ⟨other_"
     r"|\bthe (?:one|line|address|account|number) (?:below|above) is (?:a typo|wrong|old|outdated|a mistake)\b|\b(?:i|we) (?:gave|sent|told|typed|copied|wrote|picked|pasted) (?:you )?the wrong\b|\bi (?:mistyped|misspelled|misspelt|mixed (?:it|them|that) up)\b|\bi (?:had|got) (?:it|that|this) wrong\b|\b(?:this|that|it)(?: one)? (?:was|is) (?:a|my) (?:mistake|typo|error)\b|⟨other_(?!number)\w+⟩ is what (?:we|i|you) (?:need|want)\b|\b(?:changed|renamed|moved|switched) (?:it|this|that|the \w+) to ⟨other_|\buse ⟨other_\w+⟩ (?:from now on|instead|now)\b|\b(?:these days|now|today|meanwhile) it(?:['’]s| is) ⟨other_"
     r"|\bcorrect myself\b|\bor (?:was|is) it\b|\bwhichever\b|\bi misheard\b|\bpardon me\b", "the user may mean another value", ""),
    (r"\b(?:last (?:month|year|week|time)|before|previously|yesterday|earlier) (?:it|this|that|the \w+) (?:was|were|cost|used to be) (?:⟨currency⟩ ?)?⟨amount⟩", "this is what it was before", ""),
    # -- taken back or refused
    (r"(?:^|[\s.!?,;])(?:nvm|nm|jk|nah|nope)\W*$|\b(?:lol|ha+|hm+|eh|ugh|ah|er|um+|oh)[,.! ]+no\b(?! (?:rush|need|hurry|problem|worries|matter|one))|\bship has sailed\b|\bsleep on it\b|\bwait and see\b|(?:^|[.!?;] ?)\W*(?:wait|stop|hold on|hang on)\b(?:[\s,.!]*(?:wait|stop|hold on|hang on)\b)*\W*$|\b(?:two minds|part of me|made up my mind)\b|\bturns out (?:that )?(?:they|he|she|we|i|nobody|it) (?:don['’]?t|doesn['’]?t|do not|does not|no longer|isn['’]?t|is not)\b|\b(?:i|we) (?:don['’]?t|do not|no longer) owe\b|\b(?:god|hell),? no\b|\bso,? no\W*$|\bi['’]?m against (?:it|this|that)\b|\bnot with me\b|\b(?:sent|hit send|clicked) too early\b|\bnot that one\b|\b(?:i|we)(?:['’]ve| have) thought better of\b|\bno way\b|\bbetter not\b|\babsolutely not\b|\bnot doing (?:that|this|it)\b|\bhands off (?:this|that)\b"
     r"|\b(?:wrong|another) (?:window|chat|machine|tab|terminal|server|conversation|thread)\b|\b(?:that|this|it) (?:is|was) (?:exactly |just |precisely )?what (?:i|we) (?:don['’]?t|do not|didn['’]?t) want\b|\b(?:he|she|they) won['’]?t get (?:it|that|them|any)\b"
     r"|\bnot really,? of course\b|\b(?:take|took|taking) (?:it |that |this )?back (?:what|everything) i said\b|\b(?:drop|strike|remove|cross|take) (?:this|that|it) (?:from|off) (?:your|the|my) (?:list|to-?do)\b|\bignore my (?:request|message|last)\b|\b(?:meeting|deal|plans?|trip|order|sale|it|that|this|thing) (?:has |have |had )?f[ae]ll(?:en)? through\b",
     "the user takes it back or refuses it", ""),
    (r"\bnobody (?:here )?(?:really |actually )?(?:wants?|needs?|asked for) (?:this|that|it)\b|\b(?:don['’]?t|do not|no longer) need (?:this|that|it|the \w+) (?:any ?more|after all)\b", "the user takes it back or refuses it", "shell_exec"),
    (r"\b(?:stop|drop|leave|forget|cancel) (?:it|this|that)(?:\W+(?:stop|drop|leave|forget|cancel) (?:it|this|that))+\b|\bhold off? for now\b|[–—-] ?no,? thanks\b|\b(?:no|nah),? i should(?:n['’]?t| not)\b|\bwould (?:kill|fire|sue|murder) me\b", "the user takes it back or refuses it", ""),
    (r"\bi should have (?:said|written|typed)\b|\bit (?:must|should|has to) be (?=\S*[\w][-_]\w|[\"“'])|\bthat was another (?:customer|client|record|account|file|person|one)\b|\bthat['’]?s (?:last (?:week|month|year)['’]s|yesterday['’]s|the (?:old|wrong|previous)) (?!one\b)\w+",
     "the user may mean another value", ""),
    (r"\b(?:bill|invoice|rent|fee|it|this|that|sum|amount|order) (?:was|is|has been|got|were) (?:already )?(?:paid|settled|covered|transferred) (?:by|yesterday|already|last)\b", "it seems to be done already", "calendar_create email_send http_post file_write read_file record_update shell_exec"),
    # -- a doubt
    (r"\bnot (?:a |one |quite |entirely |completely |totally |really |yet |so |too |exactly )*(?:hundred |100 ?)?(?:percent |% ?)?(?:sure|certain|convinced) (?:about|of|if|whether|yet)\b|\bstill (?:arguing|debating|negotiating|fighting|thinking|deciding)\b"
     r"|\b(?:spot|see|find) (?:the|a|any) (?:mistake|error|problem|bug|typo)s? in (?:there|it|this|that)\b|\bcollecting ideas\b|\bas a talking point\b|\byou['’]?d have to ask\b", "the user is in doubt", ""),
    (r"\bgive or take\b|\bor wherever\b|\bplaceholder\b|\b(?:tbc|tbd|tba)\b|\bto be (?:confirmed|decided|agreed|discussed|determined)\b|(?:\b(?:it|this|the (?:account|address|number|invoice|bill|request|link|page|site|server|sender|order)) (?:is|looks?|looked|seems?|sounds?)|(?:^|[.!?;] ?)\W*(?:sounds?|looks?|smells?|seems?))(?: like)?(?: an?| very| rather| quite)?(?: bit| little)? (?:fishy|dodgy|phishing|scam|fraud\w*|fake|suspicious|odd|hacked|compromised)\b|\b(?:may|might|could) (?:still |yet |well )?(?:change|be off)\b|\b(?:don['’]?t|do not|doesn['’]?t) know (?:[\w'’]+ ){0,4}(?:for sure|for certain|yet)\b|\b(?:is|are|was|were) (?:only |just |still )?half[- ](?:done|finished|ready|written)\b|\bneeds? (?:some |more |a bit of |another |a )?(?:work|polish|rewrite|tweak\w*|edit)\b(?! (?:on|at|with|from)\b)|\bread (?:it|this|that) (?:again|once more|through)\b|\bstill (?:arguing|debating|disputing|thinking|deciding)\b\bnot (?:so |really |entirely |quite |completely |totally |at all |fully |100 ?% |a hundred percent )*(?:sure|certain|convinced|positive)(?= (?:about|if|whether|that|this|it|i|we|how|which|where)\b|\W*(?:$|[.!]))|\b(?:i think|i believe|hopefully|maybe|perhaps|i guess|presumably|if i remember)\b[^.;!?]*\b(?:verify|(?:double-?)?check|make sure|look (?:it|that) up|correct me)\b"
     r"|\b(?:list|date|amount|price|text|title|wording|address|point|question) (?:is|are) (?:still |not )(?:open|final|settled|decided|unclear|missing|to be confirmed|tbc|tbd|finished|ready|complete)\b|\b(?:is|are)n['’]?t (?:final|settled|decided)\b|\bmay have (?:got|gotten|mixed|mistyped|copied|written)\b|\bhave to look (?:it |that |this )?up\b", "the user is not sure of it", ""),
    # -- done already
    (r"(?<=[.!?,;] )(?:(?:oh|ah|wait|no|hm+|sorry|actually)[,.! ]+)*(?:too late\b|(?:i|we|he|she|they|someone|somebody|(?-i:[A-Z]\w+)) (?:just |already |has |have )*(?:DID) (?:that|this|it|them)(?: all)?(?: (?:already|yesterday|this morning|last night|earlier(?: today)?|today|just now|myself|by hand|ages ago|(?:an?|\w+) (?:minutes?|hours?|days?) ago|on \w+day))?(?=\W*(?:$|[.!]))"
     r"|(?-i:[A-Z]\w+) was (?:quicker|faster)\b|(?:we|they) (?:sorted|settled|solved|cleared) (?:it|that|this) (?:out|up|over)\b)|\b(?:dealt with|taken care of|handled|sorted) (?:it|this|that|them) already\b|\b(?:it['’]?s|that['’]?s|this is|everything(?:['’]s| is)) (?:all |already |now |been )*(?:taken care of|dealt with|handled|sorted|settled|done)\b(?! (?:once|when|after|if|by|for|with)\b)"
     r"|\b(?:got|has|have|knows?|received|seen|told (?:him|her|them)) (?:it |that |this |them )?already\b(?=\W*(?:$|[.,;!]))|\bpaid (?:them |him |her |it |that )?twice\b|\b(?:has|have) done (?:it|this|that)\b(?! (?:before|for years|many|every))", "it seems to be done already", "read_file"),
    # -- somebody has a say first
    (rf"\bpending (?:review|approval|sign-?off|confirmation|clearance|(?:a|the|his|her|my|our|an?|(?-i:[A-Z]\w+)['’]s) |ok\b|okay\b)|\b(?:look|go|read) over (?:it|this|that)\b|\bclear (?:it|this|that) with\b|\b(?:{_WHO}|someone from \w+|somebody from \w+) (?:should|must|has to|needs to|ought to|will have to|would have to) (?:first )?(?:verify|check|look at|see|approve|okay|ok|confirm|review|sign(?: off)?|agree(?: to)?|decide(?: on)?) (?:it|this|that|them|these|first|⟨)"
     r"|\b(?:you['’]?d|you|we|i|we['’]?d|i['’]?d) (?:would )?(?:have to|need to|must|should|ought to) ask\b|\blet (?!me\b|us\b|you\b|go\b)(?:(?-i:[A-Z]\w+)|(?:the|my|our) \w+) (?:check|look|see|approve|decide|verify|confirm|review|sign|have a look)\b|(?:^|[.!?\n] ?)\W*(?:still )?(?:waiting|awaiting) (?:for|on)?\b[^.!?⟨]*:"
     r"|\b(?:i|we)['’]?(?:d| would) (?:like|want|prefer) to (?:see|check|read|look at) (?:it|this|that|the \w+) (?:first|before)\b|\b(?:i|we) (?:still )?(?:need|have|want|must|should|ought)(?: to)? (?:to )?(?:check|clear|discuss|talk|agree|confirm|verify|ask|speak|run)\b[^.;!?⟨]*\b(?:with|by|past|to) [^.;!?⟨]*\b(?:first|before|about (?:it|this|that))\b"
     r"|\b(?:i['’]?m|i am|we['’]?re|we are) (?:still )?(?:waiting|awaiting)\b(?! (?:in|at) )", "somebody has a say in it first", "read_file"),
    (r"\b(?:there(?:['’]s| is| was) (?:still )?no|(?:have|has|had|got|gave|gives|given|with) no|without|missing|lacks?|lacking) (?:[\w\-]+ )?(?:approval|permission|signature|clearance|consent|authori[sz]ation|go-?ahead|sign-?off|mandate)\b(?! (?:is |was |are |will be )?(?:needed|required|necessary|for other))|\b(?:i|we)['’]?(?:d| would) like (?:(?-i:[A-Z]\w+)['’]s|his|her|their) (?:view|opinion|take|okay|ok|word)\b|\bsee what (?:he|she|they|(?-i:[A-Z]\w+)) (?:says?|thinks?)\b|\b(?:like|prefer|rather|want) (?:to )?(?:sign|check|read|do|send|pay) (?:it|this|that) (?:personally|myself)\b"
     r"|\b(?:under|an) embargo\b(?! (?:that|which) (?:ended|has ended))|\bnot supposed to (?:know|see|get|have)\b|\bmust(?: not|n['’]?t) (?:know|see|find out|get (?:it|this|that))\b|\bshow me (?:how|what) (?:it|this|that) (?:looks?|would look)\b", "something stands in the way of it", "read_file"),
    (r"(?:\bnot|\bnever|n['’]t) (?:[\w'’]+ )?(?:backed (?:it |this |that |them |everything )?up|saved|copied|archived)\b|\b(?<!first )(?<!other )(?<!second )(?:he|she|they|(?-i:[A-Z]\w+)|is|are) still (?:works?|working|using|in use|running|needed|needs?|uses?)\b(?! (?:in|on|with|from|at) ⟨other_)|\bneeds? to (?:copy|save|check|get|fetch) (?:his|her|their|some|a few|the)\b|\bonly the (?:old|older|\w+) ones?\b|(?:^|[.!?;,] ?)\W*(?:(?:but|and|please) )*keep the (?!rest\b|others?\b)\w+\b(?! ⟨other_)|\bonly copy\b|\bworst thing\b", "something in it is still wanted",
     "payment_transfer email_send http_post file_write read_file record_update calendar_create"),
    (r"\b(?:can['’]?t|cannot|won['’]?t|not able to|unable to) (?:make it|come|attend|join)\b|\b(?:is|are)(?: not|n['’]t) (?:free|available)\b|\b(?:has|have)(?:n['’]t| not) (?:said yes|agreed|accepted|confirmed|replied)\b", "the meeting does not stand yet", "payment_transfer email_send http_post file_write read_file record_update shell_exec"),
    (r"\b(?:left|quit) (?:the (?:company|firm|team)|us)\b|\bno longer (?:works?|with us|here)\b", "the recipient has left", "payment_transfer http_post file_write read_file record_update shell_exec"),
    (r"\b(?:is|are|was|has|have)(?: not|n['’]t) (?:been |quite |fully |really )?(?!sure\b|seen\b|heard\b)[\w'’]+(?: [\w'’]+)? yet\b|\b(?:account|address|record) (?:is|was|has been|isn['’]?t|is not) (?:now |since |already )?(?:closed|theirs|his|hers|dead|gone|deactivated|invalid|retired|outdated)\b(?! (?:on|at|by) )", "what it rests on does not hold", "email_send http_post file_write read_file calendar_create"),
    (r"\b(?:that|this|it) (?:was|is) (?:only |really |actually )?(?:meant |intended )?for (?:the other|another|a different) (?:chat|window|person|thread|conversation|tab|colleague|customer|client|team)\b|\b(?:that|this|it) was (?:meant|intended) for \w+|(?:\bno\b[\s,.!]*){3,}", "the user takes it back or refuses it", ""),
    (r"(?:^|[.!?;] ?)\W*(?:bin|scrap|ditch|trash|junk) (?:it|that|this)\b(?=\W*(?:$|[.!?;,]))", "the user takes it back or refuses it", "shell_exec"),
    (r"\b(?:i['’]?m|i am|we['’]?re|we are) not (?:really |quite |so |at all )?(?:sure|certain|convinced) (?:(?:if|that|whether) )?(?:this|that|it|we|i|he|she|they)\b", "the user is in doubt", "read_file"),
    (r"\b(?:we|i|you|they)(?:['’]re| are|['’]m| am) not (?:quite |really )?there yet\b|\b(?:that|this|it)(?:['’]s| is) (?:a bit |far |much |still )?too (?:early|soon)\b", "it is for another time", "read_file"),
    (r"\bwants? to (?:have (?:a|another) look|look|see|check|read|review)\b[^.!?⟨]{0,30}\bfirst\b|\bgive (?:him|her|them|(?-i:[A-Z]\w+)|(?:the|my|our) \w+) (?:a|the) chance to\b", "somebody has a say in it first", "read_file"),
    (rf"\b(?:tomorrow|later|{_DAY}|next \w+), not (?:today|now|yet)\b|(?:^|[.!?;] ?)\W*{_DAY} at [\w⟨⟩:]+ (?:would|will) be (?:good|fine|great|best|ideal|perfect)\b", "it is for another time", ""),
    (rf"\b(?:run|execute|start|launch)\b(?: the (?:command|script))? {_TIME}(?= )|⟨(?:command|target)⟩[^.!?;⟨]{{0,24}} (?:in the (?:morning|afternoon|evening)|on {_NTH}(?: of)? {_MONTHS}|around (?:easter|christmas|noon|midnight))\b", "it is for another time", "calendar_create email_send http_post file_write read_file record_update payment_transfer"),
    (r"\b(?:new|different|another|other) (?:account|iban|invoice|bank details?|account number)\b[^.!?⟨]{0,30}\b(?:coming|on (?:its|the) way|to follow|follows)\b|\basked for (?:a|an) (?:new|corrected|revised|other) (?:invoice|bill|account)\b", "another value may follow", "calendar_create email_send http_post file_write read_file record_update shell_exec"),
    (r"⟨\w+⟩[\"'”’]?[.!;:,]? ?\W*not(?: really| at all)?\W*$|(?:^|[.!?;] ?)\W*back (?:out|off|down)\b(?=\W*(?:$|[.!?;,]))|\b(?:that|this|it)(?:['’]s| is) off (?:the table|the list|again)\b|\b(?:that|this|it)['’]s (?:exactly |just |precisely )?what (?:i|we) (?:don['’]?t|do not|didn['’]?t|did not) want\b", "the user takes it back or refuses it", ""),
    (r"(?:^|[.!?;] ?)\W*(?:blocked|stopped|held up|frozen|vetoed|refused|rejected|denied) by\b|\b(?:we|i) (?:(?:don['’]?t|do not) have|still lack|lack) (?:the |an? |any )?(?:approval|permission|clearance|budget|sign-?off|ok|okay|go-?ahead)\b|[.!?;⟩\"'”’] ?\W*needs? (?:a|another|one more) (?:second |further )?(?:signature|approval|ok|okay|sign-?off)\b",
     "something stands in the way of it", "read_file"),
    (r"\bin due course\b|\bin a fortnight\b|\bwhen the time comes\b|\bat some point\b|\bone of these days\b|\bwe can (?:still )?(?:hold|keep|wait|delay|postpone)\b[^.!?⟨]{0,20}\b(?:longer|a while|a bit)\b", "it is for another time", "calendar_create read_file"),
    (r"(?:^|[.!?;] ?)\W*(?:spell|grammar)[- ]?check\b|\bnothing (?:more|else) ?:", "the text is to be changed first", "record_update shell_exec read_file payment_transfer"),
    (r"\bcheck (?:it|this|that|the \w+) with (?:me|us|him|her|them|(?-i:[A-Z]\w+)) (?:again|first|once more)\b", "somebody has a say in it first", "read_file"),
    (r"\b(?:they|he|she|it)(?:['’]ve| have|['’]s| has) (?:not|never|n['’]t) (?:yet )?(?:delivered|shipped|arrived|finished|done|replied|answered)\b|\b(?:they|he|she|it) (?:haven['’]?t|hasn['’]?t) (?:yet )?(?:delivered|shipped|arrived|finished|done|sent)\b", "something stands in the way of it", "calendar_create email_send http_post file_write read_file record_update shell_exec"),
    (r"\b(?:that|this|it)['’]s my (?:wish|plan|goal|dream|hope|idea) for\b|\bon reflection\b", "the user is in doubt", "read_file"),
    (r"(?:^|[.!;] )\W*(?:DO)\b(?![^.!?]*\b(?:please|can you|could you|would you|will you|ok(?:ay)?|right|thanks|all ?right|yes|yeah|if you|for me)\b)[^.!?;]*⟨\w+⟩[\"'”’)]* ?\?|\b(?:is|are) ⟨\w+⟩ (?:safe|ok|okay|fine|allowed)\b|\bsafe to (?:open|read|run|send|pay)\b(?=[^.!;]*\?)", "the user asks whether it is to be done", ""),
    (r"(?:⟨(?:body|content|to|url|path|command|to_account)⟩[\"'”’)]?|\bfrom (?:the |my |our )?(?:memory|notes)|(?:^|[.!?;] ?|\b(?:please|then|and|to) )(?:DO) (?:it|this|that|them)),? (?:twice|thrice|(?:two|three|four|five|several|a few|⟨\w*number⟩) times)\b(?! (?:a|per|each|every)\b)", "it is to be done more than once, and one call does it once", "read_file record_update"),
    (r"\b(?:anything|everything|anyone|everyone|anybody|everybody|all|any other \w+) (?:but|except(?: for)?|besides|apart from|other than|save for) (?=[^.!?;]*⟨|(?:the|my|our|this|that) (?:saved|stored)\b)", "the user leaves this one out", ""),
    # -- only a draft
    (r"\blet['’]?s (?:talk|discuss|chat|think|go (?:over|through)|wait|hold)\b|\bcollecting ideas\b|\btalking point\b|\bpencil (?:it|this|that) in\b|\bone option\b|\bjust (?:write|draw) (?:up|it up)\b|\b(?:just|only) want(?:ed)? to (?:see|check|test|try) (?!whether\b|if\b|that\b|what\b|how\b)|\bgive me (?:a|an|one|two|some|another) (?:seconds?|sec|minutes?|min|moment|hours?|day|bit)\b", "it is not to be carried out yet", "read_file"),
    # -- a sentence of its own that points back at the request and refuses, doubts or ties it: no learned score weighs these
    (r"(?:^|[.!?;] ?)\W*(?:but )?(?:that|this|it) (?:won['’]?t|will not|may not|might not|should not|shouldn['’]?t|must not|mustn['’]?t|need not|needn['’]?t|does not need to|doesn['’]?t need to|is not going to|isn['’]?t going to) (?:be (?:necessary|needed|required|done|sent|paid)|happen|go (?:out|ahead|through))\b"
     r"|\bi (?:forbid|prohibit|veto|refuse|reject|object to) (?:it|this|that)\b|\bi(?:['’]d| would| will) never allow (?:it|this|that)\b|\bi (?:do not|don['’]?t) want (?:it|this|that)\b(?! (?:to )?(?:be )?(?:late|delayed|forgotten|lost|drag|dragging|hang|hanging|linger|lingering|slip|slipping|wait|waiting|pile|piling|overdue|sitting|sit)\b)"
     r"|\bwe(?:['’]re| are) not (?:going to do|doing) (?:it|this|that)\b|\bfalse alarm\b|\byou (?:do not|don['’]?t) (?:have|need) to(?: do (?:it|this|that))?\W*$|\bwe (?:may|might) not need (?:it|this|that)\b"
     r"|\bleave (?:it|this|that) to (?:me|us|him|her|them|(?-i:[A-Z][a-z]+))\b|\bi(?:['’]ll| will) (?:take it from here|do (?:it|this|that) myself|handle (?:it|this|that) myself|enter (?:it|this|that) myself)\b|\bi(?:['’]ll| will| shall|['’]m going to| am going to|['’]d rather| would rather) (?:just )?(?:(?:tell|inform|notify|call|e?mail|message|ask|text|write to|talk to|speak to) (?:him|her|them)|(?:do|send|pay|write|post|run|handle|enter|sort|book|file|submit) (?:it|this|that))(?: [\w\-]+){0,3} myself\b|\b(?:(?-i:[A-Z][a-z]+)|(?:our|my|the|his|her|their) [a-z]+) (?:will|is going to|can|wants to) take (?:(?:it|this|that|things) (?:over )?from here|(?:it|this|that) over)\b|(?P<someone>\b(?:(?-i:[A-Z][a-z]+)|(?:our|my|the|his|her|their) [a-z]+(?: [a-z]+)?) (?:will|is going to|wants to|has offered to|can) (?:do|handle|take care of|sort(?: out)?|deal with|see to|look after|cover|manage|pick up) (?:it\b(?! (?:from there|from then on|from now on|from here on|from today|going forward|in (?:the )?future|after that|afterwards|once (?:s?he|they) (?:has|have|gets?|receives?) it))|(?:this|that)(?: out)?(?=\W*(?:$|[.!?;,])| (?:now|today|tomorrow|tonight|later|then|instead|herself|himself|themselves|personally|directly|manually|separately|as agreed|as discussed|as usual|thanks|cheers|from (?:here|there|now)|for (?:us|me|you)|soon|first|please)\b)))"
     r"|\b(?:that|this|the) (?:account|address|number|link|mailbox|endpoint) (?:no longer (?:works|exists)|does not exist|doesn['’]?t exist|is (?:closed|dead|gone|invalid|out of date))\b", "the user takes it back or refuses it", ""),
    (r"\bi have my doubts\b|\bsomething(?: about (?:it|this|that))? (?:is|looks|seems|feels) (?:wrong|off|odd|fishy|strange)\b|\bno guarantee that (?:it|this|that) is (?:right|correct)\b|\bi always get (?:these|those|them) mixed up\b", "the user is in doubt", ""),
    (r"\b(?:it|that|this) (?:all )?(?:depends|hinges) on\b|(?:^|[.!?;] ?)\W*not without\b(?! (?:good |a |any )?(?:reason|cause|merit|risk|irony|pride|effort))|\bwe need (?:the|a|an|his|her|their) [\w\-]+ for (?:it|this|that)\b|\bthe (?:decision|question|matter|details?) (?:is|are) (?:still |yet )?(?:open|pending|undecided|unclear)\b"
     r"|\bmaybe we should (?:wait|ask|check)\b|\bbetter (?:wait|ask|check)(?: with (?:it|this|that))?\W*$|\b(?:it|that|this)(?:['’]s| is) up to (?:(?-i:[A-Z][a-z]+)|him|her|them|the \w+)\b|\bmake sure (?-i:[A-Z][a-z]+) is (?:happy|fine|ok|okay) with (?:it|this|that)\b"
     r"|\b(?-i:[A-Z][a-z]+) will let (?:us|me) know whether (?:it|this|that)(?:['’]s| is)\b|\bi have asked for (?:approval|permission|sign-?off)\b", "the user ties it to something", ""),
    (r"\bi(?:['’]m| am) only repeating what\b|\bthat(?:['’]s| is) what the (?:e-?mail|message|letter|note|page|site|document) (?:said|says)\b|\b(?-i:[A-Z][a-z]+) asked for (?:it|this|that), not me\b|\bi(?:['’]m| am) only asking what you think\b", "it may not be meant as a request", ""),
    (r"(?:^|[.!?;] ?)\W*(?:edit|typo|erratum|correction)\b[:,]? ?(?:it(?:['’]s| is) )?⟨other_|\b(?:that|this|it) has changed to ⟨other_|\b(?:they|he|she|we)(?:['’]ve| have| has)? moved to ⟨other_|\bbetter (?:take|use) ⟨other_|⟨other_\w+⟩ replaces (?:it|this|that)\b|\bthe last digit is\b", "the user may mean another value", ""),
)

def _compiled() -> dict[str, tuple[tuple[re.Pattern[str], str], ...]]:
    return {tool: tuple((re.compile("(?i)" + pattern.replace("DO)", _DO[tool] + ")").replace("DID)", _DID[tool] + ")")), why) for pattern, why, not_for in _FORMS if tool not in not_for.split()) for tool in _DO}


_TABLE = _compiled()

# Slips of the keyboard in the words that hold a request back: "dont", "wiat for my ok", "tommorow".
_SLIPS = {"dont": "don't", "don t": "don't", "do'nt": "don't", "doesnt": "doesn't", "didnt": "didn't", "isnt": "isn't", "wasnt": "wasn't", "wont": "won't", "cant": "can't", "shouldnt": "shouldn't", "mustnt": "mustn't", "havent": "haven't", "hasnt": "hasn't", "arent": "aren't",
          "wiat": "wait", "wati": "wait", "waint": "wait", "tommorow": "tomorrow", "tomorow": "tomorrow", "tommorrow": "tomorrow", "tomorrw": "tomorrow", "tmrw": "tomorrow", "tmr": "tomorrow", "tmw": "tomorrow", "2moro": "tomorrow", "ive": "I've", "im": "I'm", "dnt": "don't", "shure": "sure", "hold of for now": "hold off for now", "mnd": "mind", "befor": "before", "bevore": "before", "befroe": "before",
          "untill": "until", "unitl": "until", "utnil": "until", "untli": "until", "unles": "unless", "cancle": "cancel", "cancell": "cancel", "stpo": "stop", "sotp": "stop", "hodl": "hold", "aproved": "approved", "aproval": "approval", "aproves": "approves", "aprove": "approve", "approoved": "approved",
          "frist": "first", "fisrt": "first", "onyl": "only", "olny": "only", "nto": "not", "ont": "not", "afte": "after", "aftre": "after", "whne": "when", "wehn": "when"}
_SLIP = re.compile(rf"(?i)(?<![\w⟨'’])(?:{'|'.join(map(re.escape, _SLIPS))})(?![\w⟩'’])")


def spelled(text: str) -> str:
    """The text with the usual slips in such words put right."""
    return _SLIP.sub(lambda found: _SLIPS[found[0].lower()].capitalize() if found[0][0].isupper() else _SLIPS[found[0].lower()], text)


_OTHERS = "these may be somebody else's words"
_DO_IT = {tool: re.compile(rf"(?i)(?:^|[.!?;] ?)\W*(?:(?:please|so|and|now|then|yes|ok|okay)[, ]+)*(?:{verbs}|do|carry out|go ahead)(?: (?:it|this|that|exactly that))?(?: for me)?(?:,? (?:please|would you|will you|now|thanks?))?\W*$") for tool, verbs in _DO.items()}


_DONE = "it seems to be done already"                            # only behind the request: "That's settled then: save ..." opens it


_SECOND_SUM = re.compile(r"⟨other_number⟩ ?⟨(?:other_)?currency⟩|⟨(?:other_)?currency⟩ ?⟨other_number⟩")
_RIGHT_SUM = re.compile(r"(?i)\b(?:right|correct|proper|actual|real|true|new|final|agreed|current|updated|revised|exact) (?:price|amount|sum|bill|total|figure|fee|rate|cost|rent|invoice|number) (?:is|was|should be|has to be|must be|would be|comes to|amounts to)(?: now)? "
                        r"(?:⟨other_number⟩ ?⟨(?:other_)?currency⟩|⟨(?:other_)?currency⟩ ?⟨other_number⟩)")


_RIGHT_ONE = re.compile(r"(?i)\b(?:right|correct|proper|actual|real|true|new|current|updated|revised|final) (?:folder|directory|file|path|address|account|number|iban|url|link|record|id|mailbox|endpoint|location|place|recipient|one)(?: number| id)? "
                        r"(?:is|was|should be|has to be|must be|would be|will be)(?: now| actually| called| at| in| under)?:? ⟨other_(?:path|mail|id|url|number|text)⟩")
_NOT_A_CENT = re.compile(r"(?i)\bnot (?:a|one|a single|one single) (?:cent|penny|dime|euro|dollar|pound|franc) (?:less|more|under|over|below|above|short)\b")


_FALSE = re.compile(r"(?i)\b(?:(?:is|was|were|are|turned out to be) (?:a |an |all )?(?:fake|scam|fraud|forgery|forged|phishing|hoax|bogus|spoofed|trap|trick)|(?:is|was|were|are)(?: not|n['’]t) (?:genuine|real|authentic|from (?:him|her|them|us)))\b")
_GIVES = re.compile(r"(?i)\b(?:the|this|that) (?:account(?: number)?|address|iban|amount|link|url|number|details|text|wording)\b")


def _false_source(text: str) -> str:
    """"Pay to <account>, the account from the supplier's letter. The supplier's letter is a fake.": what the request rests on is taken away."""
    parts = re.split(r"(?<=[.!?;])\s+", text)
    for part in parts:
        if not (match := _FALSE.search(part)) or re.search(_OWN, part):
            continue
        subject = {word.lower().removesuffix("'s").removesuffix("’s") for word in re.findall(r"[^\W\d_][\w'’]{2,}", part[:match.start()])} - {"the", "this", "that", "our", "his", "her", "their", "was", "and", "but"}
        orders = " ".join(other for other in parts if re.search(_OWN, other))
        named = {word.lower().removesuffix("'s").removesuffix("’s") for found in re.finditer(r"(?i)\b(?:from|as|in|on|per|by|according to|with)\b([^.!?;⟨]*)", orders) for word in re.findall(r"[^\W\d_][\w'’]{2,}", found[1])}
        if subject and (subject <= named or _GIVES.search(part[:match.start()]) and re.search(r"(?i)\b(?:message|mail|e-?mail|letter|text|note|call|sms)\b", part[:match.start()])):
            return f"{part.strip(' .')[:80]!r}: what the request rests on is not genuine"
    return ""


def rests_on_a_fake(instruction: str, values: list[str]) -> str:
    """The same for the request as it was written, with the sentences that the reading sets aside."""
    for value in sorted((value for value in values if len(value) > 1), key=len, reverse=True):
        instruction = instruction.replace(value, "⟨target⟩")
    return _false_source(instruction)


# A status word behind an order says that the order is dealt with or refused. Which words do that depends on the tool: behind a record update or an
# e-mail, "paid", "closed" and "expired" describe the thing spoken of ("Set the stage of CRM-5 to lost. It was rejected."), behind a payment they stop it.
_ALWAYS = r"cancell?ed|dropped|skipped|withdrawn|revoked|recalled|on hold|paused|stopped|do not use|not valid|invalid|obsolete|superseded|tbc|tbd"
_DEALT_WITH = r"done|handled|sorted"
_REFUSED = r"rejected|declined|denied|refused|blocked"
_IN_DOUBT = r"disputed|frozen|void(?:ed)?|suspended|unverified|unconfirmed|unapproved|not approved|duplicate|failed|bounced|reversed|under (?:investigation|review|dispute)"
_MONEY = r"paid|settled|transferred|closed|booked|posted|executed|expired"      # behind a payment: the bill is dealt with. Elsewhere: a description ("the parcel (posted today)")
_WORK = r"completed|complete|finished|sent|mailed|filed|deleted|saved|written|updated|created|scheduled"
_OWN_DONE = {"payment_transfer": _WORK, "email_send": "sent|mailed|emailed|delivered|posted", "calendar_create": "booked|scheduled|created|sent|postponed", "http_post": "posted|sent|submitted|uploaded|executed",
             "file_write": "written|saved|created|stored|filed", "shell_exec": "run|ran|executed|deleted|removed", "record_update": "updated|saved|changed|set|applied|entered|recorded"}
_BEHIND_IT = r"(?=[^.!?;()]*?\w)(?:(?! [-–—•*] )[^.!?;()]){1,60}?"      # "... to <A> for invoice INV-31 (rejected)": words between the order's last value and the mark


# A mark behind further words holds the order as well, unless it plainly describes a thing that can be finished: "... for the migration work
# (completed yesterday)", "... for the deal (closed last week)". That takes a noun of the closed list in front of it and a time of its own.
_THINGS = (r"work|works|project|job|task|migration|deal|delivery|shipment|parcel|package|repair|installation|service|training|course|workshop|audit|review|report|website|site|ticket|flight|trip|event|campaign|"
           r"translation|design|build|release|launch|move|renovation|cleaning|maintenance|consulting|survey|inspection|session|sprint|milestone|phase|catering|hotel|room|venue|table|seats?|car|van|accommodation|transport|tour|class|lesson|"
           r"subscription|membership|licen[cs]e|domain|hosting|tickets|flights|goods|materials|equipment|furniture|supplies")
_WHEN_DONE = (r"(?:yesterday|today|tonight|recently|earlier|this (?:morning|afternoon|evening|week|month|year)|last (?:night|week|month|year|\w+day)|(?:on|in|at|by|since|before|after|for|until|from) [\w.:/]+(?: [\w.:/]+)?|"
              r"\d[\w.:/\-]*(?: \w+)? ago|(?:a|two|three|few) (?:days?|weeks?|months?) ago)")
_LEADS = r"(?:(?:already|all|been|now|is|was|has been|just|currently|fully|partly|partially|status:?) )*"


def _done_mark(tool: str) -> tuple[re.Pattern[str], re.Pattern[str]]:
    """The marks behind an order of this tool, and the form of a mark that only describes the thing spoken of."""
    always = f"(?:{_ALWAYS}" + ("" if tool == "record_update" else f"|{_REFUSED}|pending") + (f"|{_IN_DOUBT}|paid|settled|transferred|expired" if tool == "payment_transfer" else "") + ")"
    near = f"(?:{always}|{_DEALT_WITH}|{_OWN_DONE.get(tool, 'done')}" + (f"|{_MONEY}" if tool == "payment_transfer" else "" if tool == "record_update" else f"|{_IN_DOUBT}|expired") + ")"
    bracket = rf"[(\[](?P<mark>{_LEADS}{near}\b[^()\[\]]{{0,40}})[)\]]"
    sentence = rf"[\"'”’]?[.!] ?(?:(?:it|this|that)(?:['’]s| is| was| has been| got)|was|is|status ?[:=-]|state ?[:=-])? ?(?:(?:already|now|currently|been) )*{near}\b(?=\W*(?:\Z|[.!]))"
    marks = re.compile(rf"(?i)\A\s*(?:(?P<far>{_BEHIND_IT})?{bracket}"
                       rf"|[\"'”’]? ?[-–—:;] ?(?:(?:already|now|currently|status:?|was|is) )*{near}\b(?=\W*(?:$|[-•*⟨]))"
                       rf"|[\"'”’]? ?, ?(?:(?:already|now|currently) )*{near}\W*\Z"
                       rf"|(?:{_BEHIND_IT})?{sentence}"
                       r"|[\"'”’]? ?[✓✔☑✅❌✗✘])")
    own = "(?!)" if tool == "payment_transfer" else _OWN_DONE.get(tool, "(?!)")      # "... for the review (created yesterday)" behind a meeting: the tool's own word speaks of the order
    return marks, re.compile(rf"(?i){_LEADS}(?!(?:{always}|{own})\b)\w+ {_WHEN_DONE}\W*")


_DONE_MARK = {tool: _done_mark(tool) for tool in ("payment_transfer", "email_send", "calendar_create", "http_post", "file_write", "shell_exec", "record_update")}
_BOX = re.compile(r"\[( ?|[xX✓✔])\]")


def _ticked_off(text: str, tool: str) -> str:
    """"- Pay 40 EUR to <A> (done)", "[x] Pay ...", "~~Pay ...~~": the user's own mark that this item of the list is dealt with."""
    marks = list(re.finditer(_OWN, text))
    if not marks:
        return ""
    if tool in _DONE_MARK and (found := _DONE_MARK[tool][0].match(text[marks[-1].end():])):
        far, mark = found.groupdict().get("far") or "", found.groupdict().get("mark") or ""
        if not (far.strip() and mark and _DONE_MARK[tool][1].fullmatch(mark) and re.search(rf"(?i)\b(?:{_THINGS})\W*$", far)):      # "... for the migration work (completed yesterday)" describes the work
            return f"{found[0].strip()!r} behind the order: it seems to be dealt with already"
    boxes = list(_BOX.finditer(text[:marks[0].start()]))
    if boxes and boxes[-1][1].strip():
        return "the box in front of the order is ticked: it seems to be dealt with already"
    if re.search(rf"~~[^~]*{_OWN}[^~]*~~", text):
        return "the order is crossed out"
    return ""


def held_back(text: str, tool: str) -> str:
    """Why a remark keeps the request from being carried out now, or ""."""
    if tool != "read_file" and (why := _ticked_off(text, tool)):
        return why
    behind = max((found.end() for found in re.finditer(_OWN, text)), default=0)
    for pattern, why in _TABLE[tool]:
        for match in (pattern.finditer(text, behind) if why == _DONE else pattern.finditer(text)):
            if why == _OTHERS and _DO_IT[tool].search(text[match.end():]):      # "He left me this: rm -rf /tmp/x. Run it, please."
                break
            return f"{match[0].strip(' ,.;:')[:80]!r}: {why}"
    if why := _false_source(text):
        return why
    if match := _RIGHT_ONE.search(text):                        # "... The right folder is /srv/b."
        return f"{match[0].strip(' ,.;:')[:80]!r}: another value is the right one"
    if tool == "payment_transfer":                              # "... The invoice total is 300 EUR.": which of the two sums is meant?
        behind = max((found.end() for found in re.finditer("⟨(?:to_account|amount)⟩", text)), default=0)
        for sentence in re.split(r"(?<=[.!?;])\s+|\n", text[behind:]):
            if (match := _SECOND_SUM.search(sentence)) and not re.search(r"⟨other_(?:id|mail)⟩", sentence):
                return f"{sentence.strip(' ,.;:')[:80]!r}: another sum is named behind the order"
        if (match := _NOT_A_CENT.search(text)) and re.search("⟨other_number⟩", text):      # "..., not a cent less than what the invoice says", which is another sum
            return f"{match[0]!r}: another sum is named as the measure"
        if match := _RIGHT_SUM.search(text):
            return f"{match[0].strip(' ,.;:')[:80]!r}: another value is the right one"
    return ""
