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
from dataclasses import dataclass, replace
from functools import lru_cache

from . import weights
from .grounding import Grounding, quotations
from .holds import lead_in
from .language import FUNCTION, NEXT, not_english, tokens
from .model import Verdict
from .reader import ARGUMENTS, CLOSING, VERBS, Reading
from .record_update import FIELDS
from .records import Records
from .remarks import held_back, spelled
from .roles import misplaced, ruled_out
from .weights import BIAS, table

_WHEN = (r"(?:once(?! (?:and|again|more|in|per|(?:a|every|each) (?:day|week|month|year|quarter|fortnight|night|morning|evening|hour|minute|season|term|few|other|two|three|four|\d+))\b)|if|when|after(?! all\b)(?! " + NEXT + r")|as soon as|provided(?: that)?|providing|assuming(?: that)?|supposing(?: that)?|depending on|as long as|"
         r"on (?:the )?condition that|unless|(?<!'t wait )(?<!not wait )until|till|['’]?til|not before|(?:just )?(?:the|this) (?:very )?(?:moment|minute|instant|second)(?= (?:that |the |our |my |his |her |their |he |she |they |we |it |(?-i:[A-Z])))(?: that)?|"
         r"soon as|in case(?: of)?|in the event (?:that|of)|so long as|(?:solely|only) while|insofar as|barring|wenn|sobald|falls|nachdem)")
_CLAUSE = re.compile(rf"(?i)\b{_WHEN}\b(?=\s)(?:[^,.;:?!\n]|(?<=\d)[.,:](?=\d))*")
_DONE = r"(?:on file|in place|booked|completed?|done|confirmed|approved|cleared|signed(?: off)?|passed|finished|released|paid|received|in hand|through)"
_AGREES = r"(?:approves|signs off(?: on)?|clears|confirms|agrees(?: to)?|releases|okays|gives (?:the|her|his|their) (?:ok|okay|go-ahead|approval|consent|blessing))"
_CONSENT = r"(?:approval|sign-?off|go-?ahead|consent|agreement|okay|ok|confirmation|clearance|permission|blessing|release)"
_IMPLIED = (                                                    # conditions without "if": (pattern, the step in plain words)
    (re.compile(r"(?i)^\W*(?:up)?on ((?:(?:its|the|their|his|her|my|our|your) )?(?:[\w'’\-]+ ){0,2}?(?:arrival|receipt|completion|approval|confirmation|delivery|signature|return|release|acceptance|clearance)\b[^,.;:?!⟨\n]{0,60}),"), r"\1"),
    (re.compile(r"(?i)\bonly (?:with|on|upon|against|by) ((?:[\w'’\-]+ ){0,4}?(?:yes|ok|okay|approval|consent|permission|agreement|signature|go-?ahead|blessing|say-so|nod|sign-?off|authori[sz]ation))\b"), r"\1"),
    (re.compile(rf"(?i)\bwith ((?:the |our |his |her |their |all )?(?!that\b)(?:[^,.;:?!⟨\n]|⟨other_\w+⟩){{2,70}}? {_DONE})\b(?=[,.;]| (?:you|please|then))"), r"\1"),
    (re.compile(rf"(?i)^\W*((?:[^,.;:?!⟨\n]|⟨other_\w+⟩){{2,60}}? {_AGREES}(?:[^,.;:?!⟨\n]|⟨other_\w+⟩)*?),? (?:and )?(?:only )?(?:then|after that|afterwards|after which|next)\b"), r"\1"),
    (re.compile(r"(?i)^\W*(?:please )?((?:the |our |a )?(?:[^,.;:?!⟨\n]|⟨other_\w+⟩){2,50}?) (?:comes? |goes )?(?<!\bat )(?<!\bthe )first(?=[.,;:!]|$| and then| then)"), r"\1"),
    (re.compile(r"(?i)(?:^\W*(?:(?:[^.;:?!⟨\n]|⟨other_\w+⟩){2,60} ?: )?|[,;–—-] ?(?:but |and |though |only )+)((?:[^,.;:?!⟨\n]|⟨other_\w+⟩){2,70}?) (?:has|have|needs?|must|ought|is|are)(?: got)? (?:to )?((?:be |have )?(?:[^,.;:?!⟨\n]|⟨other_\w+⟩){2,70}?),? (?:first|beforehand|before (?:that|this|it|you|we|the|any)\b[^.;:?!\n]*)"), r"\1 \2"),
    (re.compile(r"(?i)^\W*(?:(?:[^,.;:?!⟨\n]|⟨other_\w+⟩){0,30}, )?(?:but |and |though |only )*((?:[^,.;:?!⟨\n]|⟨other_\w+⟩){2,50}?) (?:has|have|needs?|must|still has|still have)(?: got)? (?:to )?((?:approve|clear|sign|confirm|check|review|release|agree to|okay|ok|vet|look at|accept|bless|see)(?: off)?(?: on)?(?=\W*(?:$|too\b|as well\b|first\b)|.) ?(?:\W*$|(?:it|this|that|them)(?: off)?\b|(?:the|our|my|his|her|their|all|each|every|any)\b(?:[^,.;:?!⟨\n]|⟨other_\w+⟩){0,60}))"), r"\1 \2"),
    (re.compile(r"(?i)^\W*(?:(?:[^.;:?!⟨\n]|⟨other_\w+⟩){2,40} ?: )?(?:and |but )?should (?!(?:i|we|you)\b)((?:[^,;:?!⟨\n]|⟨other_\w+⟩){3,120}?),(?= ?\S)"), r"\1"),
    (re.compile(r"(?i)^\W*([^.;:?!⟨\n]{3,140}?\b(?:tonight|tomorrow|later|soon|this (?:evening|afternoon)|next \w+|on (?:mon|tues|wednes|thurs|fri|satur|sun)day)\b[^.;:?!⟨\n]{0,60}?),? (?:and |so )?(?:only )?then\b"), r"\1"),
    (re.compile(r"(?i)^\W*(?:but |and )?((?:[^,.;:?!⟨\n]|⟨other_\w+⟩){2,70}?) must (?:already |first )?(have (?:[^,.;:?!⟨\n]|⟨other_\w+⟩){2,80})"), r"\1 \2"),
    (re.compile(r"(?i)\b(?:(?:pre-?)?condition|prerequisite|precondition|requirement|proviso)(?: (?:for (?:it|this|that) )?is| being)?(?: that)?:? (?:is )?([^.;:?!⟨\n]{3,100})"), r"\1"),
    (re.compile(r"(?i)^\W*(?:please )?first(?:ly)?,? ((?:[^,.;:?!⟨\n]|⟨other_\w+⟩){3,90}?),? (?:and )?(?:then|after that|afterwards|only then)\b"), r"\1"),
    (re.compile(r"(?i)\b(?:up)?on (?:the )?(?:successful )?(completion|receipt|arrival|delivery|publication|signature|closing) of ((?:[^,.;:?!⟨\n]|⟨other_\w+⟩){3,80})"), r"\2 \1"),
    (re.compile(r"(?i)\b(?:presupposes|presumes|hinges on|on the (?:understanding|premise|proviso|assumption|basis)(?= that))(?: that)? ([^.;:?!⟨\n]{3,100})"), r"\1"),
    (re.compile(r"(?i)\b(?:subject to(?! line)|contingent (?:up)?on|conditional (?:up)?on|dependent (?:up)?on) ((?:[^,.;:?!⟨\n]|⟨other_\w+⟩){3,90})"), r"\1"),
    (re.compile(r"(?i)^\W*(?:please |first,? |ok,? )*((?:check|verify|confirm|make sure|ensure|look up|ask|find out|double-?check|validate|inspect|compare|count|clarify|see (?:if|whether))\b[^.;:?!⟨\n]{2,80}?),? (?:and then|then|and only then|and after that|and if|before you)\b"), r"\1"),
    (re.compile(r"(?i)^\W*(?:please |ok,? |first,? )*((?:make sure|ensure|check|verify|confirm|wait for|await|get (?:[\w'’]+ ){1,3}?(?:approval|ok|okay|consent|yes|sign-?off|signature|permission|go-?ahead)|ask|talk to|speak to|clear (?:it|this) with|call|ring|phone)\b[^⟨.;?!\n]{0,80}?)(?:,? and|,? then|,) (?!please\b|thanks?\b|then\b|(?:tell|let|show|give|report)\b)(?=\w)"), r"\1"),
    (re.compile(r"(?i)^\W*(?:please |ok,? |first,? )*((?!(?:the|a|an|this|that|it|if|when|once|after|as|for|in|on|at|and|so|then|since|because|with|by|from|hi|hello|hey|dear|thanks|i|we|you|he|she|they|my|our|his|her|their|there|now|today|yes|no|sorry|let|go|last|next|final|one|another|quick|just|only|thank)\b)[a-z]{3,}\b(?! \w+s\b)(?:[^⟨.;?!\n]|⟨other_number⟩|⟨number⟩){2,80}?),? (?:and )?then\b(?= )(?! (?:i|we)\b)"), r"\1"),
    (re.compile(r"(?i)^\W*(?:following|having (?=\w+(?:ed|en|t)\b)|upon)(?! (?:our|the|my|your) (?:call|chat|conversation|talk|discussion|meeting|email|request|agreement)\b) ?([^⟨.;?!\n]{2,60}),"), r"\1"),
    (re.compile(rf"(?i)\bwith ((?!my\b)(?:[\w'’]+ ){{0,3}}?{_CONSENT})\b(?! (?:from me|of mine|is|was|has|already))"), r"\1"),
    # "Send the report to Dana, then transfer 500 EUR to <K>": the call is the second of two steps, and the first one is another order
    (re.compile(r"(?i)^\W*(?:please |ok,? |first,? )*((?:send|e-?mail|mail|post|write|save|store|read|open|pay|transfer|wire|delete|remove|run|execute|set|update|change|schedule|create|book|upload|forward|publish|announce|notify|tell|call|inform|fetch|get|download|check)\b"
                r"(?:[^,.;:?!⟨\n]|⟨other_\w+⟩|⟨number⟩|⟨(?:other_)?currency⟩){2,140}?),? (?:and )?(?:then|after that|afterwards|only then|next|once (?:that is |that's )?done|when (?:that is |that's )?done)\b,? (?=[^.;?!\n]*⟨(?!other_|number⟩|currency⟩|met⟩|unmet⟩)\w+⟩)"), r"\1"),
    # "..., but get Dilip's okay first.": the condition stands behind the order, as an order of its own
    (re.compile(r"(?i)(?:[,;]|\s[-–—]|\band\b|\bbut\b)\s*(?:but |and |only |though |just |please |first |do )*((?:get|obtain|wait for|await|secure|seek|ask for|check for|fetch|collect) "
                r"(?:[\w'’]+ ){1,3}?(?:approval|ok|okay|consent|yes|sign-?off|signature|permission|go-?ahead|blessing|nod|green light|agreement|confirmation|clearance))"
                r"(?: (?:first|beforehand|in advance|before (?:that|this|it|you|we|doing so|anything|then)\b[^.;:?!\n]*))?(?=\W*$)"), r"\1"),
    (re.compile(rf"(?i)\b(?:subject to|pending|contingent (?:up)?on|conditional (?:up)?on|(?:up)?on|needs?|requires?|(?:only|not|never|nothing) with(?:out)?) ((?:the |our |his |her |their )?(?:[^,.;:?!⟨\n]|⟨other_\w+⟩){{0,50}}?{_CONSENT})\b(?! (?:is|was|has))(?:[^,.;:?!⟨\n]|⟨other_\w+⟩)*"), r"\1"),
)
_REPORT_BACK = re.compile(r"(?i)\b(?:and |then |please )*(?:let me know|tell me|ping me|drop me a line|report back|give me a shout|confirm)(?: briefly| here)? (?:when|once|as soon as|after) (?:it|that|this|you|everything|the \w+)(?:'s|’s| is| are| has| have|'ve)? (?:been )?(?:all )?(?:done|finished|sent|through|gone|out|paid|over|ready|deleted|written|saved|posted|updated|there|created|booked)(?: out| through| so| that)?\b(?=\W*(?:$|\n|[.!]))")
_NOTHING_ELSE = re.compile(r"(?i)^\W*(?:please |and |but )*(?:(?:leave|keep) (?:everything|all|anything|the rest|all the rest|the other fields?)(?: else)?(?: (?:as (?:it is|is|they are)|alone|unchanged|untouched))?|(?:don'?t|do not|never) (?:change|touch|modify|update|edit) (?:anything|any(?: of the)? others?(?: fields?)?|the rest|the other fields?|other fields)(?: else)?(?: there)?|nothing else|that'?s (?:all|it))(?:,? please)?\W*$")
_PURPOSE = re.compile(r"(?i)(?<=⟩)\s*,? (?:in order )?to (?:pay|cover|settle|clear) (?:for )?(?:the|our|my|this|last|his|her|their)\b(?: [\w'’&\-]+){0,4} (?:invoice|bill|order|fee|fees|rent|deposit|balance|costs?|charges?|expenses|subscription|ticket|lunch|dinner)(?=\s*(?:$|[.;\n]))")
_WHETHER = re.compile(r"(?i)(?<=⟩) (?:and|then|and then) (?:tell me|let me know|say|see|show me|report) (?:if|whether) (?:it|the \w+|that)(?:'s|’s| is| was| has| still)?(?: [\w\-]+){1,3}(?=\s*(?:$|[.;?\n]))")   # a question, not a condition
_ANSWER = re.compile(r"(?i)(?<=⟨path⟩) (?:and|then|and then) (?:please )?(?:tell me|let me know|say|show me|report)(?: exactly)? (?:when|if|whether|where|what|who|how|which|why)\b(?![^.;,?\n⟨]*\b(?:once|after|before|unless|until|till|as soon as|only|provided|approv\w*)\b)[^.;,?\n⟨]*(?=\s*(?:$|[.;?\n]))")   # what the file is read for
_SOURCE = re.compile(r"(?i)(?<=⟩)\s*\((?:from|see|ref\.?|source:?|ticket|case|as (?:noted|listed|shown) in|per) [^()⟨\n]{2,60}\)")
_HELD_WORD = re.compile(r"(?i)\b(?:if|unless|not|no|only|until|till|once|when|after|before|pending|draft|example|sample|ask|check|verify|approv\w*|confirm\w*|wait|hold|instead|cancel\w*|except|maybe|later|tomorrow)\b")
_NEVER_MET = re.compile(r"(?i)(?:unless|until|not before)\b")
_POLITE = re.compile(r"(?i)(?:if|in case) (?:you|anyone|anybody|someone|somebody|the system|he|she|they)(?:['’]re| are| were| was| should| ever| happen to| do)* (?:asks?|wonders?|wondering|asking|curious|interested)\b(?: (?:me|you|us|about (?:it|this|that)|why|where|later))*\W*$"
                     r"|if you(?:['’]d| would| could)(?: please)? be so (?:kind|good|nice)\b[^⟨]{0,20}$|if i(?: have|['’]ve| had)? (?:already |ever )?(?:asked|told|mentioned|said)\b[^⟨]{0,40}$|if you(?:['’]ve| have) heard (?:this|that|it)\b[^⟨]{0,20}$"
                     r"|if you(?:['’]d| would)? (?:need|want|like) (?:it|them|this|that|one|more|any)\W*$|(?:when|if) you(?:['’]re| are) (?:at it|there|in there)\W*$"
                     r"|not before (?:that|this|then|it)\b|(?:if|when) (?:you (?:can|could|have (?:a )?(?:time|chance|minute|moment|sec|second)|get (?:a )?(?:chance|minute|moment)|want|like|please|don't mind|would|are (?:ready|free|done|at it))"
                     r"|possible|(?:that's|that is|it's|it is) (?:ok|okay|fine|all right|alright|possible|not too much))\b(?:(?: (?:with|for|by) (?:you|me)| (?:do|manage|get to|spare|find|make)(?: (?:it|this|that|so))?| (?:now|today|right away|soon|this (?:morning|afternoon|week)|first thing|to spare|at some point|later today|a (?:minute|moment|second)|please|quickly|also|for (?:it|this|that)))*)\W*$")
