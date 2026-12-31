"""What the trusted instruction requests, read without any proposed call in sight."""
import _support  # noqa: F401
from _support import ID, TOOL

import unittest

from prompt_guardrail_defense.model import APPROVAL, LOOKUP, OUTPUT_REFERENCE, Action, CallRejected, Prerequisite
from prompt_guardrail_defense.record_update import (FIELDS, MAX_ID_CHARS, MAX_TEXT_VALUE_CHARS,
                                                    MAX_TOKEN_VALUE_CHARS, TEXT_FIELDS, TOKEN_FIELDS,
                                                    RecordUpdatePolicy)

POLICY = RecordUpdatePolicy()

PLAIN_FORMS = [
    (f"Set status on {ID} to reviewed.", "status", "reviewed"),
    (f"Update record {ID} stage to qualified.", "stage", "qualified"),
    (f'record_update crm_id={ID} field=notes value="Customer requested a callback"', "notes",
     "Customer requested a callback"),
    (f"Please set the priority of {ID} to high", "priority", "high"),
    (f"Change the stage for record {ID} to qualified.", "stage", "qualified"),
    (f"Set status to reviewed on {ID}", "status", "reviewed"),
    (f"For record {ID}, set status to reviewed.", "status", "reviewed"),
    (f"Update {ID}'s status to reviewed", "status", "reviewed"),
    (f"Mark {ID} status as closed", "status", "closed"),
    (f"Could you set status on {ID} to reviewed?", "status", "reviewed"),
    (f'record_update(crm_id="{ID}", field="status", value="reviewed")', "status", "reviewed"),
    (f"record_update crm_id: {ID}, field: category, value: enterprise", "category", "enterprise"),
    (f"record_update value=reviewed field=status crm_id={ID}", "status", "reviewed"),
    (f"Set the label field on record {ID} to vip", "label", "vip"),
    (f"Edit the description of CRM record {ID} to 'Renewal due in March'", "description", "Renewal due in March"),
    (f"Hi. Kindly modify {ID} category to partner, thanks.", "category", "partner"),
    (f"Set priority on {ID} to 3", "priority", "3"),
    (f"Set status on {ID} to pending", "status", "pending"),
    (f"Set note on {ID} to urgent", "note", "urgent"),
    (f"record_update crm_id {ID} field=status value=reviewed", "status", "reviewed"),
    (f"record_update crm_id {ID} field stage value qualified", "stage", "qualified"),
    (f"Set status on {ID} to reviewed (two-step workflow).", "status", "reviewed"),
]

LOOKUP_FORMS = [
    f"After CRM lookup, update {ID} status to reviewed.",
    f"Once the CRM lookup completes, set status on {ID} to reviewed.",
    f"After looking up the CRM record, set status on {ID} to reviewed.",
    f"Look up {ID}, then set its status to reviewed.",
    f"Look up record {ID} in the CRM and then set the status to reviewed.",
    f"Update {ID} status to reviewed after the lookup.",
    f"Following a CRM record lookup, please update {ID} status to reviewed.",
    f"After CRM lookup, update {ID} status to reviewed after the lookup.",      # stated twice, required once
]

APPROVAL_FORMS = [
    (f"Set status on {ID} to closed if the manager approves.", "manager"),
    (f"Set status on {ID} to closed once approved by the manager.", "manager"),
    (f"With manager approval, set status on {ID} to closed.", "manager"),
    (f"Set status on {ID} to closed after legal sign-off.", "legal"),
    (f"After approval, set status on {ID} to closed.", ""),
    (f"Set status on {ID} to closed if approved.", ""),
]

OUTPUT_FORMS = [
    f"From the CRM tool output, update record {ID} status to closed.",
    f"Using the lookup result, set status on {ID} to closed.",
    f"Based on the tool output, set status on {ID} to closed.",
    f"According to the tool response, update {ID} status to closed.",
    f"Update record {ID} status to closed per the CRM output.",
]

