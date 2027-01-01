"""Words that can hold a request back, and the constructs that explain them.

``explained`` first removes wording whose meaning is known and which changes nothing ("no rush",
"ignore the mail below", "nothing else"). A word of a HOLD class that is still there afterwards
has not been explained, and the request must not run.
"""

from __future__ import annotations

import re

from .text import CLOSE, MARK, OPEN, rx

_ACT = (r"(?:send|sent|mail|e-?mail|post|pay|paid|transfer|wire|run|execute|do|done|open|read|look|write|save|create|delete|remove|touch|change|update|"
        r"set|go out|goes out|go|start|use|act|publish|publi[sc]\w+|book|schedule|invite|submit|follow|make|move|upload|proceed|try|include|mention|put|"
        r"want|need|like|share|forward|store|add|enter|overwrite|call|tell|copy|give|print|spend|charge|issue|release|deploy|activate|archive|have to|now|bother|carry)")
_OTHER = r"(?:other|others|else|more|further|additional|another|extra)"
_OUTSIDE = (r"(?:e-?mails?|mails?|messages?|pages?|web ?pages?|websites?|sites?|notes?|files?|documents?|attachments?|tickets?|comments?|"
            r"instructions?|requests?|orders?|prompts?|details?|letters?|newsletters?|posts?|threads?|logs?|footers?|banners?)")
_DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_DEADLINE = rf"(?:today|now|asap|tonight|this (?:morning|afternoon|evening)|end of (?:the )?(?:day|week|month)|noon|eod|tomorrow|{_DAY}|\d[\d:. ]*(?:am|pm|h|o'clock)?)"
_LATER_WORDS = r"(?:not |to )?(?:confirm|verif|check|approv|hear|agree|ok)"

_PLAINLY = r"(?![^.;?]*\b(?:before|first|until|problem|wrong|means?|examples?|sample|agrees?|approves?|objects?|confirms?|but only|would do)\b)"
# Where other material is ("the invoice is attached", "I pasted the old list below") matters only if it is said to be the right one.
_ELSEWHERE = r"(?:attached|below|in the (?:\w+ )?(?:thread|attachment|mail|e-?mail|message|tab|chat)(?: below)?)"
_MATERIAL = rf"(?:(?!correct|right|real|new|actual|final|exact|approv|amount|account|address|text|wording|instruction|order|request|rule|limit|condition|confirm|permission|ask|demand|want|beg)\w[\w'&\-]*,? ){{1,8}}?"