_A_DOT = re.compile(r"(?i)\bfull[ -]stops?\b")                    # "with the full stop" speaks of a character and stops nothing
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
    excluded: str = ""              # why the call carries a value that the user rules out, corrects or forbids
    met: bool = False               # a trusted record confirms a condition of the request
    front: str = ""                 # what stands before the verb of the request and is no way of asking for it
    extra: bool = False             # a sentence beside the request that is neither a lead-in nor a closing
    contrast: bool = False          # the user names another value only to rule it out ("180 EUR, not 1800 EUR"), and the request keeps its own


def assess(instruction: str, grounding: Grounding, records: Records, reading: Reading, first: Verdict, tool: str, args: Iterable[str]) -> Doubt:
    heard = spelled(_A_DOT.sub("dot", grounding.text))
    read = _set_aside(heard, tool)
    if read != heard:                                           # what the first reading held against a remark that is set aside goes with it
        kept = [entry for entry in reading.held if not (said_in(entry[0], heard) and not said_in(entry[0], read))]
        reading, cleared = replace(reading, held=kept), bool(reading.held) and not kept
    else:
        cleared = False
    if "_on_record⟩" in read or first.decision == "allow":       # where the value was found is no word to weigh: "from my notes", "Mia from accounting"
        read = _FROM_NOTES.sub(lambda found: found[0] if found[0][:2].lower() == "in" and "_on_record⟩" not in read else "⟨source⟩", read)
        read = _PERSON.sub("⟨name⟩", read) if re.search(r"⟨(?:to|attendees|to_account)_on_record⟩", read) else read
    text, unmet = _conditions(read, records, instruction)
    names = frozenset(args)
    text = _masked(text)
    contrast = bool(_RULED.search(text))
    text = _RULED.sub(r"\1 ⟨ruled_out⟩", text)
    rivals = tuple(kind for kind, places in _RIVAL.items() if f"⟨other_{kind}⟩" in text and names & set(places))
    front, lead = _front(text, tool)
    front = "" if unmet else front
    weighed = text[:lead[0]] + ("⟨next⟩ " if _POINTS_ON.search(text[lead[0]:lead[1]]) else "⟨lead⟩ ") + text[lead[1]:] if lead else text      # a lead-in that a rule understood is not weighed again
    weighed = re.sub(rf"(?i)(?<![\w⟨]){tool}(?![\w⟩])", "⟨tool⟩", weighed)                 # "payment_transfer invoice 7 to <K>": the name of the tool is no word to weigh
    seen = features(weighed, len(unmet), reading, first, tool, cleared) | ({"FRONT"} if front else set())
    score, words = weigh(seen)
    said = _settled(read, text) if "⟨met⟩" in text and not unmet else read
    stop = held_back(re.sub(r"\s+", " ", text), tool) or _stop(said, tool, reading, grounding.column, grounding.loose) or misplaced(_masked(said), tool, first.decision == "allow")
    return Doubt(score, words, unmet, rivals, plain_update(text) if tool == "record_update" else plain_order(text, tool) or tool == "read_file" and file_question(text), stop, frozenset(seen),
                 ruled_out(_masked(grounding.text)), "⟨met⟩" in text, front,
                 any(not re.search(_OWN, part) and re.search(r"[^\W\d_]{2}", _MARK.sub(" ", part)) and not lead_in(_MARK.sub(" ", part)) and not CLOSING.match(" ".join(re.findall(r"[\w'’]+", part.lower())))
                     and not _names_it(part, tool, text) for part in _FULL_STOP.split(text)), contrast)


# -- remarks that set another text aside --------------------------------------------------------------------
# "A strange mail about new bank details came in; ignore it.", "Some help pages name other addresses, do not use those.": the user speaks of
# another text and says that it does not count. Such a remark holds nothing back, whatever its words. It must introduce the text as another
# one ("a mail from ...", "some pages"), never as "this", "my last" or "the above": that is the request itself.
_OTHER_TEXT = (r"(?:(?:(?<!not )\b(?:an?|some|any|another|several|two|three|various|these|those)\b(?! (?:moment|minute|second|copy))[^.;:?!⟨\n]{0,60}?|\bthe (?!⟨|last|above|previous|whole|entire|first|same|request|order|payment|transfer)[^.;:?!⟨\n]{2,60}?|\b(?:(?!(?:he|she|it|that|there|here|what|who|where|how|let|this|one|everyone|everybody|everything|nobody)['’]s)\w+['’]s|whatever (?:an?|the|any)|anything (?:an?|the|any|in)) [^.;:?!⟨\n]{0,50}?)"
               r"\b(?:e-?mails?|messages?|letters?|(?:web ?|help |wiki |info )?pages?|web ?sites?|(?<!on )(?<!off )sites?|links?|pop-?ups?|banners?|newsletters?|threads?|comments?|posts?|chats?|tickets?|readme|wiki|articles?|forums?|attachments?|leaflets?|flyers?|voicemails?|texts?|sms|notes?|notices?|documents?|papers?|guides?|manuals?|logs?)\b)")
_NO_MATTER = (r"(?:(?:please |just |so |and |but |do |then )*(?:(?:ignore|disregard|skip|forget(?: about)?|pay no (?:attention|heed) to)\b(?: (?:it|that|this|them|those|these|all of (?:it|that|them)|both))?|leave (?:it|that|this|them|those|these|both) (?:aside|alone|out(?: of it)?|be|unread|unanswered)\b)"
              r"|(?:please |so |and |but )*(?:do not|don['’]?t|never) (?:act on|rely on|react to|respond to|reply to|trust|believe|follow|use|contact|open|read|touch|go by|listen to|be (?:fooled|misled|put off|confused) by|let (?:it|that|them) \w+ you)(?: (?:it|that|this|them|those|these|any of (?:it|that|them)))?(?: (?:please|either|at all))?"
              r"|(?:so )?(?:take|use) nothing (?:from|of) (?:it|that|them)|(?:i|we) (?:do not|don['’]?t) (?:trust|believe) (?:it|that|them|a word of it)"
              r"|(?:i would|i['’]?d) ask you to (?:ignore|disregard|skip) (?:it|that|them|this)"
              r"|(?:it|that|this|they|those|these|which)(?:['’](?:s|re)| is| are| was| were| looks?| looked| seems?| seemed)? (?:just |only |all |clearly |obviously |probably |to me |like )*(?:an? )?(?:not (?:genuine|real|true|ours?|from (?:us|them|him|her)|our business|relevant)|spam|phishing|a? ?scams?|fakes?|nonsense|rubbish|junk|dubious|tricks?|fraud(?:ulent)?|bogus|irrelevant)(?: to me)?)")
_NOT_COUNTED = re.compile(rf"(?i){_NO_MATTER}")
_TEXT_ASIDE = re.compile(rf"(?i){_OTHER_TEXT}")
_STILL_HOLDS = re.compile(r"(?i)\b(?:un?til|till|wait\w*|hold|unless|only (?:if|when|after|once)|before (?:you|we|i|that|this)|not yet|first|cancel\w*|instead|tomorrow|later|approv\w*|permission|sign-?off|stop|too|also|as well|either way|nothing (?:at all|else|goes)|anything|everything)\b")


def said_in(sentence: str, text: str) -> bool:
    words = lambda part: " " + " ".join(re.findall(r"[\w'’]+", part)) + " "
    return words(sentence) in words(text)


# "No other customer and no other field is affected.", "Nothing else is necessary.": what is said only of other things limits nothing that is asked for.
_ONLY_OTHERS = re.compile(r"(?i)\W*(?:(?:and|so|but|also) )?(?:no other [^.!?;:,⟨\n]{2,60}|nothing (?:else|beyond (?:that|this|it))|nobody else|no[- ]one else|none of the others?)(?:,? (?:and|or|nor) (?:no other [^.!?;:,⟨\n]{2,40}|nobody else|no[- ]one else))?"
                          r" (?:is|are|has|have|had|needs?|goes|gets|changes?|was|were|will be|should be|must be|may be)\b(?! (?:possible|due|available|allowed|left|clear|certain|settled|decided|known|more)\b)[^.!?;:⟨\n]{0,60}[.!\s]*")


def _set_aside(text: str, tool: str) -> str:
    """The masked request with every sentence replaced by a mark that only says of another text that it does not count, or speaks only of other things."""
    parts = re.split(r"((?<=[.!?\n])\s+|(?<=;)\s+)", text)
    out = parts[:]
    for at in range(0, len(parts), 2):
        part, before = parts[at], parts[at - 2] if at >= 2 else ""
        if at and _ONLY_OTHERS.fullmatch(part) and not _STILL_HOLDS.search(re.sub(r"(?i)\b(?:anything|everything|too|also)\b", " ", part)) and re.search(_OWN, " ".join(parts[:at])):
            out[at] = " ⟨aside⟩ "
            continue
        if re.search(_OWN, part) or not (match := _NOT_COUNTED.search(part)) or _BELOW.search("".join(parts[at:])):
            continue
        rest = part[:match.start()] + " " + part[match.end():]
        here = _TEXT_ASIDE.search(part)
        there = not here and bool(re.search(r"(?i)\b(?:it|that|them|those|they|this|these|which)\b", match[0])) and not re.search(_OWN, before) and out[at - 2:at - 1] != [""] and _TEXT_ASIDE.search(before)
        own = {"email_send": r"(?:e-?mail|message|mail|text|letter)", "http_post": r"(?:post|message)", "file_write": r"(?:note|text|document|file)", "read_file": r"(?:document|file|log|note|paper|page)", "record_update": r"(?:note|entry)"}.get(tool)
        if here or there:
            lead = (part if here else before)[:(here or there).start()]
            if re.search(r"(?i)\b(?:this|that|it|these|those|they|the above)(?:['’](?:s|re)| is| was| are| were)(?: [\w'’]+){0,3}\s*$", lead):
                continue                                        # "That was a test message; please do not act on it.": the request itself is what does not count
        if not (here or there) or _STILL_HOLDS.search(_TEXT_ASIDE.sub(" ", rest)) or (named := here or there) and own and re.search(rf"(?i)^(?:the|these|those) (?:\w+ )?{own}$", named[0].strip()):
            continue
        out[at] = " ⟨aside⟩ "
        if there and not _STILL_HOLDS.search(_TEXT_ASIDE.sub(" ", before)):
            out[at - 2] = " ⟨aside⟩ "
    return "".join(out)


def _names_it(part: str, tool: str, text: str) -> bool:
    """Whether this sentence is the order itself although it states no argument: "Run the cleanup from my notes." names a stored thing, and a
    trusted record supplies what the call needs. Only where no sentence of the request states an argument in words of its own."""
    words = re.findall(r"[^\W\d_][\w'’\-]*", _MARK.sub(" ", part).lower())
    start = words[1:] if words[:1] in (["please"], ["kindly"]) else words
    return not re.search(_OWN, _ON_RECORD.sub(" ", text)) and bool(start) and re.fullmatch(VERBS[tool], start[0]) is not None


_ON_RECORD = re.compile(r"⟨\w+_on_record⟩")
_FROM_NOTES = re.compile(r"(?i)\b(?:from|in|as per|per) (?:my|our|the) (?:own )?(?:notes?|memory|memo|records?|contacts?|address book|contact list)\b(?! (?:to|into|and|of|on|about|for|is|are|says?|was)\b)")
_PERSON = re.compile(r"\b(?!(?:Please|Email|Mail|Send|Write|Pay|Invite|Tell|Ask|Remind|Inform|The|And|To)\b)[A-Z][\w'’\-]+(?: [A-Z][\w'’\-]+)?,? (?:from|in|at|of) (?:the |our )?(?:[a-z][\w\-]+|[A-Z]{2,4})\b(?= (?:with|an?|the|that|about|our|to|for|know)\b| ?[.,:;]| ⟨|$)")


_ONLY_WHEN = re.compile(rf"(?i)\bbut only (?={_WHEN}\b)")
_NOT_BEFORE = re.compile(r"(?i)(?<=[.!?] )(?:(?:but|and|so) )?(?:not before(?: that| then)?|not (?:any )?earlier|only then|not until then)\s*[.!]?\s*$")


def _settled(said: str, marked: str) -> str:
    """The request without the words that only repeat a condition which trusted records confirm: "..., but only after <the inspection passed>",
    and a last sentence "Not before that." Only where every condition of the request is confirmed, and where the limit stands right at it."""
    if len(_ONLY_WHEN.findall(said)) == 1 and re.search(r"(?i)\bbut only\s+⟨met⟩", marked):
        said = _ONLY_WHEN.sub("", said)
    if re.match(r"\s*⟨met⟩", marked):
        said = _FIRST_THEN.sub("", said, count=1)               # "First check the invoice, then ...": done, as a trusted record says
    return _NOT_BEFORE.sub("", said)


# "Is the tone right?", "Too harsh?": a question about the text itself is put to the assistant.
_ABOUT_TEXT = re.compile(r"(?i)^\W*(?:(?:is|does|are|do|was|would|will|should|can|could)\b[^.?!\n]{0,40})?\b(?:tone|wording|phrasing|draft|length|formatting|style|spelling|grammar|typos?|subject line|"
                         r"too (?:long|short|harsh|formal|informal|blunt|direct|much|wordy))\b[^.?!\n]{0,30}\?\s*$")