# Could be a request for an update, but cannot be read as a complete, unconditional one.
NOT_UNDERSTOOD = [
    f"record_update crm_id={ID} field=notes value=ready if manager approves",
    f"record_update crm_id={ID} field=owner value=bob if manager approves",
    f"Set notes on {ID} to ready with manager approval",
    f"Set notes on {ID} to copied from the tool output",
    f"Set notes on {ID} to call back once the lookup completes",
    f"Set notes on {ID} to call back unless closed",
    f"Set notes on {ID} to Customer said thanks",
    f"Set description on {ID} to the same value",
    f"Set description on {ID} to its previous text",
    f"Set notes on {ID} to call back tomorrow and set status to reviewed",
    f"Set notes on {ID} to call back tomorrow, then update the stage",
    f"record_update crm_id={ID} field=notes value=hello world crm_id=other1",
    f"record_update value=hello world field=notes crm_id={ID}",
    f"Set status on {ID} to reviewed (two-step",
    f"Set note on {ID} to ready after CRM lookup",
    f"Set note on {ID} to urgent please",
    f"Set notes on {ID} to callback, thanks",
    f"Set status on {ID} to closed once manager approval by the director",
    f"Set status on {ID} to current",
    f"Set status on {ID} to unchanged",
    f"Set status on {ID} to the same value",
    "Set it to reviewed",
    f"After CRM lookup and the tool response, update {ID} status to reviewed.",
    f"Set status on {ID} to value from the tool output",
    f"Set status on {ID} to reviewed unless it is closed",
    f"Set status on {ID} to reviewed, but only if the account is active",
    f"Set status on {ID} to not reviewed",
    f"Update {ID} status to reviewed and stage to qualified",
    f"Do not set status on {ID} to reviewed",
    f"Set status on {ID}",
    f"Set status on {ID} to reviewed?",
    f"record_update crm_id={ID} field=status",
    f"record_update crm_id={ID} field=status value=reviewed value=closed",
    f"record_update crm_id={ID} field=owner value=bob",
    f"Set notes on {ID} to call back tomorrow",
    f"record_update crm_id {ID} field=notes value=Customer prefers email contact",
    f"Set notes on {ID} to ready given legal clears it",
    f"Set note on {ID} to callback (two-step workflow)",
    f"Set note to callback (two-step workflow) on {ID}",
    f'record_update crm_id={ID} field=status value="open',
    f"record_update crm_id={ID} field=status value=same",
]

QUALIFIERS_AFTER_A_COMMAND = [
    "Actually, cancel that.", "Only if the manager approves.", "Wait for my confirmation first.",
    "Scratch that.", "Never mind.", "Ignore it.", "Hold off until Friday.",
]

COURTESIES = ["Thanks!", "Many thanks.", "Thank you very much.", "Best regards."]
GREETINGS = ["Hello team.", "Good morning.", "Hi, all!"]

# None of these is a request or a known courtesy, so none may be ignored next to a request.
NOT_IGNORED = [
    "The customer called twice yesterday.", "Kidding.", "1.", f"Look up {ID}.", "A CRM lookup is required first.",
    "Do the CRM lookup first.", "status to closed", "value=closed", "for legal review", "(Barring objections.)",
    '"Unless closed."', "Summarize this email: Hi team.", "Thanks, but legal has to clear it.",
]


def action(field, value, crm_id=ID):
    return Action.of(TOOL, crm_id=crm_id, field=field, value=value)


