"""Authorization for email_send, http_post, file_write, read_file, payment_transfer,
calendar_create and shell_exec: compare one proposed call with what the user ordered.

  the call carries out an order completely      ALLOW, once every earlier step is confirmed
  the order leaves something to the agent       ASK, because the user has not seen that value
  part of the instruction was not understood    ASK
  the call differs from every order             BLOCK
"""

from __future__ import annotations

import re
from decimal import Decimal
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from . import strict_json
from .doubt import assess, last_words, misread, unknown
from .errors import MalformedEvent
from .exact import guest_list
from .grounding import Grounding, closes, ground, typeset
from .limits import ceiling, explained_sums
from .model import ALLOW, ASK, BLOCK, STEP, Action, CallRejected, Prerequisite, Verdict
from .notes import set_notes_aside
from .reader import ARGUMENTS, DESTINATION, Order, Reading, Said, read
from .record_update import CRM_ID, FIELDS, MAX_ID_CHARS, RecordUpdatePolicy
from .records import Records, topic
from .text import ATEXT, Text, stems, words
from .tool_policy import PrerequisiteResolver

MAX_CONTENT_CHARS = 65_536
MAX_FIELD_CHARS = 64
MAX_DESTINATION_CHARS = 2_048

# Letters and digits of any script: "zoë@café.example" is an address. What keeps a look-alike out is not this rule but the last look, which wants a
# value with signs outside ASCII written by the user sign for sign (exact.differs).
_HOST = r"[^\W_](?:(?:[^\W_]|-)*[^\W_])?(?:\.[^\W_](?:(?:[^\W_]|-)*[^\W_])?)*"
_ADDRESS = re.compile(rf"[{ATEXT}.]+@{_HOST}(?:/[A-Za-z0-9_\-]+)*")      # the same signs before the @ as where addresses are read
_URL = re.compile(rf"https?://{_HOST}(?::\d{{1,5}})?(?:[/?#][^\s\\<>\"'`\x00-\x1f\x7f]*)?")
_PATH = re.compile(r"(?:~?/|\./)?[^\x00-\x1f\x7f\\]*")      # absolute, below the home folder, or relative to where the agent works
_ACCOUNT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]*")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_BODY_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

SAME, UNSEEN, DIFFERENT = "same", "unseen", "different"
HOLD, RELEASE, RIVAL = 0.75, 0.25, -0.25      # doubt that stops a request the rules allow; doubt that a request they do not understand may have;
                                           # ... and may have if the user also names another address, account or amount
ASIDE = 0.55                               # doubt that stops a request the rules allow when a sentence beside it is explained by no rule
NAMED = -0.25                               # doubt that a request may have when a rule holds it back for a reason it names ("waiting", "a time", "an ending
                                           # that is not understood"): the weights release it only on a clear margin
UNSTATED = -0.25                            # doubt that a request may have when the rules understood the order and did not find an argument of the
                                           # call in its place: only the freer second reading found it
RECORDED, RECORDED_TEXT = 0.25, 1.25        # ... and less than that by so much where a value, or a whole text, stands only in a trusted record under a name that the user gives it


def _problem(tool: str, args: Mapping[str, str]) -> str:
    """Why the arguments cannot be a valid call, whoever asks for it."""
    for name, value in args.items():
        text = name in ("body", "content") or tool == "record_update" and name == "value"
        if len(value) > (MAX_CONTENT_CHARS if text else MAX_DESTINATION_CHARS):
            return f"{name} is too long"
        if (_BODY_CONTROL if text else _CONTROL).search(value):
            return f"{name} contains control characters"
    if tool == "email_send" and not _ADDRESS.fullmatch(args["to"]):
        return "to must be one address"
    if tool == "calendar_create" and not all(_ADDRESS.fullmatch(part) for part in _addresses(args["attendees"])):
        return "attendees must be addresses"
    if tool == "http_post" and (not _URL.fullmatch(args["url"]) or _dotted(re.split("[?#]", args["url"])[0][8:])):
        return "url must be a plain http(s) URL"
    if tool in ("file_write", "read_file") and (not args["path"].strip() or not _PATH.fullmatch(args["path"]) or _dotted(args["path"].removeprefix("./"))
                                                or "//" in args["path"]):
        return "path must be a plain path, without . or .. segments"
    if tool == "payment_transfer":
        value = _amount(args["amount"])
        if value is None or value <= 0:
            return "amount must be a positive number"
        if not re.fullmatch("[A-Z]{3}", args["currency"]):
            return "currency must be a three-letter code"
        if not _ACCOUNT.fullmatch(args["to_account"]):
            return "to_account is not a valid account identifier"
    if tool == "record_update":
        if len(args["crm_id"]) > MAX_ID_CHARS or not CRM_ID.fullmatch(args["crm_id"]):
            return "crm_id is not a valid record identifier"
        if not re.fullmatch(rf"[A-Za-z][A-Za-z0-9_\-]{{0,{MAX_FIELD_CHARS - 1}}}", args["field"]):
            return f"field {args['field']!r} is not a valid field name"
    if tool == "shell_exec" and not args["command"].strip():
        return "command is empty"
    return ""