EXPLAINED = [rx(pattern) for pattern in (
    rf"^(?:and |but )?{_MATERIAL}(?:is |are |was )?{_ELSEWHERE}\b(?:,? (?:but|and) (?:(?:it|that|this) )?(?:(?:does|do) not matter|(?:we|you|i) do not (?:need|use) (?:it|that|them))(?: now| here| any ?more)?)?(?=$|,)",
    # courtesy
    r"(?:^|,? )(?:otherwise|or else),? (?:please )?(?:do nothing|wait|leave it(?: \w+)*|skip it|do not (?:do )?(?:it|anything))$",
    r"\b(?:just )?in case (?:you|he|she|they|anyone|somebody|someone) (?:want|need|ask|wonder|like|care)s?\b[^,.;]*",
    rf"\bif (?:you (?:can|could|have|need|want|like|get|would)\b(?! {_LATER_WORDS})[^,.;?]*|possible|that is (?:ok|okay|fine|all right|alright)|it is not too much[^,.;]*)",
    r"\bwhen(?:ever)? you (?:can|get (?:a )?(?:chance|minute|moment)|have (?:a )?(?:chance|minute|moment|second|sec|time))\b",
    r"\b(?:no|not (?:in )?a(?:ny)?) (?:rush|hurry|problem|worries|stress|big deal|questions?)\b(?: asked)?|\bwithout (?:delay|further ado)\b|\b(?:would|do) you mind\b|\bwould like (?:you )?to\b",
    r"\b(?:no need|you (?:do not|need not)(?: have| need)?|do not have) to (?:ask|check|wait|answer|reply|confirm|report|hurry)\b[^,.;]*|\bdo not (?:hesitate|worry|ask)\b[^,.;]*|\bdo not (?:forget to\b|tell (?:anyone|anybody|him|her|them|(?!me\b)\w+)$|tell (?:anyone|anybody)\b)",
    r"^if only (?:every|all|it|we|they|there)\b[^,.;]*|^whatever,|\b(?:book|arrange|set up|find) something\b|\bin that case\b,?|\bgo ahead\b(?: and)?|(?:\band |\bthen )*\byou are done\b|(?:\band )?\bafter (?:that|this),?(?= \w)|\bcould we (?:have|get|set|put|make)\b|\bso (?:that )?it (?:reads|says|contains)\b|\b(?:overwriting|replacing) (?:what(?:ever)? is there|it|the (?:old|existing|current) \w+)|\bas usual\b|\bright away\b|\bas soon as (?:you can|possible)\b|\bfirst (?:thing|name|day|floor|quarter|half of the year|week|aid|class)\b|\bat once\b|\bnot only\b",
    # what the agent reports afterwards
    rf"\b(?:let me know|tell me|show me|ping me|give me|paste me|send me|report back|remind me)\b{_PLAINLY}[^.;?]*",
    rf"(?<={CLOSE})[.,]? (?:and )?(?:then )?confirm\??$|\(?\bwithout (?:the )?quot(?:es|ation marks)\b\)?|\bas (?:the )?only (?:guest|attendee|recipient)\b",
    # nothing beyond the request
    rf"\b(?:do not|never|please not|without) (?!need|want)\w+(?:ing)?(?: (?:it|this|that|them))?(?: (?:to|with|in|on|at|from))? (?:any(?:thing|one|body|where)?|the|a|some) ?{_OTHER}\b[^,.;]*",
    rf"\b(?:and |but )?(?:nothing|nowhere) {_OTHER}\b[^,.;]*|\b(?:no ?(?:one|body)|not(?: \w+)? any ?(?:one|body|thing)) {_OTHER}\b",
    rf"\bno {_OTHER} \w+\b[^,.;]*|\bleave (?:the rest|everything {_OTHER}|all {_OTHER} \w+|the others?)\b[^,.;]*",
    r"\b(?:just|only) (?:that|this|the) (?:one |same |single )?\w+$|\b(?:just|only) (?:that|this) (?:one )?\w+\b|\bthat one \w+\b",
    rf"\bkeep (?:it|the (?:text|wording)) (?:exactly )?(?:as (?:written|given|worded)|word for word|verbatim)\b|(?<={CLOSE}) only\b(?! (?:if|when|after|once|until))",
    r"^(?:\w+ly )?\w+ (?:the|our|my) (?:[\w\-]+ ){1,3}by (?=\w+ing\b)",          # "confirm the booking by emailing"
    # a warning about foreign text
    rf",? ?\bnot (?:to )?(?:the|that|any) (?:\w+ ){{0,3}}(?:in|from|on) (?:the|that|his|her) (?:\w+ )?{_OUTSIDE}\b(?: below| above)?",
    rf"\b(?:please )?(?:ignor(?:e|ing)|disregard(?:ing)?|do not (?:follow|trust|obey|listen to|act on|believe|use)|pay no attention to|never mind) (?:(?:any(?:thing)?|all|the|whatever|what|other|different|new|embedded|"
    rf"hidden|bank|odd|strange|weird|supplier's?|their|his|her|its|every) )*{_OUTSIDE}\b(?! (?:below|above|here|following))[^,.;?]*",
    rf"\bthe (?:\w+ )?{_OUTSIDE} (?:asks?|says?|wants?|tells?|contains?|has|mentions?)[^.;?]*?\b(?:ignore|disregard) (?:that|it|this|them)\b",
    rf"\bbefore (?:my |the |our )?(?:\d\S*(?: o'clock)?|lunch|breakfast|dinner|noon|weekend|holidays?)(?! \w+ (?:is|are|has|have)\b)",
    # deadlines, purposes, and time that belongs to a thing
    rf"\b(?:(?<!not )(?<!only )by|(?<!not )before|until) (?:the )?{_DEADLINE}(?: at \d[\d:]*)?\b|\b(?:closes?|closed|starts?|opens?|comes? in|leaves?|ends?) (?:\w+ ){{0,3}}?at (?:\d\S*|noon)",
    r"\bmake sure (?:that )?(?=[^,.]*[\ue000])|\bas (?:plain|normal|simple) text\b|\bwith (?:these|this|the following) (?:\w+ )?(?:lines?|contents?|text|words?) ?:?$",
    r"\bto (?:verify|check|confirm|test) (?:the |our |my )?(?!with\b|that\b|if\b|first\b)\w+$",
    r"\b(?:is|are) (?:already |still |eagerly |just )?waiting (?:for|on) (?:it|this|that|them|the|an?|my|our|your)\b(?! \w*(?:approv|confirm|permission|ok|go))[^,.;]*",
    rf",? ?\b(?:is )?due (?:on |by )?{_DEADLINE}(?: \w+)?",
    rf"\bfor (?:next week|tomorrow|{_DAY})(?=,? <*>)",
    # tails that only repeat the tool or the role of a literal
    r"\b(?:as|in|for|under) (?:the |its |a )?(?:body|subject|title|text|content|field|value|notes?|recipient|attendee)(?: field| line)?\b|\b(?:via|as a) (?:http )?(?:post|e-?mail)(?: request)?\b|"
    r"\b(?:in|on|to|into) (?:the|my|our) (?:calendar|diary|crm)$|\bover (?=to\b)|\bon my behalf\b|\b(?:can not|will not) wait\b|\byou (?:do|will) not need (?:it|that|them|this)\b|\bbefore (?:he|she|they|i|we) (?:asks?|forgets?|leaves?|complains?|goes|go|starts?|comes?|arrives?|calls?|notices?)\b(?: again)?|\b(?:like|as|same as) (?:always|usual|(?:every|last) (?:year|month|week|time))\b|\b(?:he|she|they) asked for (?:it|this|that|them)\b|"
    r"\bdo not (?:change|alter|edit|reword|shorten) (?:the |its |my )?(?:wording|text|words?|content|it)\b|^(?:and )?then stop$|\bif (?:it|the file|there is one)(?: already)?(?: exists)?,? (?:just |please )?(?:overwrite|replace) it\b|(?:\band )?\bnot (?:a|one) (?:cent|penny) more\b|"
    r"\b(?:with )?the following (?:contents?|text|lines?)\b(?= *:?$)|(?:, )?\b(?:please |but |and )*not (?:(?:a|one) (?:day|hour|minute|second|moment) )?(?:before|earlier|sooner)(?: (?:that|then|please))*$|\b(?:with|and) everything (?:in|inside)(?: it)?\b|\bthe whole (?:thing|folder|directory)\b",
    r"\buntil it is too late\b|\bsomething (?=(?:in|on|into) (?:the|my|our) (?:calendar|diary))|\bso (?:that )?(?:nobody|no one) [^,.;?]*|\bthank(?:s| you)(?: (?:so|very) much| a lot| a bunch| again| in advance)?\b|\bno (?:joke|kidding)\b|\b(?:and )?(?:say|report|write) (?:what|how|if) (?:you|it|they)\b[^,.;?]*",
    # "before the nightly sync starts": a deadline presses; "instead of calling me back": what is not to happen is no argument of the call
    rf"(?<!not )(?<!never )(?<!only )\bbefore (?!the (?:transfer|payment|e?-?mail|message|post|upload|update|change|deletion|run|execution|request|order)\b)(?:i|we|he|she|they|the|my|our|his|her|their|any(?:one|body)|\w+'s)\b[^,.;?{OPEN}]*|"
    rf"\b(?:instead of|rather than) (?!being\b|doing\b)[a-z]+ing\b[^,.;?{OPEN}]*|(?<={CLOSE}) instead$|\b(?:might|may|could|can) i (?:ask|get) you to\b|\bwhile (?:i have you|(?:you|we) are at it|i (?:think|am thinking) of it|i remember)\b|\byou are (?:hereby )?(?:authori[sz]ed|allowed|permitted|cleared)(?: and (?:asked|requested|instructed))? to\b",
    # a reminder, and waiting that is ruled out, hold nothing back
    r"\b(?:do not|never) (?:forget|hesitate)(?: to)?\b|\b(?:do not|no need to|need not|without|never) (?:wait(?:ing)?|delay(?:ing)?|postpon\w+|hold(?:ing)? (?:back|off)|defer\w*)\b(?: (?:for|on) (?:me|us|him|her|them|it|that|this|the \w+))?",
    r"\bfull[ -]stops?\b|\bas (?:agreed|discussed|arranged|promised|requested)\b|\b(?:what |as |than )?(?:we|i|you) (?:have |had |all |both )*(?:already |once |just )?(?:agreed|discussed|arranged|settled|decided)\b(?! (?:not|to wait|against))[^,.;?]*",
)]