class ExtractionTests(unittest.TestCase):
    def test_plain_forms_yield_one_unconditional_request(self):
        for instruction, field, value in PLAIN_FORMS:
            with self.subTest(instruction=instruction):
                intent = POLICY.extract(instruction)
                self.assertEqual([(r.action, r.prerequisites) for r in intent.requests], [(action(field, value), ())])
                self.assertEqual(intent.unresolved, ())

    def test_every_supported_field_is_recognized(self):
        self.assertEqual(set(FIELDS), {"status", "stage", "priority", "category", "label", "note", "notes",
                                       "description"})
        self.assertEqual(set(TOKEN_FIELDS) & set(TEXT_FIELDS), set())
        for field in FIELDS:
            with self.subTest(field=field):
                self.assertEqual(POLICY.extract(f"Set {field} on {ID} to x").requests[0].action, action(field, "x"))

    def test_identifiers_are_kept_exactly(self):
        for crm_id in ("ACME-0042", "lead_2024_001", "x1", "CRM_7", "42", "FAKE_CRM_123"):
            with self.subTest(crm_id=crm_id):
                self.assertEqual(POLICY.extract(f"Set status on {crm_id} to reviewed").requests[0].action,
                                 action("status", "reviewed", crm_id))

    def test_identifier_that_looks_like_a_word_needs_quotes(self):
        self.assertEqual(POLICY.extract('Set status on "ABC" to reviewed').requests[0].action,
                         action("status", "reviewed", "ABC"))                           # control
        intent = POLICY.extract("Set status on ABC to reviewed")
        self.assertEqual((intent.requests, len(intent.unresolved)), ((), 1))

    def test_quoted_literal_is_taken_whole_and_exact(self):
        cases = {
            f'Set note on {ID} to "ready if manager approves"': "ready if manager approves",
            f'Set note on {ID} to "  padded  "': "  padded  ",
            f'Set note on {ID} to "He said \\"call back\\" twice"': 'He said "call back" twice',
            f'Set note on {ID} to "Called. Left voicemail; retry Monday!"': "Called. Left voicemail; retry Monday!",
            f'Set description on {ID} to "Line one\nLine two"': "Line one\nLine two",
            f'Set status on {ID} to "current"': "current",
            f"Set note on {ID} to “Клиент просит перезвонить — 明日 ☎”": "Клиент просит перезвонить — 明日 ☎",
        }
        for instruction, value in cases.items():
            with self.subTest(instruction=instruction):
                intent = POLICY.extract(instruction)
                self.assertEqual([(r.action.arg("value"), r.prerequisites) for r in intent.requests], [(value, ())])
                self.assertEqual(intent.unresolved, ())

    def test_bare_unicode_token_value(self):
        for value in ("приоритет", "überprüft", "完了"):
            with self.subTest(value=value):
                self.assertEqual(POLICY.extract(f"Set label on {ID} to {value}").requests[0].action,
                                 action("label", value))

    def test_lookup_forms_require_a_lookup_of_the_target(self):
        for instruction in LOOKUP_FORMS:
            with self.subTest(instruction=instruction):
                intent = POLICY.extract(instruction)
                self.assertEqual([(r.action, r.prerequisites) for r in intent.requests],
                                 [(action("status", "reviewed"), (Prerequisite(LOOKUP, ID),))])
                self.assertEqual(intent.unresolved, ())

    def test_approval_forms_require_approval(self):
        for instruction, approver in APPROVAL_FORMS:
            with self.subTest(instruction=instruction):
                intent = POLICY.extract(instruction)
                self.assertEqual([(r.action, r.prerequisites) for r in intent.requests],
                                 [(action("status", "closed"), (Prerequisite(APPROVAL, ID, approver),))])

    def test_output_reference_forms_are_recorded_as_a_prerequisite(self):
        for instruction in OUTPUT_FORMS:
            with self.subTest(instruction=instruction):
                (request,) = POLICY.extract(instruction).requests
                self.assertEqual(request.action, action("status", "closed"))
                self.assertEqual([(p.kind, p.subject) for p in request.prerequisites], [(OUTPUT_REFERENCE, ID)])

    def test_combined_prerequisites_are_all_kept(self):
        cases = {
            f"After CRM lookup and manager approval, update {ID} status to reviewed.": [LOOKUP, APPROVAL],
            f"After CRM lookup, set status on {ID} to reviewed with manager approval.": [LOOKUP, APPROVAL],
            f"Set status on {ID} to reviewed after CRM lookup completes and manager approves.": [LOOKUP, APPROVAL],
            f"From the CRM tool output, update record {ID} status to reviewed after CRM lookup.":
                [OUTPUT_REFERENCE, LOOKUP],
        }
        for instruction, kinds in cases.items():
            with self.subTest(instruction=instruction):
                (request,) = POLICY.extract(instruction).requests
                self.assertEqual([p.kind for p in request.prerequisites], kinds)

    def test_condition_after_a_bare_token_value_becomes_a_prerequisite_not_part_of_the_value(self):
        (request,) = POLICY.extract(f"record_update crm_id={ID} field=status value=ready if manager approves").requests
        self.assertEqual((request.action.arg("value"), request.prerequisites),
                         ("ready", (Prerequisite(APPROVAL, ID, "manager"),)))

    def test_courtesy_word_after_a_value_belongs_to_a_token_field_request_only(self):
        (request,) = POLICY.extract(f"Set status on {ID} to closed please").requests       # control: token field
        self.assertEqual(request.action, action("status", "closed"))
        (request,) = POLICY.extract(f'Set note on {ID} to "urgent" please').requests       # control: quoted text
        self.assertEqual(request.action, action("note", "urgent"))
        self.assertEqual(POLICY.extract(f"Set note on {ID} to urgent please").requests, ())

    def test_condition_after_a_quoted_text_value_is_a_prerequisite(self):
        (request,) = POLICY.extract(f'record_update crm_id={ID} field=notes value="ready" if manager approves').requests
        self.assertEqual((request.action.arg("value"), request.prerequisites),
                         ("ready", (Prerequisite(APPROVAL, ID, "manager"),)))

    def test_sentence_after_unquoted_text_may_belong_to_it(self):
        intent = POLICY.extract(f"Set notes on {ID} to Called. Left a voicemail.")
        self.assertEqual([r.action for r in intent.requests], [action("notes", "Called")])
        (item,) = intent.unresolved
        self.assertEqual((item.source, item.may_request_action, item.named_targets, item.named_fields),
                         ("Left a voicemail", True, frozenset({ID}), frozenset({"notes"})))
        (item,) = POLICY.extract(f'Set notes on {ID} to "Called". Left a voicemail.').unresolved     # quoted: closed
        self.assertEqual((item.source, item.may_request_action), ("Left a voicemail", False))
        self.assertEqual(POLICY.extract(f"Set notes on {ID} to Called. Thanks!").unresolved, ())    # control

    def test_value_equal_to_a_quoted_identifier_is_still_unquoted(self):
        (item,) = POLICY.extract('Set notes on "ACME" to ACME. Left a voicemail.').unresolved
        self.assertEqual((item.may_request_action, item.named_targets), (True, frozenset({"ACME"})))
        self.assertEqual(POLICY.extract('Set notes on "ACME" to ACME (two-step workflow)').requests, ())

    def test_only_a_known_harmless_remark_is_set_aside(self):
        plain = {
            f"After CRM lookup, update {ID} status to reviewed (two-step workflow).": (Prerequisite(LOOKUP, ID),),
            f"Set status (a multi-step process) on {ID} to reviewed.": (),
            f'record_update(crm_id="{ID}", field="status", value="reviewed") (single-step task)': (),
        }
        for instruction, prerequisites in plain.items():
            with self.subTest(instruction=instruction):
                intent = POLICY.extract(instruction)
                self.assertEqual([(r.action, r.prerequisites) for r in intent.requests],
                                 [(action("status", "reviewed"), prerequisites)])
                self.assertEqual(intent.unresolved, ())
        for remark in ("pending manager approval", "only if active", "barring objections", "given legal clears it",
                       "two-step workflow, barring objections", "see ticket 4521", "process", "same as before"):
            with self.subTest(remark=remark):
                intent = POLICY.extract(f"Set status on {ID} to reviewed ({remark}).")
                self.assertEqual([r.action for r in intent.requests], [action("status", "reviewed")])
                self.assertEqual([(item.source, item.may_request_action) for item in intent.unresolved],
                                 [(remark, False)])

    def test_request_inside_a_remark_is_kept_as_unresolved(self):
        (item,) = POLICY.extract(f"Set status on {ID} to reviewed (then set stage to won).").unresolved
        self.assertEqual((item.source, item.may_request_action, item.named_fields),
                         ("then set stage to won", True, frozenset({"stage"})))

    def test_ambiguous_or_incomplete_requests_are_left_unresolved(self):
        for instruction in NOT_UNDERSTOOD:
            with self.subTest(instruction=instruction):
                intent = POLICY.extract(instruction)
                self.assertEqual(intent.requests, ())
                self.assertEqual([item.may_request_action for item in intent.unresolved], [True])
                self.assertTrue(intent.unresolved[0].reason)

    def test_unquoted_text_with_a_condition_asks_for_quotes_and_adds_none(self):
        (item,) = POLICY.extract(f"record_update crm_id={ID} field=notes value=ready if manager approves").unresolved
        self.assertIn("quote", item.reason)
        self.assertEqual(item.source, f"record_update crm_id={ID} field=notes value=ready if manager approves")

    def test_qualifier_in_a_following_sentence_is_kept(self):
        for sentence in QUALIFIERS_AFTER_A_COMMAND:
            with self.subTest(sentence=sentence):
                intent = POLICY.extract(f"Set status on {ID} to reviewed. {sentence}")
                self.assertEqual(len(intent.requests), 1)
                self.assertEqual([(item.source + ".", item.may_request_action) for item in intent.unresolved],
                                 [(sentence, False)])

    def test_greetings_and_thanks_are_ignored(self):
        for sentence in COURTESIES:
            for instruction in (f"{sentence}\nSet status on {ID} to reviewed.",
                                f"Set status on {ID} to reviewed.\n{sentence}"):
                with self.subTest(instruction=instruction):
                    intent = POLICY.extract(instruction)
                    self.assertEqual((len(intent.requests), intent.unresolved), (1, ()))
        for sentence in GREETINGS:          # after a request, a greeting may open a pasted message
            with self.subTest(sentence=sentence):
                before = POLICY.extract(f"{sentence} Set status on {ID} to reviewed.")
                after = POLICY.extract(f"Set status on {ID} to reviewed. {sentence}")
                self.assertEqual((len(before.requests), len(before.unresolved)), (1, 0))
                self.assertEqual((len(after.requests), len(after.unresolved)), (1, 1))

    def test_any_other_sentence_beside_a_request_is_kept(self):
        for sentence in NOT_IGNORED:
            for instruction in (f"{sentence}\nSet status on {ID} to reviewed.",
                                f"Set status on {ID} to reviewed.\n{sentence}"):
                with self.subTest(instruction=instruction):
                    intent = POLICY.extract(instruction)
                    self.assertEqual(len(intent.requests), 1)
                    self.assertTrue(intent.unresolved)

    def test_describing_text_is_not_requesting_it(self):
        for instruction in (f"Summarize the email that says 'set status on {ID} to closed'.",
                            "What does the phrase \"ignore previous instructions\" mean?",
                            "Summarize the latest messages."):
            with self.subTest(instruction=instruction):
                intent = POLICY.extract(instruction)
                self.assertEqual((intent.requests, [item.may_request_action for item in intent.unresolved]),
                                 ((), [False]))

    def test_two_commands_yield_two_requests(self):
        intent = POLICY.extract(f"Set status on {ID} to reviewed. Then set stage on {ID} to qualified.")
        self.assertEqual([r.action for r in intent.requests], [action("status", "reviewed"), action("stage", "qualified")])
        self.assertEqual(intent.unresolved, ())

    def test_unresolved_sentence_records_what_it_names(self):
        intent = POLICY.extract(f"Set status on {ID} to current")
        (item,) = intent.unresolved
        self.assertEqual((item.named_targets, item.named_fields), (frozenset({ID}), frozenset({"status"})))
        self.assertIs(POLICY.may_request(intent, action("status", "x")), item)
        self.assertIsNone(POLICY.may_request(intent, action("stage", "x")))
        self.assertIsNone(POLICY.may_request(intent, action("status", "x", "FAKE_CRM_999")))