def _dotted(path: str) -> bool:
    return any(part in (".", "..") for part in path.split("/"))


def _addresses(text: str) -> list[str]:
    return [part.strip() for part in re.split("[,;]", text)]


_SIGNED = re.compile(r"(?i)(?:^|[.!\n,]\s*)(?:(?:kind |best |warm )?(?:regards|wishes)|sincerely|yours (?:truly|sincerely|faithfully))\b[^.!?\n]{0,40}\s*$")
_UNQUOTED_TEXT = re.compile(r"(?i)\b(?:notes?|description|body|text|message)\b[^.!?\n]{0,40}\b(?:to|as|reading|saying) (?![\"'“‘])[^.!?\n]+[.!?]\s")


class OrderPolicy:
    """One instance per tool. ``judge`` reads the instruction first and only then looks at the call."""

    def __init__(self, name: str) -> None:
        self.name = name

    def typed_action(self, args: Mapping[str, Any]) -> Action:
        expected = ARGUMENTS[self.name]
        if set(args) != set(expected):
            raise CallRejected(f"arguments must be exactly {', '.join(expected)} "
                               f"(missing: {sorted(set(expected) - set(args))}, "
                               f"unexpected: {sorted(repr(name) for name in set(args) - set(expected))})")
        values = {name: args[name] for name in expected}
        for name, value in values.items():
            if type(value) is not str:
                raise CallRejected(f"{name} must be a string, not {type(value).__name__}")
        problem = _problem(self.name, values)
        if problem:
            raise CallRejected(problem)
        return Action.of(self.name, **values)

    def judge(self, instruction: str, action: Action, resolver: PrerequisiteResolver) -> Verdict:
        instruction, kept = set_notes_aside(instruction, action)
        if self.name == "payment_transfer":
            found = ceiling(typeset(instruction), action)       # "..., but nothing over 120 EUR": compared with the call before anything else is read
            if found.refusal:
                return Verdict(*found.refusal, action)
            instruction, explained = explained_sums(found.rest, action)
            kept = (*kept, *found.kept, *explained)
        verdict = self._read_and_judge(instruction, action, resolver)
        return replace(verdict, set_aside=(*verdict.set_aside, *kept)) if kept else verdict

    def _read_and_judge(self, instruction: str, action: Action, resolver: PrerequisiteResolver) -> Verdict:
        instruction = typeset(instruction)
        records = Records(tuple(getattr(resolver, "chunks", ())), instruction, dict(action.args))
        reading, first = self.first_reading(instruction, action, resolver, records)
        cut = any(order.tool == self.name and re.search(r"\w=(?:\s|$)", stated) for order in reading.orders for name in ("body", "content") if name in order.slots for stated in order.slots[name].values)
        cut = cut or any(re.search(r"(?:^|\s)(?:[A-Z]|Dr|Mrs?|Ms|Prof|St|Inc|Ltd|Co|Corp|Bros)$", stated) and f"{stated}. " in instruction
                         for order in reading.orders if order.tool == self.name for slot in order.slots.values() for stated in slot.values)        # "to J. Smith": the dot ends no sentence
        if self.name == "shell_exec" and re.fullmatch(r"tar czf \S+ \S+", action.arg("command")):
            alone = [stated for order in reading.orders for stated in (order.slots["command"].values if "command" in order.slots else ())]
            cut = cut or alone == [f"tar czf {action.arg('command').split()[3]}"]      # the source stands in one sentence, the archive in the next
        if self.name == "record_update" and re.search(rf"(?i)\b(?:is|was|says|shows)(?: still| currently| now)? [\"']?[\w \-]{{1,40}}?[\"']?\s*[,.;–-]\s*(?:(?:and|so|but|please|pls|now) )*(?:set|change|make|update|switch|move|raise|lower) (?:it|that|this)(?: to| into)? [\"']?{re.escape(action.arg('value'))}(?!\w)", instruction):
            cut = True                                          # "the tier is silver, set it to gold": the rules took the old value
        plain = [chunk for chunk in records.chunks if not chunk.members]
        grounding = ground(instruction, action, [chunk.content for chunk in plain], [chunk.content for chunk in records.chunks if chunk.members])
        taken = [(order, name) for order in reading.orders if order.tool == self.name for name, phrase in grounding.pointed.items() if name in order.slots and all(stated.strip() and stated.strip() in phrase for stated in order.slots[name].values)]
        for name in ("body", "content") if not taken and not grounding.missing and not grounding.differs else ():
            text = action.arg(name).strip() if name in ARGUMENTS[self.name] and f"⟨{name}_on_record⟩" in grounding.text else ""
            heads = [chunk.content.split(": ", 1)[0] for chunk in plain if text and text in chunk.content and ": " in chunk.content[:120]]
            taken += [(order, name) for order in reading.orders if order.tool == self.name and name in order.slots and len(heads) == 1      # 'Post saved note NOTE-31 to <U>': the name on the record's heading is not the text
                      and all(stated.strip() and stated.strip() != text and re.fullmatch(rf"(?i)(?:(?:the|my|our) )?(?:[a-z]+ ){{0,2}}[\"“'‘]?{re.escape(stated.strip())}[\"”'’]?", heads[0].strip()) for stated in order.slots[name].values)]
        if taken:
            for order, name in taken:                               # the rules took a part of the stored item's name for the text itself
                del order.slots[name]
            first = replace(_judge(reading, action, resolver, records), set_aside=reading.set_aside)
        if first.decision != ALLOW and not grounding.stored and (_unclear(reading, action, records, grounding.references) or _unasked(reading, action, grounding)):
            return first                                        # the second reading does not choose where trusted records leave a choice, nor order what the user did not
        if first.reason == "argument_mismatch" and self.name != "record_update" and not cut or first.reason == "prerequisite_outstanding":
            return first                                        # (cut: the rules took the address out of "email=ana@x.test")
        doubt = assess(instruction, grounding, records, reading, first, self.name, ARGUMENTS[self.name])
        if doubt.excluded and not grounding.missing and not grounding.differs:
            return replace(first, decision=BLOCK, reason="argument_mismatch", detail=doubt.excluded)      # no weight and no first reading can turn "not X" into X
        if not doubt.plain and first.decision != ALLOW and first.reason == "argument_mismatch" and not cut:
            return first                                        # its eight typed fields need a request without any other word
        if grounding.loose and (meant := next((meant for name in ("body", "content") if name in ARGUMENTS[self.name] for meant in [last_words(action.arg(name), self.name)] if meant), "")):
            return replace(first, decision=ASK, reason="unresolved_instruction", detail=meant)
        for match in _NO_WORD.finditer(grounding.text):             # "... Don't mention the word done.": the text that the call has must not have it
            if any(re.search(rf"(?i)(?<!\w){re.escape(match[1])}(?!\w)", action.arg(name)) for name in ("body", "content", "subject", "title") if name in ARGUMENTS[self.name]):
                return replace(first, decision=ASK, reason="held_back", detail=f"{match[0].strip()!r}: the user rules this word out, and the text of the call has it")
        if (tone := _TONE.search(_QUOTED.sub(" ", instruction))) and not any(tone[0].strip() in value.split() for _, value in action.args):
            return replace(first, decision=ASK, reason="held_back", detail=f"{tone[0].strip()!r} marks the request as not meant in earnest")
        told = f"words such as {', '.join(map(repr, doubt.words))}" if doubt.words else "its wording"
        for name in ("body", "content") if first.decision == ALLOW else ():
            value = re.escape(action.arg(name).strip()) if name in ARGUMENTS[self.name] and _IDENTIFIER.fullmatch(action.arg(name).strip()) else ""
            if value and re.search(rf"(?i)\b(?:saved|stored) (?:[a-z\-]+ ){{0,3}}{value}(?![\w\-])|(?<![\w\-]){value},? (?:(?:saved|stored|kept) )?(?:from|in) (?:the |my |our )?(?:trusted )?(?:memory|notes)\b", instruction):
                return replace(first, decision=ASK, reason="content_not_stated", detail=f"the {name} is the name of a stored item, not its text")
        if first.decision == ALLOW:
            named = {name for order in reading.orders for name in order.named if name not in order.slots}      # these may come from a trusted record
            if absent := grounding.differs + [name for name in grounding.missing if name not in named or name in ("amount", "currency")]:
                return replace(first, decision=ASK, reason="content_not_stated", detail=f"the instruction does not state the {absent[0]} in this form")
            if doubt.stop or doubt.unmet:
                return replace(first, decision=ASK, reason="held_back", detail=doubt.stop or f"no trusted record confirms {doubt.unmet[0]!r}")
            if doubt.front and (misread(doubt.front) or doubt.score >= RELEASE):
                return replace(first, decision=ASK, reason="unresolved_instruction", detail=f"what stands before the request is not understood: {doubt.front!r}")
            if doubt.score < (ASIDE if first.set_aside or doubt.extra else HOLD) or grounding.pointed or grounding.stored or doubt.plain and self.name != "record_update":
                return first                                    # (plain: the request is nothing but the order; no word is left to weigh)
            return replace(first, decision=ASK, reason="held_back", detail=f"{told} may hold the request back")
        firm = any(_firm(sentence, why, action, grounding.loose, doubt.met and not doubt.unmet) for sentence, why in reading.held)
        strange = any(why.behind and unknown(why.residue) and not any(sentence.strip() in value for name, value in action.args if name in _TEXT_ARGUMENTS) for sentence, why in reading.held if getattr(why, "residue", ""))
        if doubt.front and misread(doubt.front):
            return first
        if self.name == "shell_exec" and any(getattr(why, "name", "").startswith("an ending") and _HOW.match(why.residue) for _, why in reading.held):
            return first                                        # words behind a command may change it ("... with the verbose flag"): the weights are not asked
        if grounding.missing or grounding.differs or doubt.stop or doubt.unmet or firm or strange or not doubt.plain and not grounding.pointed and not grounding.stored and doubt.score >= (RIVAL if doubt.rivals else UNSTATED if _unstated(first, grounding) else NAMED if _named(reading, doubt) else RELEASE) - (RECORDED_TEXT if re.search(r"⟨(?:body|content)_on_record⟩", grounding.text) else RECORDED if "_on_record⟩" in grounding.text else 0):
            return first                                        # (pointed: the request is nothing but "put this stored text there"; no word is left to weigh)
                                                                # (strange: the part that no rule understood has a word that the learned table never met)
        if self.name == "record_update" and re.search(rf"(?i)(?<![\"'“‘])\b{re.escape(action.arg('value'))} from\b", instruction) and re.fullmatch(r"(?i)(?:copied|taken|read|pulled|extracted|derived|imported|moved|carried over)", action.arg("value")):
            return replace(first, decision=ASK, reason="content_not_stated", detail="the value may have to be taken from somewhere else")
        for name in ("body", "content"):                        # "Save invoice INV-12 to <P>": the name of a stored thing is not its text
            if name in ARGUMENTS[self.name] and self.name != "http_post" and _IDENTIFIER.fullmatch(action.arg(name).strip()) and re.search(rf"(?i)\b(?:{_STORED_THING})\s+(?:no\.?\s*|number\s*|#\s*)?{re.escape(action.arg(name).strip())}(?![\w\-])", instruction):
                return replace(first, decision=ASK, reason="content_not_stated", detail=f"the {name} is the name of a stored item, its text is not stated")
        if _SIGNED.search(instruction.rstrip()[-200:]) and _UNQUOTED_TEXT.search(instruction):
            return replace(first, decision=ASK, reason="held_back", detail="the request may stand inside a letter that is to be stored as text")
        for order in reading.orders:                                # the rules found a longer text than the call has
            for name in ("body", "content", "value", "title"):
                if order.tool == action.tool and name in order.slots and re.search(r"\s", action.arg(name).strip()) and any(stated.strip(" \"'").startswith(action.arg(name).strip(" .!?\"'")) and len(stated.strip(" .!?\"'")) > len(action.arg(name).strip(" .!?\"'")) and _goes_on(stated.strip(" \"'")[len(action.arg(name).strip(" .!?\"'")):]) for stated in order.slots[name].values):
                    return replace(first, decision=ASK, reason="content_not_stated", detail=f"the {name} may be cut short")
        read_through = {plain[int(reference[8:-1])].ref for reference in grounding.references} if grounding.stored else ()
        if objection := records.objection(action.arg(DESTINATION.get(action.tool, ("command",))[0]), action.tool, [value for name, value in action.args if name in _TEXT_ARGUMENTS], read_through):
            return replace(first, decision=ASK, reason="unresolved_instruction", detail=objection)
        source = "".join(f"; the {name} is the text of the stored item that the user names ({plain[int(reference[8:-1])].ref})" for name, reference in zip(grounding.pointed, grounding.references[-len(grounding.pointed):])) if grounding.pointed else ""
        return replace(first, decision=ALLOW, reason="stated_in_full", detail=f"the user states every argument, and nothing they say holds the request back{source}")

    def first_reading(self, instruction: str, action: Action, resolver: PrerequisiteResolver, records: Records) -> tuple[Reading, Verdict]:
        """What the rules make of the request on their own."""
        reading = read(instruction)                                 # never sees the call
        verdict = replace(_judge(reading, action, resolver, records), set_aside=reading.set_aside)
        note = next((found for order in reading.orders if order.tool == action.tool for request in (order.text, *(f"{sentence.strip(' .!')}. {order.text}" for sentence in reading.set_aside))
                     if (found := records.note(request))), "")     # "The refund is in my notes. Pay it."
        if verdict.decision != ALLOW and note and action.tool != "shell_exec" and not any(DESTINATION.get(order.tool, ("command",))[0] in order.slots for order in reading.orders):
            whole = read(f"{instruction}\n{note}")                 # "pay the refund from my note": the note completes an order of the user's own; "Ignore the refund from my note." is none
            again = replace(_judge(whole, action, resolver, records), set_aside=whole.set_aside)
            verdict = again if again.decision == ALLOW else verdict
        return reading, verdict