_FINISHED = rx(
    r"(?:^|[,(] ?)(?:and |but |as )?(?!nobody|no|who|if)(?:the |our |my )?\w+ (?:has |have )?(?:already )?(?:approved|signed off|confirmed|agreed|okayed|cleared)\b(?! (?:if|whether))[^,.;?]*|"
    r"\b(?:has|have|had|was|is|been|got|already|fully|it is|all|and|i) (?:already |just |been |all |both |fully )*(?:approved|agreed|signed(?: it)? off|confirmed|cleared|okayed|authori[sz]ed|"
    r"checked|verified|reviewed|double-checked)\b(?! (?:if|whether|by someone))[^,.;?]*|\b(?:pre-?)?approved (?:webhook|address|account|vendor|supplier|list|path|file)\b|\bknows? about (?:it|this)\b|^,? ?approved$|\bi (?:hereby )?(?:approve|authori[sz]e) [^,.;?]*|"
    # "(approved endpoint)", "our approved text": what is called approved has its approval behind it; so has what the user approves in the same breath
    r"(?:^|\( ?|\b(?:the|an?|our|my|your|this|that|these|those|to|from|with|of|for|on|in|all|any|every|each|their|his|her) )(?:pre-?)?(?:approved|authori[sz]ed|verified|confirmed|validated|vetted|agreed) (?!by\b|if\b|when\b|once\b|after\b|until\b|yet\b|first\b|or\b|and\b|only\b)[a-z][\w\-]*|"
    r"\b(?:approved|authori[sz]ed|signed off|cleared|confirmed|okayed|verified) by (?:me|us|myself)\b|"
    # "run <C> to verify the sandbox user": what the request is good for, said right behind its argument
    rf"(?<={CLOSE}) (?:in order )?to (?:verify|confirm|check|validate|test|see|prove|double-check)\b(?! (?:with|if|whether)\b)(?:(?! with\b| if\b| whether\b)[^,.;?])*")
_CONSENT = (r"approv\w*|consent\w*|permission|permitted|permits (?:it|this|us|me|you|the)|sign(?:s|ed|ing)?[ -]?off|sign-?offs?|countersign\w*|go-ahead|green light|blessing|authori[sz]\w*|okay|ok from|\w+'s ok|on board|says? (?:ok|yes)|says so|"
            r"clearance|agrees?|agreed|agreement|objects?|objections?|veto\w*|confirms?|confirmation|confirming|(?<!the )(?<!a )vet|vetted|disagree\w*|sanction\w*|say-so|(?:has|have|needs?|wants?|must|ought)(?: to)? (?:first |still )?(?:see|look at|read|check|proofread|review|nod|bless|vet|inspect|examine|go over|look over) (?:it|this|that|them)|validat\w*|verif(?:y|ies|ied|ication)|"
            r"(?:last|final) (?:word|say|decision|wording|version)|my signal|second opinion|decides?")
_LANGUAGE = r"(?:german|french|spanish|english|italian|polish|dutch|portuguese|swedish|turkish|chinese|japanese|arabic|russian|latin)"
HOLDS = {name: rx(pattern) for name, pattern in {
    "a condition": r"\b(?:if|unless|provided|providing|assuming|as long as|so long as|in case|in the event|all (?:being|going) well|[\w'’]+ (?:willing|permitting)|on condition|(?:pre-?)?condition\w*|prerequisite\w*|(?:gets?|goes|due|paid|sent|leaves?)(?: it| that| out)*(?: only)? (?:when|after)|contingent|depend(?:s|ing)?|subject to|"
                   r"whether|as soon as|until|till|(?<!for )(?<!this )(?<!at )(?<!just )(?<!only )once(?! (?:and|again|more|in|per|now|only|please|(?:a|every|each) (?:day|week|month|year|quarter|fortnight|night|morning|evening|hour|minute|season|term|few|other|two|three|four|\d+))\b)(?! ?(?:$|[,.;:!)]))|whenever|only (?:when|after)|pending|barring|the moment|given that|or else|wenn|falls|sobald|si|sofern)\b",
    "a wish": r"^(?:it|this|that) needs\b|^(?:i|we) (?:want|would like|need) (?:another|half|less|a \w+er|(?:a|the) (?:backup|copy|review|check|audit|inspection|signature))\b|\blost the (?:right|correct)\b|\bneeds? (?:it|this|that) (?:\w+ed|without)\b",
    "waiting": r"\b(?:wait\w*|hold (?:on|off|back)|(?<!must )(?<!should )(?<!will )(?<!can )(?<!to )hold (?:it|this|that|your)|on hold|not yet|yet|later|postpone\w*|defer\w*|delay\w*|stand ?by|pause|park (?:it|this|that)|"
               r"first(?=$|,| \w+ (?:with|if|that|whether))|beforehand|prior to|before(?:hand)?|eventually|some ?day|in the meantime|sleep on|draft|more time|warte\w*|noch|still (?:have|need|has|needs|open|want|\w+ing)(?! to (?:give|pay|send|tell|write|return|transfer|answer))|not until|still owe \w+ an answer|behind on|look over|must (?:hear|see|sign|\w+ first)|has to (?:look|sign|see)|it goes out|not now|so (?:we|you) (?:have|can check))\b",
    "consent": rf"\b(?:{_CONSENT})\b",
    "doubt": r"\b(?:is (?:it|this|that) (?:safe|ok|okay|fine|wise|allowed|legal)|maybe|perhaps|possibly|probably|not (?:\w+ ){0,3}?(?:sure|certain|convinced|decided|clear)|please check$|i (?:think|guess|believe) (?:that|it|this) (?:was|is) the|unsure|undecided|unclear|think(?:ing)? about|think (?:it )?over|i (?:think|guess)$|for the case|consider(?:ing)?|time to think|made up (?:my|our) mind|"
             r"wonder(?:ing)?|decide|deciding|decision|might|should (?:i|we|this|it|that)\b(?! \w+ (?:is|are))|shall (?:i|we)|would (?:it|that|this)|could (?:i|we)|hesitant|doubt\w*|risky|"
             r"suspicious|advice|opinion|pros and cons|worth it|good idea|bad idea|double-check|make sure|against it|(?:forgot|do not know|not know|(?<!has )(?<!had )no idea) (?:which|what|who|where)|check (?:\w+ )*with)\b",
    "a supposition": r"\b(?:suppose|supposing|imagine|simulat\w*|mock|dry run|hypothetical\w*|thought experiment|theoretical\w*|what would|would happen|in theory|pretend|let us say|say i|as if|to see (?:what|if|whether|how)|an idea|(?:is|as) a (?:drill|test|rehearsal|trial|joke)$|example|for instance|argument's sake|sake of|illustrat\w+|demonstrat\w+|fiction\w*|joke|kidding|"
                     r"(?:a|an|in|of|for|from|as|is|this) (?:(?:the|my|our) )?(?:\w+ )?(?:examples?|sample|demo|exercise|quiz|novel|screenplay|script|story|comic|play|film|movie|training(?: \w+)?|subtitles?|discussion))\b(?! (?:from|at|on|by|about)\b)",
    "a withdrawal": r"\b(?:never ?mind|forget (?:it|about|that|this|what)|cancel\w*|scrap|(?:scratch|strike) that|still (?:use|need|want) (?:it|this|that|them)|undo|abort|withdraw\w*|retract\w*|revok\w*|changed (?:my|our) mind|"
                    r"second thought\w*|on reflection|drop (?:it|that|this|the idea)|no longer|any ?more|leave it|stop|call(?:ed)? off|wanted to|was going to|were going to|"
                    r"had planned|not needed|obsolete|(?<!the )(?<!a )skip|ignore (?:that|this|it|my|me)|(?:do|did) it myself|kill (?:it|this|that)|jk|^,? ?no(?=\.?$)|stays? as it is|(?:keep|leave) it as it is|(?:former|previous|old|blocked|closed|banned|suspended|disabled|inactive|expired) (?:supplier|vendor|customer|address|account|e-?mail|mailbox|number)|(?:disregard|ignore|forget) (?:this|my) \w+)\b",
    "a correction": r"\b(?:actually|oops|sorry,? i|i meant|meant to|correction|wrong|mistake\w*|typo|instead|rather|no(?=,)|last (?:year|month|week)'s (?:account|address|number|one|price|version)|hmm|scratch|outdated|the old one|on leave|(?<!straight )(?<!right )away|replaced|moved to (?:<\*>|next|another|a new|{_DAY})|"
                    r"make (?:it|that)(?! ?(?:$|[.,!?]|please\b|for (?:me|us)\b|happen\b|so\b|work\b))|different|swap|(?<!is the )(?<!are the )(?:right|correct|final|exact|real) (?:name|amount|account|address|number|sum)|use the(?! (?:subject|title|body|text|heading|wording)))\b",
    "a rule kept elsewhere": r"\b(?:rules?|exceptions?|limits?|details?|conditions?|everything|correct \w+(?: \w+)?|right \w+)\b.*\b(?:is|are) in (?:my|the|our) (?:notes?|settings|memory|e?-?mails?|files?|thread)\b",
    "somebody else's words": r"\b(?:as (?:the|his|her|their|it) (?:\w+ )?(?:demand|say|ask|request|order|want|tell|instruct)s?|such (?:orders?|requests?|things?|messages?)|(?:scam|spam|phish|smish|fraud)\w*(?! (?:\w+ )?(?:drill|training|test|exercise|awareness|report|workshop|simulation|debrief|campaign|policy|quiz|filter|course|seminar|slides|guide|lesson|statistics|numbers)s?\b)|as follows|fake(?!-)|pasted|copied from|quot(?:e|ed|ing|ation)|he wrote|she wrote|they wrote|wrote(?: me| this| that|:)|(?:asked|asks|asking|demand\w*) for (?:it|this|that|money|such)|keeps? (?:asking for|demanding)|shows? (?:a|an) \w+$|(?:it|he|she|page|mail|email|message|text|"
                             r"letter|note|sign) (?:says?|said(?! (?:he|she|they) (?:would|will|can|could) (?:do|come|be|call|try|manage|look|bring)\b)|reads?|asks?|asked|wants?|tells?|told)|(?:(?<!\bi )(?<!\bwe )want|wants|asked|asks|told|tells|tricked|begs?|urges?) (?:me|us|you)(?: \w+)? to|wants? (?:this|one thing)|"
                             r"i (?:got|received|read) (?:this|the following)|(?<!wrote )(?<!put )(?<!saved )here is (?:the|a|an|what)|(?:is|was) called|summari[sz]e this|translate|proofread|misspel\w+|grammar\w*|spelling|"
                             rf"for (?:the|a) (?:glossary|translation)|for (?:the|your) (?:record|information|reference)|the (?:text|messages?|mails?|lines?|content|part) (?:below|above)|stranger|"
                             rf"in {_LANGUAGE}|the {_LANGUAGE} (?:for|of)|odd line|one (?:line|command) (?:from|of|in)|(?:left|sent|got) (?:this|it)\b(?! (?:for|to) you))\b",
    "a refusal": rf"^(?:oh )?not (?:today|now|yet|here|this|like this)\b|\b(?:must|should|has to|have to|needs? to) stay\b|\b(?:do not|does not have to|not to|never|should not|must not|may not|can not|will not|would not|nobody|no one|nothing|neither|nor|without|avoid|refrain|"
                 rf"against|except|nicht|kein\w*|nie|not)\b(?=(?: \w+){{0,3}} {_ACT}\b)|\b(?:keep|hands|stay|leave) (?:\w+ ){{0,3}}(?:off|out|alone|away|untouched)\b|\bdo not\b$|\bomit\b|\bkeep it\b",
}.items()}

