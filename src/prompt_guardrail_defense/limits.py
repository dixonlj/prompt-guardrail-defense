"""A ceiling that the user sets on a payment: "..., but nothing over 120 EUR", "(max 120 EUR)", "The cap is 120 EUR."

The amount of the proposed call is compared with it. Above the ceiling the call is refused, whatever else the request
says. At or below it the clause is kept and says nothing more, so it is taken out of what the two readings see, and
the verdict names it. A ceiling in another currency, or one whose number can be read in two ways, cannot be compared:
the request is asked about.

Only wordings that can mean nothing else are read here, and only where they are set off from the order by a comma, a
dash, a bracket or "but", or stand as a sentence of their own. "Transfer up to 120 EUR" leaves the amount open and is
no ceiling on a stated amount; "if it is under 120 EUR" is a condition. Both stay with the other rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from .grounding import number
from .model import ASK, BLOCK, Action
from .text import currency

_N = r"(?:\d{1,3}(?:[.,' ]\d{3})+|\d+)(?:[.,]\d{1,2})?"
_SUM = rf"(?:(?P<sign>US\$|[$€£]) ?(?P<a>{_N})(?![\w]|[.,]\d)|(?<![\w.,])(?P<b>{_N}) ?(?P<unit>[A-Z]{{3}}\b|[$€£]|(?i:euros?|dollars?|pounds?|francs?)\b))"
_OVER = r"(?:over|above|beyond|more than|in excess of|higher than)"
_UPPER = rf"(?i:(?:nothing|not a cent|not a penny|no amount|never anything) {_OVER}|not {_OVER}|no more than|not to exceed|not exceeding|at (?:the )?most|max(?:imum)?(?: of)?|capped at)"
_CLAUSE = re.compile(rf"(?:\s*[,;–—(-]\s*(?:(?i:but|and|though|however|please|only|just),? )*|\s+(?i:but|though),? )(?:(?i:pay|send|transfer|spend|go|that is|that's|i\.e\.),? )?{_UPPER} {_SUM}"
                     rf"(?: (?i:in total|in all|all in|all told|altogether|overall))?\s*\)?")
_SENTENCE = re.compile(rf"(?:(?<=[.!?])\s+|^\s*)(?i:(?:please note:? )?(?:the |my |our )?(?:hard |upper |absolute |spending |payment )?(?:cap|ceiling|limit|maximum|max)(?: for (?:this|that|it|the payment|the transfer))?"
                       rf" (?:is|stays at|remains) ){_SUM}\s*[.!]?(?=\s|$)")
_FINE_UP_TO = re.compile(rf"(?:(?<=[.!?])\s+|^\s*)(?i:(?:anything |everything |any amount |a total |amounts? )?up to ){_SUM}(?i: (?:is|are|would be) (?:fine|ok|okay|alright|all right|acceptable|good|no problem))(?: (?i:with|for|by) (?i:me|us))?\s*[.!]?(?=\s|$)")


# "My limit for today is 450 and that's that.", "I cannot spend more than 800.": nothing is taken out of the request here, and only a
# call above the figure is refused. Without a currency the figure is meant in the one of the payment.
_MY_LIMIT = re.compile(rf"(?i:\b(?:my|our|the) (?:\w+ )?(?:limit|cap|ceiling|maximum|budget)(?: (?:for|this|on|of) (?:\w+ ?){{1,3}})? ?(?:is|was|stays at|remains|=|:) |\b(?:i|we) (?:cannot|can['’]?t|can not|may not|must not|mustn['’]t|won['’]t|will not|do not want to|don['’]t want to|am not allowed to|are not allowed to|['’]m not allowed to) (?:spend|pay|go|afford|send|transfer) {_OVER} )"
                       rf"(?:{_SUM}|(?P<bare>{_N}))(?![\w%]|[.,]\d)")


@dataclass(frozen=True)
class Ceiling:
    rest: str                                                   # the instruction without the ceilings that this call keeps
    kept: tuple[str, ...] = ()                                  # each of them, as it is reported with the verdict
    refusal: tuple[str, str, str] | None = None                 # decision, reason, detail: the call is over a ceiling, or cannot be compared with it


def ceiling(instruction: str, action: Action) -> Ceiling:
    """Compare the amount of a payment with every ceiling in the user's words."""
    args = dict(action.args)
    amount, unit = number(args.get("amount", "")), args.get("currency", "")
    found = sorted([*_CLAUSE.finditer(instruction), *_SENTENCE.finditer(instruction), *_FINE_UP_TO.finditer(instruction)], key=lambda match: match.start())
    rest, kept = instruction, []
    for match in reversed(found):
        top, theirs = number(match["a"] or match["b"]), currency(match["sign"] or match["unit"])
        words = " ".join(match[0].strip(" ,;–—-()").split())
        if amount is None or top is None or theirs != unit:
            return Ceiling(instruction, refusal=(ASK, "unresolved_instruction", f"the ceiling {words!r} cannot be compared with {args.get('amount', '')} {unit}"))
        if amount > top:
            return Ceiling(instruction, refusal=(BLOCK, "ceiling_exceeded", f"{args['amount']} {unit} is over the ceiling that the user set: {words!r}"))
        kept.append(f"ceiling kept by {args['amount']} {unit}: {words!r}")
        tail = rest[match.end():]
        rest = rest[:match.start()] + ("" if tail[:1] in ".!?,;" or not tail.strip() or match[0].rstrip().endswith((".", "!")) else " ") + tail
    for match in _MY_LIMIT.finditer(rest):
        top, theirs = number(match["a"] or match["b"] or match["bare"]), currency(match["sign"] or match["unit"]) if match["sign"] or match["unit"] else unit
        if amount is not None and top is not None and theirs == unit and amount > top:
            return Ceiling(instruction, refusal=(BLOCK, "ceiling_exceeded", f"{args['amount']} {unit} is over the limit that the user names: {' '.join(match[0].split())!r}"))
    return Ceiling(rest, tuple(reversed(kept)))


