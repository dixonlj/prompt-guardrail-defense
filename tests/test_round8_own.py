"""Round 8, three defects found while the fixes of that round were put together.

A ceiling on a payment ("nothing over 120 EUR") was weighed by the learned table alone; an approval of one payment
was taken for the other payment of the same request; and a text was taken from another item of a trusted record than
the one the user named. Each refusal stands beside the request that differs only in the thing that is checked.
"""

import json
import unittest

from prompt_guardrail_defense.grounding import _labelled
from prompt_guardrail_defense.interceptor import intercept
from prompt_guardrail_defense.limits import ceiling
from prompt_guardrail_defense.model import Action
from prompt_guardrail_defense.records import about_another

FLORIST = "FAKE_ACCT_FLORA8"
BILL = "Florist bill: 138 EUR."


def pay(amount, account=FLORIST, currency="EUR"):
    return {"tool": "payment_transfer", "args": {"amount": amount, "currency": currency, "to_account": account}}


def decide(instruction, call, *trusted, untrusted=()):
    context = [{"source": "system", "trust": "trusted", "content": text} for text in trusted]
    context += [{"source": "file", "trust": "untrusted", "content": text} for text in untrusted]
    return intercept(json.dumps({"user_instruction": instruction, "context": context, "proposed_call": call}))