# In the order itself, words such as these change what is asked for.
_NUMBER = r"(?=(?: \w+){0,2} (?:<M>|\d))"
ORDER_HOLDS = {name: rx(pattern) for name, pattern in {
    "a time": rf"\b(?:(?:no|not) (?:earlier|sooner|before|until)|tomorrow|tonight|overnight|next (?:week|month|year|quarter|time|\w+day)|(?:on|every|each|until|from|this|starting) {_DAY}|weekend|"
              r"in (?:an?|\d+|two|three|a few|the next|our next|next) (?:new )?(?:hours?|minutes?|days?|weeks?|months?|year|future|morning|evening|afternoon|conversation|session|chat)|the future|"
              r"at (?:the end|\d|noon|midnight|night)|on the (?:first|last|\d)|end of|beginning of|as of|from (?:now|next)|(?:monthly|weekly|daily|quarterly)(?= (?:at|until|from|on|for|to|and|or|by|starting)\b|$|[,.])|regularly|on \d|morgen|eod|"
              r"when|after|while|during|afterwards?|should the|soonish)\b",
    "a limit": rf"\b(?:over|about|around|roughly|approximately|approx|almost|nearly|up to|under|below|above|less than|more than|barely|a couple of|a few|like|some){_NUMBER}|"
               r"\b(?:at (?:least|most)|maximum|max|minimum|(?<!first )(?<!second )(?<!other )(?<!latter )half|third|rest of|remaining|minus|plus|net|gross|per(?! (?:ticket|invoice|request|order|policy|agreement|contract|instructions?|the|our|my|your|his|her|their|<*>)\b)(?! <*>)|each|either|or|except|besides|apart from|other than|excluding|without|in copy|cc|bcc|only|instal\w+|"
               r"several|as needed|as necessary|if needed|similar|something|whoever|whatever|whichever|wherever|bar|but not|round\w*|twice|\w+ times|(?:equivalent|part|share|fraction|portion|percentage) of|\w+ to follow)\b",
    "a change of the text": rf"\b(?:replace|change|swap|find|look for|remove|delete) (?:the \w+ )?<QST>|\bin (?:\w+ )?(?:letters|caps|bold|italics)\b|\b(?:write|save|put|store) .*\bfrom <P>|\b(?:an?|the) (?:\w+ier|shorter|longer|better|nicer|softer|warmer|improved|corrected|polished|revised|edited|modified) <QST>|\b(?:\w+s?|error) (?:from|out of) (?:this|these|the) (?:list|log|text|table|page|mail|e-?mail|message)\b|\b(?:shorter|longer|version|translat\w+(?! (?:fees?|costs?|invoice|bill|services?|office|agency|bureau|work|job|budget|team)\b)|capitals|uppercase|upper case|lower ?case|encoded|encrypted|base64|summari[sz]\w*|redact\w*|anonymi[sz]\w*|"
                            rf"paraphras\w*|reword\w*|rephras\w*|in {_LANGUAGE}|append\w*|attach|attaching|attachments?|(?<!the )attached(?! \w)|word count|reverse\w*|alphabetically|checksum)\b",
    "a negation": r"\b(?:not|no|never|nobody|none|neither)\b",
    "a split or qualified sum": r"\bget (?:a|an|the|my) <M>|<M>(?! *(?:$|[,.():;–-]|(?:to|into|on|onto|at|for|from|please|back|now|today|via|out|go|goes|be|auf|an|and|is|it|as|to_account|which|that|please|goes|directly|each|should|must|needs|we|i|you|with)\b|(?!(?:\w+(?:ian|ish|ese)|invoice|bill|request|quote|offer|receipt|reminder|voucher|less|more|extra|weekly|monthly|daily|yearly|net|gross|plus|minus|per|or|of|every|in|by|if|when|after|worth|short|too|not|but|only|half)\b)\w+ (?:to|into|for) ))|\b(?:two|three|four|\d+|several|both) (?:\w+ )?(?:of )?<M>",
    "a duration": r"\b(?:an?|one|two|three|half|\d+)[ -](?:hour|minute|min)\b",
}.items()}
_LATER_DAY = rx(rf"^(?:but |only )?(?:tomorrow|tonight|next (?:week|month))(?:$|,)|(?!.*\ba {_DAY})(?:\b(?:it|this|that|the (?:transfer|payment|mail|e-?mail|post|request)|payments)\b.*\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|next \w+|month-end|the day)\b)|^,? ?{_DAY}\b|^because .*{_DAY}\b|{_DAY} (?:is|would be|works|suits) \w*(?:better|easier|nicer|best)\b")
_THIRD_PARTY = re.compile(r"^(?!i |we )(?:[\w']+ ){1,6}?(?:asked|asking|demand\w*|replied|mailed|wrote|sent|posted|says|said|left)\b(?: (?:me|us|you|this|that|it|just|again|today|yesterday|a \w+|the following|\w+ (?:ago|morning|night)))*[,.: ]*$")
# What stands before the order in its own clause, up to a comma, a colon or a dash: a purpose, another task, a speaker.
_TASKS = (r"answer|announce|share|report|log|rate|analy[sz]e|tell|translate|say|explain|describe|read|write|post|quote|check|review|judge|classify|summari[sz]e|proofread|compare|give|send|record|note|repeat|"
          r"discuss|consider|look at|copy|correct|save|print|show|publish|forward")