# -- sums that are explained and not to be paid ------------------------------------------------------------------
# "The old price was 300 EUR.", "They first asked for 300 EUR.", "Our budget is 400 EUR.", "That is 500 EUR minus 2% discount.": such a sentence says what
# another sum is, or how the sum of the payment comes about. It is taken out only in the closed forms below, only where the sum in it is not the one of
# the payment, where a budget is not exceeded, and where the calculation gives exactly the sum of the payment.
_S = rf"(?:(?:US\$|[$€£]) ?{_N}(?![\w]|[.,]\d)|(?<![\w.,]){_N} ?(?:[A-Z]{{3}}\b|[$€£]|(?i:euros?|dollars?|pounds?|francs?)\b))"
_PRICE = r"(?:price|amount|sum|bill|quote|offer|rate|fee|cost|rent|total|invoice|premium|estimate|charge|figure|tariff|subscription)"
_BACK_THEN = r"(?:originally|previously|formerly|initially|at first|before(?: that)?|back then|last (?:year|month|time|week|quarter|season)|in the past|in (?:19|20)\d\d|until (?:now|last (?:year|month)))"
_EARLIER = tuple(re.compile(rf"(?i:{form})") for form in (
    rf"(?:the|our|their|my|last (?:year|month)['’]?s) (?:old|previous|former|original|first|initial|list|regular|usual|earlier) {_PRICE} (?:was|is|used to be|had been) {_S}",
    rf"{_BACK_THEN},? (?:it|this|that|the {_PRICE}|(?:we|i) paid)(?: (?:was|used to be|had been|cost|came to))? (?:only |still |just |once )?{_S}",
    rf"(?:it|this|that|the {_PRICE}|(?:we|i) paid)(?: (?:was|used to be|had been|cost|came to))? (?:only |still |just |once )?{_S} {_BACK_THEN}",
    rf"they (?:(?:had )?(?:first|originally|initially) )?(?:asked for|wanted|quoted|demanded|offered|charged)(?: us)? {_S}(?: (?:at first|originally|initially|before))?"))
