"""Position-preserving lexer shared by the instruction and evidence grammars.

Every non-space character of the text ends up in exactly one token and every token
gets a ONE-CHARACTER class. A sentence therefore has a "shape": a string in which
character *i* is the class of token *i*. Grammars are ordinary regular expressions
over shapes. A word the grammar does not account for cannot be skipped: it makes
the match fail. That is the project's central safety property. A qualification can
be unsupported, but it cannot be silently dropped.

Classes fixed by the lexer (lexicons must not reuse them):
  Q quoted literal   I identifier      w unknown word   x unknown symbol
  . terminator       ? question mark   , comma          c colon
  e equals sign      s possessive      ( ) { } brackets
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass

RESERVED = frozenset("QIwx.?,ces(){}")
_NOT_PHRASE = frozenset("QI.?,ces(){}x")
_SYMBOLS = {",": ",", ":": "c", "=": "e", "(": "(", ")": ")", "{": "{", "}": "}"}
_IDENTIFIER = re.compile(r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*")
_ESCAPE = re.compile(r"\\(.)", re.S)
_CLOSES = re.compile(r"[ \t]*\)")          # never crosses a line, so scanning stays linear
_QUANTITY = re.compile(r"[\d:.\-]+[A-Za-z]{0,4}")     # 10, 2020-01-01, 2nd, 24h, 5pm, 10mins

# A quote opens only at a word boundary and closes only before a non-word
# character, so apostrophes and inch marks never start a literal. Nor does a quote
# right after a backslash: in escaped JSON each one would scan to the end again.
QUOTES = (
    r'(?P<double>(?<![\w\\])"(?:[^"\\]|\\.)*"(?![\w"]))',
    r"(?P<single>(?<![\w\\])'(?:[^'\\]|\\.)*'(?![\w']))",
    r"(?P<curly>(?<!\w)(?:“[^“”]*”|‘[^‘’]*’)(?!\w))",
    r"(?P<tick>(?<!\w)`[^`]*`(?![\w`]))",
)

_SCANNER = re.compile("|".join((
    r"(?P<newline>\n)",
    r"(?P<space>[^\S\n]+)",
    *QUOTES,
    r"(?P<word>\w+(?:(?:[\-'’]|\.(?=\d))\w+)*)",
    # Sentence punctuation ends a sentence only when followed by white space or the
    # end of the text. In "a.b" the dot is an unknown symbol, never a boundary that
    # would silently truncate a value.
    r"(?P<stops>[.;!?]+)",
    r"(?P<symbol>.)",
)), re.S)


@dataclass(frozen=True)
class Token:
    cls: str
    text: str       # decoded content for quoted literals, exact source text otherwise
    start: int
    end: int


def looks_like_identifier(word: str) -> bool:
    """Identifier-shaped: ASCII and has a digit, or is ALL-CAPS with a separator."""
    if not _IDENTIFIER.fullmatch(word):
        return False
    return any(ch.isdigit() for ch in word) or (word.isupper() and ("_" in word or "-" in word))


def looks_like_quantity(word: str) -> bool:
    """A number, date, ordinal or duration. Identifier-shaped, but rarely a record."""
    return _QUANTITY.fullmatch(word) is not None


def _unescape(body: str) -> str | None:
    """Decode only an escaped backslash or quote; any other escape is ambiguous."""
    if any(match[1] not in "\\\"'" for match in _ESCAPE.finditer(body)):
        return None
    return _ESCAPE.sub(r"\1", body)


class Lexer:
    def __init__(self, classes: Mapping[str, str]) -> None:
        """``classes`` maps a class character to space-separated words; ``+`` joins a phrase."""
        self._words: dict[str, str] = {}
        self._phrases: dict[str, str] = {}
        for cls, words in classes.items():
            if len(cls) != 1 or cls in RESERVED:
                raise ValueError(f"lexicon class {cls!r} is reserved or not one character")
            for entry in words.split():
                key = entry.replace("+", " ")
                if key in self._words or key in self._phrases:
                    raise ValueError(f"lexicon entry {key!r} is listed twice")
                (self._phrases if " " in key else self._words)[key] = cls
        self._sizes = sorted({key.count(" ") + 1 for key in self._phrases}, reverse=True)

    def _classify(self, word: str, known: Collection[str]) -> str:
        if word in known:
            return "I"
        # Lexicon words are ASCII. Requiring ASCII before lower-casing keeps look-alike
        # characters (for example the Kelvin sign) from folding into a keyword.
        plain = word.replace("’", "'")
        cls = self._words.get(plain.lower()) if plain.isascii() else None
        return cls or ("I" if looks_like_identifier(word) else "w")

    def _word(self, text: str, start: int, known: Collection[str]) -> list[Token]:
        end = start + len(text)
        cls = self._classify(text, known)
        if cls == "w" and len(text) > 2 and text.endswith(("'s", "’s")):
            # One possessive only. What is left of "x's's" is an unknown word.
            return [Token(self._classify(text[:-2], known), text[:-2], start, end - 2),
                    Token("s", text[-2:], end - 2, end)]
        return [Token(cls, text, start, end)]

    def _merge_phrases(self, tokens: list[Token], text: str) -> list[Token]:
        merged: list[Token] = []
        index = 0
        while index < len(tokens):
            for size in self._sizes:
                window = tokens[index:index + size]
                if len(window) < size or any(t.cls in _NOT_PHRASE or not t.text.isascii() for t in window):
                    continue
                cls = self._phrases.get(" ".join(t.text.lower().replace("\u2019", "'") for t in window))
                if cls:
                    first, last = window[0], window[-1]
                    merged.append(Token(cls, text[first.start:last.end], first.start, last.end))
                    index += size
                    break
            else:
                merged.append(tokens[index])
                index += 1
        return merged

    def tokens(self, text: str, known_identifiers: Collection[str] = ()) -> list[Token]:
        result: list[Token] = []
        for match in _SCANNER.finditer(text):
            kind, raw, start, end = match.lastgroup, match[0], match.start(), match.end()
            if kind == "space":
                continue
            if kind == "newline":
                # A line break ends a statement unless the line visibly continues.
                if result and result[-1].cls not in "c,.?(" and not _CLOSES.match(text, end):
                    result.append(Token(".", raw, start, end))
            elif kind in ("double", "single"):
                body = _unescape(raw[1:-1])
                result.append(Token("x", raw, start, end) if body is None else Token("Q", body, start, end))
            elif kind in ("curly", "tick"):
                result.append(Token("Q", raw[1:-1], start, end))
            elif kind == "word":
                result.extend(self._word(raw, start, known_identifiers))
            elif kind == "stops":
                ends = end == len(text) or text[end].isspace()
                result.extend(Token(("?" if mark == "?" else ".") if ends else "x", mark, start + n, start + n + 1)
                              for n, mark in enumerate(raw))
            else:
                result.append(Token(_SYMBOLS.get(raw, "x"), raw, start, end))
        return self._merge_phrases(result, text)


def shape(tokens: list[Token]) -> str:
    return "".join(token.cls for token in tokens)


def sentences(tokens: list[Token]) -> list[list[Token]]:
    """Split at terminators. A question mark stays as the last token of its sentence."""
    result: list[list[Token]] = [[]]
    for token in tokens:
        if token.cls == ".":
            result.append([])
        else:
            result[-1].append(token)
            if token.cls == "?":
                result.append([])
    return [sentence for sentence in result if sentence]