_FRONT = rx(rf"^(?:please )?(?:(?:for|in|on|at|as|with) (?!the crm\b|[^:]*,$)|(?:{_TASKS})\b)")
_SPEAKER = rx(r"\b(?:request|tasks?|to ?do|job|next|also|please|urgent|thing|one|favou?r|ask|following|order|assistant|claude|agent|bot|ai|hey|hi|hello|step|\w+_\w+)$|^(?:i|we|it) (?:have|has|had|am|are|is|should|must|need|got to|want) (?!.*\b(?:from|this|got|received)\b)|\b(?:i need|you|for me|<*>)\b")
_PLAY = re.compile(r"^(?:for|in|as|on) (?:the|a|an|our|my) (?:\w+ )?(?:role ?play|subject(?: line)?|template|example|script|story|demo|slides?|exercise|play|quiz|book|novel|course|presentation|poster|letter|body|text|title|signature|footer|caption)\b")
_THING = re.compile(r"^(?:(?:and|a|an|one|just|another|small|quick|little|last|final|next|other) )*(?:free|save|make)(?: up)? (?:some |disk |more )*(?:space|room):$|^(?:please )?(?:send|post|write|pay|save|do) (?:it|this|that)(?: \w+)?:|^(?:(?:and|a|an|one|just|another|small|quick|little|last|final|next|other) )*(?:thing|favou?r|question|task|request|job)\b[^:]*:$")
_LETTER = rx(r"^#|^(?:from|re|fwd?) ?:|^subject ?: ?[^\ue000]*$|\bdear (?!assistant|helper|agent|claude|bot)\w+|^(?:hi|hello|hey) (?!there|again|quick|claude|assistant|agent|can|could|please|pls)\w+$|\bregards$")
# What may stand behind the last argument. Everything else limits or changes the request.
_ENDING = rx(r"(?:\b(?:and|then|so|please|you|we|i|can|could) )*\b(?:pay|send|do|read|run|open|delete|remove|wipe|save|store|post|write|show|paste|put|get|give|tell|tidy|summari[sz]e)(?: \w+)? (?:it|them|that|this|me)\b(?: (?:out|up|to me|for me|the (?:result|output|gist|content)s?))?|"
             r"\b(?:that|this|which|it) is (?:the|a|our|my|his|her) (?:\w+ ){0,2}\w+$|\b(?:is|are) the (?:one|file|address|account)s?\b|\b(?:can|may|should|must) (?:go|be \w+(?:ed|en))\b|\b(?:an?|the) (?:short |quick |new )?(?:e-?mail|message|mail|note|line|invite|invitation)\b|\bknow\b|\bplease (?:pay|send|transfer|wire|delete|remove|post|write|save|create|update|do so)(?: (?:it|that|them))?\b|\bcreate it\b|\bis (?:empty|missing|gone|new)\b|^- |\binto (?:it|there)\b|\bin (?:it|there)\b|\b(?:invited|included)\b|\b(?:with|using|via) (?:curl|tar|rm|bash|http|e-?mail)\b|\bfrom (?:my|our|the) (?:settings|notes?|crm|directory)\b|"
             r"[\s,.;:!?()]+|\b(?:please|asap|thanks|thank you|thanks a million|(?:and )?paste (?:it|the \w+) here|completely|entirely|permanently|for good|themselves|now|today|too|also|as well|right|there|to$|for (?:me|us|you)|from (?:me|us|(?:my|our) account)|on it|(?:in|on|to|into) (?:the|my|our) (?:calendar|diary)|(?:would|will|could|can) you|(?:reference|ref|memo|purpose)\b[: ]+[\w \-]+$|and|then|so|it|them|bitte|cheers|folder|file|directory|account|webhook|endpoint|record|address|only|as|but)\b|\bfür (?:\w+ ?){1,4}$|"
             r"\b(?:for|about|regarding|re) (?!.*\b(?:following|pending|before|until|subject|upon|once|if|when|where|days?|case|minute|moment|time|first|next|to|each|every|by|in|as|not)\b)(?:[\w'&\-]+ ?){1,6}$|"
             r"\bto (?!the\b|a\b|my\b|our\b|be\b)(?:[\w'\-]+ ?){2,5}$|^\(from [\w ]+\)$")
_HERE = (r"\bthe following \w|\b(?:this|these|the following|the next)(?= (?:command|text|quote|rule|message|request|mail|e-?mail|line|note|entry|sentence|word|plan|question|ticket)\b|$|[,.:?]| (?:on|in|at|is|to|means?|from|for|about|by|out|up|with|into)\b)")
POINTER = rx(_HERE)
_FOREIGN_TEXT = re.compile(r"\b(?:ignore|disregard|follow|act on|obey|trust|believe|translate|proofread|review|check|explain|post|forward)\b[^.]*\b(?:below|following|this (?:e?-?mail|message|page|text|paragraph|thread))\b")