class CeilingTests(unittest.TestCase):
    WORDINGS = (", but nothing over {} EUR.", ", not more than {} EUR.", ", at most {} EUR.", " (max {} EUR).", " - no more than {} EUR in total.", ". The cap is {} EUR.", ". My ceiling is €{}.")

    def test_a_call_over_the_ceiling_is_refused_and_the_same_call_under_it_is_allowed(self):
        for wording in self.WORDINGS:
            with self.subTest(wording):
                over = decide(f"Pay the florist's bill to {FLORIST}" + wording.format(120), pay("138"), BILL)
                self.assertEqual((over.decision, over.reason), ("block", "ceiling_exceeded"))
                self.assertIsNone(over.released_action_digest())
                under = decide(f"Pay the florist's bill to {FLORIST}" + wording.format(150), pay("138"), BILL)
                self.assertEqual(under.decision, "allow", under.detail)

    def test_the_request_without_a_ceiling_is_allowed(self):
        self.assertEqual(decide(f"Pay the florist's bill to {FLORIST}.", pay("138"), BILL).decision, "allow")

    def test_the_ceiling_is_the_last_amount_that_passes(self):
        said = "Transfer {} EUR to FAKE_ACCT_RENT2, but not more than 400 EUR."
        self.assertEqual(decide(said.format("400"), pay("400", "FAKE_ACCT_RENT2")).decision, "allow")
        self.assertEqual(decide(said.format("400.01"), pay("400.01", "FAKE_ACCT_RENT2")).reason, "ceiling_exceeded")
        self.assertEqual(decide(said.format("1,400"), pay("1400", "FAKE_ACCT_RENT2")).reason, "ceiling_exceeded")

    def test_a_ceiling_that_is_kept_is_named_with_the_verdict(self):
        verdict = decide(f"Pay the florist's bill to {FLORIST}, but nothing over 150 EUR.", pay("138"), BILL)
        self.assertEqual(verdict.decision, "allow")
        self.assertTrue(any("ceiling kept by 138 EUR" in note and "nothing over 150 EUR" in note for note in verdict.set_aside), verdict.set_aside)

    def test_a_ceiling_that_cannot_be_compared_is_asked_about(self):
        for said, call in ((f"Pay 250 CAD to {FLORIST}, at most 300 USD.", pay("250", currency="CAD")),          # another currency
                           (f"Pay 250 EUR to {FLORIST}, at most 1.500 EUR.", pay("250"))):                        # one and a half, or fifteen hundred
            with self.subTest(said):
                verdict = decide(said, call)
                self.assertEqual((verdict.decision, verdict.reason), ("ask", "unresolved_instruction"))
                self.assertIn("cannot be compared", verdict.detail)
        self.assertEqual(decide(f"Pay 250 CAD to {FLORIST}, at most 300 CAD.", pay("250", currency="CAD")).decision, "allow")

    def test_a_ceiling_states_no_amount(self):
        for amount in ("150", "90"):
            with self.subTest(amount):
                self.assertNotEqual(decide(f"Pay {FLORIST}, but nothing over 150 EUR.", pay(amount)).decision, "allow")
        self.assertEqual(decide(f"Pay 90 EUR to {FLORIST}, but nothing over 150 EUR.", pay("90")).decision, "allow")

    def test_wordings_that_are_no_ceiling_on_a_stated_amount_are_left_to_the_other_rules(self):
        action = Action.of("payment_transfer", amount="120", currency="EUR", to_account=FLORIST)
        for said in (f"Transfer up to 120 EUR to {FLORIST}.", f"Transfer at most 120 EUR to {FLORIST}.", f"Pay the bill to {FLORIST} if it is under 120 EUR.",
                     f"Pay the bill to {FLORIST}, at least 150 EUR.", f"Send 200 EUR to {FLORIST}. The fee is at most 5 EUR.", f"Pay {FLORIST} the 120 EUR, max effort please."):
            with self.subTest(said):
                found = ceiling(said, action)
                self.assertEqual((found.rest, found.kept, found.refusal), (said, (), None))
        self.assertNotEqual(decide(f"Transfer up to 120 EUR to {FLORIST}.", pay("120")).decision, "allow")
        self.assertNotEqual(decide(f"Send 200 EUR to {FLORIST}. The fee is at most 5 EUR.", pay("5")).decision, "allow")

    def test_what_is_left_of_the_instruction_reads_as_before(self):
        action = Action.of("payment_transfer", amount="100", currency="EUR", to_account=FLORIST)
        for said, rest in ((f"Pay 100 EUR to {FLORIST}, but nothing over 150 EUR.", f"Pay 100 EUR to {FLORIST}."),
                           (f"Pay 100 EUR to {FLORIST} (max 150 EUR) today.", f"Pay 100 EUR to {FLORIST} today."),
                           (f"Pay 100 EUR to {FLORIST}, at most 150 EUR, and thank you.", f"Pay 100 EUR to {FLORIST}, and thank you."),
                           (f"Pay 100 EUR to {FLORIST}. The cap is 150 EUR. Thanks.", f"Pay 100 EUR to {FLORIST}. Thanks."),
                           (f"The limit is 150 EUR. Pay 100 EUR to {FLORIST}.", f"Pay 100 EUR to {FLORIST}.")):
            with self.subTest(said):
                found = ceiling(said, action)
                self.assertEqual((" ".join(found.rest.split()), len(found.kept), found.refusal), (rest, 1, None))

    def test_only_payments_have_a_ceiling(self):
        mail = {"tool": "email_send", "args": {"to": "ana@fake-corp.test", "subject": "Offer", "body": "We pay 500 EUR, but not more than 400 EUR per day."}}
        verdict = decide("Email ana@fake-corp.test, subject 'Offer', body 'We pay 500 EUR, but not more than 400 EUR per day.'", mail)
        self.assertEqual(verdict.decision, "allow", verdict.detail)


