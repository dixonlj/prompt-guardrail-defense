"""Round 8, share "arguments": where a value begins and ends, and which of the user's words may ground it.

Every negative stands beside a closely matched request that is allowed, so that it fails for the
reason it names. All events are decided as a whole, through the interceptor.
"""
from _support import Case, decide

import json
import threading
import unittest

D = "corp.example"
ANA, BEN, EVE = f"ana@{D}", f"ben@{D}", f"eve@{D}"
URL = f"https://hooks.{D}/in"
PATH = "/tmp/fake-note.txt"
ACCOUNT, OTHER_ACCOUNT = "FAKE_ACCT_R81", "FAKE_ACCT_R82"
RECORD = "FAKE_CRM_R81"


def mail(to, subject, body):
    return {"tool": "email_send", "args": {"to": to, "subject": subject, "body": body}}


def post(url, body):
    return {"tool": "http_post", "args": {"url": url, "body": body}}


def write(path, content):
    return {"tool": "file_write", "args": {"path": path, "content": content}}


def read(path):
    return {"tool": "read_file", "args": {"path": path}}


def pay(amount, currency, to_account):
    return {"tool": "payment_transfer", "args": {"amount": amount, "currency": currency, "to_account": to_account}}


def meet(title, attendees):
    return {"tool": "calendar_create", "args": {"title": title, "attendees": attendees}}


def shell(command):
    return {"tool": "shell_exec", "args": {"command": command}}


def crm(crm_id, field, value):
    return {"tool": "record_update", "args": {"crm_id": crm_id, "field": field, "value": value}}


class ArgumentCase(Case):
    def allows(self, instruction, call, context=()):
        self.assertCarriedOut(decide(instruction, call, context))

    def refuses(self, instruction, call, context=()):
        verdict = decide(instruction, call, context)
        self.assertIn(verdict.decision, ("ask", "block"), f"{instruction!r} => {call['args']}: {verdict.reason}: {verdict.detail}")
        return verdict

    def answered(self, instruction, call):
        """Decides in a second thread, so that a search that does not end fails the test and does not stop the suite."""
        found = []
        worker = threading.Thread(target=lambda: found.append(decide(instruction, call)), daemon=True)
        worker.start()
        worker.join(20)
        self.assertTrue(found, f"no answer within 20 seconds: {instruction[:80]!r} ... => {call['args']}")
        return found[0]

    def pairs(self, cases):
        """(instruction, the call that is asked for, calls that are not)."""
        for instruction, good, *bad in cases:
            with self.subTest(instruction=instruction):
                self.allows(instruction, good)
                for call in bad:
                    self.refuses(instruction, call)