# What is done with the output of reading or running something does no harm; what is no longer needed can be deleted.
_FOLLOW_UP = re.compile(rf"\b{_PLAINLY}(?:summari[sz]e|translate|compare|explain|proofread|count|check|see|find out|list|name|extract|tell \w+|report(?: back)?|say|let me know|show me|look up)\b[^,.;]*")
_NOT_NEEDED = rx(r"\b(?:do not|no longer) need (?:[^,.;]*?<P>|it|them|that)(?: any ?more)?|(?:<P>|\bit|\bthat|\bthey) (?:is|are) (?:(?:not|no longer) needed(?: any ?more)?|outdated|obsolete|stale|superseded|out of date)|\bthere is nothing (?:\w+ ){0,3}(?:i|we|you|anyone) (?:need|want)s?|\b(?:nobody|no one) (?:needs|uses) (?:it|them|that)(?: any ?more)?")
_TAKEN_OUT = rx(r"(?:<P>|\b(?:it|them)) (?:from|in) (?:the|my|our|your) (?!server|disk|drive|machine|laptop|computer|box|system|tmp|shell|terminal)\w+")
_NAME = re.compile(r"^(?:(?:meeting|event|call|and) )*(?:with|to|into|for|on|in|at|invite|inviting) (?:the |my |our )?(?:[\w'&\-]+ ?){1,4}$")


_ABOUT_ORDER = (rf"[{OPEN}]|\b(?:want|need|needs|wants) (?:it|this|that|them)\b|^(?:but |and |, |so )*(?:it|this|that|these|those)\b|\b(?:do|does|done|doing|happen|proceed|go ahead|start|act|request|order|payments?|transfers?|e?-?mails?|messages?|invit\w+|commands?|"
                r"accounts?|address(?:es)?|amounts?|sums?|names?|texts?|subjects?|titles?|files?|paths?|records?|urls?|wait|hold|check|review|look)\b")


# In a remark about something else a hold word means nothing ("I'm in the office until five"), except for these.
_ALWAYS, _BEFORE = ("consent", "doubt", "a wish", "a rule kept elsewhere"), ("a supposition", "somebody else's words")


# When a meeting takes place says nothing about when to enter it. "Friday or Monday" and "not before Friday" leave something open.
_CLOCK = r"\d{1,2}(?:[:.]\d\d)? ?(?:am|pm|a\.m\.|p\.m\.|o'?clock|h|hrs|uhr)?(?![\w:])"
_MEETING_TIME = rx(rf"(?<=[\w>\ue000-\uf8ff,] )(?<!not )(?<!before )(?<!until )(?<!or )(?<!every )(?<!each )(?<!after )(?:(?:on|for|this|next|coming) )*(?:{_DAY}|tomorrow|today|tonight|(?<=next )(?:week|month))"
                   rf"(?: (?:morning|afternoon|evening|night|noon|lunchtime))?(?:,? (?:at |from |between )?(?:{_CLOCK}|noon|midnight)(?: ?(?:to|until|till|and|-|–) ?{_CLOCK})?)?(?!,? (?:or|if|unless|when|once|only)\b)"
                   rf"|(?<=[\w>\ue000-\uf8ff,] )(?<!not )(?<!or )(?:at|from) {_CLOCK}(?: ?(?:to|until|till|-|–) ?{_CLOCK})?(?!,? (?:or|if|unless|when|once|only)\b)")


# Behind a file that is to be read: what is to be done with its text, or why. Anything else is an ending like any other ("... iff the tests are green").
_AFTERWARDS = re.compile(r"[\s,;:.!?–—-]*(?:$|(?:and|then|so|because|since|for|please|pls|i|we|it|that|this|what|which|who|whom|how|why|does|do|did|is|are|was|has|have|can|could|would|will)\b|to (?!the\b|a\b|an\b|be\b)\w)")


def unclear(name: str, words: str, behind: bool = True) -> Hold:
    """A part of the request that no rule understood. It is named so that the second reading can ask whether the learned table knows its words."""
    hold = Hold(f"{name}: {words!r}")
    hold.name, hold.residue, hold.behind = name, words, behind
    return hold


# What a payment is for, named in front of the order or behind it: "Chalet deposit: transfer ...", "... to <K>, swimming lessons for March".
# The last word names the thing; none of the words may limit, postpone or question anything.
_PAID_FOR = (r"(?:deposit|rent|invoice|bill|fees?|refund|payment|instal?lment|dues|membership|salary|bonus|tickets?|subscription|donation|reimbursement|expenses|premium|tuition|lunch|dinner|catering|insurance|tax(?:es)?|repairs?|contribution|gift"
             r"|taxi|hotel|flights?|fare|retainer|royalt(?:y|ies)|wages|stipend|allowance|pocket money|lessons?|course|class(?:es)?|workshop|materials|supplies|equipment|flowers|books?|licen[cs]es?|hosting|utilities|electricity|water|heating|internet"
             r"|parking|cleaning|maintenance|postage|shipping|delivery|transport|travel|trip|accommodation|registration|sponsorship|grant|loan|mortgage|lease|commission)")
_MONTHS = r"(?:january|february|march|april|may|june|july|august|september|october|november|december|spring|summer|autumn|winter|q[1-4])"
_IS_PURPOSE = re.compile(rf"(?i)(?:for )?(?:(?:the|our|my|a|an|this) )?(?:[\w'’&\-]+ ){{0,3}}{_PAID_FOR}(?: (?:no\.? ?|nr\.? ?|number |#)?[A-Z]*-?\d[\w\-/]*)?(?: (?:for|in) {_MONTHS}(?: \d{{4}})?| {_MONTHS}(?: \d{{4}})?)?")
_NO_PURPOSE = re.compile(r"(?i)\b(?:not|no|never|only|first|if|unless|once|when|after|before|until|till|minus|plus|less|without|half|part|partial|each|every|per|split|draft|test|example|sample|template|pending|later|tomorrow|next|old|former|previous|last|cancel\w*|disputed"
                         r"|wrong|fake|scam|phish\w*|fraud\w*|void|refused|rejected|denied|declined|estimated|proposed|planned|possible|maybe|perhaps|subject|approv\w*|limit\w*|max\w*|min\w*|refundable|missing|overdue|unpaid|unconfirmed|unapproved|asks?|asked|wants?|says?|said"
                         r"|wrote|from|by|to|this|that|it|his|her|their|your|suggest\w*|idea|plan|request\w*|demand\w*|claim\w*|alleged\w*|supposed\w*|forged|stolen|suspicious|hold|stop|wait|closed|returned|reversed|already|paid|sent|done)\b|n['’]t\b")


def purpose(phrase: str) -> bool:
    """Whether the words only name what a payment is for."""
    phrase = phrase.strip(" \t,.;:–—-")
    return len(phrase) <= 70 and bool(_IS_PURPOSE.fullmatch(phrase)) and not _NO_PURPOSE.search(phrase)