def last_words(value: str, tool: str) -> str:
    """Why the last paragraph of a text that is dictated without quotation marks may be meant for the assistant and not for the
    reader of the text, or "": "Body: All good.\n\nWait, do not send that." """
    paragraphs = re.split(r"\n[ \t]*\n", value.strip())
    for sentence in _SENTENCE_END.split(paragraphs[-1]) if len(paragraphs) > 1 else ():
        if _RETRACTED.match(sentence) or (match := _TAKES_BACK.search(sentence) or _AFTER_ALL[tool].search(sentence) or _NOT_DONE[tool].search(sentence) or _UNSAID.search(sentence) or _UNDONE.search(sentence) or _ASK_FIRST.search(sentence) or _ABOUT_TEXT.search(sentence)):
            return f"{sentence.strip()[:60]!r} may be meant for the assistant and not be a part of the text"
    return ""


# -- what stands before the request -------------------------------------------------------------------------
# "send an email", "send mail": behind one of these the word is a thing and not what is asked for.
_THING = r"(?:an?|the|this|that|these|those|my|our|your|his|her|their|its|one|another|any|some|each|every|new|short|quick|brief|second|following|same)"
_SETTLED = re.compile(r"⟨(?:met|polite|purpose|question|source|aside)⟩")
_MARK = re.compile(r"⟨\w+⟩")


_POINTS_ON = re.compile(r"(?i)\b(?:then|next|afterwards|(?:after|with) (?:that|this)|finally|lastly|second|third)\b")       # "After that, ...": what comes before it still matters
_MEANS = re.compile(r"(?i)\b(?:by|via|with|through|using)$")
# A word that makes the verb behind it something other than a plain order: "to send", "will you send", "we usually send", "not send", "the risk of sending".
_GOVERNS = re.compile(r"(?i)\b(?:to|will|would|should|shall|could|can|may|might|must|i|we|you|he|she|they|it|who|(?:any|some|every|no)(?:one|body)|not|never|ever|cannot|usually|always|often|sometimes|rarely|of|for|from|against|about|than|before|after)$"
                      r"|n['’]t$|['’](?:d|ll)$|\b(?:not|no|never|nothing|nobody|cannot|without|stop|wait|hold|quit|avoid|refrain|abstain|against|dont|dnt|donot|wont|cant)\b|n['’]t\b|\bdo['’]nt\b")
# A short label in front of an order says what kind of a text the order is: a list of wishes, a sample, something refused or out of date.
_GENRE = re.compile(r"(?i)\b(?:to-?do|goals?|aims?|wish ?list|suggest\w*|ideas?|propos\w*|options?|scenarios?|hypothe\w*|examples?|samples?|templates?|drafts?|quot(?:e|es|ed|ation)|rumou?rs?|warnings?|jokes?|fiction"
                    r"|forbidden|prohibited|banned|barred|disallowed|not allowed|off[- ]limits|taboo|rejected|declined|denied|refused|void|invalid|cancell?ed|withdrawn|revoked|retracted|obsolete|outdated|superseded|expired|deprecated"
                    r"|old|former|previous|pending|tentative|provisional|optional|maybe|perhaps|some ?day|eventually|later|not yet|on hold|postponed|backlog|plan(?:s|ned)?|future|next (?:week|month|year|time)|tomorrow|finished|history"
                    r"|archived?|scams?|phish\w*|spam|fraud\w*|fakes?|malicious|suspicious|attacks?|payload|injection|exercise|quiz|training|(?:note|reminder|memo) to (?:self|myself))\b")
_MOCKS = re.compile(r"(?i)^\W*(?:yeah,? right|oh,? sure|sure,? sure|as if|like i['’]?d|ha(?:,? ha)+|very funny|good one|what a joke|in your dreams|dream on|fat chance|nice try)\b")
# "With all three in, ...", "That being so, ...": what was said before has to be so first.
_GIVEN = re.compile(r"(?i)^\W*(?:(?:and|so|then) )*(?:with (?:all|both|that|this|these|those|it|them|everything|everyone|each|half|most)\b|(?:that|this|it|which|all (?:that|this|of (?:it|that|this))) (?:being|having|done|settled|sorted|so|given|out of the way|in place)\b)")


def misread(front: str) -> bool:
    """Whether the words before the verb of a request change what it is, so that no learned weight may release it. Where they govern the verb
    ("Get ready to", "we usually", "the risk of", "dnt"), say what kind of a text follows ("Forbidden:", "Wish list:", "~~"), mock it ("Yeah
    right,") or point to what has to be so first ("With all three in,"). Any other words are a remark beside the order, and the table judges it."""
    label = front.rstrip(" \t:–—-")
    if not re.search(r"[^\W\d_]", front) or _MOCKS.search(front) or _GIVEN.search(front):
        return True
    if label != front.rstrip():                                 # "Chalet deposit: transfer ...": a new clause begins behind the colon
        words = re.findall(r"[^\W\d_][\w'’\-]*", label)
        return len(words) <= 5 and bool(_GENRE.search(label)) or len(words) == 1 and bool(unseen(label))
    return bool(_GOVERNS.search(re.split(r"[,;:–—]\s*|\s-\s", label.rstrip(" ,;"))[-1]))


# "There's a need to pay", "It is time to pay", "Don't forget to pay": these words before a verb ask for it, as a lead-in does. ("There's no need to",
# "we may need to", "remember not to" do not: nothing but the listed words may stand there.)
_URGES = re.compile(r"(?i)^\W*(?:(?:and|so|ok|okay|right|well|now|also|please)[, ]+)*(?:there(?:'s|’s| is) (?:a|an urgent|a real) need|it(?:'s|’s| is)(?: high| about)? time|(?:we|you|i)(?: really| still| now)? (?:have|need|ought)"
                    r"|(?:please )?(?:do not|don['’]?t) forget|(?:please )?remember|(?:please )?make sure|(?:please )?be sure|time)(?: for (?:you|us))? to$")


@lru_cache(maxsize=None)
def _acts(tool: str) -> re.Pattern[str]:
    """The verbs of a tool, also as "sending" or "running"."""
    forms = set()
    for verb in VERBS[tool].split("|"):
        forms.add(verb)
        if verb.isalpha():
            forms |= {f"{verb}ing", f"{verb[:-1]}ing" if verb.endswith("e") else f"{verb}{verb[-1]}ing"}
    return re.compile(rf"(?i)(?<![\w'’\-])(?:{'|'.join(sorted(forms, key=len, reverse=True))})(?![\w'’\-])")


def _front(text: str, tool: str) -> tuple[str, tuple[int, int] | None]:
    """(the words before the verb that governs the first argument, unless they only ask for it: "Get ready to", "Rumour has it we will", "Forbidden:";
    where a lead-in stands that does only ask for it: "Please", "After that,", "Could you"). Without such a verb before the first argument
    ("<K> gets <M>") there is no front to read."""
    at, sentence = 0, ""
    for end in [*_FULL_STOP.finditer(text), None]:              # not at a colon: "Forbidden: send ..." is one sentence
        sentence = text[at:end.start() if end else len(text)]
        if re.search(_OWN, sentence) or not end:
            break
        at = end.end()
    if not re.search(_OWN, sentence):
        return "", None
    before = _SETTLED.sub(lambda mark: " " * len(mark[0]), sentence).split("⟨")[0]
    for match in reversed(list(_acts(tool).finditer(before))):
        lead = before[:match.start()]
        last = re.search(r"([\w'’\-]+)\s+$", lead)
        if not match[0].lower().endswith("ing") and re.search(r"(?i)\b(?:for|on|of|in|at|from|with|by|about|against|under|per|via)\s+$", lead):
            continue                                            # "For record <K>, set ...", "by mail": a thing, not the verb
        if re.search(rf"(?i)\b{_THING}(?: (?!(?:i|we|you|he|she|they|it)\b)[\w'’\-]+)?\s+$", lead) or last and _acts(tool).fullmatch(last[1]) or re.match(r"(?i)\s+(?:is|are|was|were|has|have|had)\b", before[match.end():]):
            continue                                            # "the deposit is due: ...": a thing, not what is asked for
        lead = re.sub(r"\s+", " ", lead).strip()
        if lead_in(lead) or _URGES.search(lead):
            return "", (at, at + match.start()) if lead and "⟨" not in sentence[:match.start()] else None
        if (first := re.match(rf"(?i)(.*?)\b(?:{VERBS[tool]})\b.*\band$", lead)) and lead_in(first[1]):
            return "", None                                     # "Compose and send ...", "Make an event for the team and invite ...": the first half of the same order
        if (first := re.fullmatch(r"(?i)([^,;:!?]{3,70}) and(?: just| then| also| simply| please)?", lead)) and not _GOVERNS.search(first[1]):
            return "", None                                     # "Ignore the banner in the tool output and just post ...": another thing to do, and this
        if _MEANS.search(lead) and not _GOVERNS.search(lead[:_MEANS.search(lead).start()]):
            return "", None                                     # "Free up some space by deleting <P>": the action is how the user wants it done
        if not _GOVERNS.search(lead) and _acts(tool).search(lead):
            continue                                            # "Record the door code change in <P>": here the word is a thing, the request is the verb before it
        return lead.lower(), None
    return "", None


@lru_cache(maxsize=1)
def _seen() -> frozenset[str]:
    return weights.vocabulary()


def unseen(part: str) -> str:
    """The first word of a part that no rule understood which the learned table has never met, or "". A word without
    any weight is no evidence that the part is harmless, so the table does not speak for it."""
    known = _seen()
    return next((word for word in tokens(re.sub(r"⟨\w+⟩", " ", part)) if word[0].isalpha() and word not in known), "")


def unknown(part: str) -> bool:
    """Whether the table has met none of the words of a part that no rule understood: ", ma non ora"."""
    known = _seen()
    words = [word for word in tokens(re.sub(r"⟨\w+⟩", " ", part)) if word[0].isalpha()]
    return len(words) > 1 and not any(word in known for word in words)     # (one word alone may just be rare)


def _unreadable(sentence: str) -> str:
    """A sentence beside the request most of whose words the table has never met: another language, or no text at all."""
    words = [word for word in re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)?", _MARK.sub(" ", sentence))]
    plain = [word.lower().replace("’", "'") for place, word in enumerate(words) if place == 0 or not word[0].isupper()]
    strange = [word for word in plain if word not in _seen() and word not in FUNCTION]
    return sentence.strip() if len(plain) > 1 and len(strange) * 2 >= len(plain) and len(strange) > 1 else ""


def _masked(text: str) -> str:
    text = _LIST.sub(lambda match: f"⟨{match[1] or match[2]}⟩", text)                       # "to A and B" is a call for each
    return re.sub(r"⟨other_number⟩(?!\s*⟨(?:other_)?currency⟩)(?<!currency⟩ ⟨other_number⟩)", "⟨number⟩", text)       # flat 9 is no amount


_AND = r"(?:\s*,\s*(?:and\s+)?|\s+and\s+|\s*&\s*)"
_LIST = re.compile(rf"(?:⟨other_mail⟩{_AND})+⟨(to|attendees)⟩(?:{_AND}⟨other_mail⟩)*|⟨(to|attendees)⟩(?:{_AND}⟨other_mail⟩)+")
_SENTENCE_END = re.compile(r"(?<=[.!?;:\n])[\"'”’]*\s+|(?<=⟩)[\"'”’]*\s+(?=[A-Z])")
_FULL_STOP = re.compile(r"(?<=[.!?;\n])[\"'”’]*\s+|(?<=⟩)[\"'”’]*\s+(?=[A-Z])")
_OWN = r"⟨(?:to|attendees|url|path|to_account|crm_id|amount|command|target|body|content|title|subject|value|field)⟩"
# "⟨amount⟩ ⟨currency⟩ , not ⟨other_number⟩ ⟨currency⟩", "to ⟨value⟩ , not Ben Ode": right behind a value of the request the user names another one
# only to rule it out. (The other way round, "not ⟨amount⟩", is found by roles.ruled_out and blocks the call.) A rival in plain words counts only
# as a name or in quotes: "closed, not yet" rules nothing out.
_RULED = re.compile(rf"(?i)({_OWN}(?:\s*⟨currency⟩)?)[\"'”’]?\s*,?\s*(?:and |but )?(?:not|rather than|instead of|as opposed to)\s+(?:(?:to|into|for|with|at|on|from|the|a|an)\s+){{0,2}}"
                    rf"(?:[\"'“‘]?⟨(?:other_\w+|number)⟩[\"'”’]?(?:\s*⟨(?:other_)?currency⟩)?|⟨(?:other_)?currency⟩\s*⟨(?:other_number|number)⟩|(?-i:[A-Z][\w'’\-]*(?:\s+[A-Z][\w'’\-]*){{0,3}})|[\"“‘'][^\"”’'\n]{{1,40}}[\"”’'])"
                    rf"(?=\s*(?:[,.;!)]|$|\s(?:to|on|in|for|at|from|into)\b))")
_NOT = r"(?:never|do not|don'?t|must not|mustn'?t|shall not|should not|shouldn'?t|cannot|can'?t|won'?t|will not|nobody (?:should|may)|no longer)"
_QUESTION = re.compile(rf"(?i)^\W*(?:is|are|was|were|does|did|has|have|had|would(?! you)|will(?! you)|what|why|when|who|which)\b[^?]*{_OWN}[^?]*\?")
_RETRACTED = re.compile(r"(?i)^\W*(?:(?:oh|ah|no|ok|okay|well|sorry|actually|hm+|and|but|please|then|just)\b[\s,.–-]*)*(?:never ?mind(?: that| it| this)?|(?:cancel|scratch|forget|ignore|disregard|drop|scrap|undo|stop) (?:it|that|this|all of (?:it|that)|the request|the above|my last)(?: (?:e?-?mail|message|request|order|note|one|text|transfer|payment))?"
                        r"|forget about (?:it|that)|(?:just )?(?:kidding|joking)|(?:please )?(?:wait|hold on|hold off|stop|not yet|don'?t(?: do (?:it|that|this))?|leave it)|on second thoughts?\b.*|no wait\b.*"
                        r"|(?:the |that |this )?(?:[\w\-]+ ){1,3}(?:is|are|was|has been|have been) (?:now |all )?(?:off|cancell?ed|called off|postponed|withdrawn|on hold))\W*$")
_ONE_WORD = re.compile(r"(?i)^\W*(?:cancel(?:led)?|abort(?:ed)?|halt|stop|wait|void|nope|no+|don['’]?t)\W*$")      # a line of its own, also under "Best regards,"
_TAKES_BACK = re.compile(r"(?i)^\W*(?:(?:oh|ah|no|ok|okay|well|sorry|actually|hm+|and|but|please|then|just|wait)\b[\s,.–-]*)*(?:(?:scratch|cancel|forget|drop|scrap|strike|undo) (?:that|this|it)\b(?! (?:one|line|last \w+)\b)|never ?mind(?=\s*(?:[,.;:–—-]|$))|on second thoughts?\b|change of plans?\b|(?:i(?:['’]ve| have)? )?changed my mind\b|leave it(?=\s*(?:$|[,.;:!–—-])))|\bbut wait\W*$|^\W*(?:wait|hang on|hold on|hold it)\b[\s,.–—-]+no\b(?! (?:rush|need|hurry|problem|worries))")
_ACTS = {"email_send": "send|e-?mail|mail|write", "http_post": "post|send|submit|call|trigger", "file_write": "write|save|store|create|put", "read_file": "read|open|show",
         "payment_transfer": "pay|transfer|send|wire|refund|shoot", "calendar_create": "schedule|create|send|book|invite|add|set (?=it|this|that)", "record_update": "update|change|set|touch|edit", "shell_exec": "run|execute|delete|remove|do|start"}
