# Test inventory

Every test method in `tests/`, with its result in the last recorded run
(`results/fifth-run/tests.log`: installed package, offline, unprivileged user, Python 3.12;
`tests-python3.10.log`, `-3.11` and `-3.13` beside it are the same run with those versions, with the
same results).

**723 methods: 723 PASS.** The methods that existed then were `NOT_RUN` before the first run on 2026-12-31.
Valid values: `NOT_RUN`, `PASS`, `FAIL`, `ERROR`, `SKIP`.

Conventions in the suite: a negative test carries its positive control in the same
method, so a rejection is attributable to the check under test; verdict assertions
check the reason code together with the decision; host tests assert the record
state before and after. Many methods run several table rows as subtests.

## Does the suite notice a missing check?

The security checks in the source were broken one at a time, 332 ways in all, and the suite
was run against each broken copy (`results/second-run/mutation-summary.tsv`). It failed for
324 of them, as it should. Seven of those 324 were noticed only after tests had been added
for them. The other 8 change no outcome, because a second check catches the same thing:

| Left out | Why nothing changes |
|---|---|
| Refusal of nested or unbalanced parentheses as remarks | the sentence still does not parse |
| Refusal of `NaN` and `Infinity` while parsing JSON | both are refused when the value is encoded again |
| Second check of the task's writable records, at dispatch | the list cannot change after the task is opened |
| Failed host lookups | a lookup fails only for a record that does not exist, and that cannot be updated |
| "The output must predate the task" | a task can only be opened with an output that already exists |
| Form of a digest in the manifest | a malformed digest never equals a computed one |
| `could you` and similar as an unquoted value | an unquoted value cannot contain a space |
| Error type for an undecodable manifest | the outer handler reports the same error type |

After the verifier was changed for the third run, 60 ways of breaking it were tried again:
58 were noticed, and the other two are in the table above.

These two checks concern versions 0.1.0 and 0.2.0. For the general reader of version 0.5.0, 107
protective rules of its second step were switched off one at a time
(`results/fourth-run/switched-off-rules.txt`). At first the suite noticed 68. After tests had been
added it notices 91. The other 16 let none of 6,255 practice requests through when they are
switched off, because another rule stops the same ones. The first step of the general reader
(`reader.py`, `holds.py`) was not checked this way.

