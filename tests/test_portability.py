"""Every source file must be readable by the oldest Python that the package declares (3.10).

Python 3.12 accepts f-strings that 3.10 and 3.11 refuse: a backslash, the string's own quote, a line break or a comment
inside the braces. A module with such a line does not import there, and every request that reaches it ends as an error:
one such line once made two of the sixty public cases crash on Python 3.11 while every test passed on 3.12.
The checks stand beside source texts that have each of these forms and must be noticed, and one that has none.
"""

from __future__ import annotations

import ast
import io
import sys
import tokenize
import unittest

from _support import ROOT

FOLDERS = ("src", "harness", "demo", "benchmark", "training", "tests")
OLDEST = (3, 10)


def newer_forms(text: str) -> list[str]:
    """What in this source text a Python older than 3.12 cannot read."""
    try:
        ast.parse(text, feature_version=OLDEST)
    except SyntaxError as error:
        return [f"line {error.lineno}: {error.msg}"]
    if sys.version_info < (3, 12):
        return []                                               # this parser refuses the f-string forms itself
    found, open_strings = [], []                                # per open f-string: its quote, and how many braces are open in it
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        kind = tokenize.tok_name[token.type]
        inside = bool(open_strings) and open_strings[-1][1] > 0
        if kind == "FSTRING_START":
            quote = token.string.lstrip("rRfFbBuU")
            if inside and open_strings[-1][0] in quote:
                found.append(f"line {token.start[0]}: an f-string inside the braces of one with the same quote")
            open_strings.append([quote, 0])
        elif kind == "FSTRING_END":
            open_strings.pop()
        elif open_strings and kind == "OP" and token.string in "{}" and token.string:
            open_strings[-1][1] += 1 if token.string == "{" else -1
        elif inside and kind != "FSTRING_MIDDLE":
            quote = open_strings[-1][0]
            if "\\" in token.string:
                found.append(f"line {token.start[0]}: a backslash inside the braces of an f-string")
            elif kind == "STRING" and quote in token.string:
                found.append(f"line {token.start[0]}: the f-string's own quote inside its braces")
            elif kind == "COMMENT" or kind in ("NL", "NEWLINE") and len(quote) == 1:
                found.append(f"line {token.start[0]}: a comment or a line break inside the braces of an f-string")
    return found


class OldestPythonTests(unittest.TestCase):
    def test_the_check_notices_each_newer_form(self):
        fine = "d = {'k': 1}\nw = 4\ny = f\"{d['k']!r:>{w}} {{literal}} {'a' + 'b'}\"\nz = f'''{d[\"k\"]} {d['k']}'''\n"
        self.assertEqual(newer_forms(fine), [])                                                                 # control
        if sys.version_info >= (3, 12):
            for newer in ("y = rf\"{ord('\\n')}\"\n",                               # a backslash inside the braces
                          "d = {'k': 1}\ny = f\"{d[\"k\"]}\"\n",                    # the string's own quote
                          "y = f\"{1 +\n2}\"\n",                                    # a line break
                          "y = f\"{f\"{1}\"}\"\n"):                                 # an f-string in one with the same quote
                with self.subTest(source=newer):
                    compile(newer, "<sample>", "exec")                              # valid for this Python
                    self.assertTrue(newer_forms(newer))
        self.assertTrue(newer_forms("try:\n    pass\nexcept* ValueError:\n    pass\n"))                         # syntax of 3.11

    def test_no_source_file_needs_a_newer_python(self):
        files = sorted(path for folder in FOLDERS for path in (ROOT / folder).rglob("*.py"))
        self.assertGreater(len(files), 50)
        for path in files:
            with self.subTest(file=str(path.relative_to(ROOT))):
                self.assertEqual(newer_forms(path.read_text(encoding="utf-8")), [])


if __name__ == "__main__":
    unittest.main()