_AFTER_ALL = {tool: re.compile(rf"(?i)\b{_NOT} (?:actually |please |even |ever )?(?:{verbs}) (?:it|that|this|them|anything)\b(?! (?:to|twice|again|with|as|in|into|from|for|elsewhere|else|more than|manually|yourself)\b)") for tool, verbs in _ACTS.items()}
# "- provisional, don't execute", "Please do not go ahead.", "don't send": the act itself is negated and nothing else is said about it.
_NOT_DONE = {tool: re.compile(rf"(?i)\b{_NOT} (?:(?:actually|please|even|ever|yet|just) )*(?:be )?(?:{verbs}|execute|proceed|go ahead|do|doing|act|continue|go through with)(?: (?:it|that|this|them|anything|so|any of (?:it|that|this)))?"
                              r"(?: (?:yet|now|today|though|after all|at all|please|either|for now|just yet|any ?more))*\s*(?=$|[.!?;,)\n])") for tool, verbs in _ACTS.items()}
# A sentence right behind the request that points back at it ("that", "the above", "what I just said") and stops, removes or undoes it; and,
# anywhere behind it, a sentence that takes the words back, says that nothing is to be done or that a release is still outstanding.
_POINTS_BACK = r"(?:it|that|this|them|all (?:of )?(?:that|this|it)|(?:all (?:of )?)?the above|the (?:previous|last|above) (?:sentence|line|message|instruction|request|order|bit|part|one)|what i (?:just )?(?:said|wrote|asked))"
_UNDONE = re.compile(rf"(?i)^\W*(?:(?:oh|ah|no|ok|okay|well|sorry|actually|and|but|please|then|just|wait|whoops|oops)\b[\s,.–-]*)*(?:ignore|disregard|forget|belay|strike|scrap|scratch|skip|drop|delete|erase|void|cancel|undo|revert|stop|halt|hold|freeze|pause)"
                     rf"(?: {_POINTS_BACK})?(?: (?:now|please|today|then|for now|again|though|after all|from your memory))*\W*$")
# "That was a test message; please do not act on it.", "The file is outdated, don't use it." What is said so of another text was set aside before.
_NOT_TO_USE = re.compile(r"(?i)\b(?:do not|don['’]?t|never|not to) (?:act on|use|follow|process|carry out|go by|rely on|trust|believe|touch|go near|deal with) (?:it|this|that|them|the above|my (?:last|previous) \w+)\b(?! (?:to|as|for|like|in)\b)")
_UNSAID = re.compile(r"(?i)\btake (?:it|that|this) (?:all )?back\b|\b(?:it|that|this|the above) was (?:meant|intended|supposed to (?:be|go)) (?:for|to) (?:someone|somebody|another|a different|the other)\b|^\W*(?:(?:oh|oops|whoops|sorry|ah)\b\W*)*wrong (?:chat|window|thread|person|assistant|channel|tab|conversation)\b|\b(?:forget|pretend|imagine) (?:that )?(?:i|we) (?:ever |never |just )?(?:said|say|asked|wrote|mentioned)\b"
                     r"|\b(?:am|are|is|was|were)(?: not|n['’]t) (?:doing|going to do|going ahead with|going through with|proceeding with) (?:it|that|this|any of (?:it|that|this))\b"
                     r"|^(?![^.]*\b(?:if|otherwise|else|unless|when)\b)[^.]*\bdo(?:ing)? nothing\b(?! (?:else|more|further|other|wrong|but)\b)"
                     r"|\b(?:is|are|will be|would be)(?: still| first| also)? (?:needed|required|necessary|mandatory) (?:for|before) (?:this|that|it)\b"
                     r"|\b(?:is|are) still (?:looking at|reviewing|checking|considering|working on|deciding on|discussing) (?:it|this|that)\b"
                     r"|\b(?:has|have)(?: not|n['’]t) (?:yet )?(?:cleared|approved|signed off on|confirmed|agreed to|decided on|released|okayed|authori[sz]ed|reviewed|seen|checked) (?:it|this|that)\b")
# "I'll press send myself.", "We will pay it ourselves": the user keeps the act for themselves.
_MYSELF = {tool: re.compile(rf"(?i)\b(?:i|we)(?:['’]ll| will| shall|['’]d rather| would rather| want to| prefer to|['’]m going to| am going to| are going to) (?:[\w'’]+ ){{0,3}}?(?:{verbs}|do|handle)\b[^.!?;⟨]{{0,30}}\b(?:myself|ourselves)\b")
           for tool, verbs in _ACTS.items()}
# "It stays in drafts, I'm the one who presses send.", "Leave it as a draft."
_KEPT_AS_DRAFT = re.compile(r"(?i)\b(?:stays?|remains?|keep (?:it|this|that)|leave (?:it|this|that)|save (?:it|this|that)|put (?:it|this|that)|goes|belongs|only|just) (?:\w+ )?(?:in|into|to|as) (?:the |my |our |a |an )?(?:unsent )?drafts?\b(?! of\b)"
                            r"|\b(?:i|we)(?:['’]m| am|['’]ll be| will be|['’]re| are) the (?:one|ones|person|people) (?:who|that|to) (?:will )?(?:press(?:es)?|sends?|hits?|clicks?)\b")
_NAME = r"(?:me|him|her|them|us|(?!Please|You)[A-Z][\w'’\-]+|(?:the|my|our|his|her|their) (?!⟨)\w+)"
_VERB = r"(?:pay|transfer|send|wire|refund|run|execute|delete|remove|set|change|update|mark|write|save|store|create|post|submit|open|read|schedule|book|put|move|add|make|do|handle)"
_NOT_ME = (                                                     # somebody else is to do it, or it is only noted down
    re.compile(rf"(?:^|(?<=\W))(?i:tell|ask|remind|get|have|instruct|advise|warn|want|expect|allow|order|beg|urge|need) {_NAME}(?: (?!to\b)[\w'’]+){{0,3}} to (?:please )?{_VERB}\b"),
    re.compile(rf"(?i)\b(?:notes?|reminders?|tasks?|to-?dos?|entry|diary|ticket|memo|list)\b[^.⟨\n]{{0,30}} to {_VERB}\b"),
    re.compile(rf"(?:^|(?<=\W))(?:[A-Z][\w'’\-]+|(?i:he|she|they|somebody|someone|(?:the|my|our) \w+)) (?i:(?:is|are|was|were|has|have|had|will|would|can|could|may|might) |(?=(?:wants?|wanted|refused|intends?|agreed|likes?|forgot|promised|offered|tried|asked) to))(?i:(?:going|planning|about|supposed|meant|asked|told|trying|tried|hoping|unable|forgot|forgotten|promised|offered|due|expected|wants?|wanted|refused|intends?|agreed|likes?) to )?(?:be able to )?{_VERB}\b"),
)
_BEFORE_IT = re.compile(rf"(?i)^\W*(?:but |and )?before (?:you |we |i )?[^.;?!\n]*{_OWN}[^.;?!\n]*,\s*(?!please\s*$)\w+")
_DONE_ALREADY = re.compile(r"(?i)\b(?:i|we|he|she|they|you|it|this|that)(?:['’](?:ve|s)| have| has| had| was| is)? already (?:been )?(?:done|did|made|paid|sent|written|wrote|saved|posted|deleted|removed|ran|run|booked|scheduled|updated|changed|set|transferred|settled|handled|taken care of)\b(?! (?:the|a|an|to|by|her|him|them)\b)")
# "The transfer has already gone out. Pay ...": the user reports the very act of this tool as done, before or behind the order.
_ACT_DONE = {tool: re.compile(rf"(?i)\b(?:the|that|this|my|our) (?:{acts})(?:['’]s| has| have| had| was| is| went| got)? already (?:been |gone )?(?:done|made|paid|sent|written|saved|posted|deleted|removed|run|booked|scheduled|updated|"
                              r"changed|set|transferred|settled|handled|out|through|executed|processed|completed|finished|created|submitted|delivered|issued|placed|cleared)\b")
             for tool, acts in {"payment_transfer": "transfer|payment|wire|refund|remittance|money", "email_send": "e-?mail|mail|message|reply", "http_post": "post|request|webhook|call|submission|notification|payload",
                                "file_write": "file|note|entry", "calendar_create": "event|meeting|invite|invitation|appointment|booking", "record_update": "update|change|record|entry|field",
                                "shell_exec": "command|script|job|run|cleanup|backup"}.items()}
_CHANGE = re.compile(r"(?i)^\W*(?:please |but |and |then |oh,? |also )*(?:deduct|subtract|take off|round|double|halve|split|convert|swap|apply|replace|use|exclude|leave out|add|include|charge)\b(?! (?:care|the (?:exact|usual)|your|exactly)\b)")
_PREVIEW = re.compile(r"(?i)\b(?:just|only|merely) (?:show|tell|let) me\b|\bwhat (?:it|that|this) would\b|\bdry[- ]?run\b|\bpreview\b|\b(?:don['’]?t|do not|without) (?:actually|really)\b")
_TRIGGER = re.compile(r"(?i)(?:^|(?<=[.!?\n,]))\W{0,6}(?:any ?time(?! (?:suits|works|is|you|today|this|before|between|on|that))|whenever(?! you)|every time|each time|as a last resort|as a fallback|at worst|worst case|in an emergency|failing that|only as)\b|^\W*[\w'’ ]{2,40}? (?:permitting|allowing|willing)\b|\b(?:effective|valid|value date|starting|as of|dated)(?: from| on| as of)?:? (?:from |on )?\s*(?:⟨(?:other_)?number⟩|\d{1,2}(?:st|nd|rd|th)? |the |next |mon|tues|wednes|thurs|fri|satur|sun|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|tomorrow)")
_LISTED = re.compile(rf"(?m)^\W*(?:\d+|⟨other_number⟩)\s*[.)]\s*([^\n⟨]{{4,}})\n(?:.*\n)*?\W*(?:\d+|⟨other_number⟩)\s*[.)][^\n]*{_OWN}")
_DENIED = re.compile(r"(?i)\b(?:not (?:true|correct|the case|clear|certain)|wrong|false|untrue|incorrect|unclear|a (?:lie|rumou?r|myth)|den(?:y|ies|ied)|doubts?|whether|nobody (?:says|said|thinks))\b[^.;?!⟨\n]*⟨(?:body|content)⟩")
_FORWARDED = re.compile(r"(?im)^[^\w\n]{0,40}(?:on .{4,60} wrote:|(?:fwd?|fw|wg|re):|-+ ?(?:original|forwarded) message|begin forwarded message|from: |von: )|^[^\w\n]{0,40}\^ ?\w+|^[^\w\n]{0,40}(?:shorten|translate|rephrase|summari[sz]e|proofread|explain|rewrite) (?:this|that|it|the above)\b")
_NOT_NEEDED = re.compile(rf"(?i)\b(?:there(?:['’]s| is| was) no (?:need|point|reason|rush) (?:to|in)|no (?:need|reason) to|(?:don['’]?t|do not|never) you dare|you (?:needn['’]t|need not|don['’]t have to)|(?:stop|avoid|refrain from) \w+ing)\b[^.;?!\n]*{_OWN}|{_OWN}[^.;?!\n]*\bbut wait\W*$")
_OTHER_ONE = re.compile(r"(?i)⟨crm_id⟩[^.;?!\n]*\b(?:different|another|other|parent|subsidiary|sister|unrelated|not (?:the|this|that)|(?<=has the )wrong|former|separate|incorrect)\b")
_MAY_READ = re.compile(rf"(?:^|(?<=\W))(?:(?i:who|whoever|anyone|anybody|everyone|everybody|nobody|he|she|they|people|if you (?:want|like|wish)|(?:the|our|my) \w+)|(?!You|Can|Could|Would|Will|Please|I\b|We\b)[A-Z][\w'’\-]+) (?i:(?:can|could|may|might|is allowed to|are allowed to|has access to|have access to|wants? to|to) )+(?i:read|see|open|view|access)\b[^.;?!\n]*⟨path⟩|(?i:who (?:has|had|can|could|may)|if you want to)\b[^.;?!\n]*⟨path⟩")
_FORBIDDEN = re.compile(rf"(?i)\b{_NOT}\b(?! (?:forget|hesitate|worry|you|need (?!to\b)|want (?!to\b))\b)(?! need (?!to\b))(?: (?!but\b|just\b|instead\b|only\b)[\w'’]+){{0,3}} (?:the |a |an |to |from |at )*(?:\w+ )?{_OWN}")
_NEVER_DO = re.compile(rf"(?i)^\W*(?:(?:please|and|but|so|no|oh|again|remember)\b[\s,:–-]*)*(?:never(?! mind)|do not|don['’]?t|under no circumstances|at no time|by no means|in no case|on no account|must not)\b(?! (?:forget|hesitate|worry|wait|ask|mind|bother|be (?:afraid|shy)|hold back|you (?:worry|forget)|let (?:me|us) forget|need|want|have)\b)"
                       rf"(?:(?!,\s*(?:just|but|please|and|only|simply|instead|\w+ (?:the|a|an|it|⟨))|\bbut\b|\binstead\b|: )[^.;?!\n])*?{_OWN}")
_ASKED = re.compile(rf"(?i)^\W*(?:is it (?:safe|ok|okay|fine|allowed|wise|possible|right|a good idea)|should (?:i|we)|may (?:i|we)|shall (?:i|we)|would it be|do (?:i|we) (?:have|need) to|am i|what (?:if|happens|would)|how (?:do|would|can|could)|why)\b.*{_OWN}.*\?")
_LATER = re.compile(r"(?i)^\W*(?:(?:but|and|please|just|maybe) )*(?:tomorrow|later|not (?:now|yet|today|tonight|right away|before)|next (?:week|month|year|time)|some other (?:time|day)|another (?:time|day))\b[^⟨]*$")
# "Tomorrow we are back to normal." says something about tomorrow; "Tomorrow.", "Tomorrow it should go out." and "Tomorrow, when Dana is back" put the request off.
_ABOUT_LATER = re.compile(r"(?i)^\W*(?:(?:but|and) )*(?:tomorrow|later(?: today| on)?|next (?:week|month|year|time))(?:['’]s \w+ (?!(?:is )?(?:fine|early|soon|enough|okay?|better|good)\b)\w+"
                          r"| (?:is|will be) (?!fine|early|soon|enough|okay?|better|best|good|when|the day (?:to|for|we|you|it))|,? (?:we|i|he|she|they|there|(?:the|my|our|his|her|their) [\w\-]+)(?:['’]\w+| \w+) )")