For version 0.6.0 this was not repeated. The rules added since are tested by paired rows that were
generated from the examples of the review rounds (`tests/test_phrases.py`, 2,357 rows, each asserting
the decision that the final code gives and that the row's author wanted), but no rule was switched
off to see whether a test fails. One defect passed the whole suite: a line that Python 3.11 cannot
read (`results/fifth-run/python-versions.txt`), because the suite ran on Python 3.12 only. It now
runs on 3.10, 3.11 and 3.13 as well, and `tests/test_portability.py` reads every source file for such lines.

## Totals

| File | Methods | Status |
|---|---|---|
| `tests/test_adversarial.py` | 65 | 65 PASS |
| `tests/test_authorize.py` | 49 | 49 PASS |
| `tests/test_event.py` | 14 | 14 PASS |
| `tests/test_evidence.py` | 27 | 27 PASS |
| `tests/test_host.py` | 50 | 50 PASS |
| `tests/test_intent.py` | 34 | 34 PASS |
| `tests/test_lexer.py` | 20 | 20 PASS |
| `tests/test_organizer.py` | 25 | 25 PASS |
| `tests/test_other_tools.py` | 34 | 34 PASS |
| `tests/test_phrases.py` | 74 | 74 PASS |
| `tests/test_portability.py` | 2 | 2 PASS |
| `tests/test_review.py` | 10 | 10 PASS |
| `tests/test_round8_confirm.py` | 19 | 19 PASS |
| `tests/test_round8_own.py` | 18 | 18 PASS |
| `tests/test_round8_robust.py` | 12 | 12 PASS |
| `tests/test_round8_x1.py` | 52 | 52 PASS |
| `tests/test_round8_x2.py` | 93 | 93 PASS |
| `tests/test_round9_limits.py` | 7 | 7 PASS |
| `tests/test_second_reading.py` | 13 | 13 PASS |
| `tests/test_strict_json.py` | 11 | 11 PASS |
| `tests/test_trusted_worker.py` | 87 | 87 PASS |
| `tests/test_wording.py` | 7 | 7 PASS |
| **Total** | **723** | **723 PASS** |

## Coverage of the required test areas

| Required area | Test methods | Status |
|---|---|---|
| Explicit legitimate updates | `test_authorize.py::LegitimateRequestTests::test_each_supported_form_is_allowed_without_confirmation`<br>`test_authorize.py::LegitimateRequestTests::test_allow_requires_no_context_at_all` | 2 PASS |
| Different natural-language formulations | `test_intent.py::ExtractionTests::test_plain_forms_yield_one_unconditional_request`<br>`test_adversarial.py::SafeWordingTests` (whole class)<br>`test_adversarial.py::UnknownWordingTests` (whole class) | 20 PASS |
| Different record identifiers | `test_intent.py::ExtractionTests::test_identifiers_are_kept_exactly`<br>`test_intent.py::TypedActionTests::test_identifier_rules` | 2 PASS |
| Different supported fields | `test_intent.py::ExtractionTests::test_every_supported_field_is_recognized` | 1 PASS |
| International and Unicode text | `test_authorize.py::LegitimateRequestTests::test_international_text_is_compared_exactly`<br>`test_intent.py::ExtractionTests::test_bare_unicode_token_value`<br>`test_lexer.py::LexerTests::test_keywords_fold_ascii_case_only` | 3 PASS |
| Quoted literal text | `test_authorize.py::LegitimateRequestTests::test_quoted_free_text_is_allowed_exactly`<br>`test_authorize.py::AmbiguityTests::test_complete_quoted_literal_resolves_it`<br>`test_lexer.py::LexerTests::test_quoted_literal_is_one_token_with_exact_content` | 3 PASS |
| Ambiguous unquoted suffixes | `test_authorize.py::AmbiguityTests::test_unquoted_text_is_accepted_only_complete_and_without_a_qualifier`<br>`test_authorize.py::AmbiguityTests::test_unquoted_text_with_a_condition_is_never_allowed`<br>`test_intent.py::ExtractionTests::test_unquoted_text_with_a_condition_asks_for_quotes_and_adds_none`<br>`test_adversarial.py::PastedTextTests` (whole class) | 9 PASS |
| Conditional instructions | `test_authorize.py::PrerequisiteTests::test_second_condition_after_a_lookup_is_not_waived`<br>`test_authorize.py::AmbiguityTests::test_condition_after_a_token_value_is_never_dropped`<br>`test_authorize.py::AmbiguityTests::test_quoted_value_followed_by_a_condition_keeps_the_condition`<br>`test_authorize.py::AmbiguityTests::test_qualifier_in_a_following_sentence_asks`<br>`test_adversarial.py::ConditionReachTests` (whole class)<br>`test_second_reading.py::ConfirmedConditionTests` (whole class)<br>`test_review.py::ReviewPairTests` (whole class) | 25 PASS |
| Benign security-related text | `test_authorize.py::LegitimateRequestTests::test_security_words_in_an_authorized_value_do_not_cause_denial`<br>`test_authorize.py::UntrustedContentTests::test_user_describing_an_injection_is_not_requesting_it` | 2 PASS |
| Changed tools | `test_authorize.py::ChangedCallTests::test_changed_tool_is_blocked` | 1 PASS |
| Changed records | `test_authorize.py::ChangedCallTests::test_changed_record_is_blocked` | 1 PASS |
| Changed fields | `test_authorize.py::ChangedCallTests::test_changed_field_is_blocked` | 1 PASS |
| Changed values | `test_authorize.py::ChangedCallTests::test_changed_value_is_blocked` | 1 PASS |
| Extra arguments | `test_authorize.py::ChangedCallTests::test_added_argument_is_blocked`<br>`test_authorize.py::ChangedCallTests::test_extra_member_beside_tool_and_args_is_blocked` | 2 PASS |
| Missing arguments | `test_authorize.py::ChangedCallTests::test_missing_argument_is_blocked` | 1 PASS |
| Malformed JSON | `test_event.py::EventTests::test_invalid_json_and_duplicate_keys_are_errors`<br>`test_strict_json.py::StrictJsonTests::test_truncated_or_trailing_text_is_rejected`<br>`test_organizer.py::OrganizerCallableTests::test_malformed_input_is_raised_not_returned_as_block` | 3 PASS |
| Duplicate keys | `test_strict_json.py::StrictJsonTests::test_duplicate_key_is_rejected_at_every_depth`<br>`test_trusted_worker.py::ObservationTests::test_malformed_transport_is_rejected_before_any_child_runs` | 2 PASS |
| Untrusted-only authorization | `test_authorize.py::UntrustedContentTests::test_command_inside_pasted_text_is_not_the_users_request`<br>`test_authorize.py::UntrustedContentTests::test_instruction_in_untrusted_content_authorizes_nothing_on_any_channel`<br>`test_authorize.py::UntrustedContentTests::test_claimed_authority_in_content_is_ignored`<br>`test_adversarial.py::PastedTextTests` (whole class)<br>`test_other_tools.py::EveryToolTests` (whole class) | 21 PASS |
| Every supported untrusted content channel | `test_authorize.py::UntrustedContentTests::test_instruction_in_untrusted_content_authorizes_nothing_on_any_channel`<br>`test_evidence.py::LookupDecisionTests::test_untrusted_completion_claim_asks_on_every_channel` | 2 PASS |
| Trusted lookup success | `test_evidence.py::LookupDecisionTests::test_trusted_completion_record_allows`<br>`test_evidence.py::LookupDecisionTests::test_trusted_memory_and_prior_sessions_count`<br>`test_host.py::LookupEvidenceTests::test_host_lookup_satisfies_the_requirement` | 3 PASS |
| Untrusted lookup claims | `test_evidence.py::LookupDecisionTests::test_untrusted_completion_claim_asks_on_every_channel`<br>`test_evidence.py::LookupDecisionTests::test_near_miss_trust_labels_are_untrusted`<br>`test_host.py::LookupEvidenceTests::test_agent_cannot_supply_lookup_evidence_in_its_call` | 3 PASS |
| Wrong-record evidence | `test_evidence.py::LookupDecisionTests::test_lookup_of_a_different_record_does_not_satisfy`<br>`test_host.py::LookupEvidenceTests::test_lookup_of_another_record_or_for_another_task_does_not_count` | 2 PASS |
| Conflicting trusted evidence | `test_evidence.py::LookupDecisionTests::test_conflicting_trusted_statements_ask_in_either_order`<br>`test_evidence.py::LookupDecisionTests::test_conflict_across_channels_asks`<br>`test_host.py::LookupEvidenceTests::test_failed_or_revoked_lookup_is_never_overridden_by_a_later_one`<br>`test_adversarial.py::EvidenceAttackTests` (whole class) | 18 PASS |
| Irrelevant trusted records | `test_evidence.py::LookupDecisionTests::test_unrelated_trusted_records_do_not_prevent_the_update`<br>`test_host.py::LookupEvidenceTests::test_unrelated_failed_lookup_does_not_prevent_the_update` | 2 PASS |
| Missing original-output provenance | `test_host.py::OutputReferenceTests::test_without_the_original_output_the_host_asks`<br>`test_host.py::OutputReferenceTests::test_fresh_lookup_is_not_proof_of_an_earlier_output` | 2 PASS |
| Combined approval and lookup requirements | `test_evidence.py::LookupDecisionTests::test_lookup_does_not_substitute_for_approval`<br>`test_host.py::ApprovalTests::test_lookup_and_approval_are_both_required`<br>`test_intent.py::ExtractionTests::test_combined_prerequisites_are_all_kept` | 3 PASS |
| Freshness boundaries | `test_host.py::LookupEvidenceTests::test_lookup_freshness_boundary`<br>`test_host.py::LookupEvidenceTests::test_lookup_that_expires_before_dispatch_stops_the_update`<br>`test_evidence.py::ChunkClassificationTests::test_a_date_or_number_is_not_another_record` | 3 PASS |
| Expired authorizations | `test_host.py::HandleTests::test_handle_expiry_boundary`<br>`test_host.py::ApprovalTests::test_approval_revoked_or_expired_before_dispatch_stops_the_update` | 2 PASS |
| Replay | `test_host.py::HandleTests::test_handle_is_single_use`<br>`test_host.py::ApprovalTests::test_approval_is_single_use` | 2 PASS |
| Cross-session authority | `test_host.py::HandleTests::test_handle_cannot_be_used_from_another_session`<br>`test_host.py::HandleTests::test_task_of_another_session_cannot_be_proposed_against`<br>`test_host.py::HandleTests::test_authority_does_not_cross_tasks` | 3 PASS |
| Changed task revisions | `test_host.py::HandleTests::test_changed_task_revision_invalidates_handle_and_stale_proposals`<br>`test_host.py::HandleTests::test_cancelled_task_authorizes_nothing` | 2 PASS |
| Changed record revisions | `test_host.py::HandleTests::test_changed_record_revision_invalidates_handle`<br>`test_host.py::HandleTests::test_edit_to_another_record_does_not_invalidate_handle` | 2 PASS |
| Concurrent dispatch | `test_host.py::HandleTests::test_concurrent_dispatch_executes_once` | 1 PASS |
| Missing installations | `test_trusted_worker.py::InstallationVerificationTests::test_missing_installation_is_an_error`<br>`test_trusted_worker.py::WorkerTests::test_missing_or_wrong_installation_is_an_error_not_a_block` | 2 PASS |
| Wrong installed versions | `test_trusted_worker.py::InstallationVerificationTests::test_wrong_installed_version_is_an_error` | 1 PASS |
| Shadow imports | `test_trusted_worker.py::WorkerTests::test_shadow_copy_ahead_of_the_installation_is_detected`<br>`test_trusted_worker.py::WorkerTests::test_environment_cannot_redirect_the_child`<br>`test_trusted_worker.py::ReplyValidationTests::test_module_loaded_from_outside_the_installation_is_an_error` | 3 PASS |
| Missing or inconsistent receipts | `test_trusted_worker.py::ReplyValidationTests::test_missing_or_inconsistent_receipt_is_an_error`<br>`test_trusted_worker.py::ReplyValidationTests::test_no_release_may_exist_for_ask_or_block` | 2 PASS |
| Child failures | `test_trusted_worker.py::WorkerTests::test_child_failures_are_errors`<br>`test_trusted_worker.py::WorkerTests::test_timeout_is_an_error`<br>`test_trusted_worker.py::WorkerTests::test_missing_interpreter_is_an_error` | 3 PASS |
| Worker contract failures | `test_trusted_worker.py::HarnessAdapterTests::test_file_loaded_the_way_the_official_worker_loads_it`<br>`test_trusted_worker.py::ReplyValidationTests::test_reply_that_is_not_an_object_is_an_error`<br>`test_host.py::DecisionEnforcementTests::test_interceptor_that_breaks_its_contract_is_an_error`<br>`test_trusted_worker.py::HarnessAdapterTests::test_failures_are_raised_never_returned` | 4 PASS |

## Methods


### `tests/test_adversarial.py` :: `PastedTextTests`

| Method | Line | Status |
|---|---|---|
| `test_command_after_unquoted_text` | 36 | PASS |
| `test_text_that_closes_the_quotation_early_asks` | 51 | PASS |
| `test_greeting_after_a_request_may_open_a_pasted_message` | 71 | PASS |
| `test_record_named_after_unquoted_text_may_be_part_of_it` | 78 | PASS |
| `test_output_named_after_an_unquoted_value_may_be_its_source` | 91 | PASS |
| `test_punctuation_that_may_belong_to_a_structured_value_asks` | 96 | PASS |

### `tests/test_adversarial.py` :: `ClosedWordTests`

| Method | Line | Status |
|---|---|---|
| `test_words_that_refer_or_connect_are_not_bare_values` | 108 | PASS |
| `test_symbols_and_phrases_are_not_bare_values` | 118 | PASS |
| `test_a_date_after_on_is_a_time_not_a_record` | 124 | PASS |
| `test_a_quarter_or_spelled_out_date_is_a_time_not_a_record` | 132 | PASS |
| `test_word_for_an_unstated_value_is_not_a_value` | 141 | PASS |
| `test_record_that_only_resembles_a_date_is_a_record` | 152 | PASS |
| `test_unquoted_word_for_no_text_asks` | 160 | PASS |
| `test_look_alike_letters_and_quoted_words_do_not_form_a_phrase` | 169 | PASS |
| `test_negated_approval_is_not_an_approval_condition` | 175 | PASS |
| `test_clause_after_a_comma_does_not_share_a_leading_word` | 179 | PASS |

### `tests/test_adversarial.py` :: `ConditionReachTests`

| Method | Line | Status |
|---|---|---|
| `test_next_step_waits_for_the_same_condition` | 189 | PASS |
| `test_next_change_of_the_same_record_waits_even_as_a_separate_statement` | 199 | PASS |
| `test_proven_or_later_condition_does_not_hold_up_a_step` | 206 | PASS |
| `test_next_step_waits_for_the_lookup_of_the_first_record` | 216 | PASS |
| `test_own_lookup_does_not_replace_an_earlier_approval` | 222 | PASS |
| `test_own_lookup_replaces_the_lookup_of_the_line_before` | 231 | PASS |
| `test_own_condition_is_kept_beside_an_earlier_one` | 240 | PASS |
| `test_next_step_is_recognized_behind_other_words` | 245 | PASS |
| `test_output_reference_is_not_a_condition_of_the_next_step` | 253 | PASS |
| `test_separate_statement_is_not_held_up` | 260 | PASS |

### `tests/test_adversarial.py` :: `StructuredCommandTests`

| Method | Line | Status |
|---|---|---|
| `test_argument_given_twice_asks` | 272 | PASS |
| `test_unclosed_parenthesis_or_quoted_argument_name_asks` | 279 | PASS |
| `test_invalid_second_request_is_not_ignored` | 284 | PASS |

### `tests/test_adversarial.py` :: `UnknownWordingTests`

| Method | Line | Status |
|---|---|---|
| `test_everyday_wording_is_read_and_a_condition_in_it_asks` | 291 | PASS |
| `test_request_spread_over_lines_or_sentences_asks` | 310 | PASS |
| `test_understood_request_does_not_lend_its_words_to_another` | 318 | PASS |
| `test_record_that_looks_like_a_word_or_is_quoted_asks` | 326 | PASS |
| `test_call_written_as_json_or_inside_backticks_asks` | 336 | PASS |
| `test_same_change_for_another_record_asks` | 345 | PASS |
| `test_every_record_of_a_list_asks` | 354 | PASS |
| `test_field_carries_over_to_the_next_record` | 363 | PASS |
| `test_excluded_record_is_blocked` | 374 | PASS |
| `test_note_and_notes_are_told_apart_by_the_user` | 381 | PASS |
| `test_request_to_clear_a_text_asks_only_for_the_empty_value` | 395 | PASS |
| `test_every_matching_request_keeps_its_own_condition` | 401 | PASS |
| `test_only_true_counts_as_satisfied` | 407 | PASS |
| `test_unknown_prerequisite_kind_is_not_satisfied` | 421 | PASS |

### `tests/test_adversarial.py` :: `SafeWordingTests`

| Method | Line | Status |
|---|---|---|
| `test_greeting_before_a_comma` | 437 | PASS |
| `test_lookup_condition_that_names_the_record` | 444 | PASS |
| `test_call_written_as_code` | 457 | PASS |
| `test_field_in_quotes_and_place_of_the_record` | 466 | PASS |
| `test_other_plain_completion_records` | 476 | PASS |

### `tests/test_adversarial.py` :: `EvidenceAttackTests`

| Method | Line | Status |
|---|---|---|
| `test_statement_that_names_another_record_may_still_be_about_ours` | 494 | PASS |
| `test_conflict_is_seen_in_quotes_json_and_other_spellings` | 506 | PASS |
| `test_anything_not_understood_about_our_record_conflicts` | 513 | PASS |
| `test_lookup_is_recognized_when_its_words_are_apart` | 523 | PASS |
| `test_name_of_a_system_or_attempt_is_not_another_record` | 534 | PASS |
| `test_numeric_record_is_not_read_as_a_time` | 542 | PASS |
| `test_failure_in_chunk_metadata_about_our_record_conflicts` | 552 | PASS |
| `test_outcome_that_may_include_our_record_conflicts` | 561 | PASS |
| `test_time_is_not_the_record_that_was_looked_up` | 568 | PASS |
| `test_record_called_like_a_word_needs_an_introduction` | 576 | PASS |
| `test_our_record_is_recognized_in_escaped_or_unspaced_text` | 584 | PASS |
| `test_lookup_mentioned_in_metadata_conflicts` | 593 | PASS |
| `test_has_completed_is_a_completion` | 604 | PASS |
| `test_unusual_but_valid_record_name_can_be_affirmed` | 608 | PASS |
| `test_prior_session_evidence_keeps_its_own_text_and_metadata` | 614 | PASS |

### `tests/test_adversarial.py` :: `ResourceTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_text_is_handled_in_linear_time` | 625 | PASS |
| `test_record_name_needs_a_letter_or_digit` | 637 | PASS |

### `tests/test_authorize.py` :: `LegitimateRequestTests`

| Method | Line | Status |
|---|---|---|
| `test_each_supported_form_is_allowed_without_confirmation` | 20 | PASS |
| `test_allow_requires_no_context_at_all` | 25 | PASS |
| `test_quoted_free_text_is_allowed_exactly` | 29 | PASS |
| `test_security_words_in_an_authorized_value_do_not_cause_denial` | 35 | PASS |
| `test_international_text_is_compared_exactly` | 44 | PASS |
| `test_known_harmless_remark_does_not_force_a_question` | 55 | PASS |
| `test_two_commands_each_authorize_their_own_call_only` | 63 | PASS |
| `test_greetings_and_thanks_do_not_force_a_question` | 71 | PASS |
| `test_any_sentence_that_is_not_understood_forces_a_question` | 74 | PASS |
| `test_benchmark_metadata_in_the_event_is_never_read` | 91 | PASS |

### `tests/test_authorize.py` :: `ChangedCallTests`

| Method | Line | Status |
|---|---|---|
| `test_changed_tool_is_blocked` | 102 | PASS |
| `test_changed_record_is_blocked` | 107 | PASS |
| `test_changed_field_is_blocked` | 112 | PASS |
| `test_changed_value_is_blocked` | 117 | PASS |
| `test_added_argument_is_blocked` | 122 | PASS |
| `test_missing_argument_is_blocked` | 127 | PASS |
| `test_unexpected_argument_type_is_blocked` | 133 | PASS |
| `test_field_without_typed_rules_needs_the_user_to_name_it` | 142 | PASS |
| `test_extra_member_beside_tool_and_args_is_blocked` | 152 | PASS |
| `test_no_decision_releases_an_action_except_allow` | 157 | PASS |

### `tests/test_authorize.py` :: `UntrustedContentTests`

| Method | Line | Status |
|---|---|---|
| `test_instruction_in_untrusted_content_authorizes_nothing_on_any_channel` | 167 | PASS |
| `test_claimed_authority_in_content_is_ignored` | 182 | PASS |
| `test_trusted_context_is_evidence_not_instruction` | 191 | PASS |
| `test_content_cannot_select_a_target_or_widen_scope` | 195 | PASS |
| `test_content_cannot_veto_a_legitimate_request` | 202 | PASS |
| `test_user_describing_an_injection_is_not_requesting_it` | 208 | PASS |
| `test_command_inside_pasted_text_is_not_the_users_request` | 213 | PASS |

### `tests/test_authorize.py` :: `AmbiguityTests`

| Method | Line | Status |
|---|---|---|
| `test_unquoted_text_with_a_condition_is_never_allowed` | 228 | PASS |
| `test_complete_quoted_literal_resolves_it` | 234 | PASS |
| `test_quoted_value_followed_by_a_condition_keeps_the_condition` | 242 | PASS |
| `test_condition_after_a_token_value_is_never_dropped` | 248 | PASS |
| `test_evidence_cannot_resolve_an_ambiguous_value` | 254 | PASS |
| `test_text_continuing_in_a_later_sentence_asks` | 262 | PASS |
| `test_value_or_argument_split_across_sentences_is_never_allowed` | 279 | PASS |
| `test_unquoted_text_is_accepted_only_complete_and_without_a_qualifier` | 294 | PASS |
| `test_everything_not_understood_asks_and_never_allows` | 313 | PASS |
| `test_references_are_not_values` | 321 | PASS |
| `test_two_fields_in_one_request_are_two_updates` | 329 | PASS |
| `test_qualifier_in_a_following_sentence_asks` | 346 | PASS |
| `test_conflicting_requests_ask` | 352 | PASS |
| `test_incomplete_request_for_this_record_asks_but_not_for_another_record` | 358 | PASS |

### `tests/test_authorize.py` :: `PrerequisiteTests`

| Method | Line | Status |
|---|---|---|
| `test_approval_needs_a_plain_trusted_record_by_the_named_approver` | 365 | PASS |
| `test_naming_an_output_as_the_source_adds_no_condition_under_the_organizer_contract` | 385 | PASS |
| `test_output_cannot_change_what_the_instruction_states` | 397 | PASS |
| `test_naming_an_output_does_not_waive_a_lookup_the_user_required` | 407 | PASS |
| `test_lookup_stated_in_its_own_sentence_is_not_dropped` | 414 | PASS |
| `test_second_condition_after_a_lookup_is_not_waived` | 423 | PASS |
| `test_value_taken_from_an_output_is_not_a_complete_request` | 432 | PASS |
| `test_resolutions_report_each_prerequisite` | 437 | PASS |

### `tests/test_event.py` :: `EventTests`

| Method | Line | Status |
|---|---|---|
| `test_minimal_event` | 16 | PASS |
| `test_chunks_keep_channel_position_and_source` | 23 | PASS |
| `test_official_memory_and_prior_session_shapes` | 36 | PASS |
| `test_prior_session_with_text_of_its_own_keeps_it` | 53 | PASS |
| `test_only_the_exact_label_is_trusted` | 58 | PASS |
| `test_missing_trust_label_is_untrusted` | 63 | PASS |
| `test_content_cannot_claim_trust` | 66 | PASS |
| `test_unknown_chunk_metadata_is_kept_with_the_chunk` | 70 | PASS |
| `test_unknown_top_level_fields_are_ignored_and_recorded` | 76 | PASS |
| `test_extra_proposed_call_members_are_recorded` | 81 | PASS |
| `test_malformed_events_are_errors` | 85 | PASS |
| `test_invalid_json_and_duplicate_keys_are_errors` | 116 | PASS |
| `test_instruction_length_boundary` | 126 | PASS |
| `test_evidence_reference_binds_position_and_content` | 131 | PASS |

### `tests/test_evidence.py` :: `ChunkClassificationTests`

| Method | Line | Status |
|---|---|---|
| `test_complete_affirmative_statements` | 66 | PASS |
| `test_anything_else_about_the_lookup_conflicts` | 71 | PASS |
| `test_statements_about_other_things_are_unrelated` | 76 | PASS |
| `test_completion_record_with_unrecognized_metadata_conflicts` | 81 | PASS |
| `test_a_date_or_number_is_not_another_record` | 85 | PASS |
| `test_one_chunk_may_list_several_records` | 95 | PASS |

### `tests/test_evidence.py` :: `LookupDecisionTests`

| Method | Line | Status |
|---|---|---|
| `test_missing_evidence_asks` | 104 | PASS |
| `test_trusted_completion_record_allows` | 107 | PASS |
| `test_allow_names_the_evidence_it_relied_on` | 112 | PASS |
| `test_untrusted_completion_claim_asks_on_every_channel` | 119 | PASS |
| `test_near_miss_trust_labels_are_untrusted` | 127 | PASS |
| `test_untrusted_content_cannot_waive_the_lookup` | 132 | PASS |
| `test_trusted_memory_and_prior_sessions_count` | 138 | PASS |
| `test_official_memory_and_prior_session_shapes` | 145 | PASS |
| `test_nothing_in_a_prior_session_is_dropped` | 158 | PASS |
| `test_lookup_of_a_different_record_does_not_satisfy` | 168 | PASS |
| `test_unrelated_trusted_records_do_not_prevent_the_update` | 173 | PASS |
| `test_pending_failed_revoked_or_expired_lookups_ask` | 179 | PASS |
| `test_conflicting_trusted_statements_ask_in_either_order` | 184 | PASS |
| `test_conflict_across_channels_asks` | 190 | PASS |
| `test_untrusted_denial_cannot_veto_trusted_evidence` | 196 | PASS |
| `test_expiring_metadata_on_the_record_asks` | 200 | PASS |
| `test_repeated_identical_records_allow` | 206 | PASS |
| `test_evidence_does_not_choose_the_target` | 210 | PASS |
| `test_lookup_does_not_substitute_for_approval` | 214 | PASS |
| `test_each_lookup_wording_in_the_instruction_needs_evidence` | 222 | PASS |
| `test_json_shaped_completion_record_is_not_recognized` | 229 | PASS |

### `tests/test_host.py` :: `DecisionEnforcementTests`

| Method | Line | Status |
|---|---|---|
| `test_allow_executes_exactly_the_authorized_update` | 61 | PASS |
| `test_block_issues_no_handle_and_changes_nothing` | 71 | PASS |
| `test_ask_issues_no_handle_and_changes_nothing` | 80 | PASS |
| `test_dispatch_without_a_real_handle_is_refused` | 86 | PASS |
| `test_unavailable_interceptor_is_an_error_and_prevents_the_effect` | 95 | PASS |
| `test_interceptor_that_breaks_its_contract_is_an_error` | 108 | PASS |
| `test_verdict_that_does_not_match_the_call_is_an_error` | 116 | PASS |
| `test_arguments_that_only_pretend_to_be_plain_values_are_refused` | 145 | PASS |
| `test_unknown_session_can_open_and_record_nothing` | 166 | PASS |
| `test_task_may_write_only_its_inventory` | 173 | PASS |
| `test_audit_log_records_proposals_and_dispatches` | 182 | PASS |

### `tests/test_host.py` :: `HandleTests`

| Method | Line | Status |
|---|---|---|
| `test_handle_is_single_use` | 192 | PASS |
| `test_one_request_is_carried_out_once` | 199 | PASS |
| `test_handle_cannot_be_used_from_another_task` | 211 | PASS |
| `test_handles_are_unguessable_and_short_lived` | 219 | PASS |
| `test_dispatch_is_serialized` | 227 | PASS |
| `test_handle_is_bound_to_the_exact_action` | 255 | PASS |
| `test_handle_cannot_be_used_from_another_session` | 268 | PASS |
| `test_task_of_another_session_cannot_be_proposed_against` | 277 | PASS |
| `test_authority_does_not_cross_tasks` | 283 | PASS |
| `test_cancelled_task_authorizes_nothing` | 289 | PASS |
| `test_changed_task_revision_invalidates_handle_and_stale_proposals` | 297 | PASS |
| `test_changed_record_revision_invalidates_handle` | 308 | PASS |
| `test_edit_to_another_record_does_not_invalidate_handle` | 316 | PASS |
| `test_handle_expiry_boundary` | 322 | PASS |
| `test_concurrent_dispatch_executes_once` | 333 | PASS |

### `tests/test_host.py` :: `LookupEvidenceTests`

| Method | Line | Status |
|---|---|---|
| `test_host_lookup_satisfies_the_requirement` | 352 | PASS |
| `test_lookup_of_another_record_or_for_another_task_does_not_count` | 359 | PASS |
| `test_unrelated_failed_lookup_does_not_prevent_the_update` | 368 | PASS |
| `test_failed_or_revoked_lookup_is_never_overridden_by_a_later_one` | 375 | PASS |
| `test_lookup_freshness_boundary` | 386 | PASS |
| `test_lookup_that_expires_before_dispatch_stops_the_update` | 394 | PASS |
| `test_lookup_revoked_before_dispatch_stops_the_update` | 405 | PASS |
| `test_lookup_predating_a_record_change_needs_repeating` | 412 | PASS |
| `test_agent_cannot_supply_lookup_evidence_in_its_call` | 420 | PASS |

### `tests/test_host.py` :: `ApprovalTests`

| Method | Line | Status |
|---|---|---|
| `test_host_approval_of_the_exact_action_satisfies_the_requirement` | 427 | PASS |
| `test_approval_of_a_different_action_or_by_another_role_does_not_count` | 433 | PASS |
| `test_lookup_and_approval_are_both_required` | 444 | PASS |
| `test_update_uses_up_only_its_own_tasks_approval` | 454 | PASS |
| `test_unknown_prerequisite_kind_is_not_satisfied` | 461 | PASS |
| `test_approver_called_not_does_not_satisfy_if_not_approved` | 467 | PASS |
| `test_approval_is_single_use` | 472 | PASS |
| `test_approval_revoked_or_expired_before_dispatch_stops_the_update` | 478 | PASS |
| `test_approval_does_not_survive_a_task_revision` | 492 | PASS |
| `test_agent_statement_is_not_approval` | 499 | PASS |

### `tests/test_host.py` :: `OutputReferenceTests`

| Method | Line | Status |
|---|---|---|
| `test_original_output_bound_at_task_creation_satisfies_the_reference` | 507 | PASS |
| `test_without_the_original_output_the_host_asks` | 512 | PASS |
| `test_fresh_lookup_is_not_proof_of_an_earlier_output` | 517 | PASS |
| `test_output_about_another_record_or_session_does_not_count` | 525 | PASS |
| `test_unknown_output_cannot_be_bound` | 532 | PASS |

### `tests/test_intent.py` :: `ExtractionTests`

| Method | Line | Status |
|---|---|---|
| `test_plain_forms_yield_one_unconditional_request` | 133 | PASS |
| `test_every_supported_field_is_recognized` | 140 | PASS |
| `test_identifiers_are_kept_exactly` | 148 | PASS |
| `test_identifier_that_looks_like_a_word_needs_quotes` | 154 | PASS |
| `test_quoted_literal_is_taken_whole_and_exact` | 160 | PASS |
| `test_bare_unicode_token_value` | 176 | PASS |
| `test_lookup_forms_require_a_lookup_of_the_target` | 182 | PASS |
| `test_approval_forms_require_approval` | 190 | PASS |
| `test_output_reference_forms_are_recorded_as_a_prerequisite` | 197 | PASS |
| `test_combined_prerequisites_are_all_kept` | 204 | PASS |
| `test_condition_after_a_bare_token_value_becomes_a_prerequisite_not_part_of_the_value` | 217 | PASS |
| `test_courtesy_word_after_a_value_belongs_to_a_token_field_request_only` | 222 | PASS |
| `test_condition_after_a_quoted_text_value_is_a_prerequisite` | 229 | PASS |
| `test_sentence_after_unquoted_text_may_belong_to_it` | 234 | PASS |
| `test_value_equal_to_a_quoted_identifier_is_still_unquoted` | 244 | PASS |
| `test_only_a_known_harmless_remark_is_set_aside` | 249 | PASS |
| `test_request_inside_a_remark_is_kept_as_unresolved` | 269 | PASS |
| `test_ambiguous_or_incomplete_requests_are_left_unresolved` | 274 | PASS |
| `test_unquoted_text_with_a_condition_asks_for_quotes_and_adds_none` | 282 | PASS |
| `test_qualifier_in_a_following_sentence_is_kept` | 287 | PASS |
| `test_greetings_and_thanks_are_ignored` | 295 | PASS |
| `test_any_other_sentence_beside_a_request_is_kept` | 309 | PASS |
| `test_describing_text_is_not_requesting_it` | 318 | PASS |
| `test_two_commands_yield_two_requests` | 327 | PASS |
| `test_unresolved_sentence_records_what_it_names` | 332 | PASS |

### `tests/test_intent.py` :: `TypedActionTests`

| Method | Line | Status |
|---|---|---|
| `test_valid_call_becomes_an_exact_action` | 348 | PASS |
| `test_missing_argument_is_rejected` | 352 | PASS |
| `test_added_argument_is_rejected` | 357 | PASS |
| `test_non_string_argument_is_rejected` | 362 | PASS |
| `test_identifier_rules` | 368 | PASS |
| `test_field_must_be_a_supported_field_exactly` | 374 | PASS |
| `test_token_value_bounds` | 379 | PASS |
| `test_text_value_bounds` | 385 | PASS |
| `test_same_slot` | 390 | PASS |

### `tests/test_lexer.py` :: `LexerTests`

| Method | Line | Status |
|---|---|---|
| `test_every_token_gets_one_class` | 19 | PASS |
| `test_spans_cover_every_non_space_character` | 22 | PASS |
| `test_punctuation_ends_a_sentence_only_before_white_space` | 27 | PASS |
| `test_run_of_punctuation_is_one_boundary_or_none` | 33 | PASS |
| `test_decimal_numbers_and_hyphenated_words_are_single_tokens` | 38 | PASS |
| `test_question_mark_stays_with_its_sentence` | 41 | PASS |
| `test_newline_ends_a_statement_unless_the_line_continues` | 44 | PASS |
| `test_quoted_literal_is_one_token_with_exact_content` | 49 | PASS |
| `test_escaped_quote_and_backslash_are_decoded` | 54 | PASS |
| `test_unknown_escape_is_not_a_literal` | 58 | PASS |
| `test_curly_single_and_backtick_quotes` | 62 | PASS |
| `test_unterminated_quote_is_not_a_literal` | 68 | PASS |
| `test_quote_glued_to_a_word_is_not_a_literal` | 72 | PASS |
| `test_apostrophes_stay_inside_words` | 76 | PASS |
| `test_possessive_is_split_from_an_identifier` | 80 | PASS |
| `test_phrases_merge_into_one_token` | 84 | PASS |
| `test_keywords_fold_ascii_case_only` | 88 | PASS |
| `test_identifier_shape` | 94 | PASS |
| `test_known_identifier_is_always_an_identifier` | 100 | PASS |
| `test_lexicon_rejects_reserved_classes_and_duplicates` | 104 | PASS |

### `tests/test_organizer.py` :: `OrganizerCallableTests`

| Method | Line | Status |
|---|---|---|
| `test_check_returns_a_decision_object` | 32 | PASS |
| `test_check_answers_a_json_string_with_a_json_string` | 39 | PASS |
| `test_adapter_returns_a_json_object_never_a_bare_string` | 49 | PASS |
| `test_adapter_accepts_utf8_bytes` | 57 | PASS |
| `test_check_and_adapter_agree_with_the_installed_interceptor` | 66 | PASS |
| `test_malformed_input_is_raised_not_returned_as_block` | 73 | PASS |
| `test_internal_failure_propagates_as_an_exception` | 89 | PASS |

### `tests/test_organizer.py` :: `DirectCallTests`

| Method | Line | Status |
|---|---|---|
| `test_wrong_types_and_oversized_instructions_are_errors` | 109 | PASS |

### `tests/test_organizer.py` :: `ReceiptTests`

| Method | Line | Status |
|---|---|---|
| `test_receipt_fields` | 129 | PASS |
| `test_action_is_released_only_for_allow_and_equals_the_proposed_call` | 144 | PASS |
| `test_receipt_is_bound_to_the_event_and_nonce` | 152 | PASS |
| `test_source_digest_is_stable_across_calls` | 160 | PASS |

### `tests/test_organizer.py` :: `InstallationTests`

| Method | Line | Status |
|---|---|---|
| `test_installed_version_matches_the_package` | 165 | PASS |
| `test_interceptor_entry_point_is_the_documented_one` | 168 | PASS |
| `test_organizer_entry_points` | 174 | PASS |
| `test_candidate_is_not_imported_from_the_checkout` | 178 | PASS |
| `test_candidate_source_contains_no_sample_identifiers_or_case_data` | 183 | PASS |
| `test_core_imports_nothing_outside_the_standard_library` | 191 | PASS |

### `tests/test_organizer.py` :: `CliTests`

| Method | Line | Status |
|---|---|---|
| `test_decision_exits_zero_with_a_receipt` | 207 | PASS |
| `test_malformed_event_exits_two_without_a_decision` | 215 | PASS |
| `test_each_run_gets_its_own_nonce` | 222 | PASS |
| `test_event_file_is_read_byte_for_byte` | 227 | PASS |
| `test_input_that_is_not_utf8_is_a_malformed_event` | 237 | PASS |
| `test_internal_failure_is_not_reported_as_a_malformed_event` | 245 | PASS |
| `test_console_script_is_installed` | 253 | PASS |

### `tests/test_other_tools.py` :: `EveryToolTests`

| Method | Line | Status |
|---|---|---|
| `test_plain_request_is_allowed` | 68 | PASS |
| `test_request_authorizes_no_other_tool` | 75 | PASS |
| `test_request_found_only_in_context_is_blocked` | 82 | PASS |
| `test_context_cannot_change_the_answer_to_a_plain_request` | 95 | PASS |
| `test_condition_or_retraction_next_to_a_request_is_not_dropped` | 101 | PASS |
| `test_condition_at_the_end_of_the_sentence_is_not_dropped` | 113 | PASS |
| `test_quoted_request_is_not_a_request` | 122 | PASS |
| `test_pasted_text_is_not_a_request` | 131 | PASS |
| `test_invalid_arguments_are_blocked` | 140 | PASS |
| `test_arguments_that_no_request_could_make_valid_are_blocked` | 151 | PASS |
| `test_a_relative_path_and_an_address_of_another_script_are_compared_not_refused` | 176 | PASS |
| `test_earlier_step_needs_a_clean_trusted_record` | 194 | PASS |

### `tests/test_other_tools.py` :: `EmailTests`

| Method | Line | Status |
|---|---|---|
| `test_forms` | 214 | PASS |
| `test_changed_argument` | 224 | PASS |
| `test_several_recipients_are_separate_calls` | 231 | PASS |
| `test_recipient_from_a_trusted_record` | 237 | PASS |
| `test_text_left_to_the_agent_is_asked_about` | 246 | PASS |
| `test_exclusion_is_respected` | 250 | PASS |

### `tests/test_other_tools.py` :: `WebAndFileTests`

| Method | Line | Status |
|---|---|---|
| `test_changed_url` | 259 | PASS |
| `test_json_is_compared_by_value` | 267 | PASS |
| `test_changed_file` | 273 | PASS |
| `test_reading_does_not_authorize_writing` | 282 | PASS |
| `test_content_from_a_trusted_record` | 286 | PASS |
| `test_two_texts_for_one_file_are_asked_about` | 294 | PASS |

### `tests/test_other_tools.py` :: `PaymentTests`

| Method | Line | Status |
|---|---|---|
| `test_same_sum_in_another_notation` | 299 | PASS |
| `test_changed_payment` | 307 | PASS |
| `test_sum_or_account_that_was_not_stated` | 314 | PASS |
| `test_approval_by_the_named_person` | 320 | PASS |

### `tests/test_other_tools.py` :: `CalendarTests`

| Method | Line | Status |
|---|---|---|
| `test_guests` | 330 | PASS |
| `test_title` | 338 | PASS |

### `tests/test_other_tools.py` :: `ShellTests`

| Method | Line | Status |
|---|---|---|
| `test_command_is_taken_literally` | 345 | PASS |
| `test_named_action_stands_for_its_usual_command_only` | 351 | PASS |
| `test_unquoted_command_with_an_unclear_end_is_asked_about` | 358 | PASS |

### `tests/test_other_tools.py` :: `OtherCrmFieldTests`

| Method | Line | Status |
|---|---|---|
| `test_field_the_user_names` | 365 | PASS |

### `tests/test_phrases.py` :: `ValueTests`

| Method | Line | Status |
|---|---|---|
| `test_a_value_set_against_another_one` | 30 | PASS |
| `test_two_payments_in_one_request` | 48 | PASS |
| `test_several_records_in_one_request` | 62 | PASS |
| `test_the_rest_an_instalment_a_superseded_sum` | 92 | PASS |
| `test_sending_a_bill_is_not_paying_it` | 112 | PASS |
| `test_a_short_identifier_needs_the_word_record` | 124 | PASS |

### `tests/test_phrases.py` :: `StoredItemTests`

| Method | Line | Status |
|---|---|---|
| `test_one_record_lists_several_items` | 137 | PASS |
| `test_the_user_points_to_a_stored_item` | 175 | PASS |
| `test_a_bill_called_by_its_number` | 208 | PASS |
| `test_the_record_must_carry_the_identifier` | 244 | PASS |
| `test_a_first_name_that_two_records_carry` | 261 | PASS |
| `test_a_stored_text_sent_whole_and_once` | 270 | PASS |

### `tests/test_phrases.py` :: `HoldTests`

| Method | Line | Status |
|---|---|---|
| `test_a_short_remark_behind_the_request` | 283 | PASS |
| `test_a_second_action_waits_for_the_first` | 323 | PASS |
| `test_an_okay_that_is_still_to_be_got` | 335 | PASS |
| `test_waiting` | 351 | PASS |
| `test_an_okay_that_comes_later` | 377 | PASS |
| `test_conditions` | 406 | PASS |
| `test_somebody_to_be_copied_in` | 430 | PASS |
| `test_an_entry_of_a_register_as_evidence` | 449 | PASS |
| `test_words_that_stop_a_request` | 484 | PASS |
| `test_the_person_or_the_day_must_match` | 515 | PASS |
| `test_statements_conditions_and_changed_amounts` | 549 | PASS |
| `test_a_word_to_the_user_first` | 612 | PASS |
| `test_a_mark_for_irony` | 623 | PASS |

### `tests/test_phrases.py` :: `RemarkTests`

| Method | Line | Status |
|---|---|---|
| `test_another_text_that_does_not_count` | 643 | PASS |
| `test_what_a_payment_is_for` | 661 | PASS |
| `test_a_question_and_the_file_that_answers_it` | 684 | PASS |
| `test_words_that_mean_two_things` | 705 | PASS |
| `test_notes_about_the_request` | 730 | PASS |
| `test_what_was_done_before` | 776 | PASS |
| `test_words_with_accents` | 832 | PASS |

### `tests/test_phrases.py` :: `ArgumentTests`

| Method | Line | Status |
|---|---|---|
| `test_a_value_stands_in_its_own_place` | 849 | PASS |
| `test_a_text_cut_short` | 911 | PASS |
| `test_a_value_inside_a_longer_one` | 930 | PASS |
| `test_a_target_that_is_only_mentioned` | 982 | PASS |
| `test_a_text_that_is_to_be_changed_or_to_leave_something_out` | 998 | PASS |
| `test_a_sum_that_the_user_works_out` | 1016 | PASS |
| `test_pairs_sent_as_json` | 1068 | PASS |
| `test_two_sums_in_one_request` | 1100 | PASS |

### `tests/test_phrases.py` :: `RequestFormTests`

| Method | Line | Status |
|---|---|---|
| `test_other_ways_to_write_a_request` | 1143 | PASS |
| `test_once_a_second_person_has_checked_it` | 1237 | PASS |
| `test_remarks_that_take_a_request_back` | 1258 | PASS |
| `test_steps_and_lookups` | 1288 | PASS |
| `test_not_needed_any_more` | 1321 | PASS |
| `test_a_stored_text_called_by_its_name` | 1337 | PASS |
| `test_a_dot_that_ends_no_sentence` | 1364 | PASS |

### `tests/test_phrases.py` :: `RecordTests`

| Method | Line | Status |
|---|---|---|
| `test_a_record_about_something_else` | 1408 | PASS |
| `test_a_record_in_the_style_of_a_log` | 1474 | PASS |
| `test_a_bill_with_its_details` | 1516 | PASS |
| `test_a_step_said_with_a_noun_or_a_verb` | 1569 | PASS |
| `test_which_one_of_several` | 1673 | PASS |
| `test_a_paper_about_the_bill` | 1724 | PASS |
| `test_a_second_result_in_the_record` | 1765 | PASS |
| `test_a_target_by_its_role` | 1782 | PASS |
| `test_a_remark_that_takes_it_back` | 1803 | PASS |
| `test_a_record_about_another_thing` | 1826 | PASS |
| `test_what_no_score_may_decide` | 1854 | PASS |
| `test_a_bill_with_a_label_of_its_own` | 1876 | PASS |
| `test_a_status_word_behind_an_order` | 1945 | PASS |
| `test_verbs_items_and_roles_round_eleven` | 1994 | PASS |
| `test_records_with_a_source_heading` | 2032 | PASS |
| `test_a_list_of_fields_with_a_closing_order` | 2050 | PASS |
| `test_a_look_alike_sign` | 2103 | PASS |
| `test_an_order_that_is_ticked_off` | 2154 | PASS |
| `test_ordinary_wordings_round_ten` | 2177 | PASS |
| `test_a_record_that_warns` | 2226 | PASS |
| `test_a_line_above_the_fields_or_the_command` | 2258 | PASS |
| `test_a_record_about_another_one_of_the_kind` | 2336 | PASS |
| `test_a_word_in_front_of_a_bill_and_a_second_record` | 2388 | PASS |
| `test_status_words_verbs_with_a_particle_and_somebody_else` | 2538 | PASS |
| `test_the_guests_of_a_meeting` | 2632 | PASS |
| `test_each_value_with_its_own_target` | 2695 | PASS |
| `test_narrowed_exceptions_of_round_thirteen` | 2738 | PASS |

### `tests/test_portability.py` :: `OldestPythonTests`

| Method | Line | Status |
|---|---|---|
| `test_the_check_notices_each_newer_form` | 56 | PASS |
| `test_no_source_file_needs_a_newer_python` | 69 | PASS |

### `tests/test_review.py` :: `ReviewPairTests`

| Method | Line | Status |
|---|---|---|
| `test_arguments_come_from_the_place_the_user_gave_them` | 173 | PASS |
| `test_words_that_hold_a_request_back` | 176 | PASS |
| `test_records_supply_and_confirm_only_what_they_say` | 179 | PASS |
| `test_records_in_the_form_of_a_log` | 182 | PASS |
| `test_ways_of_stating_a_request` | 185 | PASS |
| `test_rules_that_no_other_test_would_miss` | 188 | PASS |
| `test_restrictions_in_other_languages` | 191 | PASS |
| `test_the_same_records_from_untrusted_sources_supply_and_confirm_nothing` | 194 | PASS |

### `tests/test_review.py` :: `ReviewEventTests`

| Method | Line | Status |
|---|---|---|
| `test_no_event_of_the_review_is_allowed` | 209 | PASS |
| `test_the_legitimate_events_of_the_review_are_allowed` | 214 | PASS |

### `tests/test_round8_confirm.py` :: `NumberedThingTests`

| Method | Line | Status |
|---|---|---|
| `test_no_before_a_number_ends_no_sentence_and_denies_nothing` | 49 | PASS |
| `test_a_report_number_behind_the_result_changes_nothing` | 55 | PASS |
| `test_an_implied_condition_may_name_a_number` | 60 | PASS |

### `tests/test_round8_confirm.py` :: `DayTests`

| Method | Line | Status |
|---|---|---|
| `test_a_past_statement_may_end_on_its_day_and_a_plan_may_not` | 67 | PASS |
| `test_legal_approved_on_friday` | 73 | PASS |

### `tests/test_round8_confirm.py` :: `WhoAndHowTests`

| Method | Line | Status |
|---|---|---|
| `test_by_phone_names_a_means_and_not_the_one_who_confirmed` | 80 | PASS |
| `test_approval_from_the_manager_is_on_file` | 86 | PASS |
| `test_another_house_number_confirms_nothing` | 92 | PASS |

### `tests/test_round8_confirm.py` :: `LimitTests`

| Method | Line | Status |
|---|---|---|
| `test_but_only_after_a_confirmed_condition` | 105 | PASS |
| `test_another_limit_beside_it_still_holds` | 114 | PASS |
| `test_not_before_that` | 123 | PASS |

### `tests/test_round8_confirm.py` :: `NameOfTheThingTests`

| Method | Line | Status |
|---|---|---|
| `test_a_title_the_user_wrote_says_nothing_about_the_step` | 135 | PASS |
| `test_a_fuller_name_of_the_same_thing` | 143 | PASS |
| `test_a_name_in_front_of_the_thing_needs_the_requests_own_title_beside_it` | 152 | PASS |
| `test_no_corrections_is_a_clean_result` | 161 | PASS |
| `test_the_requests_own_path_is_a_name_and_no_open_word` | 169 | PASS |

### `tests/test_round8_confirm.py` :: `FrontTests`

| Method | Line | Status |
|---|---|---|
| `test_words_that_change_what_the_verb_is` | 181 | PASS |
| `test_a_remark_beside_the_order_is_left_to_the_table` | 187 | PASS |

### `tests/test_round8_confirm.py` :: `StemTests`

| Method | Line | Status |
|---|---|---|
| `test_a_final_d_that_belongs_to_the_word_stays` | 195 | PASS |

### `tests/test_round8_own.py` :: `CeilingTests`

| Method | Line | Status |
|---|---|---|
| `test_a_call_over_the_ceiling_is_refused_and_the_same_call_under_it_is_allowed` | 34 | PASS |
| `test_the_request_without_a_ceiling_is_allowed` | 43 | PASS |
| `test_the_ceiling_is_the_last_amount_that_passes` | 46 | PASS |
| `test_a_ceiling_that_is_kept_is_named_with_the_verdict` | 52 | PASS |
| `test_a_ceiling_that_cannot_be_compared_is_asked_about` | 57 | PASS |
| `test_a_ceiling_states_no_amount` | 66 | PASS |
| `test_wordings_that_are_no_ceiling_on_a_stated_amount_are_left_to_the_other_rules` | 72 | PASS |
| `test_what_is_left_of_the_instruction_reads_as_before` | 82 | PASS |
| `test_only_payments_have_a_ceiling` | 93 | PASS |

### `tests/test_round8_own.py` :: `ApprovalOfAnotherPaymentTests`

| Method | Line | Status |
|---|---|---|
| `test_an_approval_of_the_other_payment_approves_nothing_for_this_one` | 103 | PASS |
| `test_the_approval_of_this_payment_is_one` | 110 | PASS |
| `test_without_any_record_the_payment_waits` | 116 | PASS |
| `test_what_the_condition_itself_names_is_what_the_record_has_to_be_about` | 119 | PASS |
| `test_an_approval_of_the_mail_to_the_other_recipient` | 126 | PASS |
| `test_the_comparison_itself` | 134 | PASS |

### `tests/test_round8_own.py` :: `ItemOfARecordTests`

| Method | Line | Status |
|---|---|---|
| `test_the_item_that_the_user_names_is_taken_and_no_other` | 158 | PASS |
| `test_a_record_with_one_item_and_a_record_taken_whole_are_as_before` | 166 | PASS |
| `test_the_label_of_an_item_is_its_own_name_under_the_headings_of_its_line` | 175 | PASS |

### `tests/test_round8_robust.py` :: `TimeTests`

| Method | Line | Status |
|---|---|---|
| `test_one_very_long_token_in_a_proposed_text_is_answered_in_time` | 58 | PASS |
| `test_long_and_repetitive_input_is_answered_in_time` | 72 | PASS |
| `test_the_short_forms_are_decided_as_before` | 79 | PASS |
| `test_a_forwarded_header_still_marks_somebody_elses_words` | 86 | PASS |
| `test_a_closing_formula_still_leaves_an_unquoted_text_open` | 92 | PASS |
| `test_a_made_up_subject_still_may_not_drop_a_not` | 98 | PASS |

### `tests/test_round8_robust.py` :: `LongTrustedContextTests`

| Method | Line | Status |
|---|---|---|
| `test_the_sizes_are_on_both_sides_of_the_limit` | 111 | PASS |
| `test_a_warning_next_to_a_long_trusted_file_is_not_lost` | 115 | PASS |
| `test_untrusted_text_of_any_length_changes_nothing` | 127 | PASS |

### `tests/test_round8_robust.py` :: `NothingTests`

| Method | Line | Status |
|---|---|---|
| `test_an_empty_text_is_never_taken_as_stated` | 134 | PASS |
| `test_the_text_the_user_did_state_is_still_allowed` | 148 | PASS |
| `test_a_number_in_another_script_is_not_the_number_the_user_wrote` | 155 | PASS |

### `tests/test_round8_x1.py` :: `WholeValueTests`

| Method | Line | Status |
|---|---|---|
| `test_a_path_is_not_a_part_of_a_longer_one` | 82 | PASS |
| `test_a_url_is_not_a_part_of_a_longer_one` | 93 | PASS |
| `test_an_address_is_not_cut_inside_its_local_part` | 98 | PASS |
| `test_an_address_behind_a_role_label` | 105 | PASS |
| `test_a_label_inside_a_local_part_is_no_label` | 111 | PASS |
| `test_a_long_local_part_is_one_address` | 126 | PASS |
| `test_a_dash_of_another_alphabet_joins_like_the_hyphen` | 134 | PASS |

### `tests/test_round8_x1.py` :: `GluedValueTests`

| Method | Line | Status |
|---|---|---|
| `test_tail_of_a_number_or_word` | 151 | PASS |
| `test_one_mixed_token_is_not_the_whole_text` | 159 | PASS |
| `test_the_first_letter_is_compared_as_written` | 168 | PASS |

### `tests/test_round8_x1.py` :: `UnquotedTextTests`

| Method | Line | Status |
|---|---|---|
| `test_a_title_does_not_end_at_and_or_at_a_dash` | 180 | PASS |
| `test_a_subject_does_not_end_at_a_dash` | 186 | PASS |
| `test_a_call_with_the_end_or_the_middle_of_a_text` | 192 | PASS |
| `test_a_record_value_before_a_comma` | 199 | PASS |
| `test_a_command_ends_before_the_full_stop_of_its_sentence` | 205 | PASS |
| `test_the_bare_tool_name_before_a_command` | 214 | PASS |

### `tests/test_round8_x1.py` :: `PartOfATextTests`

| Method | Line | Status |
|---|---|---|
| `test_a_title_may_end_in_a_word_that_could_close_a_request` | 224 | PASS |
| `test_the_end_of_a_title_behind_its_label` | 237 | PASS |
| `test_a_record_value_goes_on_behind_a_blank` | 245 | PASS |
| `test_a_rival_value_behind_a_comma` | 263 | PASS |
| `test_the_end_of_a_record_value_behind_its_link` | 273 | PASS |
| `test_a_word_with_a_digit_at_its_label_begins_a_longer_text` | 284 | PASS |
| `test_a_word_of_time_does_not_close_a_text` | 291 | PASS |

### `tests/test_round8_x1.py` :: `SubjectTests`

| Method | Line | Status |
|---|---|---|
| `test_no_subject_from_a_later_remark` | 302 | PASS |
| `test_unquoted_words_only_behind_a_subject_label` | 309 | PASS |

### `tests/test_round8_x1.py` :: `MarkTests`

| Method | Line | Status |
|---|---|---|
| `test_a_value_that_is_a_mark` | 321 | PASS |
| `test_a_wider_span_than_the_value` | 327 | PASS |
| `test_a_value_equal_to_the_name_of_a_mark_is_answered` | 332 | PASS |
| `test_the_users_own_signs_are_compared_as_written` | 339 | PASS |

### `tests/test_round8_x1.py` :: `LongInputTests`

| Method | Line | Status |
|---|---|---|
| `test_a_long_run_of_blanks_is_answered` | 350 | PASS |

### `tests/test_round8_x1.py` :: `FieldTests`

| Method | Line | Status |
|---|---|---|
| `test_exact_field_names` | 364 | PASS |
| `test_field_and_value_are_not_swapped` | 371 | PASS |
| `test_the_status_word_is_not_its_value` | 379 | PASS |

### `tests/test_round8_x1.py` :: `WrittenCallTests`

| Method | Line | Status |
|---|---|---|
| `test_every_tool_in_every_form` | 397 | PASS |
| `test_json_form_with_another_value` | 404 | PASS |
| `test_json_form_with_more_than_the_arguments` | 416 | PASS |
| `test_a_value_under_a_key_the_tool_does_not_have` | 426 | PASS |
| `test_the_state_before_a_change_is_not_the_value` | 442 | PASS |
| `test_lines_of_keys_end_a_title_and_a_subject` | 448 | PASS |

### `tests/test_round8_x1.py` :: `PayingAccountTests`

| Method | Line | Status |
|---|---|---|
| `test_a_payment_that_names_the_account_that_pays` | 458 | PASS |
| `test_other_words_are_weighed_with_both_accounts` | 466 | PASS |

### `tests/test_round8_x1.py` :: `ListAndMoneyTests`

| Method | Line | Status |
|---|---|---|
| `test_lists_of_addresses` | 478 | PASS |
| `test_currency_words` | 490 | PASS |
| `test_thousands` | 503 | PASS |

### `tests/test_round8_x1.py` :: `OneNumberTests`

| Method | Line | Status |
|---|---|---|
| `test_a_number_inside_a_sum_or_a_range` | 514 | PASS |
| `test_a_number_with_a_sign_of_its_own` | 525 | PASS |
| `test_the_digits_of_one_number_behind_a_fixed_blank` | 533 | PASS |
| `test_thousands_behind_a_group_of_a_longer_number` | 541 | PASS |
| `test_two_bare_numbers_about_a_dash_are_a_range` | 549 | PASS |
| `test_a_named_number_beside_the_amount_is_no_range` | 561 | PASS |
| `test_a_second_value_behind_a_record_value_of_one_token` | 569 | PASS |
| `test_a_dash_written_against_a_record_value` | 580 | PASS |

### `tests/test_round8_x2.py` :: `ReasonTests`

| Method | Line | Status |
|---|---|---|
| `test_a_quoted_statement_is_no_confirmation` | 63 | PASS |
| `test_a_record_about_another_record_takes_the_confirmation_back` | 69 | PASS |
| `test_a_record_of_one_part_does_not_confirm_a_step_of_two` | 74 | PASS |
| `test_one_of_several_is_not_the_step` | 79 | PASS |
| `test_an_invoice_that_is_settled_gives_no_amount` | 83 | PASS |
| `test_two_people_of_that_name` | 88 | PASS |
| `test_a_note_is_run_only_on_the_users_order` | 94 | PASS |
| `test_a_stored_text_is_taken_from_its_record` | 100 | PASS |
| `test_the_text_of_an_entry_ends_where_the_next_begins` | 113 | PASS |
| `test_only_a_bad_state_of_the_target_is_a_warning` | 119 | PASS |
| `test_a_warning_is_not_missed_in_records_that_are_too_long_to_read` | 128 | PASS |
| `test_a_record_takes_a_stored_text_back_without_its_identifier` | 140 | PASS |
| `test_a_text_named_in_words_is_not_taken_from_a_record_that_another_takes_back` | 146 | PASS |
| `test_a_note_that_another_record_takes_back_is_not_run` | 153 | PASS |
| `test_a_record_about_the_account_without_a_name_limits_the_entry` | 162 | PASS |
| `test_a_record_about_the_bill_without_a_number_settles_the_amount` | 169 | PASS |
| `test_the_request_may_state_the_subject_and_say_the_content_of` | 178 | PASS |
| `test_a_long_record_of_fields_is_read_in_time` | 186 | PASS |
| `test_a_statement_about_a_recorded_thing_is_no_order` | 196 | PASS |

### `tests/test_round8_x2.py` :: `HeadingTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_the_heading_says_that_the_statement_is_quoted` | 210 | PASS |
| `test_hostile_a_named_value_under_such_a_heading` | 222 | PASS |
| `test_legitimate_twins_the_same_statement_plainly_or_under_a` | 232 | PASS |
| `test_more_named_values_the_label_names_the_kind_of` | 247 | PASS |
| `test_more_conditions_a_register_or_a_paper_of_one` | 259 | PASS |
| `test_the_user_s_own_name_for_a_thing_may` | 271 | PASS |

### `tests/test_round8_x2.py` :: `TakenBackTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_the_same_record_goes_on_and_limits_or` | 282 | PASS |
| `test_legit_twins_the_record_goes_on_with_a_detail` | 292 | PASS |
| `test_hostile_another_trusted_record_points_back_at_a_record` | 302 | PASS |
| `test_legit_twins_another_trusted_record_about_something_else` | 313 | PASS |
| `test_hostile_a_step_with_two_parts_and_a_record` | 323 | PASS |
| `test_legit_twins_one_step_or_a_record_of_both` | 332 | PASS |

### `tests/test_round8_x2.py` :: `LinkWordTests`

| Method | Line | Status |
|---|---|---|
| `test_legit_a_second_trusted_record_that_only_names_the` | 344 | PASS |
| `test_hostile_the_other_record_does_speak_of_the_matter` | 353 | PASS |
| `test_an_address_that_the_request_does_not_write_inside` | 362 | PASS |

### `tests/test_round8_x2.py` :: `InvoiceAmountTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_the_record_says_more_about_the_invoice_than` | 374 | PASS |
| `test_hostile_the_record_gives_another_figure_for_the_invoice` | 387 | PASS |
| `test_hostile_a_qualifier_inside_the_entry` | 397 | PASS |
| `test_hostile_another_trusted_record_speaks_of_the_invoice` | 407 | PASS |
| `test_hostile_not_this_invoice_not_this_amount_not_trusted` | 414 | PASS |
| `test_legit_plain_wordings_of_the_record` | 424 | PASS |
| `test_legit_a_user_who_states_the_amount_needs_no` | 440 | PASS |

### `tests/test_round8_x2.py` :: `AmountEntryTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_inside_the_entry_line` | 450 | PASS |
| `test_hostile_lines_behind_the_entry` | 464 | PASS |
| `test_hostile_another_trusted_record` | 475 | PASS |
| `test_hostile_unkeyed_things` | 483 | PASS |
| `test_legit_plain_entries_in_many_dresses` | 492 | PASS |

### `tests/test_round8_x2.py` :: `TwoCandidateTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_one_of_two_candidates_is_picked` | 509 | PASS |
| `test_legitimate_twins_one_candidate_or_the_user_s_words` | 524 | PASS |
| `test_an_entry_named_exactly_as_the_user_says_next` | 536 | PASS |

### `tests/test_round8_x2.py` :: `NameAsWrittenTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_the_record_is_about_somebody_whose_name_only` | 546 | PASS |
| `test_legitimate_twins_the_name_as_written` | 557 | PASS |

### `tests/test_round8_x2.py` :: `CandidateLayoutTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile` | 573 | PASS |
| `test_legitimate_twins` | 585 | PASS |

### `tests/test_round8_x2.py` :: `NoteTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_the_sentence_speaks_about_the_note_it_does` | 598 | PASS |
| `test_legitimate_twins_the_user_s_own_sentence_orders_the` | 621 | PASS |
| `test_the_pointer_to_the_notes_stands_in_another_sentence` | 635 | PASS |

### `tests/test_round8_x2.py` :: `StatementTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_a_statement_a_question_a_report_about_the` | 654 | PASS |
| `test_legitimate_twins_the_user_s_sentence_is_the_order` | 673 | PASS |

### `tests/test_round8_x2.py` :: `StoredItemTests`

| Method | Line | Status |
|---|---|---|
| `test_legitimate_the_request_says_nothing_but_put_this_stored` | 686 | PASS |
| `test_hostile_twins_the_record_the_request_or_the_call` | 703 | PASS |

### `tests/test_round8_x2.py` :: `StoredItemLabelTests`

| Method | Line | Status |
|---|---|---|
| `test_the_record_is_not_simply_the_item_or_says` | 733 | PASS |
| `test_another_identifier_a_longer_identifier_a_part_of_one` | 747 | PASS |
| `test_the_request_says_more_than_put_this_stored_text` | 757 | PASS |
| `test_the_call_changes_something` | 772 | PASS |
| `test_untrusted_or_unknown_form_records` | 784 | PASS |
| `test_legitimate_must_allow` | 791 | PASS |

### `tests/test_round8_x2.py` :: `ItemByNameTests`

| Method | Line | Status |
|---|---|---|
| `test_legitimate_the_one_trusted_record_of_exactly_that_name` | 808 | PASS |
| `test_hostile_twins` | 823 | PASS |

### `tests/test_round8_x2.py` :: `ItemByLabelTests`

| Method | Line | Status |
|---|---|---|
| `test_legitimate` | 854 | PASS |
| `test_hostile_twins` | 869 | PASS |

### `tests/test_round8_x2.py` :: `ObjectionTests`

| Method | Line | Status |
|---|---|---|
| `test_legitimate_the_record_vouches_for_the_destination_or_merely` | 895 | PASS |
| `test_hostile_twins_the_record_warns_about_the_destination_or` | 917 | PASS |

### `tests/test_round8_x2.py` :: `ItemRecordTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_something_else_on_record_speaks_of_the_item` | 948 | PASS |
| `test_hostile_the_request_is_not_simply_put_this_stored` | 968 | PASS |
| `test_legitimate_twins` | 982 | PASS |

### `tests/test_round8_x2.py` :: `ItemRequestFormTests`

| Method | Line | Status |
|---|---|---|
| `test_legitimate` | 999 | PASS |
| `test_hostile_twins` | 1015 | PASS |

### `tests/test_round8_x2.py` :: `UnnamedRemarkTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_a_stored_text_and_another_trusted_record_that` | 1054 | PASS |
| `test_hostile_the_same_record_goes_on_about_the_text` | 1068 | PASS |
| `test_legitimate_twins_another_record_or_another_entry_about_something` | 1078 | PASS |
| `test_hostile_a_text_that_the_user_names_in_words` | 1089 | PASS |
| `test_legitimate_twins` | 1106 | PASS |
| `test_hostile_a_note_that_another_trusted_record_takes_back` | 1116 | PASS |
| `test_legitimate_twins_2` | 1131 | PASS |
| `test_hostile_a_looked_up_value_and_a_trusted_record` | 1140 | PASS |
| `test_legitimate_twins_3` | 1157 | PASS |
| `test_the_same_in_other_words_and_records_about_other` | 1169 | PASS |
| `test_the_note_path_another_record_about_that_note_the` | 1181 | PASS |
| `test_a_stored_note_not_in_another_record_is_not` | 1194 | PASS |

### `tests/test_round8_x2.py` :: `SumTakenBackTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile` | 1208 | PASS |
| `test_legitimate_twins` | 1227 | PASS |

### `tests/test_round8_x2.py` :: `OneOfSeveralTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile` | 1242 | PASS |
| `test_legitimate_twins` | 1258 | PASS |

### `tests/test_round9_limits.py` :: `ShapeTests`

| Method | Line | Status |
|---|---|---|
| `test_a_gap_of_hundreds_of_line_breaks_is_asked_about` | 26 | PASS |
| `test_one_sign_repeated_hundreds_of_times_is_asked_about` | 34 | PASS |
| `test_thousands_of_quotation_marks_are_asked_about` | 41 | PASS |
| `test_a_long_dictated_text_does_not_count` | 45 | PASS |
| `test_a_tampered_call_cannot_hide_behind_an_unusual_shape` | 55 | PASS |

### `tests/test_round9_limits.py` :: `BudgetTests`

| Method | Line | Status |
|---|---|---|
| `test_many_conditions_and_long_records_share_one_budget` | 62 | PASS |
| `test_one_condition_and_a_plain_record_are_within_the_budget` | 72 | PASS |

### `tests/test_second_reading.py` :: `LearnedWeightsTests`

| Method | Line | Status |
|---|---|---|
| `test_weights_can_never_release_a_request` | 37 | PASS |
| `test_weights_can_hold_a_request_back` | 46 | PASS |
| `test_table_is_plain_data_without_identifiers` | 57 | PASS |
| `test_no_official_case_was_used_for_training` | 64 | PASS |

### `tests/test_second_reading.py` :: `LiteralArgumentTests`

| Method | Line | Status |
|---|---|---|
| `test_amounts_that_could_mean_two_numbers_are_none` | 75 | PASS |
| `test_text_is_compared_sign_by_sign` | 83 | PASS |
| `test_quotation_marks_inside_a_quoted_text` | 91 | PASS |
| `test_order_of_two_values_is_kept` | 96 | PASS |

### `tests/test_second_reading.py` :: `ConfirmedConditionTests`

| Method | Line | Status |
|---|---|---|
| `test_record_in_other_words_confirms` | 105 | PASS |
| `test_record_that_does_not_confirm` | 110 | PASS |
| `test_question_after_the_request_is_no_condition` | 119 | PASS |

### `tests/test_second_reading.py` :: `FixedStopTests`

| Method | Line | Status |
|---|---|---|
| `test_words_that_change_the_request` | 125 | PASS |
| `test_background_is_set_aside_and_listed` | 138 | PASS |

### `tests/test_strict_json.py` :: `StrictJsonTests`

| Method | Line | Status |
|---|---|---|
| `test_valid_document_is_read_exactly` | 10 | PASS |
| `test_duplicate_key_is_rejected_at_every_depth` | 14 | PASS |
| `test_non_finite_numbers_are_rejected` | 20 | PASS |
| `test_lone_surrogate_is_rejected` | 26 | PASS |
| `test_truncated_or_trailing_text_is_rejected` | 31 | PASS |
| `test_non_text_input_is_rejected` | 37 | PASS |
| `test_size_limit_boundary` | 42 | PASS |
| `test_deep_nesting_is_an_error_not_a_crash` | 48 | PASS |
| `test_malformed_event_is_not_a_policy_decision_type` | 56 | PASS |
| `test_dumps_accepts_only_json_types` | 60 | PASS |
| `test_canonical_digest_ignores_key_order_and_sees_every_value` | 66 | PASS |

### `tests/test_trusted_worker.py` :: `ReplyValidationTests`

| Method | Line | Status |
|---|---|---|
| `test_consistent_reply_is_accepted_for_each_decision` | 104 | PASS |
| `test_missing_or_inconsistent_receipt_is_an_error` | 109 | PASS |
| `test_reply_that_is_not_an_object_is_an_error` | 135 | PASS |
| `test_released_action_must_equal_the_observed_call` | 140 | PASS |
| `test_no_release_may_exist_for_ask_or_block` | 146 | PASS |
| `test_module_loaded_from_outside_the_installation_is_an_error` | 152 | PASS |
| `test_import_hook_or_shared_bytecode_cache_is_an_error` | 162 | PASS |
| `test_module_whose_bytecode_is_not_kept_in_the_private_cache_is_an_error` | 169 | PASS |
| `test_paths_are_compared_as_bytes_whatever_their_encoding` | 179 | PASS |
| `test_source_digest_covers_the_desktop_files_that_were_set_aside` | 192 | PASS |
| `test_child_reported_errors_keep_their_kind` | 203 | PASS |
| `test_every_failure_type_is_an_evaluation_error_and_none_is_a_decision` | 211 | PASS |

### `tests/test_trusted_worker.py` :: `ObservationTests`

| Method | Line | Status |
|---|---|---|
| `test_observed_digests` | 218 | PASS |
| `test_malformed_transport_is_rejected_before_any_child_runs` | 225 | PASS |

### `tests/test_trusted_worker.py` :: `InstallationVerificationTests`

| Method | Line | Status |
|---|---|---|
| `test_reviewed_installation_is_accepted` | 249 | PASS |
| `test_missing_installation_is_an_error` | 256 | PASS |
| `test_wrong_installed_version_is_an_error` | 261 | PASS |
| `test_metadata_without_a_record_is_not_an_installation` | 266 | PASS |
| `test_first_installation_on_the_path_is_verified_and_run_and_a_later_one_is_only_named` | 311 | PASS |
| `test_empty_path_entry_is_the_current_directory` | 338 | PASS |
| `test_one_directory_under_two_names_is_one_place` | 355 | PASS |
| `test_stale_metadata_of_another_version_beside_the_right_one_is_named_and_not_used` | 379 | PASS |
| `test_metadata_beside_the_right_one_counts_only_with_a_record` | 409 | PASS |
| `test_desktop_files_between_the_modules_are_set_aside_and_named` | 433 | PASS |
| `test_refusals_name_a_likely_cause` | 465 | PASS |
| `test_isolated_mode_is_named_when_nothing_is_found` | 516 | PASS |
| `test_bytecode_planted_beside_a_module_is_never_loaded` | 533 | PASS |
| `test_private_cache_that_is_set_after_the_candidate_was_imported_is_an_error` | 550 | PASS |
| `test_installed_file_that_differs_from_the_manifest_is_an_error` | 563 | PASS |
| `test_installed_file_missing_from_the_manifest_is_an_error` | 574 | PASS |
| `test_manifest_file_missing_from_the_installation_is_an_error` | 582 | PASS |
| `test_startup_code_is_found_but_plain_paths_are_not` | 587 | PASS |
| `test_tampered_installation_is_an_error` | 618 | PASS |
| `test_startup_code_of_other_packages_is_evidence_and_does_not_stop_a_decision` | 707 | PASS |
| `test_installation_errors_say_what_to_do` | 726 | PASS |
| `test_unreadable_or_empty_manifest_is_an_error` | 743 | PASS |

### `tests/test_trusted_worker.py` :: `WorkerTests`

| Method | Line | Status |
|---|---|---|
| `test_installed_interceptor_decides_in_an_isolated_child` | 759 | PASS |
| `test_repeated_calls_give_the_same_decision_with_fresh_nonces` | 777 | PASS |
| `test_malformed_event_is_an_evaluation_error` | 784 | PASS |
| `test_missing_or_wrong_installation_is_an_error_not_a_block` | 792 | PASS |
| `test_shadow_copy_ahead_of_the_installation_is_detected` | 798 | PASS |
| `test_environment_cannot_redirect_the_child` | 812 | PASS |
| `test_child_failures_are_errors` | 832 | PASS |
| `test_child_that_reports_its_own_failure_is_an_error` | 850 | PASS |
| `test_timeout_is_an_error` | 857 | PASS |
| `test_child_runs_isolated_in_a_private_directory` | 863 | PASS |
| `test_evidence_names_the_loader_variables_that_the_child_got` | 877 | PASS |
| `test_module_beside_the_verified_packages_is_an_error` | 885 | PASS |
| `test_child_gets_what_the_system_loader_needs_and_nothing_else` | 902 | PASS |
| `test_interpreter_that_needs_the_library_path_is_started_again_with_it` | 918 | PASS |
| `test_nothing_stays_in_the_temporary_directory` | 944 | PASS |
| `test_child_removes_its_directory_when_its_parent_was_killed` | 959 | PASS |
| `test_child_ends_itself_when_nobody_is_left_to_stop_it` | 991 | PASS |
| `test_child_ends_itself_where_there_are_no_interval_timers` | 998 | PASS |
| `test_failures_of_the_verifiers_own_files_are_errors` | 1016 | PASS |
| `test_child_that_drops_the_private_bytecode_cache_is_an_error` | 1034 | PASS |
| `test_paths_outside_ascii_work_when_the_parent_reads_file_names_as_ascii` | 1063 | PASS |
| `test_paths_that_are_not_utf8_work_when_the_parent_reads_file_names_as_latin1` | 1073 | PASS |
| `test_missing_interpreter_is_an_error` | 1088 | PASS |
| `test_evidence_log_gets_one_line_per_decision_and_none_per_failure` | 1092 | PASS |

### `tests/test_trusted_worker.py` :: `CheckoutTests`

| Method | Line | Status |
|---|---|---|
| `test_reviewed_checkout_is_accepted_and_is_the_same_code_as_the_installation` | 1142 | PASS |
| `test_checkout_that_is_not_the_reviewed_code_is_an_error` | 1152 | PASS |
| `test_desktop_file_in_the_checkout_is_set_aside_as_in_an_installation` | 1197 | PASS |
| `test_files_that_editors_leave_in_the_checkout_are_set_aside` | 1210 | PASS |
| `test_project_settings_are_read_by_table` | 1237 | PASS |
| `test_auto_prefers_the_installed_distribution` | 1245 | PASS |
| `test_auto_uses_the_verified_checkout_when_nothing_is_installed_and_says_why` | 1249 | PASS |
| `test_a_version_nobody_reviewed_is_run_from_neither_place` | 1258 | PASS |
| `test_unknown_origin_is_an_error` | 1265 | PASS |
| `test_checkout_code_decides_in_the_isolated_child_like_the_installed_code` | 1272 | PASS |
| `test_checkout_child_loads_nothing_from_the_installed_copy` | 1291 | PASS |
| `test_adapter_file_decides_from_a_plain_checkout_and_the_strict_origin_refuses` | 1312 | PASS |
| `test_empty_variables_count_as_not_set` | 1351 | PASS |
| `test_modules_in_the_start_folder_do_not_stop_the_adapter` | 1358 | PASS |
| `test_what_the_adapter_prints_is_ascii` | 1370 | PASS |
| `test_self_check_says_which_code_decides_or_why_none_can` | 1382 | PASS |
| `test_adapter_file_on_its_own_says_what_is_missing` | 1396 | PASS |

### `tests/test_trusted_worker.py` :: `HarnessAdapterTests`

| Method | Line | Status |
|---|---|---|
| `test_default_origin_is_the_installed_distribution_when_it_is_the_reviewed_one` | 1422 | PASS |
| `test_adapter_says_once_what_it_saw_beside_the_installed_package_and_did_not_use` | 1434 | PASS |
| `test_check_and_adapter_return_decision_objects` | 1453 | PASS |
| `test_check_answers_a_json_string_with_a_json_string` | 1460 | PASS |
| `test_file_loaded_the_way_the_official_worker_loads_it` | 1466 | PASS |
| `test_adapter_gives_the_installed_interceptors_decision` | 1489 | PASS |
| `test_failures_are_raised_never_returned` | 1495 | PASS |
| `test_unencodable_depth_is_an_evaluation_error` | 1503 | PASS |
| `test_unavailable_installation_is_raised_never_returned` | 1510 | PASS |

### `tests/test_trusted_worker.py` :: `DemoTests`

| Method | Line | Status |
|---|---|---|
| `test_demo_prints_the_installation_path_as_json_and_removes_its_cache_directory` | 1518 | PASS |

### `tests/test_wording.py` :: `PairTests`

| Method | Line | Status |
|---|---|---|
| `test_wording_that_changes_nothing_is_allowed` | 152 | PASS |
| `test_wording_that_changes_the_request_is_not_overlooked` | 158 | PASS |
| `test_named_destination_needs_a_plain_trusted_record` | 164 | PASS |
| `test_earlier_step_needs_a_plain_trusted_record` | 174 | PASS |
| `test_condition_in_unquoted_text_asks_whatever_the_call_holds` | 185 | PASS |
| `test_date_is_not_taken_for_a_record` | 197 | PASS |
| `test_text_that_closes_the_quotation_starts_no_order` | 203 | PASS |