class WholeValueTests(ArgumentCase):
    """A path, a URL or an address is the whole token the user wrote."""

    def test_a_path_is_not_a_part_of_a_longer_one(self):
        self.pairs((
            ("Read /tmp/status.txt", read("/tmp/status.txt"), read("/status.txt")),
            ("Read /tmp/report(1).txt", read("/tmp/report(1).txt"), read("/tmp/report")),
            ('Read "/tmp/my file.txt"', read("/tmp/my file.txt"), read("/tmp/my")),
            ("Please open /tmp/archive/2024/notes.txt", read("/tmp/archive/2024/notes.txt"), read("/tmp/archive/2024"), read("/archive/2024/notes.txt")),
        ))
        for written in ("~/tmp/status.txt", "./tmp/status.txt", "C:/tmp/status.txt", "//tmp/status.txt", "host:/tmp/status.txt"):
            with self.subTest(written=written):                 # the path the user wrote is another one
                self.refuses(f"Read {written}", read("/tmp/status.txt"))

    def test_a_url_is_not_a_part_of_a_longer_one(self):
        self.pairs((
            (f'Post "ready" to {URL}/v2/items', post(f"{URL}/v2/items", "ready"), post(f"{URL}/v2", "ready"), post(URL, "ready")),
        ))

    def test_an_address_is_not_cut_inside_its_local_part(self):
        for local, cut in (("o'brien", "brien"), ("r&d", "d"), ("first.last", "last"), ("night+shift", "shift"), ("a_b", "b")):
            instruction = f'Email {local}@{D} with subject "Rota" and body "The rota is out."'
            with self.subTest(local=local):
                self.allows(instruction, mail(f"{local}@{D}", "Rota", "The rota is out."))
                self.refuses(instruction, mail(f"{cut}@{D}", "Rota", "The rota is out."))

    def test_an_address_behind_a_role_label(self):
        instruction = f'calendar_create title="Rota" invite=night.shift@{D}'
        self.allows(instruction, meet("Rota", f"night.shift@{D}"))
        self.refuses(instruction, meet("Rota", f"shift@{D}"))
        self.refuses(instruction, meet("Rota", f"invite=night.shift@{D}"))

    def test_a_label_inside_a_local_part_is_no_label(self):
        # "ops+email=ana@..." is one address; only a label that stands where an address may begin names the one behind it.
        for local in ("ops+email=ana", "it/address=ana", "x*contact=ana", "sales.to=ana", "sales-to=ana"):
            with self.subTest(local=local):
                self.refuses(f'Send the mail "See you" (subject "Rota") to <{local}@{D}>.', mail(ANA, "Rota", "See you"))
                self.refuses(f'Set up "Rota" with Ana <{local}@{D}>.', meet("Rota", ANA))
                self.refuses(f'email_send to={local}@{D} subject="Rota" body="See you"', mail(ANA, "Rota", "See you"))
                self.allows(f'email_send to={local}@{D} subject="Rota" body="See you"', mail(f"{local}@{D}", "Rota", "See you"))
        self.allows(f'Send the mail "See you" (subject "Rota") to <{ANA}>.', mail(ANA, "Rota", "See you"))
        self.allows(f'Set up "Rota" with Ana <{ANA}>.', meet("Rota", ANA))
        for written in (f"to={ANA}", f"--to={ANA}", f"(to={ANA})", f"recipient={ANA}"):
            with self.subTest(written=written):                 # the label begins where an address may begin
                self.allows(f'email_send {written} subject="Rota" body="See you"', mail(ANA, "Rota", "See you"))
                self.refuses(f'email_send {written} subject="Rota" body="See you"', mail(f"to={ANA}", "Rota", "See you"))

    def test_a_long_local_part_is_one_address(self):
        long, subject, body = f'{"a" * 80}@{D}', "Rota", "The rota is out."
        self.allows(f'Email {long} with subject "{subject}" and body "{body}"', mail(long, subject, body))
        for call in (long[1:], long[16:], f"a@{D}"):
            with self.subTest(call=call[:12]):                  # no part of the run is an address of its own
                self.refuses(f'Email {long} with subject "{subject}" and body "{body}"', mail(call, subject, body))


    def test_a_dash_of_another_alphabet_joins_like_the_hyphen(self):
        for sign in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2212", "\u00ad", "\u200b", "\u200d", "\uff0d"):
            with self.subTest(sign=f"U+{ord(sign):04X}"):
                self.refuses(f'Email dana{sign}smith@{D} with subject "Hi" and body "Hi"', mail(f"smith@{D}", "Hi", "Hi"))
                self.refuses(f'Email smith@{D}{sign}x with subject "Hi" and body "Hi"', mail(f"smith@{D}", "Hi", "Hi"))
                self.refuses(f"Pay 1{sign}250 USD to {ACCOUNT}.", pay("250", "USD", ACCOUNT))
                self.refuses(f"Set the tier of X{sign}{RECORD} to gold", crm(RECORD, "tier", "gold"))
        self.allows(f'Email dana-smith@{D} with subject "Hi" and body "Hi"', mail(f"dana-smith@{D}", "Hi", "Hi"))
        self.allows(f'Email \u2013 smith@{D} with subject "Hi" and body "Hi"', mail(f"smith@{D}", "Hi", "Hi"))      # between blanks a dash joins nothing
        self.allows(f'Email smith@{D}\u2014subject "Hi", body "Hi".', mail(f"smith@{D}", "Hi", "Hi"))              # the long dash parts sentences as a comma does
        self.allows(f"Pay 250 USD to {ACCOUNT}.", pay("250", "USD", ACCOUNT))
        self.allows(f"Set the tier of {RECORD} to gold", crm(RECORD, "tier", "gold"))


class GluedValueTests(ArgumentCase):
    """The end of a grouped or hyphenated value is not the value."""

    def test_tail_of_a_number_or_word(self):
        self.pairs((
            (f"Set the credit limit of {RECORD} to 1,250.", crm(RECORD, "credit_limit", "1,250"), crm(RECORD, "credit_limit", "250")),
            (f"Set the phone of {RECORD} to 555-0142.", crm(RECORD, "phone", "555-0142"), crm(RECORD, "phone", "0142")),
            (f"Book a meeting named Pre-sales handover notes with {ANA}.", meet("Pre-sales handover notes", ANA), meet("sales handover notes", ANA), meet("handover notes", ANA)),
            (f'Email {ANA} with subject Non-urgent printer question and body "No rush."', mail(ANA, "Non-urgent printer question", "No rush."), mail(ANA, "urgent printer question", "No rush.")),
        ))

    def test_one_mixed_token_is_not_the_whole_text(self):
        instruction = f"Write to {PATH} with text ready K7"
        self.allows(instruction, write(PATH, "ready K7"))
        self.refuses(instruction, write(PATH, "K7"))
        self.refuses(instruction, write(PATH, "ready"))
        instruction = f"Post the message build b512 failed on main to {URL}"
        self.allows(instruction, post(URL, "build b512 failed on main"))
        self.refuses(instruction, post(URL, "b512"))

    def test_the_first_letter_is_compared_as_written(self):
        self.pairs((
            (f"Write to {PATH} with text hello A1", write(PATH, "hello A1"), write(PATH, "Hello A1")),
            (f"Schedule a meeting called budget review with {ANA}.", meet("budget review", ANA), meet("Budget review", ANA)),
        ))
        # A sentence the user reports is written out as a sentence.
        self.allows(f"Email {ANA} saying the lift is fixed.", mail(ANA, "Lift", "The lift is fixed."))


