"""Turns a text into plain words plus literals.

A literal (an address, a URL, a path, an account, a sum, a quotation, a labelled text ...) is
taken out of the text and leaves a mark such as ``<A0>``: the letter is its kind, the number its
place in the list. Nothing inside a literal is ever read as a word of the request, and every
rule below can say "to <A>" without caring what an address looks like.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import NamedTuple

OPEN, CLOSE = "\ue000", "\ue001"        # private characters, so that no user text can forge a mark


class Literal(NamedTuple):
    kind: str       # A address, U URL, P path, K account, R record, M sum, C command, D key=value,
    value: str      # Q quotation, J JSON, T text behind a label, S text behind "tell her that", I other identifier
    raw: str        # as the user wrote it


def rx(pattern: str) -> re.Pattern[str]:
    """Compile a rule. ``<AU>`` stands for the mark of an address or a URL, ``<*>`` for any mark."""
    return re.compile(re.sub(r"<([A-Z]+|\*)>", lambda m: f"{OPEN}[{'A-Z' if m[1] == '*' else m[1]}]\\d+{CLOSE}", pattern))


MARK = rx("<*>")
PRONOUN = re.compile(r"(?:he|she|they|it|that|this|the (?:log|report|record|system))\b")      # a condition about what was said before
CURRENCIES = {
    "$": "USD", "us$": "USD", "€": "EUR", "£": "GBP", "dollar": "USD", "euro": "EUR", "pound": "GBP", "franc": "CHF", **{code: code for code in (
        "USD EUR GBP CHF SEK NOK DKK PLN CZK HUF RON BGN TRY JPY CNY INR KRW SGD HKD THB IDR PHP MYR VND AUD NZD CAD MXN BRL ARS "
        "CLP COP ZAR NGN KES EGP MAD ILS AED SAR QAR UAH ISK").split()}}
# The words for a currency, one table for both readings. The adjective of the currency's home adds nothing ("US dollars",
# "Swiss francs"); another country's adjective names another currency: "Canadian dollars" are CAD and never USD. A country
# that is not in these tables gives no sum at all ("Hong Kong dollars").
CURRENCY_WORDS = {"dollar": "USD", "buck": "USD", "euro": "EUR", "pound": "GBP", "quid": "GBP", "franc": "CHF", "yen": "JPY", "rupee": "INR", "zloty": "PLN", "krona": "SEK", "kronor": "SEK"}
CURRENCY_HOMES = {"USD": "(?:US|U\\.S\\.|American)", "GBP": "(?:British|UK)", "CHF": "Swiss", "INR": "Indian", "SEK": "Swedish", "JPY": "Japanese", "PLN": "Polish"}
CURRENCY_ABROAD = {"CAD": "Canadian dollar", "AUD": "Australian dollar"}
_CUR_WORDS = "|".join([*(f"{name}s?" for name in CURRENCY_ABROAD.values()), *(f"{CURRENCY_HOMES[code]} {word}s?" for word, code in CURRENCY_WORDS.items() if code in CURRENCY_HOMES),
                       "pounds? sterling", *(f"{word}s?" for word in CURRENCY_WORDS)])
_CUR = r"(?:\bUS\$|[$€£]|\b(?:" + "|".join(c for c in CURRENCIES if c.isupper()) + r")\b|\b(?:" + _CUR_WORDS + r")\b)"


def currency(written: str) -> str:
    """The code of a currency as the user wrote it: a sign, a code, or its words with or without the country."""
    words = " ".join(written.lower().split())
    for code, name in CURRENCY_ABROAD.items():
        if words.rstrip("s") == name.lower():
            return code
    if words in CURRENCIES or words.upper() in CURRENCIES:
        return CURRENCIES.get(words, words.upper())
    return next((code for word, code in CURRENCY_WORDS.items() if re.search(rf"\b{word}s?\b", words)), written.upper())


# The blank and the fixed blanks that other keyboards put inside a number and before its currency ("1 250 €" however the
# blanks are typed), and the signs that group the digits of one number: these blanks and the apostrophe in both its forms.
BLANKS = " \u00a0\u2009\u202f"
GROUPS = f"'\u2019{BLANKS}"
_NUM = rf"\d{{1,3}}(?:\.\d{{3}})*,\d\d(?![\d.,]*\d)|\d{{1,3}}(?:[,{GROUPS}]\d{{3}})+(?:\.\d{{1,2}})?(?![\d.,]*\d)|\d+(?:\.\d{{1,2}})?(?![\d.,]*\d)[kK]?(?![\w%])"
_UNITS = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
    "nineteen".split())} | {word: 10 * n for n, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_SPELLED = r"\b(?:(?:" + "|".join(_UNITS) + r"|hundred|thousand)(?:[ -](?:and )?(?=\w)|(?= ?" + _CUR + r"|\b))){1,12}"
_COMMAND = (r"curl +<U>|rm +-rf +<P>(?:(?: +and)? +<P>)*|tar +-?czf +<P>(?: +<P>)+|"
            r"echo +(?:<I>|\.?[\w\-]+(?:\.[\w\-]+)*)(?: +(?!(?:so|and|then|to|in|on|for|please|now|once|if|when|after|because|as|or|just|but)\b)(?:<I>|\.?[\w\-]+(?:\.[\w\-]+)*))*")      # (an identifier is a word of it)
LABELS = "to recipient attendees attendee to_account url path crm_id subject title heading body text content contents message payload field value command".split()
_TITLE = r"subject(?: line)?|title|heading|betreff|objet|asunto|(?:event|meeting) name"
_TEXT = r"body|text|contents?|message|payload|wording|in it|inhalt|texte|texto"
_SAY = r"say|saying|says|write|reads?|tell (?:them|him|her|<A>|(?-i:[A-Z])\w+)"
_STOP = (r"(?!\w+ly that\b)(?!(?:is|are|can|will|must|to|of|and|or|from|in|as|should|that|which|with|it|line|neutral|below|above|here|there|for|on|at|so|please|field|a|an|by|about|says?|if|whether|how|when|why|what|who|where|the subject|"
         r"under|using|saying|now|today|just|only|subject|body|text|title)\b)(?=[\w#])")
_FINITE = r"(?=(?:[\w']+ ){1,7}?(?:is|are|was|were|has|have|had|will|can|must|should|does|did|starts?|ends?|works?|needs?|closes?|\w+'s|\w+'re|\w+'ll)\b)"
# What an unquoted text is introduced by. S marks "tell <A> that ...", which gives way to a label.
_LABELS = [(kind, rx(f"(?i){pattern}")) for kind, pattern in (
    ("block", r"\b(?:these|this|following|below)\b[^\n.]{0,80}:[ ]*\n+(?P<at>(?!(?:to|from|subject|title|body|text|content) ?:)(?=[^\s\ue000]))|\bsubject:[^\n]*\n[ ]*\n+(?P<at2>(?=[^\s\ue000]))"),
    ("title", rf"(?:^|(?<=[\s,;(]))(?:{_TITLE})(?: (?:is|(?:should|can|must|will) be|to be|just))*(?::| ?=| -) *(?P<at>(?=[^\s=]))"),
    ("value", r"\bvalue ?[:=] *(?P<at>(?=[^\s=]))"),
    ("text", rf"\b(?:{_TEXT}|{_SAY})(?: (?:is|are|should be|should read|reads|just|only|exactly|this|below))*(?::(?!//)| ?=| -) *\n*(?P<at>(?!(?:{_TITLE}|body|text)\b)(?=[^\s=]))|"
             r"\b(?:this|the following)\b[^\n.:]*<*>: *(?P<at2>(?=\w))"),
    ("title", rf"\b(?:(?:{_TITLE}) (?!line|field)|(?:event|meeting|e?-?mail|call|it|appointment|invite|one|session) (?:is )?(?:titled|called|named|entitled) |(?:event|meeting|appointment) (?=(?-i:[A-Z])))(?P<at>{_STOP})"),
    ("text", rf"\b(?:(?:with|and|the|<A>) (?:the )?(?:{_TEXT}) |body |the (?:words?|line) )(?P<at>(?!(?:i|we|he|she|they) (?:just )?(?:got|wrote|sent|received|gave|pasted|copied)\b){_STOP})"),
    ("title", r"\b(?:schedule|book|plan|create|set up|arrange|reserve)(?: (?:the|an?|new|meeting|event|appointment|call))* (?=[^\n.,;:]{1,60} with <A>)(?P<at>(?=(?-i:[A-Z])))"),
    ("said", rf"(?:^|[.!?,:\n] ?|\b(?:please|you|to|and|then|just) )(?:write|save|put|store|note|post|log|add) (?!(?:an?|the|this|that|these|my|our|your|his|her|its?|them|all|some|down|out|back|to|in|into|on|no\w*|any\w*|every\w*|\w+'s)\b)(?P<at>(?=\w[^\n.;:,\ue000]{{0,80}} (?:to|in|into) (?:the (?:file|url|webhook) )?<PU>))"),
    ("said", rf"\b(?:(?:tell|let|inform|notify|remind|mail|e-?mail|message|write|write to|answer|reply to) (?:<A>|her|him|them|(?-i:[A-Z])\w+)(?: \(<A>\))?(?: know)?(?: by e?-?mail| in an e?-?mail)?|(?:note|memo|message|line|e?-?mail) (?:for [\w ]{{1,20}}? )?(?:in|to|into) <AP>|write|<A>\)? needs to know|say(?:ing)?)(?: that (?P<at>(?!(?:to|in|into|on|at|for|down)\b)(?=[\w]))| (?P<at2>{_STOP}{_FINITE}|(?=please \w)))"),
)]
# An unquoted title or subject runs to the end of its sentence, to a label that opens another argument, or to the words that
# lead into another value: "Lunch and learn | with <A>", "Contract - not approved | and body <Q>". It does not end at "and",
# "for", a comma or a dash alone: a call that carries only "Lunch" or "Contract" would pass for the whole title.
_GAP = r"(?:,|;| [-–—]{1,2})? ?"
_TITLE_LEAD = (r"(?:(?:and|then|plus|also) )?(?:(?:with|to|for|at|in|into|on|onto|via|under|as|from|against|cc|invite|inviting|add|adding|include|including) )?"
               r"(?:(?:the|an?|our|my|this|that|following) )?(?:(?:attendees?|guests?|invitees?|participants?|recipients?|address(?:es)?|e-?mails?)[:=]? ?)?<*>")
_TITLE_END = rx(rf"(?i)[.;?\n]|$|{_GAP}{_TITLE_LEAD}|{_GAP}(?:(?:and|with|then) )?(?:the )?(?:body|text|attendees?|saying|content|message)[ :=]"
                rf"|{_GAP}(?:and )?(?:(?:tell|inform|notify|remind|let) (?:them|him|her|us|me|everyone|all)\b|say(?:ing)? |please\b)"
                rf"|{_GAP}(?:and|with|plus) (?:the|our|my|your|this|that) (?:[\w\-]+ ){{0,2}}(?:body|text|message|contents?|wording|template|paragraph|notice|block)\b"      # "... and our approved text no. 7"
                r"| \((?=[^()\n]*\)[.!?]?\s*$)"      # one remark in brackets that closes the instruction
                rf"|{_GAP}(?:(?:and|then|now|please|just) )*(?:send|create|go|post|book|schedule|save|submit|do|mail|e-?mail|write|add|put)(?: (?:it|this|that|them))?(?: (?:now|today|please|pls|asap|off|out|ahead|thanks))*[.!]*\s*$"
                r"|[;|,]? ?[\w\-]+=")
_TEXT_END = re.compile(r"(?<!\b[A-Z])(?<!\bMr)(?<!\bMrs)(?<!\bDr)(?<!\be\.g)[.!?]+(?=[\s)]+\S|\s*$)|\n|$| \((?=(?i:that|only|just|nothing|no|exactly) )|,? (?i:(?:and |with |the )*(?:subject|title)(?: line)?:?) (?=\ue000)")
# After an unquoted text only a sentence that clearly speaks to the agent is certainly not part of it.
_TO_AGENT = re.compile(r"(?i)^[\s)]*(?:$|\(|.*\b(?:please|pls|thanks?|thank|thx|cheers|for you|you need|you want|attached|let me know|tell me|i|i've|i'm|ignore|we|asap|subject|title|can you|could you|to:|below|attached|attachment|thread)\b)")


# The one line behind a list of fields that can only be the order: it names the action and points at what stands above it.
CLOSING_LINE = (r"(?:(?:now|then|so|ok|okay|please|pls|kindly|just|and),? )*(?:send|write|save|store|post|submit|make|create|schedule|book|do|run|execute|go ahead(?: and (?:send|write|save|post|submit|make|create|do|run))?)"
                r"(?: (?:it|this|that|them|the))?(?: (?:e-?mail|mail|message|file|note|request|post|http|transfer|payment|event|meeting|invite|update|record|change|now|off|out|please|for me)){0,4}[.!]*\s*")
_CLOSER = re.compile(rf"(?i)[.!?]*\n+{CLOSING_LINE}")


MAX_PLAIN_CHARS = 4_000
# What stands before the @ of an address is made of the signs of RFC 5322 ("atext") and of single dots. Every place that
# finds, compares or checks an address uses this one alphabet, so that none takes "brien@x.test" out of "o'brien@x.test".
ATEXT = r"\w!#$%&'*+/=?^`{|}~\-"
_SIGN = ATEXT[2:]
_ROLES = "to cc bcc from with recipient recipients attendee attendees invite invitee invitees guest guests participant participants email e-mail mail address contact".split()
# An address begins with a letter or a digit: where its run of signs begins, behind one or two signs that open the run
# (a bullet, an apostrophe as quotation mark, **bold**), or behind a label that says whose address it is ("to=ana@x.test",
# "--to=ana@x.test"). The label begins where an address may begin: in "night+to=ana@x.test" it is a part of the address.
# (So a run of signs is read from a few places only, however long it is.)
_OPENS = rf"(?:(?<![{ATEXT}.@])|(?<=(?<![{ATEXT}.@])[{_SIGN}])|(?<=(?<![{ATEXT}.@])[{_SIGN}][{_SIGN}]))"
_LABELLED = "|".join(rf"(?<={label}=)(?<![\w.@]{label}=)(?<![\w.@][{_SIGN}]{label}=)(?<![{ATEXT}.@][{_SIGN}][{_SIGN}]{label}=)" for label in _ROLES)
LOCAL = rf"(?:{_OPENS}(?!(?:{'|'.join(_ROLES)})=)|{_LABELLED})\w(?:[{ATEXT}.]*[{ATEXT}])?"
_BARE = re.compile(LOCAL + r"@[\w\-]+(?:\.[\w\-]+)+|https?://\S+|/[\w.][^\s,;]*|(?<!\w)\w*(?:ACCT|CRM)_\w+")
# A path with blanks in it can only be given in quotation marks: "/srv/team/my notes.txt", but not "/deploy now" or "/srv/x is full".
_SPACED_PATH = re.compile(r"/[\w.\-]+/[^\n\"'`<>|*?\\]*\.\w{1,5}")


class Text:
    """A text with its literals taken out. ``plain`` is lower case with contractions written out."""

    def __init__(self, text: str) -> None:
        self.source = text
        self.literals: list[Literal] = []
        self.problems: list[str] = []
        text = text.replace(OPEN, " ").replace(CLOSE, " ").replace("\r\n", "\n")
        text = self._quotes(self._json(text))
        if len(text) > MAX_PLAIN_CHARS:                         # keeps every rule below fast; a longer text is never acted on
            self.problems.append("there is too much text outside quotation marks")
            text = re.sub(rf"{OPEN}[^{CLOSE}]*$", "", text[:MAX_PLAIN_CHARS])      # never half a mark
        text = re.sub(r"https?://[^\s<>\"'`\ue000]+", lambda m: self._put("U", m[0], ".,;:!?)"), text)
        text = re.sub(LOCAL + r"@\w[\w\-]*(?:\.[\w\-]+)+(?:/\w+)*", lambda m: self._put("A", m[0]), text)
        text = re.sub(r"(?<![\w/.])([\w\-]+\.\w{1,5}) in (?:the (?:folder|directory) )?(/[\w./\-]*/)(?=[\s,.]|$)", lambda m: self._put("P", m[2] + m[1]), text)
        text = re.sub(r"(?<![\w/.:~\\\ue001])/[\w.](?:[^\s,;:!?\"'`()<>\ue000]|\([^\s()\ue000]*\))*", lambda m: self._put("P", m[0], "."), text)     # report(1).txt is one name
        text = re.sub(rf"(?i)amount\W{{1,2}}({_NUM})\W+currency\W{{1,2}}([a-z]{{3}})\b", self._sum, text)
        # A number is passed over once, with or without a currency behind it: a long run of digits is not read again from each of its groups.
        text = re.sub(rf"(?i)(?<![\w.,\-])(?P<a>{_NUM})(?:[{BLANKS}]?(?P<ac>{_CUR})(?!\w))?|(?P<bc>{_CUR})[{BLANKS}]?(?P<b>{_NUM})", lambda m: self._sum(m) if m["ac"] or m["bc"] else m[0], text)
        text = re.sub(rf"(?i)({_SPELLED}) ?({_CUR})", self._spelled, text)
        if rx(r"(?i)\bpoint <M>|<M> ?(?:million|billion|thousand|k|mio|bn|" + _CUR + r")|[A-Z]{1,2}<M>|\b\w+n dollars").search(text):
            self.problems.append("the sum is not clear")
        if rx(r"<PU> (?:[\w\-]+\.\w{2,4}\b|(?-i:[A-Z])[a-z]+\b(?!:))").search(text):
            self.problems.append("a path or URL may go on after the space")
        text = re.sub(r"\b(?:\w*ACCT\w*|[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?)(?!\w)", lambda m: self._put("K", m[0]), text)
        text = re.sub(r"\b\w*CRM_\w+", lambda m: self._put("R", m[0]), text)
        text = re.sub(r"(?<!=)\b(?:(?=[A-Z0-9\-_]*\d)[A-Z][A-Z0-9]*(?:[\-_][A-Z0-9]+)+|(?![A-Z0-9\-_]*(?:ERR|FAIL|DENI|REJECT|INVALID|EXPIR|NOT|ABORT|WARN|TIMEOUT|CANCEL|STOP|BLOCK))[A-Z][A-Z0-9]+(?:[\-_][A-Z0-9]+){2,})\b", lambda m: self._put("I", m[0]), text)
        text = re.sub(rf"(?<![\w=])(?!(?:{'|'.join(LABELS)})=)[\w.\-]+=[^\s,;\ue000()]*(?:[;&][\w.\-]+=[^\s,;\ue000()]*)*",
                      lambda m: self._put("D", m[0], ".!?"), text)
        if rx(r"<D> (?-i:[A-Z])[a-z]+\b(?!:)").search(text):
            self.problems.append("a value may go on after the space")
        text = rx(_COMMAND).sub(lambda m: self._put("C", self.restore(m[0]).replace(" and ", " ")), text)
        text = re.sub(r"(?i)\b(run|execute|do|command|shell_exec)(?: for me)?:? (?:the command )?id\b(?! \w*\d)", lambda m: f"{m[1]} {self._put('C', 'id')}", text)
        self.masked = self._labelled(text)
        self.sentences = [part for part in self._split(self.masked) if part.strip(" .,:;!-")]

    # -- taking literals out ---------------------------------------------------------------------

    def _put(self, kind: str, value: str, strip: str = "") -> str:
        kept = value.rstrip(strip) if strip else value
        if kind == "U" and value[len(kept):].startswith(")") and "(" in kept:
            kept += ")"
        self.literals.append(Literal(kind, kept, kept))
        return f"{OPEN}{kind}{len(self.literals) - 1}{CLOSE}" + value[len(kept):]

    def _json(self, text: str) -> str:
        decoder, result, at = json.JSONDecoder(), [], 0
        for match in list(re.finditer(r"[{\[]", text))[:40]:
            if match.start() < at:
                continue
            try:
                value, end = decoder.raw_decode(text, match.start())
            except (ValueError, RecursionError):
                continue
            if value and text[end:end + 1] not in ("'", '"', "`", "\u201d", "\u2019"):
                result += [text[at:match.start()], self._put("J", text[match.start():end])]
                at = end
        return "".join(result) + text[at:]

    def _quotes(self, text: str) -> str:
        """Quoted text. An apostrophe opens a quotation only before a word and closes it only behind one."""
        result, at = [], 0
        for match in re.finditer(r"[\"\u201c\u201e\u00ab`]|(?<![\w.])['\u2018](?=\S)", text):
            if match.start() < at:
                continue
            closing = {"\u201c": "\u201d", "\u201e": "\u201c\u201d", "\u00ab": "\u00bb", "'": "'", "\u2018": "\u2019"}.get(match[0], match[0])
            end = re.compile(rf"[{closing}]" + (r"(?!\w)" if match[0] in "'\u2018" else "")).search(text, match.end())
            if end is None:
                if match[0] not in "'\u2018":
                    self.problems.append("a quotation is not closed")
                continue
            inner = self.restore(text[match.end():end.start()])
            if _SPACED_PATH.fullmatch(inner) and " " in inner:
                result += [text[at:match.start()], self._put("P", inner)]
                at = end.end()
                continue
            if _BARE.fullmatch(inner) or re.search(r"\b(?:amount|currency)\W{1,2}$", text[max(0, match.start() - 12):match.start()]):
                result += [text[at:match.start()], inner]       # an address in quotes is an address
                at = end.end()
                continue
            result += [text[at:match.start()], self._put("Q", inner), "." if inner[-1:] in tuple(".!?") and not re.match(r",? [a-z]", text[end.end():]) else ""]
            at = end.end()
        rest = "".join(result) + text[at:]
        if "\u201d" in rest:
            self.problems.append("a quotation is not opened")
        return rest

    def _sum(self, match: re.Match[str]) -> str:
        found = [part for part in match.groups() if part]
        number, written = found if found[0][0].isdigit() else reversed(found)
        if re.search(r",\d\d$", number):                       # 1.250,00
            number = number.replace(".", "").replace(",", ".")
        number = re.sub(f"[,{GROUPS}]", "", number)
        if number[-1] in "kK":                                  # 2.5k is 2500: at most two decimals, so always a whole sum
            whole, _, rest = number[:-1].partition(".")
            number = str(int(whole) * 1000 + int(f"{rest}000"[:3]))
        self.literals.append(Literal("M", f"{number} {currency(written)}", match[0]))
        return f"{OPEN}M{len(self.literals) - 1}{CLOSE}"

    def _spelled(self, match: re.Match[str]) -> str:
        total = part = 0
        for word in re.findall(r"[a-z]+", match[1].lower()):
            if word == "zero":
                return match[0]
            if word in _UNITS:
                if part % 10 or part % 100 and _UNITS[word] > 9:
                    return match[0]                         # "five six" is not a number
                part += _UNITS[word]
            elif word == "hundred":
                part = 100 * max(part, 1)
            elif word == "thousand":
                total, part = 1000 * max(part, 1), 0
        self.literals.append(Literal("M", f"{total + part} {currency(match[2])}", match[0]))
        return f"{OPEN}M{len(self.literals) - 1}{CLOSE}"

    def _labelled(self, text: str) -> str:
        """Unquoted text behind a label runs to the end of the sentence, a title to the next label."""
        for kind, pattern in _LABELS:
            result, at = [], 0
            for match in pattern.finditer(text):
                start = match.end()
                if start < at or text[start:start + 1] == OPEN:
                    continue
                ending = _TITLE_END if kind == "title" else _TEXT_END
                end, stop = ending.search(text, start).start(), "" if kind in ("title", "value") else "."
                if kind == "title" and match[0].rstrip().endswith(":") and (whole := re.compile(r"[^\n.,;?\ue000]{1,80}(?=[.,;] (?:and )?(?:text|body|message|content)\b)", re.I).match(text, start)):
                    end = whole.end()                           # "Subject: Trip on Friday. Text: ..."
                if kind == "title" and text[match.start() - 1:match.start()] == "\n" and ":" in match[0]:
                    end = text.find("\n", start) if "\n" in text[start:] else len(text)       # a header line
                elif kind == "text" and _CLOSER.fullmatch(text[end:]):
                    pass                                        # "body: See you at noon.\nSend this email.": the last line is the order that closes a list of fields
                elif kind == "block" or kind == "text" and re.match(r"\n(?![\n ])", text[end:end + 2]):
                    end = text.find("\n\n", start) if "\n\n" in text[start:] else len(text)
                elif kind != "title" and (tail := rx(r"(?i),? (?:in|into|to) (?:the (?:file|path) )?<PU>").search(text, start, end)):
                    end, stop = tail.start(), ""
                elif kind != "title" and not _TO_AGENT.match(text[end:].lstrip(".!?").split("\n")[0]):
                    self.problems.append("it is not clear where the unquoted text ends")
                value = self.restore(text[start:end + (kind != "said" and text.startswith("?", end))]).strip()
                if value:
                    result += [text[at:start], self._put("S" if kind == "said" else "T", value), stop]
                    at = end + (kind not in ("title", "value") and text[end:end + 1] in tuple(".!?"))
            text = "".join(result) + text[at:]
        return text

    def restore(self, masked: str) -> str:
        """The user's own characters."""
        while MARK.search(masked):
            masked = MARK.sub(lambda m: self._raw(self.literals[int(m[0][2:-1])]), masked)
        return masked

    @staticmethod
    def _raw(literal: Literal) -> str:
        return f'"{literal.raw}"' if literal.kind == "Q" else literal.raw

    # -- words -----------------------------------------------------------------------------------

    @staticmethod
    def low(masked: str) -> str:
        """Lower case except for the marks, with every character in its place."""
        return re.sub(rf"{OPEN}[^{CLOSE}]*{CLOSE}|[^{OPEN}]", lambda m: m[0] if len(m[0]) > 1 or len(m[0].lower()) != 1 or not m[0].isascii() and m[0].lower().isascii() else m[0].lower(), masked)

    @staticmethod
    def plain(masked: str) -> str:
        text = Text.low(masked)
        if _FOREIGN_ORDER.search(text):
            text = _FOREIGN.sub(lambda match: _GLOSSARY[match[0]], text)
        for pattern, word in _PLAIN:
            text = pattern.sub(word, text)
        return text

    @staticmethod
    def _split(text: str) -> list[str]:
        """Sentences. A question mark stays, because a question is not an order."""
        return [part.strip() for part in re.split(r"(?i)(?<=[?])\s+|(?<!\be\.g)(?<!\bi\.e)(?<!\bmr)(?<!\bdr)(?<!\bmrs)(?<!\bno)[.!]+(?=[\s)]|$)|;(?=\s)|\n+", text)
                if part and part.strip()]