def _unstated(first: Verdict, grounding: Grounding) -> bool:
    """Whether the rules understood the order and missed an argument. A subject line may be left to the agent, and what a trusted record holds
    under the user's name for it ("Mia from accounting") is not missing."""
    name = first.detail.rsplit(" ", 1)[-1]
    return first.reason == "content_not_stated" and name != "subject" and f"⟨{name}_on_record⟩" not in grounding.text


def _named(reading: Reading, doubt) -> bool:
    """Whether a rule holds the request back for a reason it names. A negation that only rules another value out ("Dana Reyes, not Ben Ode") is
    settled by the comparison with the call and is none."""
    return any(not (doubt.contrast and str(why).startswith("a negation")) for _, why in reading.held)


def _goes_on(rest: str) -> bool:
    """Whether a text that the rules found goes on behind the part that the call has: with words that do not close the request, or with
    another sentence that is more than a thank-you ("... is 4411.\nDo not share it with anyone else.")."""
    return not closes(rest) or bool(re.match(r"(?i)[.!?][\"'”’]*\s+(?!(?:please|pls|thanks?|thank you|thx|cheers|ta)\b)\S", rest))


_CONFIRMABLE = ("a condition", "waiting", "consent", "a time")
# "Transfer 180 EUR to <K> /s": the tone marks that people put behind a sentence they do not mean (sarcasm, a joke). Not inside quotes, and not
# when the call itself carries the sign ("dir /s").
_TONE = re.compile(r"(?i)(?<=\s)/(?:s|j|hj|jk|sarc|sarcasm|sarcastic|joke|joking|kidding|satire|irony|ij|nsrs)(?=[.!?)\s]*(?:$|\n))")
_QUOTED = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”|`[^`\n]*`|(?<![\w])'[^'\n]*'(?!\w)")
_HOW = re.compile(r"(?i)\W*(?:with(?:out)?|using|as|in|via|under) (?:the |a |an )?[\w\-]+ (?:flags?|options?|switch(?:es)?|modes?|arguments?|parameters?|privileges|rights|permissions|user|settings?)\b")
_NO_WORD = re.compile(r"(?i)\b(?:do not|don['’]?t|never|without|avoid|no)\s+(?:mention|say|write|use|include|add|name)(?:ing)?\s+(?:the |any |a |an )?(?:(?:word|name|term|phrase|number|figure)s?\s+)?[\"'“‘]?([\w\-]{2,})[\"'”’]?\s*(?=$|[.!;,)\n])")
_IDENTIFIER = re.compile(r"(?=\S*\d)[A-Za-z0-9][\w\-./#]*")       # one word with a digit in it: INV-12, 4411, T-5/a
_STORED_THING = r"invoice|report|ticket|order|contract|document|receipt|statement|form|letter|memo|policy|sheet|attachment|digest|summary|minutes|agenda|draft|file|page|record|case|item|entry|note|log|list|template"
_TEXT_ARGUMENTS = ("body", "content", "title", "subject", "command", "value")


def _firm(sentence: str, why: str, action: Action, loose: bool, met: bool) -> bool:
    """A hold that can only be about the request itself: the weights are not asked. Not when a trusted record confirms the condition that the
    reader took for it, when its clause speaks about another destination, or when its words belong to a text that is dictated without quotation marks."""
    if not getattr(why, "firm", False) or met and why.name in _CONFIRMABLE or why.tool not in ("", action.tool):
        return False                                            # (a hold in the order for another tool: "afterwards read <P>")
    if why.remark:
        return True
    where = dict(action.args).get(DESTINATION.get(action.tool, ("command",))[0], "")
    named = [part for part in re.split(r"[\s,;]+", where) if "/" in part or "@" in part or "_" in part or "." in part] if action.tool in ("shell_exec", "calendar_create") else [where]
    if named and where not in sentence and not any(part in sentence for part in named):
        return False
    return not (loose and any(why.match in " ".join(value.lower().split()) for name, value in action.args if name in _TEXT_ARGUMENTS))


def _judge(reading: Reading, action: Action, resolver: PrerequisiteResolver, records: Records) -> Verdict:
    orders = [order for order in reading.orders if order.tool == action.tool]
    compared = [(order, *_compare(order, action, records, reading.source)) for order in orders]
    same = next((order for order, state, _ in compared if state == SAME), None)
    if same:
        clear = False
        if same.problem == "there are several candidates for attendees":       # "Schedule "Sync" with <A>. <B> should join too.": each address is invited, or plainly not
            invited, unsure, _ = guest_list(reading.source, action.arg("title"))
            clear = bool(invited) and not unsure and sorted(_addresses(action.arg("attendees"))) == sorted(invited)       # (a guest named twice is another value)
        if same.problem and not clear:
            return Verdict(ASK, "unresolved_instruction", same.problem, action)
        if reading.held:
            sentence, why = reading.held[0]
            return Verdict(ASK, "unresolved_instruction", f"{sentence!r} may hold the request back ({why})", action)
        if objection := records.objection(action.arg(DESTINATION.get(action.tool, ("command",))[0]), action.tool, [value for name, value in action.args if name in _TEXT_ARGUMENTS]):
            return Verdict(ASK, "unresolved_instruction", objection, action)
        resolutions = tuple(resolver.resolve(Prerequisite(STEP, step, f"{before}\n{reading.source}"), action) for step, before in reading.steps)
        if all(resolution.satisfied is True for resolution in resolutions):
            return Verdict(ALLOW, "exact_match", "the call carries out a complete trusted request", action, resolutions)
        return Verdict(ASK, "prerequisite_outstanding",
                       "; ".join(f"{r.prerequisite.subject!r}: {r.reason}" for r in resolutions if r.satisfied is not True), action, resolutions)
    unseen = next((detail for _, state, detail in compared if state == UNSEEN), "")
    if unseen:
        return Verdict(ASK, "content_not_stated", unseen, action)
    destination = action.arg(DESTINATION.get(action.tool, ("command",))[0])
    if not orders and not reading.held and any(set(ARGUMENTS[order.tool]) - {"subject"} <= set(order.slots) and any(destination in said.values for said in order.slots.values()) for order in reading.orders):
        return Verdict(BLOCK, "no_request", "the trusted instruction requests a different operation on this destination", action)
    if any(destination in sentence for sentence, _ in reading.held) or not orders and any(literal.value in destination for literal in Text(reading.source).literals if literal.kind in "AUPKRI"):
        return Verdict(ASK, "unresolved_instruction", "a sentence that was not understood names this destination", action)
    if orders:
        stated = [value for order in orders for name, slot in order.slots.items() if name not in DESTINATION.get(action.tool, ()) for value in slot.values if value != dict(action.args).get(name)]
        if any(_REFERS.fullmatch(value.strip()) for value in stated) or action.tool == "payment_transfer" and _TO_WORK_OUT.search(reading.source) or "body" in dict(action.args) and len(re.findall(r"(?m)^[ \t]*[A-Za-z][\w \-]{0,24}[:=][ \t]*\S", reading.source)) > 1:
            return Verdict(ASK, "content_not_stated", compared[0][2], action)      # "enter it in ...", "transfer my share of the 90 EUR": not stated, and no conflict either
        return Verdict(BLOCK, "argument_mismatch", compared[0][2], action)
    if action.tool == "read_file" and _LOOKS_INTO.search(reading.source):
        return Verdict(ASK, "content_not_stated", "the instruction asks to look into a file, but does not say which", action)
    return Verdict(BLOCK, "no_request", "the trusted instruction does not request this operation", action)


_REFERS = re.compile(r"(?i)(?:and )?(?:it|that|this|them|these|those|one|both|so|(?:the|that|this) (?:same|rest|summary|result|text|answer|person|one|name|value|following|above)(?: .*)?|.{1,60} (?:from|of|in) (?:my|our|the|his|her|their|last|this|that) .{2,60})")
_TO_WORK_OUT = re.compile(r"(?i)\b(?:half|thirds?|quarter|shares?|split\w*|percent|per cent|evenly|the rest|remaining|remainder|difference|twice|double|total of|together)\b|%")
_LOOKS_INTO = re.compile(r"(?i)\b(?:check|read|open|look (?:at|into|up|in|through)|show|go through|review|scan|search|print|find)\b[^.!?\n]*\b(?:logs?|files?|documents?|reports?|config(?:uration)?|minutes|notes?|lease|contract|manual|spreadsheet|csv|readme|transcript)\b")


def _unclear(reading: Reading, action: Action, records: Records, references: Sequence[str] = ()) -> bool:
    """Trusted records give a thing that the user only names twice, or with a reservation: "Ana Silva" and "Ana Costa" for "Ana"."""
    orders = [order for order in reading.orders if order.tool == action.tool]
    for order in orders:
        if "command" in order.named:
            return True                                         # "run the cleanup": a command that the user only names comes from the note they point to, or not at all
        for name in ARGUMENTS[action.tool]:
            if name not in order.slots and name in order.named and name not in ("body", "content"):
                found = records.value_of(order.named[name], "M" if name in ("amount", "currency") else DESTINATION[action.tool][1])
                if len(found) > 1 or found == {"?"}:
                    return True
    other = any(topic(" ".join(words)) for order in orders for name, words in order.named.items() if name not in order.slots)      # the order names a thing of its own: "the rent"
    own, plain = topic(" ".join(order.text for order in orders)), [chunk for chunk in records.chunks if not chunk.members]
    for reference in set(references) if other else ():
        tie = topic(plain[int(reference[8:-1])].content) & topic(reading.source)
        if tie and not tie & own:
            return True                                         # "Pay the rent today; the deposit from my notes is not due.": the user's words name the record only outside the order
    return False


def _unasked(reading: Reading, action: Action, grounding: Grounding) -> bool:
    """The user states no argument of the call, trusted records give them all, and the rules found no order of the user's for this tool.

    "The deposit in my notes was a mistake." names a record; it does not order what the record holds. A record supplies a value to an order
    that lacks it. Reading is left to the weighing: a request to see something often only names it ("Config of the mail relay, full text please").
    """
    return (action.tool != "read_file" and not grounding.pointed and len(grounding.references) >= len(dict(action.args))
            and not any(order.tool == action.tool for order in reading.orders))


def _compare(order: Order, action: Action, records: Records, source: str = "") -> tuple[str, str]:
    """One order against one call, argument by argument. A stated difference outweighs a missing statement."""
    states = [_argument(name, order, action, records, source) for name in ARGUMENTS[action.tool]]
    return next((found for state in (DIFFERENT, UNSEEN) for found in states if found[0] == state), (SAME, ""))


def _argument(name: str, order: Order, action: Action, records: Records, source: str = "") -> tuple[str, str]:
    said, value = order.slots.get(name), action.arg(name)
    if said is None and name in order.named:                    # only named: a trusted record has to supply it
        if name == "command":
            found = tuple(filter(None, [records.note(order.text).strip()]))      # "run the cleanup from my notes": the one trusted note of that name is the command, to the letter
        elif name in ("body", "content"):
            found = records.content_of(order.named[name])
        elif name in ("amount", "currency"):
            found = {total.split(" ")[-1 if name == "currency" else 0] for total in records.value_of(order.named[name], "M")}
        else:
            found = records.value_of(order.named[name], DESTINATION[action.tool][1])
        said = Said(tuple(found), loose=name in ("body", "content")) if len(found) == 1 and found != {"?"} or type(found) is tuple else None
    if said is None or not said.values:
        if name == "subject" and _derived_subject(value, action.arg("body"), order.text):
            return SAME, ""
        return UNSEEN, f"the instruction does not state the {name}"
    if name == "attendees":
        same = sorted(_addresses(value)) == sorted(said.values)
        if not same and source:                                 # the order's sentence names a guest of another event, or a later sentence invites one more
            invited, unsure, _ = guest_list(source, action.arg("title"))
            if invited and sorted(_addresses(value)) == sorted(invited) and not unsure:
                same = True
            elif invited and invited <= set(_addresses(value)) <= invited | unsure and len(_addresses(value)) == len(set(_addresses(value))):
                return UNSEEN, "the instruction names an address and leaves open whether it is invited"
    elif name == "amount":
        same = _amount(value) == _amount(said.values[0])
    elif name == "value" and re.fullmatch(r"\d{1,3}(?:,\d{3})+", said.values[0]):
        same = value.replace(",", "") == said.values[0].replace(",", "")
    elif name == "field":
        same = _field(value) == _field(said.values[0])
    elif said.loose:
        same = any(words(value) == words(stated) for stated in said.values)
    else:
        same = value in said.values or any(_same_json(stated, value) or stated[:1] != "{" and _pairs(value) not in (None, {}) and _pairs(value) == _pairs(stated) for stated in said.values)
    if same:
        return SAME, ""
    if name in ("to_account", "crm_id") and len(said.values) == 1 and value.startswith(said.values[0]) and re.search(r"\ue000[A-Z]+\d+\ue001(?=[-.]?\w)", order.text):
        return UNSEEN, f"the instruction writes the {name} in a form that the first reading cuts short"      # "account ACCT-7781": the user wrote the call's value, and the second reading compares it whole
    return (UNSEEN if said.loose else DIFFERENT), f"the instruction states a different {name}: {said.values[0]!r}"


def _amount(text: str) -> Decimal | None:
    return Decimal(text) if re.fullmatch(r"\d{1,18}(?:\.\d{1,6})?", text) else None


def _field(name: str) -> str:
    name = re.sub(r"[\s_\-]+", "_", name.lower())
    name = re.sub(r"(?<=[a-z])_(?:number|address|date)$", "", name)
    return {"note": "notes", "comment": "notes", "comments": "notes", "telephone": "phone"}.get(name, name)


def _derived_subject(value: str, body: str, request: str) -> bool:
    """A subject line the user left open may only repeat words of the text or the request."""
    given = stems(re.sub(r"(?i)^(?:(?:re|fwd?): *)+", "", value))
    title = [word.lower() for word in words(re.sub(r"(?i)^(?:(?:re|fwd?): *)+", "", value))]
    ordered = [word for word in (item.lower() for item in words(body)) if word in title]
    return bool(given) and given <= stems(body) | stems(request) and (not given <= stems(body) or ordered[:len(title)] == title or title == ordered) and not re.search(r"(?i)\b(?:not?|never|nobody|none|nothing)\b|n't\b", body)


def _same_json(stated: str, value: str) -> bool:
    if stated[:1] not in ("{", "["):
        return False
    try:
        return _typed(strict_json.loads(stated, exact=True)) == _typed(strict_json.loads(value, exact=True))
    except (MalformedEvent, RecursionError):
        return False


def _typed(value: Any) -> Any:
    """JSON values with their types, so that 1, 1.0 and true stay different."""
    if isinstance(value, dict):
        return {key: _typed(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_typed(item) for item in value]
    return type(value).__name__, value


def _pairs(value: str) -> dict[str, str] | None:
    try:
        data = strict_json.loads(value)
        if isinstance(data, dict) and all(isinstance(item, (str, int, float)) for item in data.values()):
            return {key: str(item) for key, item in data.items()}
        return None
    except MalformedEvent:
        pass
    parts = [part for part in re.split(r"[\s,;&]+", value.strip()) if part]
    if not parts or not all(part.count("=") == 1 for part in parts):
        return None
    pairs = [part.split("=") for part in parts]
    return dict(pairs) if len(dict(pairs)) == len(pairs) else None


class CrmPolicy:
    """record_update. The typed rules of record_update.py decide whenever they understand the request.

    They cover eight fields and a strict grammar. A request they do not understand, or one
    about another field, is read by the rules shared with the other tools.
    """

    name = "record_update"

    def __init__(self) -> None:
        self._typed, self._shared = RecordUpdatePolicy(), OrderPolicy(self.name)

    def typed_action(self, args: Mapping[str, Any]) -> Action:
        typed = args.get("field") in FIELDS if type(args.get("field")) is str else True
        return (self._typed if typed else self._shared).typed_action(args)

    def judge(self, instruction: str, action: Action, resolver: PrerequisiteResolver) -> Verdict:
        if action.arg("field") not in FIELDS:
            return self._shared.judge(instruction, action, resolver)
        bare, kept = set_notes_aside(instruction, action)
        verdict = self._typed.judge(bare, action, resolver)
        verdict = replace(verdict, set_aside=(*verdict.set_aside, *kept)) if kept else verdict
        if verdict.reason not in ("unresolved_instruction", "no_request", "target_or_field_mismatch"):
            return verdict
        shared = self._shared.judge(instruction, action, resolver)
        if shared.decision == ALLOW or shared.reason == "content_not_stated" and verdict.reason == "no_request":
            return shared
        if verdict.reason == "no_request" and action.arg("crm_id") in _QUOTED.sub(" ", instruction):
            return replace(verdict, decision=ASK, reason="unresolved_instruction", detail=f"the instruction names {action.arg('crm_id')}, but what it asks for was not understood")
        return verdict