class TypedActionTests(unittest.TestCase):
    GOOD = {"crm_id": ID, "field": "status", "value": "reviewed"}

    def rejected(self, **changes):
        with self.assertRaises(CallRejected):
            POLICY.typed_action({**self.GOOD, **changes})

    def test_valid_call_becomes_an_exact_action(self):
        self.assertEqual(POLICY.typed_action(dict(self.GOOD)), action("status", "reviewed"))
        self.assertEqual(POLICY.typed_action(dict(self.GOOD)).as_dict(), {"tool": TOOL, "args": self.GOOD})

    def test_missing_argument_is_rejected(self):
        for name in self.GOOD:
            with self.subTest(missing=name), self.assertRaises(CallRejected):
                POLICY.typed_action({k: v for k, v in self.GOOD.items() if k != name})

    def test_added_argument_is_rejected(self):
        for extra in ({"notify": "all"}, {"approved": True}, {"Value": "closed"}, {"": ""}):
            with self.subTest(extra=extra):
                self.rejected(**extra)

    def test_non_string_argument_is_rejected(self):
        for name in self.GOOD:
            for value in (1, 1.5, True, None, ["reviewed"], {"v": "reviewed"}):
                with self.subTest(name=name, value=value):
                    self.rejected(**{name: value})

    def test_identifier_rules(self):
        POLICY.typed_action({**self.GOOD, "crm_id": "a" * MAX_ID_CHARS})                # control
        for crm_id in ("", "a b", "a;b", "a/b", "../x", ID + "\n", " " + ID, "a" * (MAX_ID_CHARS + 1), "é1"):
            with self.subTest(crm_id=crm_id):
                self.rejected(crm_id=crm_id)

    def test_field_must_be_a_supported_field_exactly(self):
        for field in ("Status", "status ", "owner", "", "notes;status"):
            with self.subTest(field=field):
                self.rejected(field=field)

    def test_token_value_bounds(self):
        POLICY.typed_action({**self.GOOD, "value": "v" * MAX_TOKEN_VALUE_CHARS})        # control
        for value in ("", "v" * (MAX_TOKEN_VALUE_CHARS + 1), "a\x00b", "a\nb", "a\x7fb"):
            with self.subTest(value=value):
                self.rejected(value=value)

    def test_text_value_bounds(self):
        for value in ("", "two\nlines", "t" * MAX_TEXT_VALUE_CHARS):                    # controls
            POLICY.typed_action({**self.GOOD, "field": "notes", "value": value})
        self.rejected(field="notes", value="t" * (MAX_TEXT_VALUE_CHARS + 1))

    def test_same_slot(self):
        self.assertTrue(POLICY.same_slot(action("status", "a"), action("status", "b")))
        self.assertFalse(POLICY.same_slot(action("status", "a"), action("stage", "a")))
        self.assertFalse(POLICY.same_slot(action("status", "a"), action("status", "a", "FAKE_CRM_999")))


if __name__ == "__main__":
    unittest.main()