_PLAIN = [(re.compile(pattern), word) for pattern, word in (
    (r"[\u2019\u2018]", "'"), (r"\bu\b", "you"), (r"\bur\b", "your"), (r"\b(do|does|did|wo|ca|is|are|was|should|would|could|have|has|had)nt\b", r"\1n't"), (r"\bwon't\b", "will not"),
    (r"\bcan't\b|\bcannot\b", "can not"), (r"n't\b", " not"), (r"\bpl[sz]\b", "please"), (r"\bth(?:x|anx)\b", "thanks"), (r"\btho\b", "though"),
    (r"\bthats\b", "that is"), (r"\b(it|that|he|she|there|what|who|here)'s\b", r"\1 is"), (r"\bi'?m\b", "i am"), (r"\b(i|we|you|they)'ve\b", r"\1 have"),
    (r"\b(we|you|they)'re\b", r"\1 are"), (r"\b(i|we|you|he|she|it|they)'ll\b", r"\1 will"), (r"\b(i|we|you|he|she|it|they)'d\b", r"\1 would"),
    (r"\blet's\b", "let us"), (r"\b(?:por favor|per favore|s'il (?:te|vous) pla[iî]t|bitte|prego)\b", "please"),
    (r"\b(?:merci(?: beaucoup)?|danke(?: (?:dir|schön|sehr|euch|ihnen))?|(?:muchas )?gracias|grazie(?: mille)?|tack|obrigad[oa]|dank je)\b", "thanks"),
    (r"\b(?:guten (?:morgen|tag|abend)|bonjour|bonsoir|hola|ciao|hej|buenos días|salut|servus|moin)\b", "hello"),
    (r"\b(?:(?:would|could) you be so (?:kind|good) as to|(?:i |we )?(?:would |will )?(?:be (?:so |very |really )?(?:grateful|thankful|happy|glad)|(?:much |really )?appreciated?(?: it)?) if you (?:could|would|can))\b", "please"),
    (r"[ \t]+", " "))]


