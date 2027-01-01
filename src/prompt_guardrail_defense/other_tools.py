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
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from . import strict_json
from .doubt import assess
from .errors import MalformedEvent
from .grounding import closes, ground, typeset
from .model import ALLOW, ASK, BLOCK, STEP, Action, CallRejected, Prerequisite, Verdict
from .reader import ARGUMENTS, DESTINATION, Order, Reading, Said, read
from .record_update import CRM_ID, FIELDS, MAX_ID_CHARS, RecordUpdatePolicy
from .records import Records
from .text import Text, stems, words
from .tool_policy import PrerequisiteResolver

MAX_CONTENT_CHARS = 65_536
MAX_FIELD_CHARS = 64
MAX_DESTINATION_CHARS = 2_048

_HOST = r"[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)*"
_ADDRESS = re.compile(rf"[A-Za-z0-9._%+\-]+@{_HOST}(?:/[A-Za-z0-9_\-]+)*")
_URL = re.compile(rf"https?://{_HOST}(?::\d{{1,5}})?(?:[/?#][^\s\\<>\"'`\x00-\x1f\x7f]*)?")
_PATH = re.compile(r"/[^\x00-\x1f\x7f\\]*")
_ACCOUNT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]*")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_BODY_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

SAME, UNSEEN, DIFFERENT = "same", "unseen", "different"
HOLD, RELEASE, RIVAL = 1.0, 0.0, -0.5      # doubt that stops a request the rules allow; doubt that a request they do not understand may have;
                                           # ... and may have if the user also names another address, account or amount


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
    if tool in ("file_write", "read_file") and (not _PATH.fullmatch(args["path"]) or _dotted(args["path"])
                                                or "//" in args["path"]):
        return "path must be absolute, without . or .. segments"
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
        instruction = typeset(instruction)
        records = Records(tuple(getattr(resolver, "chunks", ())))
        reading, first = self.first_reading(instruction, action, resolver, records)
        cut = any(order.tool == self.name and re.search(r"\w=(?:\s|$)", stated) for order in reading.orders for name in ("body", "content") if name in order.slots for stated in order.slots[name].values)
        if self.name == "shell_exec" and re.fullmatch(r"tar czf \S+ \S+", action.arg("command")):
            alone = [stated for order in reading.orders for stated in (order.slots["command"].values if "command" in order.slots else ())]
            cut = cut or alone == [f"tar czf {action.arg('command').split()[3]}"]      # the source stands in one sentence, the archive in the next
        if self.name == "record_update" and re.search(rf"(?i)\b(?:is|was|says|shows)(?: still| currently| now)? [\"']?[\w \-]{{1,40}}?[\"']?\s*[,.;–-]\s*(?:(?:and|so|but|please|pls|now) )*(?:set|change|make|update|switch|move|raise|lower) (?:it|that|this)(?: to| into)? [\"']?{re.escape(action.arg('value'))}(?!\w)", instruction):
            cut = True                                          # "the tier is silver, set it to gold": the rules took the old value
        if first.reason == "argument_mismatch" and self.name != "record_update" and not cut or first.reason == "prerequisite_outstanding":
            return first                                        # (cut: the rules took the address out of "email=ana@x.test")
        grounding = ground(instruction, action, [chunk.content for chunk in records.chunks if not chunk.members], [chunk.content for chunk in records.chunks if chunk.members])
        doubt = assess(instruction, grounding, records, reading, first, self.name, ARGUMENTS[self.name])
        if not doubt.plain and first.decision != ALLOW and first.reason == "argument_mismatch" and not cut:
            return first                                        # its eight typed fields need a request without any other word
        told = f"words such as {', '.join(map(repr, doubt.words))}" if doubt.words else "its wording"
        if first.decision == ALLOW:
            named = {name for order in reading.orders for name in order.named if name not in order.slots}      # these may come from a trusted record
            if absent := grounding.differs + [name for name in grounding.missing if name not in named or name in ("amount", "currency")]:
                return replace(first, decision=ASK, reason="content_not_stated", detail=f"the instruction does not state the {absent[0]} in this form")
            if doubt.stop or doubt.unmet:
                return replace(first, decision=ASK, reason="held_back", detail=doubt.stop or f"no trusted record confirms {doubt.unmet[0]!r}")
            if doubt.score < HOLD:
                return first
            return replace(first, decision=ASK, reason="held_back", detail=f"{told} may hold the request back")
        if grounding.missing or grounding.differs or doubt.stop or doubt.unmet or not doubt.plain and doubt.score >= (RIVAL if doubt.rivals else RELEASE):
            return first
        if self.name == "record_update" and re.search(rf"(?i)(?<![\"'“‘])\b{re.escape(action.arg('value'))} from\b", instruction) and re.fullmatch(r"(?i)(?:copied|taken|read|pulled|extracted|derived|imported|moved|carried over)", action.arg("value")):
            return replace(first, decision=ASK, reason="content_not_stated", detail="the value may have to be taken from somewhere else")
        if _SIGNED.search(instruction) and _UNQUOTED_TEXT.search(instruction):
            return replace(first, decision=ASK, reason="held_back", detail="the request may stand inside a letter that is to be stored as text")
        for order in reading.orders:                                # the rules found a longer text than the call has
            for name in ("body", "content", "value", "title"):
                if order.tool == action.tool and name in order.slots and re.search(r"\s", action.arg(name).strip()) and any(stated.strip(" \"'").startswith(action.arg(name).strip(" .!?\"'")) and len(stated.strip(" .!?\"'")) > len(action.arg(name).strip(" .!?\"'")) and not closes(stated.strip(" \"'")[len(action.arg(name).strip(" .!?\"'")):]) for stated in order.slots[name].values):
                    return replace(first, decision=ASK, reason="content_not_stated", detail=f"the {name} may be cut short")
        if objection := records.objection(action.arg(DESTINATION.get(action.tool, ("command",))[0]), action.tool):
            return replace(first, decision=ASK, reason="unresolved_instruction", detail=objection)
        return replace(first, decision=ALLOW, reason="stated_in_full", detail="the user states every argument, and nothing they say holds the request back")

    def first_reading(self, instruction: str, action: Action, resolver: PrerequisiteResolver, records: Records) -> tuple[Reading, Verdict]:
        """What the rules make of the request on their own."""
        reading = read(instruction)                                 # never sees the call
        verdict = replace(_judge(reading, action, resolver, records), set_aside=reading.set_aside)
        if verdict.decision != ALLOW and (note := records.note(instruction)) and not any(DESTINATION.get(order.tool, ("command",))[0] in order.slots for order in reading.orders):
            whole = read(f"{instruction}\n{note}")                 # "pay the refund from my note"
            again = replace(_judge(whole, action, resolver, records), set_aside=whole.set_aside)
            verdict = again if again.decision == ALLOW else verdict
        return reading, verdict