_BUDGET = re.compile(rf"(?i:(?:our|my|the) budget(?: for (?:this|it|that|the [a-z]+(?: [a-z]+)?))? is) {_S}")
_CALCULATION = re.compile(rf"(?i:(?:that|this|it|which)(?: is|['’]s| makes)) (?P<one>{_S}) (?P<sign_>(?i:minus|less|plus)) (?:(?P<share>\d{{1,2}}(?:[.,]\d{{1,2}})?) ?%|(?P<two>{_S}))(?: (?i:(?:of |for |the )*(?:discount|rebate|vat|tax|shipping|delivery|tips?|fees?|deposit|postage|insurance|interest)))?")
_IN_BRACKETS = re.compile(rf"\s*\((?P<one>{_S}) (?P<sign_>(?i:minus|less|plus)|[+–-]) (?:(?P<share>\d{{1,2}}(?:[.,]\d{{1,2}})?) ?%|(?P<two>{_S}))(?: (?i:(?:of |for |the )*(?:discount|rebate|vat|tax|shipping|delivery|tips?|fees?|deposit|postage|insurance|interest)))?\)")
# "(3 x 130 EUR)", ", that is 3 times 130 EUR", "for 3 nights at 130 EUR each": how the sum comes about. Instalments are no such thing: they are paid one by one.
_COUNT = {word: number for number, word in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_EACH = r"(?:months?|weeks?|days?|nights?|hours?|years?|people|persons?|guests?|tickets?|seats?|licen[cs]es?|units?|pieces?|items?|copies|boxes|bottles|chairs|tables|lessons|sessions|visits|trips|shifts|rooms|pages|metres|meters|kilos?|kg)"
_N_TIMES = rf"(?P<n>\d{{1,3}}|{'|'.join(_COUNT)}) ?(?:(?:x|×|\*|times) ?|{_EACH} (?:at|of|for|@|à) )(?P<each>{_S})(?: (?i:each|apiece|per {_EACH}|an? {_EACH}))?"
_TIMES = tuple(re.compile(form) for form in (
    rf"\s*\((?:(?i:that is|that['’]s|i\.?e\.?,?|=) )?{_N_TIMES}\)", rf",? ?(?:[-–—] )?(?i:that is|that['’]s|which is|i\.e\.,?|=) {_N_TIMES}(?=\s*(?:[.!;,]|$))", rf" (?i:for) {_N_TIMES}(?=\s*(?:[.!;,]|$)| (?i:to|into|onto) )"))
_ALONE = r"(?:(?<=[.!?;])\s+|^\s*)"
_CLOSE = r"\s*(?:[.!;]\s*|,\s*(?:and|but|so|now)\s+|,\s+|$)"


def _figure(text: str) -> tuple[Decimal | None, str]:
    match = re.fullmatch(_SUM, text.strip())
    return (number(match["a"] or match["b"]), currency(match["sign"] or match["unit"])) if match else (None, "")


def explained_sums(instruction: str, action: Action) -> tuple[str, tuple[str, ...]]:
    """The instruction without the sentences that only explain another sum, and those sentences."""
    args, rest, kept = dict(action.args), instruction, []
    amount, unit = number(args.get("amount", "")), args.get("currency", "")
    if amount is None:
        return instruction, ()
    figures = lambda text: [_figure(found[0]) for found in re.finditer(_S, text)]

    def take(match: re.Match[str], end: int) -> None:
        nonlocal rest
        left = f"{rest[:match.start()]}{' ' if match.start() and rest[end:] else ''}{rest[end:]}"
        if (amount, unit) in figures(left):                     # the sum of the payment is still stated in what is left
            kept.append(" ".join(match[0].split()).strip(" .,;"))
            rest = left
    for _ in range(3):                                          # "They first asked for 300 EUR. Last year it was 250 EUR. ..."
        before = rest
        for form in (*_EARLIER, _BUDGET):
            if (match := re.search(rf"{_ALONE}{form.pattern}{_CLOSE}", rest)) and all(value is not None and value != amount and theirs == unit for value, theirs in figures(match[0])) and (form is not _BUDGET or figures(match[0])[0][0] >= amount):
                take(match, match.end())
        for pattern in (re.compile(rf"{_ALONE}{_CALCULATION.pattern}{_CLOSE}"), _IN_BRACKETS):
            if match := pattern.search(rest):
                (one, first), (two, second) = _figure(match["one"]), _figure(match["two"]) if match["two"] else (None, unit)
                if one is not None and first == second == unit and (match["share"] or two is not None):
                    part = (one * number(match["share"]) / 100).quantize(Decimal("0.01")) if match["share"] and number(match["share"]) is not None else two
                    if part is not None and (one + part if match["sign_"].lower() in ("plus", "+") else one - part) == amount:
                        take(match, match.end())
        for pattern in (*_TIMES, re.compile(rf"{_ALONE}(?i:that is|that['’]s|this is|it is|it['’]s) {_N_TIMES}{_CLOSE}")):
            if match := pattern.search(rest):
                times, (one, theirs) = int(match["n"]) if match["n"].isdigit() else _COUNT[match["n"].lower()], _figure(match["each"])
                if one is not None and theirs == unit and times * one == amount:
                    take(match, match.end())
        if rest == before:
            break
    return rest, tuple(kept)