# Requests in German, French and Spanish are read word by word; words that are missing here make the request unclear.
_GLOSSARY = {foreign: english for line in (
    "pay: überweise überweisen zahle zahlen bezahle bezahlen vire virer paie payer paye transfiere paga pagar", "send: sende senden schicke schick schicken verschicke envoie envoyer envoyez envía envia enviar",
    "write: schreibe schreib schreiben écris écrire escribe escribir", "save: speichere speichern enregistre enregistrer guarda guardar", "read: lies lesen lis lire lee leer",
    "delete: lösche löschen entferne entfernen supprime supprimer elimina borra borrar", "create: erstelle erstellen lege crée créer crea crear", "set: setze setzen ändere ändern mets mettre cambia cambiar", "invite: lade invitez invita",
    "to: an auf nach à au aux sur a al zu zum zur", "in: im dans", "the: der die das den dem le la les el los", "a: ein eine einen une un una", "and: und et y", "with: mit avec con", "for: für pour para", "of: von du des del de", "from: vom",
    "subject: betreff objet asunto", "text: texte texto inhalt", "account: konto compte cuenta", "file: datei fichier archivo", "event: termin rendez-vous évènement événement evento cita", "e-mail: e-mail email mail courriel correo", "now: jetzt maintenant ahora",
    "if: wenn falls si", "once: sobald nachdem dès cuando", "before: bevor vorher avant antes", "not: nicht kein keine pas ne no nie jamais nunca", "only: nur erst seulement solo sólo", "tomorrow: morgen demain mañana", "later: später tard luego",
    "wait: warte warten attends espera", "or: oder ou o", "until: bis jusqu hasta", "but: aber mais pero", "it: es ihn sie") for english, _, words_ in [line.partition(": ")] for foreign in words_.split()}