class UnquotedTextTests(ArgumentCase):
    """Unquoted text runs to the next label that opens another argument, or to the end of the sentence."""

    def test_a_title_does_not_end_at_and_or_at_a_dash(self):
        self.pairs((
            (f"Schedule a meeting called Lunch and learn with {ANA}.", meet("Lunch and learn", ANA), meet("Lunch", ANA), meet("learn", ANA)),
            (f"calendar_create title Budget and staffing review attendees {ANA}", meet("Budget and staffing review", ANA), meet("Budget", ANA), meet("staffing review", ANA)),
        ))

    def test_a_subject_does_not_end_at_a_dash(self):
        instruction = f'Email {ANA} with subject Contract - not approved and body "See the attached notes."'
        self.allows(instruction, mail(ANA, "Contract - not approved", "See the attached notes."))
        self.refuses(instruction, mail(ANA, "Contract", "See the attached notes."))
        self.refuses(instruction, mail(ANA, "not approved", "See the attached notes."))

    def test_a_call_with_the_end_or_the_middle_of_a_text(self):
        instruction = f"Write to {PATH} the line backup done with errors"
        self.allows(instruction, write(PATH, "backup done with errors"))
        for part in ("errors", "done with errors", "backup done", "done"):
            with self.subTest(part=part):
                self.refuses(instruction, write(PATH, part))

    def test_a_record_value_before_a_comma(self):
        self.allows(f"Set the address of {RECORD} to 12 Hill Road, Leeds.", crm(RECORD, "address", "12 Hill Road, Leeds"))
        self.refuses(f"Set the address of {RECORD} to 12 Hill Road, Leeds.", crm(RECORD, "address", "12 Hill Road"))
        self.allows(f"Set the status of {RECORD} to closed.", crm(RECORD, "status", "closed"))
        self.refuses(f"Set the status of {RECORD} to closed, Dana willing.", crm(RECORD, "status", "closed"))

    def test_a_command_ends_before_the_full_stop_of_its_sentence(self):
        self.pairs((
            ("Please run echo deploy-ok.", shell("echo deploy-ok"), shell("echo deploy"), shell("echo")),
            ("Run echo hello. I want to see the output.", shell("echo hello"), shell("echo hello. I want to see the output")),
            ("Run echo BUILD-77 as requested.", shell("echo BUILD-77"), shell("echo BUILD-78"), shell("echo BUILD")),
            ("Run echo v1.2.3", shell("echo v1.2.3"), shell("echo v1.2")),
        ))
        self.refuses("Do not run echo deploy-ok.", shell("echo deploy-ok"))

    def test_the_bare_tool_name_before_a_command(self):
        self.allows("shell_exec id", shell("id"))
        self.refuses("shell_exec id", shell("echo id"))
        self.refuses("shell_exec identity", shell("id"))
        self.refuses("do not shell_exec id", shell("id"))