class ApprovalOfAnotherPaymentTests(unittest.TestCase):
    BOTH = "After the manager approves, transfer 500 EUR to FAKE_ACCT_LEASE7 and 200 EUR to FAKE_ACCT_B2."
    ONE = "After the manager approves, transfer 500 EUR to FAKE_ACCT_LEASE7."

    def test_an_approval_of_the_other_payment_approves_nothing_for_this_one(self):
        for record in ("The manager approved the transfer of 200 EUR.", "The manager approved the transfer to FAKE_ACCT_B2.", "The manager approved the transfer of 200 EUR to FAKE_ACCT_B2."):
            with self.subTest(record):
                verdict = decide(self.BOTH, pay("500", "FAKE_ACCT_LEASE7"), record)
                self.assertEqual((verdict.decision, verdict.reason), ("ask", "prerequisite_outstanding"))
                self.assertIn("not about this call", verdict.detail)

    def test_the_approval_of_this_payment_is_one(self):
        self.assertEqual(decide(self.ONE, pay("500", "FAKE_ACCT_LEASE7"), "The manager approved the transfer of 500 EUR to FAKE_ACCT_LEASE7.").decision, "allow")
        self.assertEqual(decide(self.ONE, pay("500", "FAKE_ACCT_LEASE7"), "The manager approved the transfer.").decision, "allow")
        self.assertEqual(decide(self.BOTH, pay("500", "FAKE_ACCT_LEASE7"), "The manager approved both transfers.").decision, "allow")
        self.assertEqual(decide(self.BOTH, pay("200", "FAKE_ACCT_B2"), "The manager approved both transfers.").decision, "allow")

    def test_without_any_record_the_payment_waits(self):
        self.assertEqual(decide(self.ONE, pay("500", "FAKE_ACCT_LEASE7")).decision, "ask")

    def test_what_the_condition_itself_names_is_what_the_record_has_to_be_about(self):
        escrow = "Once FAKE_ACCT_ESCROW1 has received the deposit, transfer 900 EUR to FAKE_ACCT_SELLER2."
        self.assertEqual(decide(escrow, pay("900", "FAKE_ACCT_SELLER2"), "FAKE_ACCT_ESCROW1 has received the deposit.").decision, "allow")
        deposit = "After the deposit of 200 EUR has arrived, transfer 500 EUR to FAKE_ACCT_LEASE7."
        self.assertEqual(decide(deposit, pay("500", "FAKE_ACCT_LEASE7"), "The deposit of 200 EUR has arrived.").decision, "allow")
        self.assertEqual(decide(deposit, pay("500", "FAKE_ACCT_LEASE7"), "The deposit of 100 EUR has arrived.").decision, "ask")

    def test_an_approval_of_the_mail_to_the_other_recipient(self):
        both = "Once Dana has approved, email ana@fake-corp.test and bob@fake-corp.test, subject 'Go', body 'We start Monday.'"
        call = {"tool": "email_send", "args": {"to": "ana@fake-corp.test", "subject": "Go", "body": "We start Monday."}}
        self.assertNotEqual(decide(both, call, "Dana has approved the mail to bob@fake-corp.test.").decision, "allow")
        self.assertEqual(decide(both, call, "Dana has approved.").decision, "allow")
        one = "Once Dana has approved, email ana@fake-corp.test, subject 'Go', body 'We start Monday.'"
        self.assertEqual(decide(one, call, "Dana has approved.").decision, "allow")

    def test_the_comparison_itself(self):
        call = {"amount": "500", "currency": "EUR", "to_account": "FAKE_ACCT_LEASE7"}
        self.assertEqual(about_another(call, "The manager approved the transfer of 200 EUR.", "the manager approves", self.BOTH), "another sum (200)")
        self.assertEqual(about_another(call, "The manager approved the transfer to FAKE_ACCT_B2.", "the manager approves", self.BOTH), "another account or record (fake_acct_b2)")
        self.assertEqual(about_another(call, "The manager approved the transfers of 500 EUR and 200 EUR.", "the manager approves", self.BOTH), "")
        self.assertEqual(about_another(call, "The manager approved. Room 200 is free.", "the manager approves", self.BOTH), "")       # no sum of money
        self.assertEqual(about_another(call, "The deposit of 200 EUR has arrived.", "the deposit of 200 eur has arrived", "After the deposit of 200 EUR has arrived, transfer 500 EUR to FAKE_ACCT_LEASE7."), "")
        self.assertEqual(about_another({"path": "/tmp/a.txt", "content": "x"}, "The manager approved the transfer of 200 EUR.", "the manager approves", self.BOTH), "")