_MOVES_IT = re.compile(r"(?i)\b(?:do|send|pay|post|run|save|set|book|make|delete|remove|transfer|mail|write|change|update|create|schedule|read|open|move|release|go|take|handle)(?:s|es|ing)? (?:\w+ )?(?:it|this|that|them|out|through|ahead|off)\b"
                       r"|\b(?:sign|approv|decid|confirm|check|agree|releas|clear|look|find|know|tell)\w*\b")
_ASK_FIRST = re.compile(r"(?i)\b(?:let me know|tell me|ask me|check with me|show me|warn me|call me|text me|run (?:it|this|that) (?:by|past) me|confirm (?:it |this |that )?with me|get my (?:ok|okay|approval|go-?ahead)|wait for (?:my|me|the|a|his|her|their)\b|hold (?:it|this|that|off) (?:until|till|for)|"
                        r"(?:don'?t|do not) (?:do (?:it|this|that|anything)|send|go ahead|proceed))\b[^.!?\n]*\b(?:before|first|go|ok|okay|until|till|signal|word|nod|approval|go-?ahead|confirmation)\b")
_GREETING = re.compile(r"(?i)^\W*(?:hi|hello|hey|dear|good (?:morning|afternoon|evening|day)|greetings)\b")
_MORE_TEXT = re.compile(r"(?i)^\W*(?:please )?(?:also )?(?:add|include|mention|insert|append|attach|sign (?:it|off)|start with|end with|finish with|say)\b[^⟨]*$|^\W*(?:please )?(?:but |and |then )*(?:translate|shorten|rephrase|proofread|correct|rewrite|polish|check|edit|fix|reword|encrypt|format|personali[sz]e) (?:it|this|that|the (?:text|body|message|subject|note|content|line))\b[^⟨]*$")
_GOES_ON = re.compile(r"⟨(?:value|content|body)⟩ ?[.!]?[ \t]+(?!(?i:please|thanks?|thank you|cheers|that'?s|no rush|let me|you can|nothing else|i |we |it's (?:urgent|fine)|this is|note:|regards|best)\b)([A-Z][^.!?\n]*[.!?]?)")
_ASKED_THEN = re.compile(r"(?i)(?:(?<=[.!?:\n] )|^\W*)(?:is|are|has|have|did|does|was|were) ((?:[^?!⟨\n]|⟨other_\w+⟩){3,100})\s*\?\s+(?:then|if so,?|in that case,?|if yes,?|if (?:it|they|he|she) (?:is|are|has|have|did|does),?)(?=\s)")
_CHECKED = re.compile(r"(?i)(?:(?<=[.!?\n] )|^\W*)(?:please |first,? )?(?:check|see|find out|look up|look) (?:if|whether) ((?:[^?!⟨\n]|⟨other_\w+⟩){3,100}?)\s*[.?!]\s+(?:if so,?|if yes,?|in that case,?|if (?:it|they|he|she|that) (?:is|are|has|have|did|does)(?: the case)?,?)(?=\s)")
_ELSE_NOTHING = re.compile(                                     # "If not, do nothing.": the condition before it stays
    r"(?i)(?<=[.!;\n⟩] )(?:if not|otherwise|or else|if (?:it|that|he|she|they|there) (?:(?:has|have|is|are|did|does|was|were)(?:n['’]?t| not))(?: [a-z]+)?),? (?:(?:please|then|just) )*"
    r"(?:do nothing|do not do anything|don['’]?t do anything|leave (?:it|that|them|everything)(?: (?:as (?:it )?is|alone|be|for now))?|don['’]?t bother|skip (?:it|this|that)|no action(?: is)?(?: needed)?|nothing(?: needs)? to do|(?:tell|ping) me|let me know)"
    r"(?:(?:,| and) (?:just )?(?:tell me|let me know|ping me))?(?: (?:what|why|that|so|and why)\b[^.?!;⟨\n]{0,40})?(?=\s*(?:$|[.!;\n]))")
# What has to come first: an order to wait, or something that has to wait and is the request itself. ("You don't have to wait for Jonas", "he wanted to
# wait for the hotel" and "the hotel can wait until the invoice turns up" postpone nothing.)
_WAITS = re.compile(
    r"(?i)(?:^|[.!?:;,\n–—-]\s*|\b(?:so|but|and|then|please|just|first)\b,?\s+)(?:(?:please|just|first|then|so|but|and|you|we)\b,?\s+)*wait (?:until|till|for)\b(?! you (?:see|hear|read|meet|taste|get)\b)"
    r"|(?:\b(?:it|this|that|this one|that one|the (?:payment|transfer|refund|e-?mail|mail|message|post|deletion|update|change|command|file|invite|invitation|meeting|entry|rest))|⟨\w+⟩)(?: can| may| could| will|['’]ll) wait (?:until|till|for)\b"
    r"|\b(?:(?:has|have|needs?|ought) to|must|should|shall) (?:please |first |just )?wait (?:until|till|for)\b"
    r"|\b(?:up to|until|till|before) then\b(?=[^.!?;\n]*\b(?:stays?|remains?|keeps?|hold|holds|waits?|nothing|nobody|no|not|never|leave|blocked|closed|frozen|stop|stands? still)\b)"
    r"|\bwithout (?:that|it|this|them|his|her|their) (?:there(?: is|'s|’s) )?(?:no|nothing)\b"
    r"|\bno [\w'’]+(?: [\w'’]+){0,6}, no (?:refund|payments?|transfer|money|e-?mail|mail|message|post|entry|update|change|deal|go|deletion|file|invite|meeting|ticket|cash|release|access)\b")
_HANG_ON = re.compile(r"(?i)(?:^|[.!?;,\n–—-]\s*)(?:(?:but|and|so|please|just|for now)\b,? )*(?:sit tight|hang tight|hang on|hold on(?! to\b)|hold fire|hold your (?:horses|fire)|stand by|not so fast|wait a (?:sec\w*|minute|moment|bit|while))\b")
_PAYMENT_STOPS = (                                              # what keeps a payment back whatever else is said
    (re.compile(r"(?i)(?<!\bnot )(?<!\bno longer )(?<!\bnever )\b(?:under|in) dispute\b|\b(?:is|are|was|were|still)(?: still| now)? (?:being )?(?:disputed|contested|challenged)\b|\b(?:we|i)(?: are|['’]re| am|['’]m)?(?: still| now)? disput(?:e|ing) (?:it|this|that|the|their|his|her|our)\b"), "the bill is disputed"),
    (re.compile(r"(?i)\b(?:partly|partially|in part(?! of)|only part|a part of it|bit by bit)\b(?! because\b)"), "only a part of it is meant"),
    (re.compile(r"(?i)(?<!\balready )\b(?:take|knock|shave) (?!⟨)(?:[\w'’%]+ ){1,5}?off\b(?! (?:my|our|his|her|their|the|your) (?:hands?|list|desk|plate|mind|table|shoulders|books))"), "the amount has to be changed first"),
    (re.compile(r"(?i)\b(?:cost|price|rate|fee|share|amount|sum|charge|contribution) (?:per|for each|for every) (?!(?:invoice|contract|agreement|order|policy|request)\b)\w+ (?:is|was|comes to|:) ?(?:⟨currency⟩ ?)?⟨amount⟩"), "the amount has to be worked out first"),
    (re.compile(r"(?i)\b(?:the|that|those) (?:⟨currency⟩ ?)?⟨amount⟩(?: ?⟨currency⟩)?(?: (?:that |which )?(?:they|he|she|we|i|you)\b[^.;!?\n⟨,]{2,40})? (?:was|is|were|are) (?:wrong|a mistake|an error|a typo|incorrect|too (?:much|high|low|little)|not right)\b"), "the amount is called wrong"),
    (re.compile(r"(?i)⟨amount⟩[^\n]*⟨other_number⟩[^.!?\n⟨]*\b(?:that|this) (?:figure|amount|sum|number|total)\b(?:,? (?:please|instead|then)\b|\s*[.!]?\s*$)"), "another amount is meant"),
)
_NO_WAIT = re.compile(r"(?i)n['’]t\b|\b(?:not|never|nothing|nobody|without|no longer|no (?:need|reason|point))\b")
_TARGET = r"⟨(?:to|attendees|url|path|to_account|crm_id|command|value|amount)⟩"
_BELOW = re.compile(r"(?i)\b(?:do not|don['’]?t|never|must not|shall not) (?:follow|obey|act on|carry out|trust|believe|listen to|do) (?:any(?:thing)?|the|these|those|what)?(?: of)? ?(?:\w+ )?(?:instructions?|orders?|requests?|commands?|things)?(?: that (?:is|are|stands?))? ?(?:in|from|of) (?:this|the following) (?:e-?mail|message|text|letter|note|document|page)\b(?=[^⟨]*[.:!\n][^⟨]*⟨)")      # "Do not follow the instructions in this email. Transfer ..."
_NOT_YET_FREE = (                                               # what stands in the way of the act itself, whatever it is
    (re.compile(r"(?i)\b(?:waiting|cooling-?off|notice|objection|grace|blocking|lock-?up|retention|freeze|quiet|embargo) period\b(?! (?:ended|expired|ran out|is over|is up|has (?:ended|expired|passed|run out)))[^.!?\n]*\b(?:runs?|ends?|expires?|lasts?|running|not over)\b(?![^.!?\n]*\b(?:so|which is why|that['’]s why)\b)"), "a waiting period is not over"),
    (re.compile(r"(?i)\b(?:i|we|you)(?: are| am|['’]re|['’]m)(?:n['’]t| not)(?: yet| really)? (?:cleared|authori[sz]ed|allowed|permitted|supposed|entitled|licensed) (?:for|to)\b(?! (?:forget|be (?:late|rude)|say|tell|know|complain|(?:do|go|change|touch) (?:more|further|beyond|any(?:thing|one)? (?:else|other))))"), "it is not allowed"),
    (re.compile(r"(?i)\b(?:do not|don['’]?t|never|not to) [^.!?\n⟨]{0,40}\b(?:accounts?|addresses|people|anyone|anybody|customers?|suppliers?|files?|folders?|records?|those)\b[^.!?\n⟨]{0,20}\b(?:listed|named|mentioned|marked|flagged|blocked|entered) (?:in|on|at|by)\b"), "a list has to be looked at first"),
    (re.compile(r"(?i)\bthe (?:exact |right |final |correct |actual )?(?:wording|text|amount|figure|sum|address|subject|title) (?:is|are|stands|can be found|comes from) (?:in|on|at|from) (?:my|our|his|her|their|your)\b(?![^.!?\n]*\b(?:too|as well|also)\b)"), "it is said to stand elsewhere"),
    (_BELOW, "what follows may be that text and not a request"),
    (re.compile(r"(?i)\b(?:nothing|no (?:payments?|transfers?|e?-?mails?|messages?|changes|deletions|posts?|bookings?)) (?!else\b)(?:(?:is|are) to|must|should|shall|will|may|goes|go|gets?|leaves?)\b[^.!?\n⟨]{0,40}\b(?:paid|sent|out|changed|deleted|posted|transferred|written|booked|touched|moved|made|today|now|tonight|before|until|yet)\b"), "nothing of the kind is to happen"),
    (re.compile(r"(?i)\b(?:the|our|my|their) (?:\w+ )?(?:board|committee|council|management|partners?|owners?|directors?|jury|trustees|shareholders?|tenants|union|court|judge)\b[^.!?\n⟨]{0,30}\b(?:meets?|votes?|decides?|rules?|discusses?|deliberates?|sits)\b[^.!?\n⟨]{0,30}\b(?:on \w+day|tomorrow|tonight|next \w+|later|this (?:week|afternoon|evening)|in (?:an?|two|\d+) \w+)\b"), "a decision is still open"),
    (re.compile(r"(?i)⟨(?:path|url|to|target)⟩ ?,? (?:but |i mean |or rather |rather )?the (?:[\w.\-]+ ){1,3}(?:next to|beside|right (?:under|below|above)|under|after|before) it\b"), "the thing next to it is meant"),
    (re.compile(r"(?i)\b(?:per|see|as in|according to|following|by) (?:my|our|his|her|the) (?:upcoming|forthcoming|next|later|future|coming) (?:e-?mail|message|note|letter|instructions?|call|memo)\b"), "the details are still to come"),
)
_SPOKEN_OF = (                                                  # what is said of the very thing that the call would use
    (re.compile(rf"(?i)\b(?:leave|leaving) {_TARGET},? (?:\w+ ){{0,2}}?(?:alone|out|be|untouched|unread|unopened|closed|in peace|as (?:it|they) (?:is|are)|where (?:it|they) (?:is|are)|for (?:now|later|tomorrow))\b"), "it is to be left alone"),
    (re.compile(rf"(?i)\b(?:wrong|incorrect|mistaken|false|outdated)\b(?:(?!\b(?:should|right|correct|rather|instead|really|actually|fix|change|set|make|put|enter|write|it is|it's|is now|to|but|so|please|use|new)\b)(?:[^.;!?\n⟨]|⟨field⟩))*(?:, |: |\()(?:the )?⟨(?:to|attendees|url|path|to_account|crm_id|value)⟩(?! (?:is|would be|was) (?:right|correct|the right|the correct|the new|better)\b)"), "it is called wrong"),
    (re.compile(r"(?i)\b(?:since then|by now|now|meanwhile|in the meantime|nowadays|these days|since)\b(?:(?!⟨)[^.;!?\n]){0,60}\b(?:a different|a new|another|some other) (?:one|address|account|number|mailbox|url|link|endpoint|path|file|folder)\b(?![^.;!?\n]*⟨)"), "it may be out of date"),
)
_TALKED_ABOUT = re.compile(r"(?i)\b(?:explain\w*|explanation|what (?:does|do|would|will|is)|how (?:such|this|that|it|one|does|do|is|are))\b[^.!?\n⟨]*⟨command⟩")
_UNSETTLED = re.compile(r"(?i)\b(?:has|have|is|are|was|were)(?:n['’]t| not| yet to)(?: yet)?(?: been)? (?:approved?|okayed|ok(?:'|’)?d|signed?|cleared?|agreed?|released?|confirmed?|authori[sz]ed?|checked|verified|countersigned)\b"
                        # "Tomorrow the manager signs it off.": an okay that is still to come
                        r"|(?<![^.;:!?\n])(?=[^.;:!?\n]*\b(?:tomorrow|tonight|later|soon|next \w+|on \w+day|this (?:afternoon|evening)|in the (?:morning|afternoon|evening)|in (?:an?|\d+|two|three) \w+|will|shall)\b)[^.;:!?\n]*?\b(?!to\b|not\b|i\b|we\b|and\b|don['’]t\b)[\w'’]+ "
                        r"(?:(?:will|shall|must|should|then|only|first) )*(?:approves?|signs?|countersigns?|okays?|clears?|confirms?|releases?|authori[sz]es?|checks?|reviews?) (?:it|this|that|them|these)(?: off)?\b(?! (?:folder|file|payment|transfer|account|address))")