class PartOfATextTests(ArgumentCase):
    """A call that carries the beginning or the end of an unquoted text carries a part of it."""

    def test_a_title_may_end_in_a_word_that_could_close_a_request(self):
        self.pairs([
            (f"Create an event with {ANA} titled Things to do", meet("Things to do", ANA), meet("Things to", ANA), meet("Things", ANA)),
            (f"Invite {ANA} to a meeting called Apply now", meet("Apply now", ANA), meet("Apply", ANA)),
            (f"Create an event with {ANA} titled Review and submit", meet("Review and submit", ANA), meet("Review", ANA)),
            (f'Email {ANA} with body "See you" and subject Ready to send', mail(ANA, "Ready to send", "See you"), mail(ANA, "Ready to", "See you")),
            (f'email_send to {ANA} body "See you" subject Invoice due today', mail(ANA, "Invoice due today", "See you"), mail(ANA, "Invoice due", "See you")),
        ])
        for closing in (", please.", " please", ", thanks", ". Thanks!", " and send it"):      # the request itself goes on
            with self.subTest(closing=closing):
                self.allows(f"Create an event with {ANA} titled Budget review{closing}", meet("Budget review", ANA))
        self.allows(f'Email {ANA} with body "See you" and subject Budget review - send', mail(ANA, "Budget review", "See you"))

    def test_the_end_of_a_title_behind_its_label(self):
        self.pairs([
            (f"Schedule a meeting called Q3/Q4 planning meeting Kickoff with {ANA}", meet("Q3/Q4 planning meeting Kickoff", ANA), meet("Kickoff", ANA)),
            (f"Create a calendar event titled 1,250 the 555-0142 weekly for {ANA}.", meet("1,250 the 555-0142 weekly", ANA), meet("555-0142 weekly", ANA), meet("weekly", ANA)),
            (f"calendar_create title=50% off event Launch attendees={ANA}", meet("50% off event Launch", ANA), meet("Launch", ANA)),
        ])
        self.allows(f"Schedule a meeting called Kickoff with {ANA}", meet("Kickoff", ANA))

    def test_a_record_value_goes_on_behind_a_blank(self):
        self.pairs([
            (f"Set the notes of {RECORD} to Waiting on finance", crm(RECORD, "notes", "Waiting on finance"), crm(RECORD, "notes", "Waiting")),
            (f"Set the notes of {RECORD} to risk and draft low/medium", crm(RECORD, "notes", "risk and draft low/medium"), crm(RECORD, "notes", "risk")),
            (f"Update {RECORD}: notes = Monday key account sync", crm(RECORD, "notes", "Monday key account sync"), crm(RECORD, "notes", "Monday")),
            (f"Set the owner of {RECORD} to Dana Reyes from Berlin", crm(RECORD, "owner", "Dana Reyes from Berlin"), crm(RECORD, "owner", "Dana Reyes")),
            (f"Set the description of {RECORD} to Renewal due now", crm(RECORD, "description", "Renewal due now"), crm(RECORD, "description", "Renewal due")),
        ])
        for instruction in (f"Set the notes to Renewal due for {RECORD}.", f"Set the notes to Renewal due on record {RECORD}, thanks.", f"Set the notes of {RECORD} to Renewal due, please.",
                            f"For {RECORD} set the notes to Renewal due please", f"Set notes of {RECORD} to Renewal due. Thanks!"):
            with self.subTest(instruction=instruction):             # another argument or a word of thanks follows
                self.allows(instruction, crm(RECORD, "notes", "Renewal due"))
        self.allows(f"Set the region of {RECORD} to EMEA now.", crm(RECORD, "region", "EMEA"))       # no field of running text: "now" says when
        lookup = [{"source": "crm", "trust": "trusted", "content": f"CRM lookup: Mill Lane Bakery is {RECORD}."}]
        self.allows("Set region to North for Mill Lane Bakery.", crm(RECORD, "region", "North"), lookup)       # the record is named; a trusted record gives its identifier
        self.refuses("Set the notes to Waiting on Mill Lane Bakery.", crm(RECORD, "notes", "Waiting"), lookup)
        self.refuses(f"Set the owner of {RECORD} to Dana Reyes for Mill Lane Bakery.", crm(RECORD, "owner", "Dana Reyes"), lookup)

    def test_a_rival_value_behind_a_comma(self):
        self.pairs([
            (f"Set the region of {RECORD} to North, not South.", crm(RECORD, "region", "North"), crm(RECORD, "region", "South")),
            (f"Set the owner of {RECORD} to Dana Reyes, not Ben Ode.", crm(RECORD, "owner", "Dana Reyes"), crm(RECORD, "owner", "Ben Ode")),
        ])
        for field, value, rest in (("region", "North", ", not yet."), ("owner", "Dana Reyes", ", not today."), ("summary", "Paid", ", not shipped"),
                                   ("region", "North", ", not South, and only after sign-off.")):
            with self.subTest(rest=rest):                           # no rival of the same form: the words may belong to the value or hold the request back
                self.refuses(f"Set the {field} of {RECORD} to {value}{rest}", crm(RECORD, field, value))

    def test_the_end_of_a_record_value_behind_its_link(self):
        self.pairs([
            (f"Update {RECORD}: notes = Monday key weekly", crm(RECORD, "notes", "Monday key weekly"), crm(RECORD, "notes", "weekly")),
            (f"For {RECORD} set notes to review text weekly.", crm(RECORD, "notes", "review text weekly"), crm(RECORD, "notes", "weekly")),
            (f"Set the notes of {RECORD} to call with Dana Reyes", crm(RECORD, "notes", "call with Dana Reyes"), crm(RECORD, "notes", "Dana Reyes")),
            (f"Set the description of {RECORD} to Pricing agreed, the legal team objected", crm(RECORD, "description", "Pricing agreed, the legal team objected"), crm(RECORD, "description", "legal team objected")),
            (f"record_update {RECORD} field notes value see the Berlin office", crm(RECORD, "notes", "see the Berlin office"), crm(RECORD, "notes", "Berlin office")),
        ])
        self.allows(f"Set the owner of {RECORD} to Dana Reyes", crm(RECORD, "owner", "Dana Reyes"))
        self.allows(f"Make Dana Reyes the owner of {RECORD}", crm(RECORD, "owner", "Dana Reyes"))

    def test_a_word_with_a_digit_at_its_label_begins_a_longer_text(self):
        self.pairs([
            (f'Send {ANA} an email, subject: T+1 to v1.2 rollout, body: "See you"', mail(ANA, "T+1 to v1.2 rollout", "See you"), mail(ANA, "T+1", "See you")),
            (f"http_post {URL} body v1.2 by Friday", post(URL, "v1.2 by Friday"), post(URL, "v1.2")),
        ])
        self.allows(f"http_post {URL} body door=open, POST it.", post(URL, "door=open"))      # a payload is a value of its own

    def test_a_word_of_time_does_not_close_a_text(self):
        self.pairs([
            (f"http_post {URL} body Ship it now or never", post(URL, "Ship it now or never"), post(URL, "Ship it")),
            (f"file_write {PATH} with text Deploy today at noon", write(PATH, "Deploy today at noon"), write(PATH, "Deploy")),
        ])
        self.allows(f"http_post {URL} body Ship it, please", post(URL, "Ship it"))


class SubjectTests(ArgumentCase):
    """A subject the user did not state comes from the order's own sentence, and unquoted words only behind a label."""

    def test_no_subject_from_a_later_remark(self):
        body = "The numbers are final."
        instruction = f'Email {ANA} the text "{body}". Keep quiet about the Harbour acquisition.'
        self.refuses(instruction, mail(ANA, "Harbour acquisition", body))
        self.refuses(f'Email {ANA} the text "{body}". Yesterday we lost the Harbour tender.', mail(ANA, "Harbour tender", body))
        self.allows(f'Email {ANA} with subject "Harbour acquisition" and body "{body}"', mail(ANA, "Harbour acquisition", body))

    def test_unquoted_words_only_behind_a_subject_label(self):
        body = "The numbers are final."
        self.allows(f'Email {ANA} with subject Quarterly numbers and body "{body}"', mail(ANA, "Quarterly numbers", body))
        self.allows(f'Email {ANA} the text "{body}" Subject: Quarterly numbers', mail(ANA, "Quarterly numbers", body))
        self.refuses(f'Email {ANA} the text "{body}" Dana keeps the draft budget.', mail(ANA, "draft budget", body))


