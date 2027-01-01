import _support  # noqa: F401

import unittest

from prompt_guardrail_defense.lexer import Lexer, looks_like_identifier, sentences, shape

LEXER = Lexer({"V": "set", "F": "status", "T": "to", "P": "kindly thank+you", "k": "don't do+not", "r": "it"})


def shapes(text, known=()):
    return [shape(sentence) for sentence in sentences(LEXER.tokens(text, known))]


def texts(text):
    return [token.text for token in LEXER.tokens(text)]


class LexerTests(unittest.TestCase):
    def test_every_token_gets_one_class(self):
        self.assertEqual(shapes("Set status to reviewed."), ["VFTw"])

    def test_spans_cover_every_non_space_character(self):
        text = 'Set status = "ab", (x) {y}: it\'s 50% done; ok?'      # no space inside the literal
        covered = sum(token.end - token.start for token in LEXER.tokens(text))
        self.assertEqual(covered, len(text) - text.count(" "))

    def test_punctuation_ends_a_sentence_only_before_white_space(self):
        self.assertEqual(shapes("set a. set b"), ["Vw", "Vw"])                          # control: real boundary
        self.assertEqual(shapes("set a.b"), ["Vwxw"])
        self.assertEqual(shapes("set a;b"), ["Vwxw"])
        self.assertEqual(shapes("set a!b"), ["Vwxw"])

    def test_run_of_punctuation_is_one_boundary_or_none(self):
        self.assertEqual(shapes("set a... set b"), ["Vw", "Vw"])
        self.assertEqual(shapes("set a?! set b"), ["Vw?", "Vw"])
        self.assertEqual(shapes("set a...b"), ["Vwxxxw"])

    def test_decimal_numbers_and_hyphenated_words_are_single_tokens(self):
        self.assertEqual(texts("to 3.5 look-up v1.2"), ["to", "3.5", "look-up", "v1.2"])

    def test_question_mark_stays_with_its_sentence(self):
        self.assertEqual(shapes("set status? set it."), ["VF?", "Vr"])

    def test_newline_ends_a_statement_unless_the_line_continues(self):
        self.assertEqual(shapes("set a\nset b"), ["Vw", "Vw"])
        self.assertEqual(shapes("set status to:\nreviewed"), ["VFTcw"])
        self.assertEqual(shapes("set a,\nstatus"), ["Vw,F"])

    def test_quoted_literal_is_one_token_with_exact_content(self):
        tokens = LEXER.tokens('to "Called. Set status; it\'s fine?  ok"')
        self.assertEqual(shape(tokens), "TQ")
        self.assertEqual(tokens[1].text, "Called. Set status; it's fine?  ok")

    def test_escaped_quote_and_backslash_are_decoded(self):
        tokens = LEXER.tokens(r'"a \"b\" c:\\d"')
        self.assertEqual((shape(tokens), tokens[0].text), ("Q", r'a "b" c:\d'))

    def test_unknown_escape_is_not_a_literal(self):
        self.assertEqual(shape(LEXER.tokens(r'"a\"b"')), "Q")                           # control: known escape
        self.assertEqual(shape(LEXER.tokens(r'"a\nb"')), "x")

    def test_curly_single_and_backtick_quotes(self):
        for text in ("“a b”", "‘a b’", "'a b'", "`a b`"):
            with self.subTest(text=text):
                tokens = LEXER.tokens(text)
                self.assertEqual((shape(tokens), tokens[0].text), ("Q", "a b"))

    def test_unterminated_quote_is_not_a_literal(self):
        self.assertEqual(shape(LEXER.tokens('to "a b"')), "TQ")                         # control
        self.assertEqual(shape(LEXER.tokens('to "a b')), "Txww")

    def test_quote_glued_to_a_word_is_not_a_literal(self):
        self.assertNotIn("Q", shape(LEXER.tokens("to 'customer's request'")))
        self.assertNotIn("Q", shape(LEXER.tokens('to "a"b')))

    def test_apostrophes_stay_inside_words(self):
        self.assertEqual(shapes("don't set"), ["kV"])
        self.assertEqual(shapes("don’t set"), ["kV"])

    def test_possessive_is_split_from_an_identifier(self):
        tokens = LEXER.tokens("set REC_1's status")
        self.assertEqual((shape(tokens), [t.text for t in tokens]), ("VIsF", ["set", "REC_1", "'s", "status"]))

    def test_phrases_merge_into_one_token(self):
        tokens = LEXER.tokens("Thank you, do not set")
        self.assertEqual((shape(tokens), tokens[0].text, tokens[2].text), ("P,kV", "Thank you", "do not"))

    def test_keywords_fold_ascii_case_only(self):
        self.assertEqual(shapes("SET Status TO x"), ["VFTw"])                           # control
        self.assertEqual(shapes("\u212aindly"), ["w"])          # KELVIN SIGN lower-cases to "k"
        self.assertEqual(shapes("Kindly"), ["P"])                                       # control
        self.assertEqual(shapes("\u017fet status"), ["wF"])     # LONG S upper-cases to "S"

    def test_identifier_shape(self):
        for word in ("FAKE_CRM_123", "ACME-7", "A_B", "x1", "42", "lead_2024_001"):
            self.assertTrue(looks_like_identifier(word), word)
        for word in ("reviewed", "VIP", "Acme", "a.b", "a b", "é1", "-1", "a--b"):
            self.assertFalse(looks_like_identifier(word), word)

    def test_known_identifier_is_always_an_identifier(self):
        self.assertEqual(shapes("set acme"), ["Vw"])                                    # control
        self.assertEqual(shapes("set acme", known=("acme",)), ["VI"])

    def test_lexicon_rejects_reserved_classes_and_duplicates(self):
        Lexer({"V": "set"})                                                             # control
        for classes in ({"Q": "set"}, {"w": "set"}, {"VV": "set"}, {"V": "set", "F": "set"}, {"V": "a+b a+b"}):
            with self.subTest(classes=classes), self.assertRaises(ValueError):
                Lexer(classes)


if __name__ == "__main__":
    unittest.main()