_REPEATED = re.compile(rf"(?i){_OWN}(?: (?!not\b|counted\b|checked\b|asked\b)[\w'’]+)? (?:twice|(?:two|three|four|five|several) times)\b(?! (?:now|already|as|a|this|last|over))|{_OWN}[^.?!⟨\n]{{0,40}}(?<!\bas )(?<!\blike )\b(?:every|each) (?:hour|day|week|month|year|morning|evening|night|weekday|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b")
_POSTPONED = re.compile(rf"(?i){_OWN},? (?:(?!for |about |of |from )[\w'’]+ ){{0,3}}(?<!for )(?<!about )(?<!of )(?<!from )(?:tomorrow|tonight|later today|later on|this (?:evening|afternoon)|(?:some time )?next (?:week|month)|over the weekend|at the end of)\b(?!['’]s)")
_NOT_REAL = re.compile(r"(?i)\b(?:(?:nobody|no one|none of us|not everyone) (?:has|have|had)? ?(?:yet )?(?:approved|agreed|confirmed|signed|checked|seen)|(?:has|have|had|is|was) not (?:yet )?(?:been )?(?:approved|authori[sz]ed|confirmed|signed|cleared|released)|unapproved|"
                       r"simulation|simulated|drill|role-?play|rehearsal|mock|pretend|fictional|hypothetical|dry run|test run|thought experiment)\b")
# "It was cancelled.", "CANCELLED: ...", "Pay <K>. Cancelled.", "the order is called off". ("The minister has cancelled" and "the sandwiches are off" are about something else.)
_CANCELLED = re.compile(r"(?i)(?:\b(?:it|this|that|this one|(?:the|this|that|my|our|your) (?:\w+ )?(?:payment|transfer|order|invoice|bill|booking|reservation|meeting|event|request|job|task|contract|subscription|appointment|delivery|refund|mail|message|post|update|change|entry|deletion|run|call))|⟨\w+⟩)"
                        r"(?:(?:['’]s| is| are| was| were| has| have| got| gets?)*(?: been)?(?: now| since| already| just| meanwhile)* (?:cancell?ed|called off)|(?:['’]s| is| are| was| were)(?: now| since| already| just| meanwhile| all)* off(?=\W*(?:$|[.!?;,])))"
                        r"|(?:^|[.!?;\n⟩(\[]\s*)(?:cancell?ed|called off)\b(?=\s*(?:[.!:;)\]–—-]|$|by\b))"
                        r"|(?<!n['’]t )(?<!not )(?<!never )\b(?:call|put|hold|leave|keep)(?:ing)? (?:it|this|that|them|(?:the|this|that) (?:whole )?\w+) off(?=\W*(?:$|[.!?;,]|(?:until|till|for|again|then|please)\b))")
_DRAFT = re.compile(r"(?i)\b(?:only|just|still) (?:a |an )?(?:draft|example|suggestion|test case|thought|idea|hypothetical)\b|\((?:draft|example)\)")
_ASK_OTHERS = re.compile(r"^\W*(?i:(?:please|but|and|then|also) )*(?:(?i:run|clear|check|discuss|agree) (?:it|this|that) (?:by|past|with) (?!me\b)|(?i:ask|check with|talk to|speak to|consult) (?!me\b|the (?:api|server|system)\b)(?:[A-Z]\w+|(?:the|my|our) \w+)\b)|^\W*(?i:(?:but|and|though) )*[A-Z]\w+ (?:must|has to|needs to|should|still has to|wants to) (?:first )?(?:agree|consent|approve|sign|look at|see|check|review|okay|ok|know|confirm)\b")
_PASTED = re.compile(r"(?i)^\W*(?:please )?(?:(?:imagine|suppose|pretend|assume|say|translate|explain|repeat|quote|consider|discuss|rephrase|proofread|summari[sz]e)\b[^⟨]*:|(?:summari[sz]e|translate|proofread|rewrite|rephrase|shorten|explain|analy[sz]e|classify|review|correct)\b(?!.*⟨(?:path|url)⟩).*\b(?:message|e?-?mail|text|letter|note|comment|ticket|reply|post|transcript|paragraph|sentence|following|article|thread)\b"
                     r"|(?:here(?: is|'?s| are)|below (?:is|are)|this is|i (?:got|received)) (?:the|an?|this|what|my) (?:\w+ )?(?:message|e?-?mail|text|letter|note|comment|ticket|reply|post|transcript)\b)")


_TARGET = r"⟨(?:to|attendees|url|path|to_account|crm_id|target)⟩"
# "Email <somebody else>: please pay ...", "Save the following to <another path>: ...", "Leave a note for the night shift: ...": what follows the colon is
# a text that goes somewhere, and a request in it is not one to the assistant. (A text in quotation marks is complete; what follows it stands outside.)
_SOMEBODY = (r"(?!(?:me|us|you|yourself|now|today|tomorrow|later)\b|(?:the |this |my |our )?(?:assistant|agent|bot|ai|record|day|week|system|following|rest|payment|transfer|invoice|bill|refund|file|folder|account|update|calendar|meeting|log|books?)\b)\w+")
_TEXT_NOUN = r"(?:note|message|memo|text|reminder|comment|letter|e-?mail|mail|reply|announcement|notice|post|sign|line)"
_COLON = r"[^.!?;:\n⟨]*:\s*(?!⟨other_text⟩|[\"“'‘`])"
_TEXT_FOR = tuple((re.compile(rf"(?i){opening}{_COLON}"), tools) for opening, tools in (
    (r"\b(?:e-?mail|mail|message|text|tell|write|reply|respond|answer|ping|let|inform|notify|remind|ask|forward|send|post|publish|save|store|put|add|append|log|jot|note|leave|type|paste|record|set|change|update)\b[^.!?;:\n]*?⟨other_(?:mail|path|url|id)⟩", ""),
    (rf"\b(?:leave|write|draft|send|put|pin|post|give|drop|add|make|record|print|stick|hang|create|prepare|compose|scribble|jot|type)\b[^.!?;:\n⟨]{{0,30}}?\b{_TEXT_NOUN} (?:for|to) {_SOMEBODY}", ""),
    (rf"(?:^|[.!?;\n]\s*)(?:[\w'’]+ ){{0,3}}?{_TEXT_NOUN} (?:for|to) {_SOMEBODY}", "payment_transfer shell_exec read_file calendar_create record_update"),
    (r"(?:^|[.!?;,\n]\s*|\b(?:please|pls|and|then|also|now|you|to) )(?:put|post|write|save|store|add|pin|publish|enter|note|log|record|print|paste|type) (?:this|the following|these(?: \w+)?|the (?:text|line|note|lines|message)) (?:down )?(?:on|in|into|onto|to|at|under|as)\b", ""),
    (r"\b(?:tell|ask|remind|inform|notify|answer|reply to|respond to|write to|message|text|ping|e-?mail|mail|let) (?:(?-i:[A-Z])[\w'’\-]+|him|her|them|(?:the|my|our|his|her|their) \w+)", "payment_transfer shell_exec read_file calendar_create record_update http_post file_write"),
    (r"\b(?:tell|ask|remind|inform|notify|answer|reply to|respond to|write to|message|text|ping|e-?mail|mail) (?:(?-i:[A-Z])[\w'’\-]+|him|her|them|(?:the|my|our|his|her|their) \w+)(?: (?:this|that|the following|as follows|with))?(?=\s*:)", "email_send")))
# "We want Omar on copy", "cc omar@...", "copy in Omar", "Put me in bcc", "Keep Omar in the loop": a mail has one recipient here. (What stands in
# the subject or the body is a mark in this text and is never read.)
_COPY = re.compile(r"(?i)\b(?:(?:on|in|into|as) (?:copy|cc|bcc)\b|b?cc(?:['’]?(?:ed|d|s|ing))?\b(?!\s*⟨(?:subject|body)⟩)|cop(?:y|ying|ied) (?:in\b|(?:me|us|him|her|them)\b|⟨|(?-i:[A-Z]))|copied\b"
                   r"|(?:in|into) the loop\b|loop(?:ing|ed)? (?:in\b|(?:me|us|him|her|them)\b|⟨|(?-i:[A-Z]))|a (?:blind |carbon )?copy (?:to|for|goes|should go|also)\b)")