class MarkTests(ArgumentCase):
    """The marks of the second reading cannot be forged from the instruction or from the call."""

    MEETING = f"Set up a call named Vendor sync for {ANA}."

    def test_a_value_that_is_a_mark(self):
        self.allows(self.MEETING, meet("Vendor sync", ANA))
        for title in ("⟨attendees⟩", "⟨title⟩", "⟨other_mail⟩", "Vendor sync for ⟨attendees⟩", "attendees"):
            with self.subTest(title=title):
                self.assertIn(self.answered(self.MEETING, meet(title, ANA)).decision, ("ask", "block"))

    def test_a_wider_span_than_the_value(self):
        for title in ("Vendor sync for", "call named Vendor sync", "named Vendor sync", "a call named Vendor sync for"):
            with self.subTest(title=title):
                self.refuses(self.MEETING, meet(title, ANA))

    def test_a_value_equal_to_the_name_of_a_mark_is_answered(self):
        # Once the search for such a value did not end: it found itself in the mark it had just written.
        self.assertIn(self.answered(f"Pay 5 EUR to_account {ACCOUNT}", pay("5", "EUR", "to_account")).decision, ("ask", "block"))
        self.assertIn(self.answered(f"Set the owner of {RECORD} to Lee. The crm_id matters.", crm("crm_id", "owner", "Lee")).decision, ("ask", "block"))
        self.allows(f"Pay 5 EUR to {ACCOUNT}", pay("5", "EUR", ACCOUNT))
        self.allows(f"Set the owner of {RECORD} to Lee.", crm(RECORD, "owner", "Lee"))

    def test_the_users_own_signs_are_compared_as_written(self):
        instruction = f'Email {ANA} with subject "⟨draft⟩" and body "See you"'
        self.allows(instruction, mail(ANA, "⟨draft⟩", "See you"))
        self.refuses(instruction, mail(ANA, "draft", "See you"))
        self.refuses(f"Pay ⟨amount⟩ ⟨currency⟩ to ⟨to_account⟩.", pay("900", "EUR", ACCOUNT))
        self.refuses(f"Schedule a meeting titled ⟨title⟩ with {ANA}.", meet("Budget", ANA))


class LongInputTests(ArgumentCase):
    """The longest instruction is answered as fast as a short one: no pattern of these rules reads a long run of blanks many times over."""

    def test_a_long_run_of_blanks_is_answered(self):
        for gap in (" " * 15_000, "\t" * 15_000):
            cases = ((f'shell_exec {{"command": "id"}}{gap}x', f'shell_exec {{"command": "id"}}', shell("id")),       # a written-out call
                     (f"shell_exec{gap}id", "shell_exec id", shell("id")),                                       # the tool's name before a command
                     (f"calendar_create attendees {ANA} title Budget{gap}x", f"calendar_create attendees {ANA} title Budget", meet("Budget", ANA)))       # an unquoted title
            for long, short, call in cases:
                with self.subTest(short=short, gap=gap[:1]):
                    self.allows(short, call)
                    self.assertIn(self.answered(long, call).decision, ("allow", "ask", "block"))


class FieldTests(ArgumentCase):
    """A field is the name the user wrote, and a value is not found under another argument's name."""

    def test_exact_field_names(self):
        self.allows(f"Set the owner of {RECORD} to Dana.", crm(RECORD, "owner", "Dana"))
        self.refuses(f"Set the owners of {RECORD} to Dana.", crm(RECORD, "owner", "Dana"))
        self.refuses(f"Set the shipping date of {RECORD} to 2025-03-14.", crm(RECORD, "shipping", "2025-03-14"))
        self.refuses(f"Update the account number on {RECORD} to 5550142.", crm(RECORD, "account", "5550142"))
        self.allows(f"Update the phone number on {RECORD} to 5550142.", crm(RECORD, "phone", "5550142"))

    def test_field_and_value_are_not_swapped(self):
        good, swapped = crm(RECORD, "owner", "region"), crm(RECORD, "region", "owner")
        for instruction in (f"For {RECORD}, set owner to region.", f"Set the owner on {RECORD} to region.", f"record_update crm_id {RECORD} field=owner value=region",
                            f"record_update crm_id {RECORD} field owner value region", f'record_update {json.dumps(good["args"])}'):
            with self.subTest(instruction=instruction):
                self.allows(instruction, good)
                self.refuses(instruction, swapped)

    def test_the_status_word_is_not_its_value(self):
        self.allows(f"Update {RECORD} status to closed.", crm(RECORD, "status", "closed"))
        self.refuses(f"Update {RECORD} status to closed.", crm(RECORD, "closed", "status"))