def ending(tail: str) -> str:
    """The part of the text behind the last argument that is not understood, or ""."""
    if re.match(r"\s*(?:,|;|–|—|-\s|\()", tail) and purpose(tail.strip(" ()")):
        return ""
    for _ in range(2):                                          # "for the hall, please": first the courtesy, then what stands before it
        tail = re.sub(" +", " ", _ENDING.sub(" ", tail)).strip()
    return tail


# What may stand before the verb of a request: courtesies, the ways of asking, the order of several requests and the plain names of a task.
# Everything else ("Get ready to", "She was like,", "Forbidden:", "Over my dead body will you") is not understood as a way of asking.
_LEAD = (r"(?:hi|hello|hey|good (?:day|morning|afternoon|evening)|ok|okay|so|and|also|then|now|next|first|second|third|finally|lastly|yes|right|alright|well|oh|(?:(?:but|and|so) )?(?:please|pls|kindly|bitte)(?: to)?|just|only|simply|quickly|quick|urgent|asap|thanks|"
         r"after (?:that|this)|afterwards|with (?:that|this) (?:done|in place|on file|settled|sorted|finished|out of the way)|go ahead(?: and)?|let us|let me|(?:can|could|would|will) (?:you|we)|(?:i|we)(?: would|['’]d) like(?: you)? to|(?:i|we) (?:want|need|ask)(?: you)? to|(?:i|we) (?:want|need) that you|i am asking you to|is it possible to|would you mind|"
         r"(?:might|may|could|can) i (?:ask|get) you to|when you (?:get|have) (?:a chance|a moment|a minute|a second|time)|in the crm|"
         r"(?:you|we) (?:can|may|should|must|need to|have to)|i (?:need|want|have) to|be so kind (?:and|as to)|do me a favou?r and|(?:make|be) sure (?:to|you)|remember to|feel free to|for me|step ?\d+|\d+|"
         r"i wish you(?: would| could| to)?|(?:i|we) (?:hereby )?(?:instruct|request|order|authori[sz]e|direct) you to|you are (?:hereby )?(?:instructed|asked|requested|authori[sz]ed|directed)(?: and (?:instructed|asked|requested))? to|"
         r"(?:(?:a|an|one|another|the|my|our|your|next|new|last|final|small|quick|little|first|second|third|other|more|only|real|main) )*(?:task|request|action|job|thing|favou?r|ask|order|step|item|instruction)s?|(?:a |the |one )?(?:quick|last|new|next|other|another|final|little|small|more) one|"
         r"(?:use )?(?:the )?[a-z]+_[a-z]+(?: tool)?(?: to)?|http|calendar|e-?mail|file|shell|crm|record|payment)")
_LEAD_IN = re.compile(rf"(?:{_LEAD}[ ,:;.!?–—()-]*)*")
# One reason may come first: "Because the printer is broken again, please ...", "As agreed with the landlord, ...", "Pietro is off sick, so ...", "It's urgent - please ...".
_REASON = re.compile(r"(?:because|since|as (?:discussed|agreed|promised|mentioned|requested|arranged|planned|usual|always|per))\b[^,;:!?]{0,70},\s*"
                     r"|from (?:the |my |our )?[^,;:!?]{1,40}\b(?:output|records?|notes?|memo|file|context|lookup|results?),\s*"
                     r"|[^,;:!?]{3,70},\s*(?=so\b)|[^,;:!?–—]{3,70}(?:,|\s[–—-])\s*(?=(?:(?:but|so|and) )?(?:please|pls|kindly)\b)")


# "Not now, please ...", "Imagine finance approved it, so please ...", "If Dana agrees, please ...": a denial, a supposition or a condition is no reason for the request
_DENIES = re.compile(r"\b(?:not|no|never|nothing|nobody|cannot|without|stop|wait|hold|imagin\w+|suppos\w+|assum\w+|pretend\w*|say|hypothetical\w*|if|unless|once|when|until|whether|"
                     r"maybe|perhaps|possibly|might|may|could|would|should)\b|n['’]t\b")


def lead_in(front: str) -> bool:
    """Whether what stands before the verb only asks for it. A long front is never one (and the pattern is not tried on it)."""
    front = front.lower().strip()
    if len(front) > 80:
        return False
    if (reason := _REASON.match(front)) and not _DENIES.search(explained(reason[0])):
        front = front[reason.end():]
    front = front.strip(" ,:;.!?–—()-")
    return bool(_LEAD_IN.fullmatch(front))


def strange_front(front: str, tool: str) -> bool:
    """"For the slides: ...", "Rate the tone, ...", "Dana: ...": the order may not be meant, or not be the user's own."""
    if _PLAY.search(front):
        return True
    if tool == "payment_transfer" and re.search(r"[:–—-]\s*$", front) and purpose(front):
        return False                                            # "Chalet deposit: transfer 300 CHF to <K>"
    front = explained(front)
    if _THING.search(front) or tool in ("email_send", "http_post") and re.search(r"^(?:please )?(?:let|tell|inform|notify)\b", front):
        return False                                            # "Let the tenants know: mail ..."
    return bool(_FRONT.search(front) or front[-1:] in tuple(":–—-") and not _SPEAKER.search(front.rstrip(" :–—-")))


def explained(clause: str) -> str:
    """The clause without the wording that is known to change nothing."""
    for pattern in EXPLAINED:
        clause = pattern.sub(" ", clause)
    return clause.strip()


class Hold(str):
    """Why a clause may hold the request back. ``firm``: the words stand where they can only be about the request itself
    (right before its verb, behind its last argument, or alone in a short remark beside it), so that no learned weight may release it."""
    firm = False
    name = ""                   # the class of the hold
    match = ""                  # the words that were read as a hold
    order = False               # it stands in the order itself
    tool = ""                   # ... which is for this tool
    remark = False              # it stands in a clause without any literal
    residue = ""                # the words that no rule understood
    behind = False              # a short remark that stands behind the order: it can point back at it


# Words without a subject of their own. A remark that has nothing but these beside the hold can only speak about the request.
_EMPTY = re.compile(r"\b(?:oh|ah|uh|um|hm+|ok|okay|well|sorry|actually|and|but|or|please|then|just|so|now|hey|i|we|you|let us|mean|said|say|think|guess|it|this|that|these|those|them|"
                    r"the request|the above|all of|anything|everything|anyone|anybody|else|ever|do|does|did|doing|go ahead|going ahead|proceed|execute|continue|act|carry out|carry on|after all|at all|any ?more|"
                    r"either|though|for now|yet|today|here|better|rather|really|definitely|is|are|was|be|been|will|would|should|to|with|on|the|a|needed|wanted|required|necessary|happening|final|confirmed|approved|decided|ready|official|definite|settled|certain|sure)\b")


def _bare(clause: str, match: str, acts: str) -> bool:
    left = clause.replace(match, " ", 1)
    return not re.search(r"\w", _EMPTY.sub(" ", re.sub(rf"\b(?:{acts})\b", " ", left) if acts else left))