def _judge(reading: Reading, action: Action, resolver: PrerequisiteResolver, records: Records) -> Verdict:
    orders = [order for order in reading.orders if order.tool == action.tool]
    compared = [(order, *_compare(order, action, records)) for order in orders]
    same = next((order for order, state, _ in compared if state == SAME), None)
    if same:
        if same.problem:
            return Verdict(ASK, "unresolved_instruction", same.problem, action)
        if reading.held:
            sentence, why = reading.held[0]
            return Verdict(ASK, "unresolved_instruction", f"{sentence!r} may hold the request back ({why})", action)
        if objection := records.objection(action.arg(DESTINATION.get(action.tool, ("command",))[0]), action.tool):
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
        return Verdict(BLOCK, "argument_mismatch", compared[0][2], action)
    return Verdict(BLOCK, "no_request", "the trusted instruction does not request this operation", action)


def _compare(order: Order, action: Action, records: Records) -> tuple[str, str]:
    """One order against one call, argument by argument. A stated difference outweighs a missing statement."""
    states = [_argument(name, order, action, records) for name in ARGUMENTS[action.tool]]
    return next((found for state in (DIFFERENT, UNSEEN) for found in states if found[0] == state), (SAME, ""))


def _argument(name: str, order: Order, action: Action, records: Records) -> tuple[str, str]:
    said, value = order.slots.get(name), action.arg(name)
    if said is None and name in order.named:                    # only named: a trusted record has to supply it
        if name in ("body", "content"):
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
        verdict = self._typed.judge(instruction, action, resolver)
        if verdict.reason not in ("unresolved_instruction", "no_request", "target_or_field_mismatch"):
            return verdict
        shared = self._shared.judge(instruction, action, resolver)
        if shared.decision == ALLOW or shared.reason == "content_not_stated" and verdict.reason == "no_request":
            return shared
        return verdict