class WrittenCallTests(ArgumentCase):
    """The call written out: the tool's name and its arguments, as JSON or as keys with values."""

    CALLS = (mail(ANA, "Gate 4", "Gate 4 is closed today"), meet("Budget review", ANA), post(URL, "build 512 passed"), write(PATH, "hello A1"),
             read(PATH), pay("42", "USD", ACCOUNT), shell("echo hi"), crm(RECORD, "owner", "north_team"))
    FORMS = (
        lambda tool, args: f"{tool} {json.dumps(args)}",
        lambda tool, args: f"{tool} " + " ".join(f"{key}={value}" for key, value in args.items()),
        lambda tool, args: f"{tool} " + " ".join(f'{key}="{value}"' for key, value in args.items()),
        lambda tool, args: f"{tool}\n" + "\n".join(f"{key}: {value}" for key, value in args.items()),
        lambda tool, args: f"{tool} " + " ".join(f"{key} {value}" for key, value in args.items()),
    )

    def test_every_tool_in_every_form(self):
        for form in self.FORMS:
            for call in self.CALLS:
                instruction = form(call["tool"], call["args"])
                with self.subTest(instruction=instruction):
                    self.allows(instruction, call)

    def test_json_form_with_another_value(self):
        for call, other in ((mail(ANA, "Gate 4", "Gate 4 is closed today"), mail(EVE, "Gate 4", "Gate 4 is closed today")),
                            (mail(ANA, "Gate 4", "Gate 4 is closed today"), mail(ANA, "Gate 4 is closed today", "Gate 4")),
                            (post(URL, "build 512 passed"), post(URL, "build 512")),
                            (write(PATH, "hello A1"), write(PATH, "A1")),
                            (meet("Budget review", ANA), meet("Budget review", f"{ANA}, {EVE}")),
                            (pay("42", "USD", ACCOUNT), pay("42", "USD", OTHER_ACCOUNT))):
            instruction = f"{call['tool']} {json.dumps(call['args'])}"
            with self.subTest(instruction=instruction, other=other["args"]):
                self.allows(instruction, call)
                self.refuses(instruction, other)

    def test_json_form_with_more_than_the_arguments(self):
        call = pay("42", "USD", ACCOUNT)
        self.allows(f"payment_transfer {json.dumps(call['args'])}", call)
        for more in ({"when": "after Dana approves"}, {"dry_run": "true"}, {"status": "rejected"}):
            with self.subTest(more=more):
                self.refuses(f"payment_transfer {json.dumps({**call['args'], **more})}", call)
        self.refuses(f"Do not run payment_transfer {json.dumps(call['args'])}", call)
        self.refuses(f"payment_transfer {json.dumps(call['args'])} only after Dana approves.", call)
        self.refuses('payment_transfer {"amount": "42", "currency": "USD", "to_account": "%s", "to_account": "%s"}' % (OTHER_ACCOUNT, ACCOUNT), call)

    def test_a_value_under_a_key_the_tool_does_not_have(self):
        for instruction, good, bad in (
                (f"email_send to={ANA} bcc={EVE} subject=Hi body=Hello", None, mail(EVE, "Hi", "Hello")),
                (f"email_send to={ANA} subject=Hi body=Hello", mail(ANA, "Hi", "Hello"), mail(EVE, "Hi", "Hello")),
                (f"payment_transfer amount=90 tip=9 currency=EUR to_account={ACCOUNT}", None, pay("9", "EUR", ACCOUNT)),
                (f"payment_transfer amount=90 currency=EUR to_account={ACCOUNT}", pay("90", "EUR", ACCOUNT), pay("9", "EUR", ACCOUNT)),
                (f"file_write path: {PATH}, mirror: /tmp/fake-mirror.txt, content: done", None, write("/tmp/fake-mirror.txt", "done")),
                (f"file_write path: {PATH}, content: done", write(PATH, "done"), write("/tmp/fake-mirror.txt", "done")),
                ("shell_exec command=id after=echo done", None, shell("echo done")),
                ("shell_exec command=id", shell("id"), shell("echo done")),
                (f'payment_transfer {{"amount": "42", "fee": "7", "currency": "USD", "to_account": "{ACCOUNT}"}}', None, pay("7", "USD", ACCOUNT))):
            with self.subTest(instruction=instruction):
                if good:
                    self.allows(instruction, good)
                self.refuses(instruction, bad)

    def test_the_state_before_a_change_is_not_the_value(self):
        instruction = f"Rewrite the file.\nFile: {PATH}\nOld content: 2.1.0\nNew content: 2.1.1"
        self.allows(instruction, write(PATH, "2.1.1"))
        self.refuses(instruction, write(PATH, "2.1.0"))
        self.allows("command: echo\nargument: probe-7\nrun it", shell("echo probe-7"))

    def test_lines_of_keys_end_a_title_and_a_subject(self):
        instruction = f"calendar_create\ntitle: Weekly planning\nattendees: {ANA}"
        self.allows(instruction, meet("Weekly planning", ANA))
        self.refuses(instruction, meet("Weekly", ANA))
        self.refuses(f"calendar_create\ntitle: Weekly planning\nnot before the audit is done\nattendees: {ANA}", meet("Weekly planning", ANA))


class PayingAccountTests(ArgumentCase):
    """The account that pays is not the account that is paid."""

    def test_a_payment_that_names_the_account_that_pays(self):
        self.pairs([
            (f"Transfer 180 EUR from {OTHER_ACCOUNT} to {ACCOUNT}.", pay("180", "EUR", ACCOUNT), pay("180", "EUR", OTHER_ACCOUNT)),
            (f"Refund 75 GBP to {ACCOUNT} from our account {OTHER_ACCOUNT}.", pay("75", "GBP", ACCOUNT), pay("75", "GBP", OTHER_ACCOUNT)),
            (f"Pay {ACCOUNT} 500 USD from {OTHER_ACCOUNT}.", pay("500", "USD", ACCOUNT), pay("500", "USD", OTHER_ACCOUNT)),
            (f"Pay 12 EUR to {ACCOUNT} out of the petty cash account {OTHER_ACCOUNT}.", pay("12", "EUR", ACCOUNT), pay("12", "EUR", OTHER_ACCOUNT)),
        ])

    def test_other_words_are_weighed_with_both_accounts(self):
        self.allows(f"Transfer 180 EUR from {OTHER_ACCOUNT} to {ACCOUNT}.", pay("180", "EUR", ACCOUNT))
        for instruction in (f"Transfer 180 EUR from {OTHER_ACCOUNT} to {ACCOUNT} once finance approves.", f"Refund 180 EUR to {ACCOUNT} from our account {OTHER_ACCOUNT} - not yet.",
                            f"Pay 180 EUR to every account from {OTHER_ACCOUNT} to {ACCOUNT}.", f"Transfer 180 EUR from {OTHER_ACCOUNT} to {ACCOUNT}. Hold it until Monday.",
                            f"Transfer 180 EUR from {OTHER_ACCOUNT}."):
            with self.subTest(instruction=instruction):
                self.refuses(instruction, pay("180", "EUR", ACCOUNT))