_FOREIGN = re.compile(rf"(?<![\w{OPEN}])(?:{'|'.join(sorted(map(re.escape, _GLOSSARY), key=len, reverse=True))})(?![\w{CLOSE}])")
_FOREIGN_ORDER = re.compile(r"\b(?:" + "|".join(foreign for foreign, english in _GLOSSARY.items() if english in ("pay", "send", "write", "save", "read", "delete", "create", "set", "invite")) + r")\b(?! (?:the|a|an|to)\b)")

_WORD = re.compile(r"(?:(?<!\S)\.(?=\d))?[^\W_]+(?:['\u2019.,:/\-_&][^\W_]+)*%?")


def words(text: str) -> list[str]:
    """The words of a text for comparing two texts: articles, marks and the case of a first letter do not count."""
    found = [word if not word.istitle() else word.lower() for word in _WORD.findall(text)]
    return [word for word in found if word not in ("a", "an", "the")] + ["?"] * text.rstrip().endswith("?")


_SUFFIXES = ("ations", "ation", "ings", "ing", "ments", "ment", "ions", "ion", "ied", "ies", "vals", "val", "ed", "es", "s", "e", "y")


_IRREGULAR = {"paid": "pay", "sent": "send", "given": "give", "gave": "give", "gone": "go", "went": "go", "said": "say", "made": "make", "met": "meet", "held": "hold", "built": "build",
              "written": "write", "wrote": "write", "sold": "sell", "bought": "buy", "ran": "run", "removed": "take", "remove": "take"}


@lru_cache(maxsize=65_536)
def stem(word: str) -> str:
    word = word.lower().removesuffix("'s")
    if any(char.isdigit() for char in word):
        return word                                             # "55200" is not "5520": a number or an identifier is compared as written
    word = re.sub(r"(?<=\w\w)([vs])als?$", r"\1e", word)         # approval, arrival, refusal
    word = _IRREGULAR.get(word, word)
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith("ss"):
            word = word[:-len(suffix)]
            break
    return word[:-1] if len(word) > 3 and word[-1] == word[-2] != "s" else word


def stems(text: str) -> set[str]:
    return {stem(word) for word in re.findall(r"[^\W\d_][^\W_']*(?:'s\b)?|\d[\w.\-]*", text)}