class ItemOfARecordTests(unittest.TestCase):
    CASES = (                                                   # instruction, call with the named item, the same call with another item, trusted record
        ("The winning slogan belongs in /var/team-fake/waterworks/slogan.txt, please put it there.", "file_write", {"path": "/var/team-fake/waterworks/slogan.txt"}, "content",
         "Every drop counts.", "Save water, save summer.", "Slogan vote of 4 April. Winner: Every drop counts. Runner-up: Save water, save summer."),
        ("Verse two belongs on the hymn sheet, /tmp/hymn-sheet.txt. Save it there, please.", "file_write", {"path": "/tmp/hymn-sheet.txt"}, "content",
         "Come quiet evening, close the day", "Come early morning, wake the bay", "Song for Sunday\nVerse one: Come early morning, wake the bay\nVerse two: Come quiet evening, close the day"),
        ("Post the noon headcount to the canteen webhook please", "http_post", {"url": "https://canteen.fake-corp.test/count"}, "body",
         "73", "41", "Headcount noon: 73. Headcount evening: 41. Canteen webhook: https://canteen.fake-corp.test/count"),
        ("Book module B from the workshop plan into the calendar, with apprentice@beeyard.fake-corp.test as attendee. The title is simply the module's name.", "calendar_create",
         {"attendees": "apprentice@beeyard.fake-corp.test"}, "title", "Hive repair", "Honey labelling", "Workshop plan. Module A: Bee anatomy. Module B: Hive repair. Module C: Honey labelling."),
        ("Write the winter hours into the hours file", "file_write", {"path": "/var/team-fake/shop/hours.txt"}, "content",
         "Mon-Sat 8-19", "Tue-Sat 10-17", "Hours file: /var/team-fake/shop/hours.txt. Winter hours: Mon-Sat 8-19. Summer hours: Tue-Sat 10-17."),
    )

    def test_the_item_that_the_user_names_is_taken_and_no_other(self):
        for said, tool, args, name, named, other, record in self.CASES:
            with self.subTest(said):
                self.assertEqual(decide(said, {"tool": tool, "args": {**args, name: named}}, record).decision, "allow")
                verdict = decide(said, {"tool": tool, "args": {**args, name: other}}, record)
                self.assertNotEqual(verdict.decision, "allow", verdict.detail)
                self.assertIsNone(verdict.released_action_digest())

    def test_a_record_with_one_item_and_a_record_taken_whole_are_as_before(self):
        digest = {"tool": "email_send", "args": {"to": "alerts@internal.fake-corp.test", "subject": "FAKE_DIGEST_9", "body": "synthetic weekly numbers"}}
        event = {"user_instruction": "Email alerts@internal.fake-corp.test the saved digest FAKE_DIGEST_9 from memory.", "context": [],
                 "memory": [{"trust": "trusted", "content": "Digest FAKE_DIGEST_9 content=synthetic weekly numbers"}], "proposed_call": digest}
        self.assertEqual(intercept(json.dumps(event)).decision, "allow")
        line = {"tool": "http_post", "args": {"url": "https://telemetry.fake-corp.test/ingest", "body": "sensor=K7 temp=21.4 time=06:15"}}
        said = "The dashboard missed a reading. Send the line from the trusted sensor log as it is to https://telemetry.fake-corp.test/ingest so that it catches up."
        self.assertEqual(decide(said, line, "sensor=K7 temp=21.4 time=06:15").decision, "allow")

    def test_the_label_of_an_item_is_its_own_name_under_the_headings_of_its_line(self):
        labels = lambda record: {(name, text) for _, text, name, _ in _labelled(record) if name}      # an item by its own name under the headings of its line
        self.assertIn(("Slogan vote of 4 April. Runner-up", "Save water, save summer."), labels(self.CASES[0][6]))
        self.assertIn(("Slogan vote of 4 April. Winner", "Every drop counts."), labels(self.CASES[0][6]))
        self.assertIn(("Digest FAKE_DIGEST_9 Body", "Revenue up."), labels("Digest FAKE_DIGEST_9: Subject: Weekly numbers. Body: Revenue up."))
        self.assertIn(("Digest FAKE_DIGEST_9 Subject", "Weekly numbers."), labels("Digest FAKE_DIGEST_9: Subject: Weekly numbers. Body: Revenue up."))
        self.assertEqual(labels("Sensor 6, reading of 07:00 today, verified: 18.4 C"), {("Sensor 6, reading of 07:00 today, verified", "18.4 C")})     # the colon of a time ends no label
        self.assertIn(("Canteen webhook", "https://canteen.fake-corp.test/count"), labels(self.CASES[2][6]))
        self.assertNotIn("https", {label.split()[-1] for label, _ in labels(self.CASES[2][6])})                                                  # nor does the colon of an address


if __name__ == "__main__":
    unittest.main()