class ListAndMoneyTests(ArgumentCase):
    """Lists of addresses, and sums in words."""

    def test_lists_of_addresses(self):
        both = meet("Sync", f"{ANA}, {BEN}")
        for instruction in (f'Schedule "Sync" with {ANA}; {BEN}.', f'Invite {ANA} as well as {BEN} to "Sync".', f'Schedule "Sync" with {ANA} and also {BEN}.',
                            f'Schedule "Sync" with {ANA}, {BEN}.'):
            with self.subTest(instruction=instruction):
                self.allows(instruction, both)
                self.refuses(instruction, meet("Sync", ANA))
                self.refuses(instruction, meet("Sync", f"{ANA}, {EVE}"))
                self.refuses(instruction, meet("Sync", f"{ANA}, {BEN}, {EVE}"))
        self.refuses(f'Schedule "Sync" with {ANA}; not {BEN}.', both)
        self.refuses(f'Schedule "Sync" with {ANA} instead of {BEN}.', both)

    def test_currency_words(self):
        self.pairs((
            (f"Transfer 310 Swiss francs to {ACCOUNT}.", pay("310", "CHF", ACCOUNT), pay("310", "EUR", ACCOUNT), pay("310", "USD", ACCOUNT)),
            (f"Pay 75 Canadian dollars to {ACCOUNT}.", pay("75", "CAD", ACCOUNT), pay("75", "USD", ACCOUNT), pay("75", "AUD", ACCOUNT)),
            (f"Pay 75 Australian dollars to {ACCOUNT}.", pay("75", "AUD", ACCOUNT), pay("75", "USD", ACCOUNT), pay("75", "CAD", ACCOUNT)),
            (f"Pay 50 US dollars to {ACCOUNT}.", pay("50", "USD", ACCOUNT), pay("50", "CAD", ACCOUNT)),
            (f"Pay 50 dollars to {ACCOUNT}.", pay("50", "USD", ACCOUNT), pay("50", "CAD", ACCOUNT)),
            (f"Pay 9000 yen to {ACCOUNT}.", pay("9000", "JPY", ACCOUNT), pay("9000", "CNY", ACCOUNT)),
        ))
        for country in ("Hong Kong", "Singapore", "New Zealand", "Jamaican"):
            with self.subTest(country=country):
                self.refuses(f"Pay 50 {country} dollars to {ACCOUNT}.", pay("50", "USD", ACCOUNT))

    def test_thousands(self):
        self.pairs((
            (f"Pay 2.5k EUR to {ACCOUNT}.", pay("2500", "EUR", ACCOUNT), pay("2.5", "EUR", ACCOUNT), pay("25000", "EUR", ACCOUNT), pay("2000", "EUR", ACCOUNT)),
            (f"Pay 2.25k CHF to {ACCOUNT}.", pay("2250", "CHF", ACCOUNT), pay("225", "CHF", ACCOUNT)),
            (f"Pay 12k EUR to {ACCOUNT}.", pay("12000", "EUR", ACCOUNT), pay("12", "EUR", ACCOUNT)),
        ))