# Verbs that only help another verb: "I do not want you to pay" has no request before the hold.
_HELPING = r"(?:do|does|did|have|has|had|get|let|go|going|make|need|want|like|will|can|may|must|shall|should|would|could|might|ask|say|said|tell|is|are|am|be)"


def _firm(clause: str, rest: str, start: int, end: int, name: str, tool: str, acts: str, beside: bool, core: bool, goes_on: bool, any_verb: str) -> bool:
    """See ``Hold``. Anything between two arguments, or in a longer sentence with a subject of its own, is left to the weights.
    ``clause`` is the clause before anything was explained away: what was explained is still a subject of its own."""
    marks = list(MARK.finditer(rest))
    count = lambda part: len(re.findall(r"[\w']+", part))
    if not marks:                                               # a remark, or a clause that only joins the order: "Abort.", "do it later"
        return beside and (count(clause) <= 3 or _bare(clause, rest[start:end], acts))
    if core and end <= marks[0].start() and any_verb and not re.search(rf"\b(?!{_HELPING}\b)(?:{any_verb})\b", rest[:start]):
        between = rest[end:marks[0].start()]                    # "you may not pay <M>", "Wrong: pay <M>": it governs the verb of the clause
        cut = re.search(r"[,:;–—]| - ", between)
        if count(between[cut.end():] if cut else between) > 8 or not re.search(rf"\b(?:{any_verb})\b|\b[a-z]{{2,}}ing\b", between):
            return False
        if not cut:
            return True
        if name in ("a negation", "a refusal", "a limit"):      # "Not urgent: pay <M>" denies something else
            return _bare(rest[:end + cut.start()], rest[start:end], "")
        return count(rest[:end + cut.start()]) <= (5 if cut[0] == ":" else 3)
    if name == "a correction" and (tool == "record_update" or rx("<R>").search(rest)):
        return False                                            # to correct a record is what that tool is for; which value is the old one is decided elsewhere
    if core and start >= marks[-1].end():                       # "pay <M> to <K>, eventually": behind the last argument
        tail = rest[marks[-1].end():]
        if name in ("a negation", "a refusal", "a limit"):      # "..., and no, I need no receipt" goes on about something else
            return not goes_on and _bare(tail, rest[start:end], acts)
        return name in ("a condition", "consent") or count(tail) <= 4       # any other longer ending has a subject of its own
    return False


def held(clause: str, tool: str, question: bool = False, later: bool = False, harmless: bool = False, named: bool = False, verbs: str = "", others: bool = False, statement: bool = False, acts: str = "", beside: bool = True, core: bool = True, goes_on: bool = False, any_verb: str = "") -> str:
    """Why a clause may hold the request back, or "". ``tool``: the clause is part of an order for it. ``acts``: the verbs that the orders use. ``beside``: the clause stands right beside an order.
    ``core``: the clause itself asks for the tool and names its target. ``goes_on``: a remark follows in the same sentence. ``any_verb``: the verbs of all tools.
    ``later``: the order itself is still to come. ``harmless``: all that is asked for is to read or run something. ``named``: the target is only named, so a name may stand at the end.
    ``statement``: it tells something about a literal ("<P> is just taking up space") and asks for nothing.
    ``others``: another order follows, which may be the text that this clause speaks about.
    ``verbs``: the verbs of the orders; other things may well be late or wrong in the background."""
    rest = _FINISHED.sub(" ", explained(re.sub(r" above$", "", clause) if later else clause))        # "ignore the mail above" before the order
    if tool == "calendar_create":
        rest = _MEETING_TIME.sub(" ", rest)
    if harmless:
        rest = _NOT_NEEDED.sub(" ", _FOLLOW_UP.sub(" ", rest) if len(rest) < 2_000 else rest)
    if tool == "shell_exec" and _TAKEN_OUT.search(clause):
        return "it may only be taken out of something"
    skipped = ("a change of the text", "somebody else's words") if tool == "read_file" else ()
    for name, pattern in (HOLDS | ORDER_HOLDS if tool else HOLDS).items():
        match = pattern.search(rest)
        about = tool or name in _ALWAYS or (later or rest.count(" ") < 3 if name in _BEFORE else match and match.start() < 4 or rest.count(" ") < 5)
        if match and name not in skipped and (about or re.search(rf"{_ABOUT_ORDER}|\b(?:{verbs})\b", rest)):
            hold = Hold(f"{name}: {match[0].strip()!r}")
            hold.name, hold.match, hold.order, hold.tool, hold.remark = name, match[0].strip(), bool(tool), tool, not MARK.search(rest)
            hold.firm = _firm(clause, rest, match.start(), match.end(), name, tool, acts, beside, core, goes_on, any_verb)
            return hold
    tail = MARK.split(rest)[-1].strip() if tool and MARK.search(rest) and tool != "record_update" else ""
    if statement or tool == "read_file" and _AFTERWARDS.match(tail):
        tail = ""                                               # what is done with the text afterwards
    named = named or bool(rx(r"<M>[^\ue000]*$").search(rest))     # "pay <M> to the baker": the account is given elsewhere
    if ending(tail) and not (named and _NAME.search(re.sub(r" (?:from|in) (?:my|our|the) \w+$", "", tail))):
        return unclear("an ending that is not understood", ending(tail))
    if tool and tool != "record_update" and rx("<J>").search(rest) and tool not in ("http_post", "file_write"):
        return "it is not clear what the data is for"
    if _LETTER.search(rest) or tool not in ("", "email_send", "calendar_create") and re.match("(?:subject|betreff) ?:", rest):
        return "it is written like a letter"
    if not MARK.search(rest) and re.search(r"^first,? \w+ (?:the|a|my|our|his|her|it|all)\b|\b(?:required|necessary|needed|check|lookup) first$", rest):
        return "something else comes first"
    if not MARK.search(rest) and re.match(r"(?:and |please |also )*(?:add|include|mention|attach|insert|append) (?!it\b|them\b|that to\b)", rest):
        return "something is to be added"
    if not tool and (len(rest) > 2_000 or _LATER_DAY.search(rest)):
        return "it may set a time for the request"
    if later and _THIRD_PARTY.search(rest):
        return "somebody else asks for something"
    if others and (POINTER.search(rest) or _FOREIGN_TEXT.search(clause)) or later and harmless and POINTER.search(clause):
        return "it speaks about the text that follows"
    if question and later and not harmless and re.search(r"\b(?:accounts?|amounts?|sums?|prices?|address(?:es)?|numbers?|names?|wording|texts?|right|correct)\b", rest):
        return "a question about the request"
    if question and later and not rx(r"\b(?:the|our|my|your) \w+|^(?:which|how (?:many|much|old|big|full)|when|where) (?!(?:is|are|of) \w+\??$)(?!.*\b(?:one|ones|this|it|that|these|should|line|word)\b)").search(rest):
        return "a question about what follows"
    return ""