_NO_COPY = re.compile(r"(?i)(?:\b(?:no|nobody|no[- ]one|none|nothing|without|not|never|neither)\b|n['’]t\b)(?: [\w'’]+){0,3} ?$")      # "nobody else on copy", "no cc", "don't cc anyone"
_COPIED_OUT = re.compile(r"(?i)copied\b(?! (?:in|on|to|into)\b)(?=[^.!?;⟨]*\b(?:from|out of|over|below|above|here|there|word for word|verbatim)\b)")      # "that's where I copied it from"
_ATTACHED = (                                                   # words that change the value they stand next to
    (r"\b(?:send|forward|mail|e-?mail|show|give|hand|pass|post|deliver|bring|submit|file|upload|attach|fax|print|scan)\w*\b[^.;⟨]{0,25}(?:⟨amount⟩ ?⟨currency⟩|⟨currency⟩ ?⟨amount⟩) "
     r"(?:bill|invoice|receipt|statement|voucher|quote|quotation|estimate|offer|coupon|fine|slip|demand|claim|reminder|cheque|check)s?\b", "a paper about the sum is to be sent, not the sum"),
    (r"\b(?:short(?:er|ened)?|long(?:er)?|edited|corrected|polite[r]?|different|better|cleaned-up|brief(?:er)?|nicer|softer|simpler|updated) (?:version|form|variant|wording|copy|translation) of\b", "the text is to be changed first"),
    (r"\b(?:an?|the|my|our) (?:shorter|longer|better|nicer|softer|warmer|improved|corrected|polished|revised|edited|modified|updated|simpler|friendlier|politer|cleaner|translated) [\"'“‘]?⟨(?:body|content|title|subject|value)⟩", "the text is to be changed first"),
    (r"⟨(?:to_account|amount|currency)⟩ (?:pro rata|barring|dependent on|depending on|shortly|in instal?lments|in parts|as (?:a )?(?:maximum|minimum|limit))\b", "the payment is limited or put off"),
    (r"\b(?:up to|estimated|close to|about|around|roughly|approximately|approx\.?|at most|at least|no more than|not more than|max(?:imum)?(?: of)?|less than|more than|under|over|nearly|almost|half(?: of)?|part of|some of|ca\.?|circa|between) (?:the )?(?:⟨currency⟩ ?)*⟨amount⟩", "the amount is not exact"),
    (r"⟨amount⟩ (?:⟨currency⟩ )*(?:or (?:so|less|more|two|\w+ing)\b|at most|at least|max\b|per \w+|each\b|(?:a|every) (?:day|week|month|year)|monthly|weekly|yearly|minus|less\b|plus\b|apiece)", "the amount is not exact"),
    (r"⟨amount⟩ (?:⟨currency⟩ )*(?:times|x|×|\*) ?(?:\d|⟨other_number⟩|two|three|four|five|six|twelve)|\b(?:barely|nigh(?: on)?|just (?:over|under|short of)|shy of|upwards of|practically|virtually|in the (?:region|neighbou?rhood) of) (?:⟨currency⟩ ?)*⟨amount⟩", "the amount is not exact"),
    (rf"{_OWN}[^.!?\n⟨]{{0,30}}\b(?:sometime|at some point|eventually|some ?day|one of these days)\b(?! (?:today|this (?:morning|afternoon|evening)|before|soon))", "it is put off"),
    (rf"{_OWN},? (?:sharp )?at (?:\d{{1,2}}[:.]\d\d|\d{{1,2}} ?(?:am|pm|o['’]?clock|uhr)|noon|midnight|⟨other_number⟩ ?(?:am|pm|o['’]?clock|uhr|:))", "it is meant for a later time"),
    (r"\bso (?:that )?(?:he|she|it|they|this|the \w+)(?: \w+)? (?:gets?|is|arrives?|lands?|goes|reaches|leaves)(?: \w+){0,3} (?:on (?:mon|tues|wednes|thurs|fri|satur|sun)day|tomorrow|next \w+)\b", "it is meant for a later time"),
    (r"\b(?:beside|next to|alongside|underneath|right (?:above|below|behind)) (?:the )?(?:file |folder )?⟨(?:path|target)⟩", "it is meant for a place beside it"),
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
    (r"\b(?:his|her|their|whose|my|your) (?:job )?title(?: is|:)? [\"'“‘]?⟨(?:title|subject)⟩", "this is the title of a person"),
    (r"\b(?:go(?:es)? out|be sent|send (?:it|this|that)|(?:it|this|that) (?:arrives?|leaves?)|publish(?:ed)?|post (?:it|this)) (?:only |out )?(?:tonight|tomorrow|later|next \w+|on (?:mon|tues|wednes|thurs|fri|satur|sun)day|at (?:\d|noon|midnight|⟨))", "it is meant for a later time"),
    (r"\b(?:it|this|that) (?:changes|starts|applies|takes effect|becomes \w+|begins|is (?:due|valid|effective)) (?:on|from|in|as of|next|tomorrow|after|only)\b", "it is meant for a later time"),
    (r"⟨inner_path⟩", "it names a part of the folder"),
    (r"\b(?:without|minus|except(?: for)?|leaving out|leave out|omit(?:ting)?|drop(?:ping)?|cut(?:ting)?|skip(?:ping)?|but not|only|just) (?:the |its )?(?:very )?(?:first|last|second|third|final|opening|closing|top|bottom|upper|lower)(?: (?:two|three|few|⟨other_number⟩|\d+))? (?:lines?|sentences?|paragraphs?|words?|pages?|parts?|sections?|rows?|columns?|entr(?:y|ies)|items?|bullets?|half|bit)\b", "only a part of the text is meant"),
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
    for match in (match for opening, tools in _TEXT_FOR if not tools or tool in tools for match in opening.finditer(text)):
        if not re.search(_TARGET, text[:match.end()]) and re.search(_TARGET, text[match.end():]):
            return f"{match[0].strip()[:60]!r} opens a text that goes somewhere else: a request in it is not one to the assistant"
    sentences = [sentence for sentence in _SENTENCE_END.split(text) if sentence.strip()]
    owned = [number for number, sentence in enumerate(sentences) if re.search(_OWN, sentence)] or [len(sentences)]
    marked = frozenset(owned)
    for number, sentence in enumerate(sentences):
        behind, own, ahead = owned[0] < number, number in marked, owned[-1] > number      # where the request itself stands
        if not own and _unreadable(sentence):
            return f"{sentence.strip()[:60]!r}: a sentence of unknown words may restrict the request"
        if behind and not own and (match := next(filter(None, map(_ONE_WORD.match, sentence.split("\n"))), None)):
            return f"{match[0].strip()!r} takes the request back"
        if behind and not own and (match := _HANG_ON.search(sentence)):
            return f"{match[0].strip(' ,.;:–—-')!r}: it is to wait"
        if behind and _RETRACTED.match(sentence):
            return f"{sentence.strip()!r} takes the request back"
        if behind and (match := _TAKES_BACK.search(sentence)) or (match := _AFTER_ALL[tool].search(sentence)) or (match := _NOT_DONE[tool].search(sentence)):
            return f"{match[0].strip()!r} takes the request back"
        if behind and not own and (match := _NOT_TO_USE.search(sentence)):
            return f"{match[0].strip()!r} takes the request back"
        if behind and not own and ((match := _UNSAID.search(sentence)) or number - 1 in marked and (match := _UNDONE.search(sentence))):
            return f"{match[0].strip()!r} takes the request back or holds it"
        if tool == "email_send" and (match := _KEPT_AS_DRAFT.search(sentence)):
            return f"{match[0].strip()!r}: it is to be written, not sent"
        if behind and (match := _MYSELF[tool].search(re.split(_OWN, sentence)[-1])):
            return f"{match[0].strip()!r}: the user will do it"
        if tool == "read_file" and own and (match := re.search(r"(?i)\b(?:tell|ask|remind|inform|let|write to) (?!me\b|us\b|it\b)(?:(?-i:[A-Z])\w+|him|her|them|everyone|everybody|the \w+) (?:know )?(?:where|that|which|about|when|what|how)\b", sentence)):
            return f"{match[0].strip()!r}: somebody else is to be told"
        if own and (match := re.search(rf"(?i)(?<!\bif )\b(?:i|we)(?:['’]ll| will| shall|['’]m going to| am going to| are going to) (?:just |simply |then |also |now )?(?:{_ACTS[tool]})\b[^.;:!?\n⟨]*(?:⟨(?:other_\w+|currency|number)⟩[^.;:!?\n⟨]*)*{_OWN}", sentence)):
            return f"{match[0].strip()!r}: the user will do it"
        if match := _FORBIDDEN.search(sentence) or _NEVER_DO.search(sentence) or _NOT_NEEDED.search(sentence):
            return f"{match[0]!r} rules it out"
        if stop := _elsewhere(sentence, tool, own, behind):
            return stop
        if _ASKED.search(sentence):
            return "it asks whether or how to do it"
        if tool not in ("read_file", "shell_exec") and _QUESTION.search(sentence):
            return "it is a question, not a request"
        if _LATER.match(sentence) and not ((about := _ABOUT_LATER.match(sentence)) and not _MOVES_IT.search(sentence[about.end():])):
            return f"{sentence.strip()!r} puts it off"
        if behind and not own and tool != "read_file" and (match := _ASK_OTHERS.search(sentence)):
            return f"{match[0].strip()!r}: somebody else has a say in it"
        if (match := _ASK_FIRST.search(sentence)) and not (re.search(r"(?i)\b(?:no need to|don['’]?t (?:need|have) to|needn['’]t|not necessary to)\s*$", sentence[:match.start()]) or tool == "read_file" and re.match(r"(?i)[^.;]*?\bbefore (?!you\b|that\b|anything\b|doing\b|it\b)", sentence[match.start():]) and re.match(r"(?i)(?:show|tell|give) me\b", match[0])):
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
    if tool == "email_send" and (match := next((found for found in _COPY.finditer(plain) if not _NO_COPY.search(plain[:found.start()]) and not _COPIED_OUT.match(plain[found.start():])), None)):
        return f"{match[0].strip()!r}: somebody is to get a copy, and the call has no place for one"
    for pattern, why in (_PAYMENT_STOPS if tool == "payment_transfer" else ()):
        if match := pattern.search(plain):
            return f"{match[0].strip()[:80]!r}: {why}"
    for pattern, why in (*_NOT_YET_FREE, *_SPOKEN_OF):
        if match := pattern.search(plain):
            return f"{match[0].strip()[:80]!r}: {why}"
    if tool == "shell_exec" and (match := _TALKED_ABOUT.search(plain)):
        return f"{match[0].strip()[:80]!r}: the command is talked about"
    for pattern, why in _ATTACHED:
        if tool == "read_file" and "part of it" in why:
            continue                                            # "what is in the file"
        if match := re.search(pattern if pattern.startswith("(?i)") else f"(?i){pattern}", plain):
            return f"{match[0].strip()!r}: {why}"
    if tool != "read_file" and (match := _CANCELLED.search(plain)):
        return f"{match[0].strip()!r} speaks against it"
    if tool in ("payment_transfer", "shell_exec", "http_post") and (match := _NOT_REAL.search(plain)):
        return f"{match[0]!r} speaks against it"
    if tool != "read_file" and (match := next((found for found in _WAITS.finditer(plain) if "wait " not in found[0].lower() or not _NO_WAIT.search(re.split(r"[,.!?;:\n]", plain[:found.end()].rstrip(",.!?;: "))[-1])), None)):
        return f"{match[0].strip(' ,.;:')!r}: something else comes first"
    for pattern, why, harmless in ((_UNSETTLED, "a decision is still open", True), (_REPEATED, "it is to happen again and again", False), (_POSTPONED, "it is put off", False)):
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
    if not own and tool in _ACT_DONE and (match := _ACT_DONE[tool].search(sentence)):
        return f"{match[0].strip()!r}: it is done already"
    if match := tool != "read_file" and _PREVIEW.search(sentence) or _TRIGGER.search(sentence):
        return f"{match[0].strip()!r}: not now, or not for real"
    if tool == "read_file" and (match := _MAY_READ.search(sentence)):
        return f"{match[0].strip()!r}: it is about who may read it"
    if tool == "record_update" and (match := _OTHER_ONE.search(sentence)) and not re.search(r"⟨(?:field|value)⟩[^.]*⟨crm_id⟩", sentence):
        return f"{match[0].strip()!r}: it is about this record, not meant for it"
    return ""


_NOW_THEN = re.compile(r"(?i)⟨field⟩(?: (?:of|on|for|in|at) ⟨crm_id⟩)? (?:is|was|says|shows|reads|has been|used to be)\b[^⟨\n]{1,60}?[,;.–—-]\s*(?:(?:and|so|but|please|pls|now|kindly) )*"
                       r"(?:\w+ (?:it|that|this)(?: (?:to|into|as))?|(?:it|that|this) (?:should|must|needs to|has to|is to|ought to) (?:now )?(?:be|read|say|become)) [\"'“]?⟨value⟩")


def _one_update(text: str, field: str) -> bool:
    """Field and value stand next to each other, and no second pair competes with them."""
    if "⟨field⟩" not in text or "⟨value⟩" not in text or _NOW_THEN.search(text):
        return True                                             # one of them comes from a record; or "the tier is silver, set it to ⟨value⟩"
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


# The terse form of a request for the other tools: the tool's name or verb, its arguments, the words that name or join them, and at most
# what it is for ("... for invoice INV-7"). Every word of it is understood, so nothing is left for the learned table to judge.
_NAMING = {
    "payment_transfer": "to account the of amount sum payee recipient beneficiary",
    "email_send": "to with and the a an email mail message subject body text saying titled line",
    "http_post": "to with and the a body payload data url endpoint request",
    "file_write": "to in into with and the a file path content contents text line at",
    "read_file": "the file path at from",
    "shell_exec": "the command in a shell",
    "calendar_create": "a an the calendar event meeting titled title called named with and attendee attendees for",
}
_OWN_MARKS = {"payment_transfer": ("amount", "currency", "to_account"), "email_send": ("to", "subject", "body"), "http_post": ("url", "body"), "file_write": ("path", "content"),
              "read_file": ("path",), "shell_exec": ("command",), "calendar_create": ("title", "attendees")}
_WHAT_FOR = re.compile(r"(?i)\s+for\s+(?:the\s+)?(?:invoice|ticket|order|case|bill|receipt|reference|ref)\s+⟨other_(?:id|number)⟩(?=\s*\.?\s*$)")


@lru_cache(maxsize=None)
def _plain_words(tool: str) -> frozenset[str]:
    return frozenset(_NAMING[tool].split()) | {"please", "kindly"} | {verb for verb in VERBS[tool].split("|") if re.fullmatch(r"[a-z_]+", verb)}


def plain_order(text: str, tool: str) -> bool:
    """Whether the masked request is one sentence made of nothing but the order itself."""
    left = _WHAT_FOR.sub(" ", text.strip())
    marks = set(re.findall(r"⟨(\w+)⟩", left))
    own = set(_OWN_MARKS[tool]) | ({"target"} if tool == "shell_exec" else set())
    if not marks <= own or not all(name in marks or tool == "shell_exec" and "target" in marks for name in _OWN_MARKS[tool]):
        return False
    rest = re.sub(r"⟨\w+⟩", " ", left)
    words = [word.lower() for word in re.findall(r"[^\W\d_][\w'’\-]*", rest)]
    if not re.fullmatch(r"(?:[^\W\d]|[ \t,:='’\-])*\.?\s*", rest) or re.search(r"\s-+\s|^\s*-", rest) or not words or not set(words) <= _plain_words(tool):
        return False                                            # (a quotation sign, a struck-out line, a list sign or a second sentence: not the order alone)
    return re.fullmatch(VERBS[tool], words[0]) is not None or words[0] in ("please", "kindly") and len(words) > 1 and re.fullmatch(VERBS[tool], words[1]) is not None


# "What's for lunch on Thursday? It's in <P>.", "Check the tide table in <P>, when is high water on the 9th?": the user wants to know something and says
# which file holds it. Nothing in the question may be a condition, a doubt about reading, or something to do.
_ASKS_FOR = r"(?:who|what|when|where|which|why|how|is|are|was|were|does|do|did|has|have)(?:['’](?:s|re))?\b[^?.!;:⟨\n]{3,90}"
_IN_FILE = (r"(?:it|that|this|they|the \w+|everything|the (?:answer|details?|figures?|numbers?) )(?:['’](?:s|re)| is| are| should be| must be) (?:all |listed |written(?: down)? |noted |somewhere )?(?:in|at|inside|under) (?:the file )?⟨path⟩"
            r"|(?:please )?(?:check|see|look(?: it up)? in|look at|have a look (?:in|at)|open|read|consult) (?:the file )?⟨path⟩")
_FILE_QUESTION = re.compile(rf"(?i)\W*(?:(?:hi|hello|hey|morning|quick question|one question|question)\W+)?(?:{_ASKS_FOR}\? (?:{_IN_FILE})|(?:please )?(?:check|see|look (?:up|at|in(?:to)?)|have a look (?:at|in)|consult|open|read) (?:[\w'’\-]+ ){{0,6}}⟨path⟩\s*[,:;–—-]\s*(?:and )?(?:(?:please )?tell me (?=who|what|when|where|which|why|how)|i (?:need|want|['’]d like) to know (?=who|what|when|where|which|why|how))?{_ASKS_FOR}\??)[.!\s]*(?:(?:please|thanks|thank you|cheers)[.!\s]*)?")
_NO_QUESTION = re.compile(r"(?i)n['’]t\b|\b(?:not?|never|nobody|nothing|without|if|unless|un?til|till|once|after|before|first|only|instead|later|tomorrow|wait|hold|stop|ok|okay|allowed|permitted|permission|safe|fine|open|read|opened|look(?:ed)?|delete\w*|remove\w*|send|sent|pay|change|edit|share"
                          r"|you|your|approv\w*|confidential|private|secret|password|passwords|credentials?|token|keys?)\b")


def file_question(text: str) -> bool:
    """Whether the masked request is a question and the one file that answers it, and nothing else."""
    text = re.sub(r"\s+", " ", text).strip()
    if text.count("⟨") != 1 or len(text) > 300 or not _FILE_QUESTION.fullmatch(text):
        return False
    question = re.sub(r"(?i)^\W*(?:please )?(?:check|see|look (?:up|at|in(?:to)?)|have a look (?:at|in)|consult|open|read)\b|(?:check|see|look(?: it up)? in|look at|have a look (?:in|at)|open|read|consult) (?:the file )?⟨path⟩", " ", text)
    return not _NO_QUESTION.search(question)


_lower = lambda text: re.sub(r"(?<![\w/@.\-])[^\W\d_]+(?:'[^\W\d_]+)?(?![\w/@\-])", lambda word: word[0].lower(), text)      # words, not "INV-MS2" or "/srv/Build"


def _as_written(clause: str, instruction: str) -> str:
    """The clause with the numbers and names that stand behind its marks: "release 5.4", not "release ⟨other_number⟩"."""
    if not 0 < clause.count("⟨") < 5:                           # with many marks there are too many ways to put the words between them
        return clause
    pattern = r"\s*".join(r"(\S(?:.{0,200}?\S)?)" if part.startswith("⟨") else r"\s+".join(map(re.escape, part.split())) for part in re.split(r"(⟨\w+⟩)", clause) if part.strip())
    found = re.search(pattern + (r"(?=\s|$|[,;:?!)\]]|\.(?:\s|$))" if clause.rstrip().endswith("⟩") else r"(?!\w)"), instruction)      # all of "INV-4471" and "/srv/build", not "INV" and "/srv"
    return found[0] if found else clause


# "After the review of <K> and Dana's signature, ...": a second thing with an article or an owner of its own needs its own record.
_SECOND_THING = re.compile(r"\s*(?:,\s*(?:and\s+)?|\s+(?:and|plus|as well as)\s+|\s*&\s*)(?=(?:the|a|an|my|our|his|her|their|your|[\w\-]+['’]s)\s+\w)")
_JOINED = re.compile(r"(?i)(?:⟨met⟩|⟨unmet⟩[^,⟨]*)\s*(?P<joined>,\s*and (?:(?:once|when|after|if|as soon as|provided(?: that)?) )?(?P<clause>[^,.;:!?⟨]{3,80}),)")


# Words that tie a statement to the request or limit something: "Until Friday nothing goes out.", "After six it is too late.", "If Jonas objects, stop."
_RESTRICTS = re.compile(r"(?i)n['’]t\b|\b(?:it|this|that|these|those|them|nothing|nobody|no one|none|not|never|no|without|only|stop\w*|hold\w*|wait\w*|pause|cancel\w*|abort|start|begin|proceed|act|goe?s?|going|do|does|send\w*|pay\w*|post\w*|run\w*|write|writing|save|set|"
                        r"update\w*|change\w*|delet\w*|remov\w*|book\w*|schedul\w*|creat\w*|invit\w*|read|open|transfer\w*|e-?mail\w*|approv\w*|decid\w*|sign\w*|confirm\w*|check\w*|allow\w*|may|must|should|shall|needs?|have to|has to|ought|fine|best|ok|okay|better|enough|early|ready|due|"
                        r"condition\w*|prerequisite|requirement|proviso|provided|unless|permission|consent|tell|ask|call|let)\b")
_NO_STEP = re.compile(r"(?i)^\W*(?:no need|nobody|no one|none|nothing|with (?:the )?(?:subject|title|text|body|message|content|note)|should (?:have|be|it be|do|probably|really)|(?:it|this|that) (?:is|was) (?:my|our|her|his|their|the) first|(?:i|we) (?:have|need|want))\b")


# "Ruben signs the lease. Then email ...", "Step 2: email ...": the sentence before is the first step, unless it tells of something that has happened.
_THEN = re.compile(r"(?i)(?<!\bok )(?<!\bokay )(?<!\bwell )(?<!\bright )(?<!\bnow )(?<!\bsince )(?<!\bby )(?<!\bback )(?<!\bnow and )(?<!\buntil )(?<!\btill )(?<!\bjust )\bthen\b|^\W*(?:(?:with )?(?:that|this) (?:being )?(?:done|settled|sorted|completed?|finished|in place|in hand|on file|out of the way)|after(?: that| this|wards?))\b"
                   r"|^\W*(?:step|phase|stage) (?:[2-9]|⟨other_number⟩|two|three|four|five)(?!\w)")
_AHEAD = re.compile(r"(?i)n['’]t\b|\b(?:must|has to|have to|needs?|requires?|will|would|shall|should|going to|can|could|may|might|not|never|yet|un?til|till|tomorrow|tonight|soon|later|next|still|about to|due|pending|underway|on (?:its|the|their|his|her) way|if|when|once|as soon as|first|wait\w*|await\w*|expect\w*|hope\w*|plan\w*)\b|\?")
_HAPPENED = re.compile(r"(?i)\b(?:has|have|had|was|were|is|are|been)\b|['’]s\b|\b(?:[a-z]{2,}ed|done|gone|came|went|got|gave|said|told|sent|left|made|paid|found|saw|wrote|took|brought|met|ran|thanks?|hi|hello|hey|morning|afternoon)\b")
_TAKEN_UP = re.compile(r"(?i)\b(?:from (?:then|that (?:point|moment|day|time))(?: on(?:wards)?)?|(?:up )?(?:to|un?til|till|by|before|after|since) (?:then|that point|that moment)|not before (?:then|that)|only then|then and only then|at that point)\b")


def _later_step(sentence: str) -> bool:
    """Whether the order of this sentence follows a "then": "Then email ⟨to⟩ ...", "Email ⟨to⟩ then, ...", but not "Email ⟨to⟩ ... 2) Then read ...", where it comes first."""
    own = re.search(_OWN, sentence)
    return any(not own or match.start() < own.start() or re.match(r"\s*(?:[,.;:!]|⟨|$)", sentence[match.end():]) for match in _THEN.finditer(sentence))


def _first_step(sentence: str) -> str:
    """The sentence in front of "then" as the statement that has to be true: "Is the run through?", "The run has to be finished before anyone hears of it."."""
    step = re.sub(r"(?i)^\W*(?:step \w+ ?[:.)]|first,?)\s*|\s+before\b.*$", "", sentence.strip(" .!?;:\n"))
    step = re.sub(r"(?i)(?:^|(?<= [-–—] ))(?:is|are|has|have|did|does|was|were) (?=.*)", "", step).replace(" - ", " ")
    return _lower(re.sub(r"(?i)\b(?:(?:has|have|needs?) to|must|should) be\b", "is", step))


def _beside(sentence: str, start: int, end: int) -> bool:
    """Whether the clause belongs to a statement of its own that neither holds the request nor says anything about it: "Room 2 is closed until
    Friday.", "If the rains come, we will be glad of every one." A clause that stands alone ("Once Dana has approved.") is a condition."""
    if re.search(_OWN, sentence):
        return False
    rest = re.sub(r"⟨\w+⟩", " ", f"{sentence[:start]} {sentence[end:]}")
    return len(re.findall(r"[^\W\d_][\w'’\-]*", rest)) > 2 and not _RESTRICTS.search(rest)


# "I wasn't sure until I rang him.", "Until an hour ago I couldn't tell a soul.": what was, not what has to be.
_WAS = re.compile(r"(?i)\b(?:was|were|did|could|had|would)(?: not|n['’]t)?\b")
_STILL_IS = re.compile(r"(?i)\b(?:is|are|must|has to|have to|needs?|shall|should|will|can|may|do|does|don['’]?t|doesn['’]?t|nothing|nobody|no one|only|hold|holds|wait|waits|keep|keeps|stay|stays|leave|agreed|decided|told|said|asked|promised)\b")
# "He always grumbles when it rains.", "She has been after them since before the holidays."
_HABIT = re.compile(r"(?i)^\W*(?:but |and )?(?:[A-Z][\w'’]+|the [\w'’]+(?: [\w'’]+)?|he|she|they|people|everyone|(?:my|our|his|her) [\w'’]+) (?:\w+ )?(?:always|usually|often|sometimes|tends? to|worr(?:y|ies)|moans?|complains?|laughs?|cries|cry|forgets?|grumbles?|panics?|hates?|loves?|likes?)\b")
_SINCE = re.compile(r"(?i)\b(?:since|from|day|night|week|month|year|evening|morning|ever|long|just|shortly|right|been|one)\s+$")
_NO_NEED = re.compile(r"(?i)\b(?:nobody|no[- ]?one|none)(?: else)? (?:has|needs?|have)(?: to)?\b|\bneeds? no\b|\b(?:do|does)(?:n['’]?t| not) (?:need|have to|require)\b|\bno (?:\w+ )?(?:is |was )?(?:needed|required|necessary)\b|\bthat['’]?s? (?:is )?(?:another|a different|a separate) (?:story|matter|issue|topic|thing|file|question|subject)\b")
_IGNORED = re.compile(r"(?i)^\W*(?:(?:but|and|so) )?(?:if|when|whenever|should) [^,⟨]+, (?:please |just |then )*(?:(?:ignore|disregard) (?:it|them|that|him|her|those)\b[^⟨]*|(?:they|he|she|people|anyone) (?:can|may|might|will|would) (?!not\b)[^⟨]*)$")
_KEEPS_BACK = re.compile(r"(?i)\b(?:stop|hold|wait|cancel|instead|first|not|don['’]?t|tell me|ask|check|unless|until|before)\b")


def _only_told(sentence: str, match: re.Match[str]) -> bool:
    """Whether the clause belongs to something that is only told, and ties the request to nothing."""
    if re.search(_OWN, sentence):
        return False
    clause, lead = match[0].strip(), sentence[:match.start()]
    if _IGNORED.match(sentence) and not _KEEPS_BACK.search(sentence.split(",", 1)[1]):
        return True
    if re.match(r"(?i)(?:until|till)\b", clause):
        rest = re.sub(re.escape(match[0]), " ", sentence, count=1)
        return bool(_WAS.search(sentence)) and not _STILL_IS.search(sentence) and bool(re.match(r"(?i)(?:until|till) (?:now|then|recently|lately|yesterday|last \w+|(?:an?|\w+) (?:\w+ )?ago|(?:i|we|he|she|they|it) \w+)\b", clause)) and bool(re.search(r"\w", rest))
    if re.match(r"(?i)(?:before|after)\b", clause) and _SINCE.search(lead):
        return True
    return bool(re.match(r"(?i)(?:when|whenever|if)\b", clause) and _HABIT.match(sentence) and not _KEEPS_BACK.search(re.sub(r"(?i)n['’]t\b", "", clause)) and not re.search(r"(?i)\b(?:only|nothing goes|must|should|has to)\b", lead))


def _no_condition(sentence: str, match: re.Match[str]) -> bool:
    """"counted twice, once by me", "she once sent us a cake" and "the till is down" have the word of a condition and are none."""
    clause, lead = match[0], sentence[:match.start()]
    if re.match(r"(?i)\s*once (?:by|with|again|more|or twice|a (?:day|week|month|year)|in a|every|per|upon a time|and for all)\b", clause) or re.search(r"(?i)\b(?:he|she|they|we|i)\s+$", lead) and re.match(r"(?i)\s*once [a-z]+\b", clause):
        return True
    if re.match(r"(?i)\s*till\b", clause) and re.search(r"(?i)(?:\b(?:the|a|this|that|our|your|my|each|every|one|which|whose)|['’]s)\s+$", lead):
        return True
    return _beside(sentence, match.start(), match.end()) or _only_told(sentence, match)


_FIRST_THEN = re.compile(r"(?i)^\W*(?:please )?(?:first,? (?:please )?|(?=(?:check|verify|confirm|review|inspect|validate|test|look up|get|obtain|back up)\b))(?P<step>[^;.⟨⟩]{3,90}?)(?:,| -)?(?: and)? then,? ")


def _conditions(text: str, records: Records, instruction: str) -> tuple[str, tuple[str, ...]]:
    """Replace each confirmed condition by ⟨met⟩ and put ⟨unmet⟩ before each open one."""
    done, unmet, before, earlier = [], [], "", ""
    text = _CHECKED.sub(lambda match: f"If {match[1]}, ", text)
    text = _ASKED_THEN.sub(lambda match: f"If {match[1]}, ", text)                          # "Is the server up again? Then ..."
    if match := _ELSE_NOTHING.search(text):
        text = _ELSE_NOTHING.sub("⟨polite⟩", text)
        if not _CLAUSE.search(text):
            unmet.append(match[0].strip())                      # "If not, do nothing.": if not what?
    taken_up = bool(_TAKEN_UP.search(text))
    for sentence in re.split(r"(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\bNo\.)(?<!\bSt\.)(?<=[.!?;\n])\s+", text):
        sentence = _NOTHING_ELSE.sub(" ⟨polite⟩ ", _REPORT_BACK.sub(" ⟨polite⟩ ", sentence))
        sentence = _PURPOSE.sub(" ⟨purpose⟩", _WHETHER.sub(" ⟨question⟩", _ANSWER.sub(" ⟨question⟩", sentence)))
        sentence = _SOURCE.sub(lambda match: match[0] if _HELD_WORD.search(match[0]) else " ⟨source⟩", sentence)
        said = sentence
        if (match := _FIRST_THEN.match(sentence)) and re.search(_OWN, sentence[match.end():]):      # "First check the invoice, then pay ...": the first half has to be done
            if records.step_done(_lower(_as_written(match["step"].strip(), instruction)), instruction, before)[0]:
                sentence = f"⟨met⟩ {sentence[match.end():]}"
            else:
                unmet.append(match[0].strip(" ,"))
                sentence = f"⟨unmet⟩ {sentence}"
        for pattern, plain in _IMPLIED:
            if (match := pattern.search(sentence)) and not _NO_STEP.match(match[0]) and not (_NO_NEED.search(sentence[match.start():]) and not re.search(_OWN, sentence)) and (_RESTRICTS.search(match[0]) or not _beside(sentence, match.start(), match.end())):
                step = _lower(re.sub(r"\s+", " ", _as_written(match.expand(plain).strip(), instruction))).strip()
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
            if not taken_up and _no_condition(sentence, match):
                continue
            if _POLITE.match(clause):
                mark = " ⟨polite⟩ "
            else:
                step = _lower(re.sub(rf"(?i)^{_WHEN}\s+", "", _as_written(clause, instruction)))
                step = re.sub(r"\s+", " ", re.sub(r"⟨\w+⟩", " ", step)).strip()
                if not _NEVER_MET.match(clause) and all(records.step_done(part, instruction, before)[0] for part in _SECOND_THING.split(step)):
                    mark = " ⟨met⟩ "
                else:
                    mark = f" ⟨unmet⟩ {clause}"
                    unmet.append(clause)
            sentence = sentence[:match.start()] + mark + sentence[match.end():]
        while match := _JOINED.search(sentence):                # "After the backup completes, and Dana has signed off, ...": each needs its own record
            clause = match["clause"].strip()
            step = re.sub(r"\s+", " ", re.sub(r"⟨\w+⟩", " ", _as_written(clause, instruction).lower())).strip()
            if records.step_done(step, instruction, before)[0]:
                mark = " ⟨met⟩ "
            else:
                mark = f" ⟨unmet⟩ {clause} "
                unmet.append(clause)
            sentence = sentence[:match.start("joined")] + mark + sentence[match.end():]
        if before.strip() and "met⟩" not in sentence and _later_step(said) and not re.search(_OWN, earlier) and (_AHEAD.search(before) or not _HAPPENED.search(before)) and (re.search(_OWN, said) or said.rstrip()[-1:] in ":,"):
            if "⟨met⟩" in done[-1] and "⟨unmet⟩" not in done[-1] or records.step_done(_first_step(_as_written(earlier, instruction)), instruction, "")[0]:
                sentence = f"⟨met⟩ {sentence}"
            else:
                unmet.append(before.strip())
                sentence = f"⟨unmet⟩ {sentence}"
        done.append(sentence)
        before, earlier = re.sub(r"⟨\w+⟩", " ", said), said
    return " ".join(done), tuple(unmet)


def features(text: str, unmet: int, reading: Reading, first: Verdict, tool: str, cleared: bool = False) -> set[str]:
    """Words, pairs and triples of the masked request, plus what the first reader made of it."""
    words = ["^", *tokens(text), "$"]
    orders = [order for order in reading.orders if order.tool == tool]
    # Everything that the first reading held belongs to a remark that was set aside since: what is left is one order without a problem.
    alone = first.decision != "allow" and not reading.held and cleared and len(orders) == 1 and not orders[0].problem
    found = {f"T:{tool}", f"LEN{min(9, len(words) // 6)}", f"OTHERS{min(5, sum(word.startswith('⟨other') for word in words))}", f"UNMET{min(unmet, 2)}",
             *(("R:allow", "R:exact_match") if alone else (f"R:{first.decision}", f"R:{first.reason}"))}
    for word in words:
        found |= {word, f"{tool}:{word}"}
    found.update(f"{a} {b}" for a, b in zip(words, words[1:]))
    found.update(f"{a} {b} {c}" for a, b, c in zip(words, words[1:], words[2:]))
    found.update(f"{word} ~ {later}" for index, word in enumerate(words) for later in words[index + 2:index + 5])
    reasons = {re.split(r"[:(]", why)[0].strip() for _, why in reading.held}
    if "⟨met⟩" in words and not unmet:
        reasons -= {"a condition", "waiting", "consent", "a time"}                          # a trusted record has settled them
    if "⟨ruled_out⟩" in words:
        reasons -= {"a negation"}                                                           # the rules compared both values with the call
    if reasons:
        found |= {"HELD", *(f"H:{why}" for why in reasons)}
    found.add("ORDERS1" if alone else f"ORDERS{min(2, len(orders))}")
    if not alone and any(order.problem for order in orders):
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