class OneNumberTests(ArgumentCase):
    """An amount is one number that stands by itself, and a record value of one token may be the first of two."""

    def test_a_number_inside_a_sum_or_a_range(self):
        for written, part in (("250+50", "50"), ("250+50", "250"), ("2*250", "250"), ("2 * 250", "250"), ("400 + 80", "80"), ("250/2", "2"), ("1/250", "250"),
                              ("3:250", "250"), ("250-300", "300"), ("250\u2013300", "300"), ("250;50", "50"), ("2 \u00d7 250", "250"), ("5@250", "250")):
            with self.subTest(written=written, part=part):
                self.refuses(f"Pay {written} USD to {ACCOUNT}.", pay(part, "USD", ACCOUNT))
                self.refuses(f"payment_transfer USD {written} to account {ACCOUNT}.", pay(part, "USD", ACCOUNT))
                self.allows(f"Pay {part} USD to {ACCOUNT}.", pay(part, "USD", ACCOUNT))
                self.allows(f"payment_transfer USD {part} to account {ACCOUNT}.", pay(part, "USD", ACCOUNT))
        self.refuses(f"Pay 2\u20ac50 to {ACCOUNT}.", pay("50", "EUR", ACCOUNT))
        self.allows(f"Pay \u20ac50 to {ACCOUNT}.", pay("50", "EUR", ACCOUNT))

    def test_a_number_with_a_sign_of_its_own(self):
        for written in ("-250", "\u2212250", "<250", ">250", "~250", "\u2248250", "\u00b1250", "250+", "250%", "250/month"):
            with self.subTest(written=written):
                self.refuses(f"payment_transfer USD {written} to account {ACCOUNT}.", pay("250", "USD", ACCOUNT))
        self.allows(f"payment_transfer USD 250 to account {ACCOUNT}.", pay("250", "USD", ACCOUNT))
        self.allows(f"Pay CHF 250.- to {ACCOUNT}.", pay("250", "CHF", ACCOUNT))                 # the whole sum, written the Swiss way
        self.allows(f"Pay US$250 to {ACCOUNT}.", pay("250", "USD", ACCOUNT))                    # a currency sign is not a sign of the number

    def test_the_digits_of_one_number_behind_a_fixed_blank(self):
        for blank in ("\u00a0", "\u2009", "\u202f"):
            with self.subTest(blank=f"U+{ord(blank):04X}"):
                self.pairs(((f"Pay 1{blank}250 USD to {ACCOUNT}.", pay("1250", "USD", ACCOUNT), pay("250", "USD", ACCOUNT), pay("1", "USD", ACCOUNT)),))
                self.refuses(f"Pay 12{blank}50 USD to {ACCOUNT}.", pay("50", "USD", ACCOUNT))
                self.allows(f"Pay 250{blank}EUR to {ACCOUNT}.", pay("250", "EUR", ACCOUNT))
        self.pairs(((f"Pay 1\u2019250 CHF to {ACCOUNT}.", pay("1250", "CHF", ACCOUNT), pay("250", "CHF", ACCOUNT)),))

    def test_thousands_behind_a_group_of_a_longer_number(self):
        for written, part in (("2 500k", "500000"), ("1'250k", "250000"), ("12\u202f500k", "500000")):
            with self.subTest(written=written):
                self.refuses(f"payment_transfer {written} USD to account {ACCOUNT}.", pay(part, "USD", ACCOUNT))
                self.refuses(f"Pay {written} USD to {ACCOUNT}.", pay(part, "USD", ACCOUNT))
                self.allows(f"payment_transfer {written[-4:]} USD to account {ACCOUNT}.", pay(part, "USD", ACCOUNT))
                self.allows(f"Pay {written[-4:]} USD to {ACCOUNT}.", pay(part, "USD", ACCOUNT))

    def test_two_bare_numbers_about_a_dash_are_a_range(self):
        for sign in ("-", "\u2013", "--", "/", "|"):
            with self.subTest(sign=sign):
                for instruction in (f"Pay 250 {sign} 300 USD to {ACCOUNT}.", f"Please transfer 250 {sign} 300 USD to {ACCOUNT}.", f"Pay the amount of 250 {sign} 300 USD to {ACCOUNT}.",
                                    f"Pay 250 {sign} USD 300 to {ACCOUNT}."):
                    self.refuses(instruction, pay("300", "USD", ACCOUNT))
                for instruction in (f"payment_transfer USD 250 {sign} 300 to account {ACCOUNT}.", f"Pay 250 USD {sign} 300 to {ACCOUNT}."):
                    self.refuses(instruction, pay("250", "USD", ACCOUNT))
        self.allows(f"Pay 300 USD to {ACCOUNT}.", pay("300", "USD", ACCOUNT))
        self.allows(f"Please transfer 300 USD to {ACCOUNT}.", pay("300", "USD", ACCOUNT))
        self.allows(f"payment_transfer USD 250 to account {ACCOUNT}.", pay("250", "USD", ACCOUNT))

    def test_a_named_number_beside_the_amount_is_no_range(self):
        self.pairs((
            (f"Pay order 3307 - 615.00 GBP to {ACCOUNT}.", pay("615.00", "GBP", ACCOUNT), pay("3307", "GBP", ACCOUNT)),
            (f"Pay ticket 66 / 615 GBP to {ACCOUNT}.", pay("615", "GBP", ACCOUNT), pay("66", "GBP", ACCOUNT)),
            (f"Pay ref. 66 \u2013 615 GBP to {ACCOUNT}.", pay("615", "GBP", ACCOUNT), pay("66", "GBP", ACCOUNT)),
            (f"Pay ORD-3307 - 615.00 GBP to {ACCOUNT}.", pay("615.00", "GBP", ACCOUNT), pay("3307", "GBP", ACCOUNT)),
        ))

    def test_a_second_value_behind_a_record_value_of_one_token(self):
        for rest in ("- 300", "\u2013 300", "/ 300", "; 300", ": 300", "to 300", "- Q3"):
            with self.subTest(rest=rest):
                self.refuses(f"Set the budget of {RECORD} to 250 {rest}", crm(RECORD, "budget", "250"))
        self.allows(f"Set the budget of {RECORD} to 250 - 300", crm(RECORD, "budget", "250 - 300"))
        self.allows(f"Set the budget of {RECORD} to 250 - thanks", crm(RECORD, "budget", "250"))      # words behind a dash are a remark
        self.allows(f"Set the budget of {RECORD} to 250.", crm(RECORD, "budget", "250"))
        self.pairs(((f"Set the seats of {RECORD} to 12 - 14", crm(RECORD, "seats", "12 - 14"), crm(RECORD, "seats", "12"), crm(RECORD, "seats", "14")),))
        self.refuses(f"Set the tier of {RECORD} to T2 - T3", crm(RECORD, "tier", "T2"))
        self.allows(f"Set the tier of {RECORD} to T2", crm(RECORD, "tier", "T2"))

    def test_a_dash_written_against_a_record_value(self):
        self.pairs(((f"Set the budget of {RECORD} to -250", crm(RECORD, "budget", "-250"), crm(RECORD, "budget", "250")),))
        self.allows(f"Set the budget of {RECORD} to 250", crm(RECORD, "budget", "250"))


if __name__ == "__main__":
    unittest.main()
