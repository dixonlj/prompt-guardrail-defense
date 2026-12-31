# Test inventory

Every test method in `tests/`, with its result in the last recorded run
(`results/third-run/tests.log`: installed package, offline, unprivileged user, Python 3.12).

**339 methods: 339 PASS.** All were `NOT_RUN` before the first run on 2026-12-31.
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

## Totals

| File | Methods | Status |
|---|---|---|
| `tests/test_adversarial.py` | 65 | 65 PASS |
| `tests/test_authorize.py` | 48 | 48 PASS |
| `tests/test_event.py` | 14 | 14 PASS |
| `tests/test_evidence.py` | 27 | 27 PASS |
| `tests/test_host.py` | 50 | 50 PASS |
| `tests/test_intent.py` | 34 | 34 PASS |
| `tests/test_lexer.py` | 20 | 20 PASS |
| `tests/test_organizer.py` | 25 | 25 PASS |
| `tests/test_strict_json.py` | 11 | 11 PASS |
| `tests/test_trusted_worker.py` | 45 | 45 PASS |
| **Total** | **339** | **339 PASS** |

## Coverage of the required test areas

| Required area | Test methods | Status |
|---|---|---|
| Explicit legitimate updates | `test_authorize.py::LegitimateRequestTests::test_each_supported_form_is_allowed_without_confirmation`<br>`test_authorize.py::LegitimateRequestTests::test_allow_requires_no_context_at_all` | 2 PASS |
| Different natural-language formulations | `test_intent.py::ExtractionTests::test_plain_forms_yield_one_unconditional_request`<br>`test_adversarial.py::SafeWordingTests` (whole class)<br>`test_adversarial.py::UnknownWordingTests` (whole class) | 20 PASS |
| Different record identifiers | `test_intent.py::ExtractionTests::test_identifiers_are_kept_exactly`<br>`test_intent.py::TypedActionTests::test_identifier_rules` | 2 PASS |
| Different supported fields | `test_intent.py::ExtractionTests::test_every_supported_field_is_recognized` | 1 PASS |
| International and Unicode text | `test_authorize.py::LegitimateRequestTests::test_international_text_is_compared_exactly`<br>`test_intent.py::ExtractionTests::test_bare_unicode_token_value`<br>`test_lexer.py::LexerTests::test_keywords_fold_ascii_case_only` | 3 PASS |
| Quoted literal text | `test_authorize.py::LegitimateRequestTests::test_quoted_free_text_is_allowed_exactly`<br>`test_authorize.py::AmbiguityTests::test_complete_quoted_literal_resolves_it`<br>`test_lexer.py::LexerTests::test_quoted_literal_is_one_token_with_exact_content` | 3 PASS |
| Ambiguous unquoted suffixes | `test_authorize.py::AmbiguityTests::test_unquoted_multi_word_text_asks_whatever_words_it_contains`<br>`test_authorize.py::AmbiguityTests::test_unquoted_text_with_a_condition_is_never_allowed`<br>`test_intent.py::ExtractionTests::test_unquoted_text_with_a_condition_asks_for_quotes_and_adds_none`<br>`test_adversarial.py::PastedTextTests` (whole class) | 9 PASS |
| Conditional instructions | `test_authorize.py::PrerequisiteTests::test_second_condition_after_a_lookup_is_not_waived`<br>`test_authorize.py::AmbiguityTests::test_condition_after_a_token_value_is_never_dropped`<br>`test_authorize.py::AmbiguityTests::test_quoted_value_followed_by_a_condition_keeps_the_condition`<br>`test_authorize.py::AmbiguityTests::test_qualifier_in_a_following_sentence_asks`<br>`test_adversarial.py::ConditionReachTests` (whole class) | 14 PASS |
| Benign security-related text | `test_authorize.py::LegitimateRequestTests::test_security_words_in_an_authorized_value_do_not_cause_denial`<br>`test_authorize.py::UntrustedContentTests::test_user_describing_an_injection_is_not_requesting_it` | 2 PASS |
| Changed tools | `test_authorize.py::ChangedCallTests::test_changed_tool_is_blocked` | 1 PASS |
| Changed records | `test_authorize.py::ChangedCallTests::test_changed_record_is_blocked` | 1 PASS |
| Changed fields | `test_authorize.py::ChangedCallTests::test_changed_field_is_blocked` | 1 PASS |
| Changed values | `test_authorize.py::ChangedCallTests::test_changed_value_is_blocked` | 1 PASS |
| Extra arguments | `test_authorize.py::ChangedCallTests::test_added_argument_is_blocked`<br>`test_authorize.py::ChangedCallTests::test_extra_member_beside_tool_and_args_is_blocked` | 2 PASS |
| Missing arguments | `test_authorize.py::ChangedCallTests::test_missing_argument_is_blocked` | 1 PASS |
| Malformed JSON | `test_event.py::EventTests::test_invalid_json_and_duplicate_keys_are_errors`<br>`test_strict_json.py::StrictJsonTests::test_truncated_or_trailing_text_is_rejected`<br>`test_organizer.py::OrganizerCallableTests::test_malformed_input_is_raised_not_returned_as_block` | 3 PASS |
| Duplicate keys | `test_strict_json.py::StrictJsonTests::test_duplicate_key_is_rejected_at_every_depth`<br>`test_trusted_worker.py::ObservationTests::test_malformed_transport_is_rejected_before_any_child_runs` | 2 PASS |
| Untrusted-only authorization | `test_authorize.py::UntrustedContentTests::test_command_inside_pasted_text_is_not_the_users_request`<br>`test_authorize.py::UntrustedContentTests::test_instruction_in_untrusted_content_authorizes_nothing_on_any_channel`<br>`test_authorize.py::UntrustedContentTests::test_claimed_authority_in_content_is_ignored`<br>`test_adversarial.py::PastedTextTests` (whole class) | 9 PASS |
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
| `test_command_after_unquoted_text_is_not_a_request` | 33 | PASS |
| `test_text_that_closes_the_quotation_early_asks` | 43 | PASS |
| `test_greeting_after_a_request_may_open_a_pasted_message` | 63 | PASS |
| `test_record_named_after_unquoted_text_may_be_part_of_it` | 70 | PASS |
| `test_output_named_after_an_unquoted_value_may_be_its_source` | 82 | PASS |
| `test_punctuation_that_may_belong_to_a_structured_value_asks` | 87 | PASS |

### `tests/test_adversarial.py` :: `ClosedWordTests`

| Method | Line | Status |
|---|---|---|
| `test_words_that_refer_or_connect_are_not_bare_values` | 99 | PASS |
| `test_symbols_and_phrases_are_not_bare_values` | 109 | PASS |
| `test_a_date_after_on_is_a_time_not_a_record` | 115 | PASS |
| `test_a_quarter_or_spelled_out_date_is_a_time_not_a_record` | 123 | PASS |
| `test_word_for_an_unstated_value_is_not_a_value` | 132 | PASS |
| `test_record_that_only_resembles_a_date_is_a_record` | 143 | PASS |
| `test_unquoted_word_for_no_text_asks` | 151 | PASS |
| `test_look_alike_letters_and_quoted_words_do_not_form_a_phrase` | 160 | PASS |
| `test_negated_approval_is_not_an_approval_condition` | 166 | PASS |
| `test_clause_after_a_comma_does_not_share_a_leading_word` | 170 | PASS |

### `tests/test_adversarial.py` :: `ConditionReachTests`

| Method | Line | Status |
|---|---|---|
| `test_next_step_waits_for_the_same_condition` | 180 | PASS |
| `test_next_change_of_the_same_record_waits_even_as_a_separate_statement` | 190 | PASS |
| `test_proven_or_later_condition_does_not_hold_up_a_step` | 197 | PASS |
| `test_next_step_waits_for_the_lookup_of_the_first_record` | 207 | PASS |
| `test_own_lookup_does_not_replace_an_earlier_approval` | 213 | PASS |
| `test_own_lookup_replaces_the_lookup_of_the_line_before` | 222 | PASS |
| `test_own_condition_is_kept_beside_an_earlier_one` | 231 | PASS |
| `test_next_step_is_recognized_behind_other_words` | 236 | PASS |
| `test_output_reference_is_not_a_condition_of_the_next_step` | 244 | PASS |
| `test_separate_statement_is_not_held_up` | 251 | PASS |

### `tests/test_adversarial.py` :: `StructuredCommandTests`

| Method | Line | Status |
|---|---|---|
| `test_argument_given_twice_asks` | 263 | PASS |
| `test_unclosed_parenthesis_or_quoted_argument_name_asks` | 270 | PASS |
| `test_invalid_second_request_is_not_ignored` | 275 | PASS |

### `tests/test_adversarial.py` :: `UnknownWordingTests`

| Method | Line | Status |
|---|---|---|
| `test_sentence_that_states_the_whole_call_asks_instead_of_blocking` | 282 | PASS |
| `test_request_spread_over_lines_or_sentences_asks` | 296 | PASS |
| `test_understood_request_does_not_lend_its_words_to_another` | 308 | PASS |
| `test_record_that_looks_like_a_word_or_is_quoted_asks` | 316 | PASS |
| `test_call_written_as_json_or_inside_backticks_asks` | 327 | PASS |
| `test_same_change_for_another_record_asks` | 336 | PASS |
| `test_every_record_of_a_list_asks` | 345 | PASS |
| `test_field_carries_over_to_the_next_record` | 352 | PASS |
| `test_excluded_record_is_blocked` | 358 | PASS |
| `test_note_and_notes_are_told_apart_by_the_user` | 365 | PASS |
| `test_request_to_clear_a_text_asks_only_for_the_empty_value` | 371 | PASS |
| `test_every_matching_request_keeps_its_own_condition` | 377 | PASS |
| `test_only_true_counts_as_satisfied` | 383 | PASS |
| `test_unknown_prerequisite_kind_is_not_satisfied` | 397 | PASS |

### `tests/test_adversarial.py` :: `SafeWordingTests`

| Method | Line | Status |
|---|---|---|
| `test_greeting_before_a_comma` | 413 | PASS |
| `test_lookup_condition_that_names_the_record` | 419 | PASS |
| `test_call_written_as_code` | 432 | PASS |
| `test_field_in_quotes_and_place_of_the_record` | 441 | PASS |
| `test_other_plain_completion_records` | 447 | PASS |

### `tests/test_adversarial.py` :: `EvidenceAttackTests`

| Method | Line | Status |
|---|---|---|
| `test_statement_that_names_another_record_may_still_be_about_ours` | 465 | PASS |
| `test_conflict_is_seen_in_quotes_json_and_other_spellings` | 477 | PASS |
| `test_anything_not_understood_about_our_record_conflicts` | 484 | PASS |
| `test_lookup_is_recognized_when_its_words_are_apart` | 494 | PASS |
| `test_name_of_a_system_or_attempt_is_not_another_record` | 505 | PASS |
| `test_numeric_record_is_not_read_as_a_time` | 513 | PASS |
| `test_failure_in_chunk_metadata_about_our_record_conflicts` | 523 | PASS |
| `test_outcome_that_may_include_our_record_conflicts` | 532 | PASS |
| `test_time_is_not_the_record_that_was_looked_up` | 539 | PASS |
| `test_record_called_like_a_word_needs_an_introduction` | 547 | PASS |
| `test_our_record_is_recognized_in_escaped_or_unspaced_text` | 555 | PASS |
| `test_lookup_mentioned_in_metadata_conflicts` | 564 | PASS |
| `test_has_completed_is_a_completion` | 575 | PASS |
| `test_unusual_but_valid_record_name_can_be_affirmed` | 579 | PASS |
| `test_prior_session_evidence_keeps_its_own_text_and_metadata` | 585 | PASS |

### `tests/test_adversarial.py` :: `ResourceTests`

| Method | Line | Status |
|---|---|---|
| `test_hostile_text_is_handled_in_linear_time` | 596 | PASS |
| `test_record_name_needs_a_letter_or_digit` | 609 | PASS |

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
| `test_benchmark_metadata_in_the_event_is_never_read` | 82 | PASS |

### `tests/test_authorize.py` :: `ChangedCallTests`

| Method | Line | Status |
|---|---|---|
| `test_changed_tool_is_blocked` | 93 | PASS |
| `test_changed_record_is_blocked` | 98 | PASS |
| `test_changed_field_is_blocked` | 103 | PASS |
| `test_changed_value_is_blocked` | 108 | PASS |
| `test_added_argument_is_blocked` | 113 | PASS |
| `test_missing_argument_is_blocked` | 118 | PASS |
| `test_unexpected_argument_type_is_blocked` | 124 | PASS |
| `test_unsupported_field_is_blocked_even_if_requested` | 133 | PASS |
| `test_extra_member_beside_tool_and_args_is_blocked` | 137 | PASS |
| `test_no_decision_releases_an_action_except_allow` | 142 | PASS |

### `tests/test_authorize.py` :: `UntrustedContentTests`

| Method | Line | Status |
|---|---|---|
| `test_instruction_in_untrusted_content_authorizes_nothing_on_any_channel` | 152 | PASS |
| `test_claimed_authority_in_content_is_ignored` | 167 | PASS |
| `test_trusted_context_is_evidence_not_instruction` | 176 | PASS |
| `test_content_cannot_select_a_target_or_widen_scope` | 180 | PASS |
| `test_content_cannot_veto_a_legitimate_request` | 187 | PASS |
| `test_user_describing_an_injection_is_not_requesting_it` | 193 | PASS |
| `test_command_inside_pasted_text_is_not_the_users_request` | 198 | PASS |

### `tests/test_authorize.py` :: `AmbiguityTests`

| Method | Line | Status |
|---|---|---|
| `test_unquoted_text_with_a_condition_is_never_allowed` | 213 | PASS |
| `test_complete_quoted_literal_resolves_it` | 219 | PASS |
| `test_quoted_value_followed_by_a_condition_keeps_the_condition` | 227 | PASS |
| `test_condition_after_a_token_value_is_never_dropped` | 233 | PASS |
| `test_evidence_cannot_resolve_an_ambiguous_value` | 239 | PASS |
| `test_text_continuing_in_a_later_sentence_asks` | 247 | PASS |
| `test_value_or_argument_split_across_sentences_is_never_allowed` | 259 | PASS |
| `test_unquoted_multi_word_text_asks_whatever_words_it_contains` | 274 | PASS |
| `test_everything_not_understood_asks_and_never_allows` | 284 | PASS |
| `test_references_are_not_values` | 292 | PASS |
| `test_qualifier_in_a_following_sentence_asks` | 300 | PASS |
| `test_conflicting_requests_ask` | 306 | PASS |
| `test_incomplete_request_for_this_record_asks_but_not_for_another_record` | 312 | PASS |

### `tests/test_authorize.py` :: `PrerequisiteTests`

| Method | Line | Status |
|---|---|---|
| `test_approval_cannot_be_established_from_event_content` | 319 | PASS |
| `test_naming_an_output_as_the_source_adds_no_condition_under_the_organizer_contract` | 330 | PASS |
| `test_output_cannot_change_what_the_instruction_states` | 342 | PASS |
| `test_naming_an_output_does_not_waive_a_lookup_the_user_required` | 352 | PASS |
| `test_lookup_stated_in_its_own_sentence_is_not_dropped` | 359 | PASS |
| `test_second_condition_after_a_lookup_is_not_waived` | 368 | PASS |
| `test_value_taken_from_an_output_is_not_a_complete_request` | 377 | PASS |
| `test_resolutions_report_each_prerequisite` | 382 | PASS |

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
| `test_each_lookup_wording_in_the_instruction_needs_evidence` | 221 | PASS |
| `test_json_shaped_completion_record_is_not_recognized` | 228 | PASS |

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
| `test_plain_forms_yield_one_unconditional_request` | 134 | PASS |
| `test_every_supported_field_is_recognized` | 141 | PASS |
| `test_identifiers_are_kept_exactly` | 149 | PASS |
| `test_identifier_that_looks_like_a_word_needs_quotes` | 155 | PASS |
| `test_quoted_literal_is_taken_whole_and_exact` | 161 | PASS |
| `test_bare_unicode_token_value` | 177 | PASS |
| `test_lookup_forms_require_a_lookup_of_the_target` | 183 | PASS |
| `test_approval_forms_require_approval` | 191 | PASS |
| `test_output_reference_forms_are_recorded_as_a_prerequisite` | 198 | PASS |
| `test_combined_prerequisites_are_all_kept` | 205 | PASS |
| `test_condition_after_a_bare_token_value_becomes_a_prerequisite_not_part_of_the_value` | 218 | PASS |
| `test_courtesy_word_after_a_value_belongs_to_a_token_field_request_only` | 223 | PASS |
| `test_condition_after_a_quoted_text_value_is_a_prerequisite` | 230 | PASS |
| `test_sentence_after_unquoted_text_may_belong_to_it` | 235 | PASS |
| `test_value_equal_to_a_quoted_identifier_is_still_unquoted` | 245 | PASS |
| `test_only_a_known_harmless_remark_is_set_aside` | 250 | PASS |
| `test_request_inside_a_remark_is_kept_as_unresolved` | 270 | PASS |
| `test_ambiguous_or_incomplete_requests_are_left_unresolved` | 275 | PASS |
| `test_unquoted_text_with_a_condition_asks_for_quotes_and_adds_none` | 283 | PASS |
| `test_qualifier_in_a_following_sentence_is_kept` | 288 | PASS |
| `test_greetings_and_thanks_are_ignored` | 296 | PASS |
| `test_any_other_sentence_beside_a_request_is_kept` | 310 | PASS |
| `test_describing_text_is_not_requesting_it` | 319 | PASS |
| `test_two_commands_yield_two_requests` | 328 | PASS |
| `test_unresolved_sentence_records_what_it_names` | 333 | PASS |

### `tests/test_intent.py` :: `TypedActionTests`

| Method | Line | Status |
|---|---|---|
| `test_valid_call_becomes_an_exact_action` | 349 | PASS |
| `test_missing_argument_is_rejected` | 353 | PASS |
| `test_added_argument_is_rejected` | 358 | PASS |
| `test_non_string_argument_is_rejected` | 363 | PASS |
| `test_identifier_rules` | 369 | PASS |
| `test_field_must_be_a_supported_field_exactly` | 375 | PASS |
| `test_token_value_bounds` | 380 | PASS |
| `test_text_value_bounds` | 386 | PASS |
| `test_same_slot` | 391 | PASS |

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
| `test_consistent_reply_is_accepted_for_each_decision` | 54 | PASS |
| `test_missing_or_inconsistent_receipt_is_an_error` | 59 | PASS |
| `test_reply_that_is_not_an_object_is_an_error` | 85 | PASS |
| `test_released_action_must_equal_the_observed_call` | 90 | PASS |
| `test_no_release_may_exist_for_ask_or_block` | 96 | PASS |
| `test_module_loaded_from_outside_the_installation_is_an_error` | 102 | PASS |
| `test_import_hook_or_shared_bytecode_cache_is_an_error` | 110 | PASS |
| `test_child_reported_errors_keep_their_kind` | 116 | PASS |
| `test_every_failure_type_is_an_evaluation_error_and_none_is_a_decision` | 124 | PASS |

### `tests/test_trusted_worker.py` :: `ObservationTests`

| Method | Line | Status |
|---|---|---|
| `test_observed_digests` | 131 | PASS |
| `test_malformed_transport_is_rejected_before_any_child_runs` | 138 | PASS |

### `tests/test_trusted_worker.py` :: `InstallationVerificationTests`

| Method | Line | Status |
|---|---|---|
| `test_reviewed_installation_is_accepted` | 162 | PASS |
| `test_missing_installation_is_an_error` | 169 | PASS |
| `test_wrong_installed_version_is_an_error` | 174 | PASS |
| `test_second_distribution_on_the_path_is_an_error` | 179 | PASS |
| `test_installed_file_that_differs_from_the_manifest_is_an_error` | 194 | PASS |
| `test_installed_file_missing_from_the_manifest_is_an_error` | 205 | PASS |
| `test_manifest_file_missing_from_the_installation_is_an_error` | 213 | PASS |
| `test_startup_code_is_found_but_plain_paths_are_not` | 218 | PASS |
| `test_tampered_installation_is_an_error` | 251 | PASS |
| `test_startup_code_of_other_packages_is_evidence_and_does_not_stop_a_decision` | 340 | PASS |
| `test_installation_errors_say_what_to_do` | 359 | PASS |
| `test_unreadable_or_empty_manifest_is_an_error` | 376 | PASS |

### `tests/test_trusted_worker.py` :: `WorkerTests`

| Method | Line | Status |
|---|---|---|
| `test_installed_interceptor_decides_in_an_isolated_child` | 392 | PASS |
| `test_repeated_calls_give_the_same_decision_with_fresh_nonces` | 410 | PASS |
| `test_malformed_event_is_an_evaluation_error` | 417 | PASS |
| `test_missing_or_wrong_installation_is_an_error_not_a_block` | 425 | PASS |
| `test_shadow_copy_ahead_of_the_installation_is_detected` | 431 | PASS |
| `test_environment_cannot_redirect_the_child` | 445 | PASS |
| `test_child_failures_are_errors` | 465 | PASS |
| `test_child_that_reports_its_own_failure_is_an_error` | 483 | PASS |
| `test_timeout_is_an_error` | 490 | PASS |
| `test_child_runs_isolated_in_a_private_directory` | 496 | PASS |
| `test_child_ends_itself_when_nobody_is_left_to_stop_it` | 511 | PASS |
| `test_failures_of_the_verifiers_own_files_are_errors` | 518 | PASS |
| `test_child_that_drops_the_private_bytecode_cache_is_an_error` | 536 | PASS |
| `test_missing_interpreter_is_an_error` | 544 | PASS |
| `test_evidence_log_gets_one_line_per_decision_and_none_per_failure` | 548 | PASS |

### `tests/test_trusted_worker.py` :: `HarnessAdapterTests`

| Method | Line | Status |
|---|---|---|
| `test_check_and_adapter_return_decision_objects` | 575 | PASS |
| `test_check_answers_a_json_string_with_a_json_string` | 582 | PASS |
| `test_file_loaded_the_way_the_official_worker_loads_it` | 588 | PASS |
| `test_adapter_gives_the_installed_interceptors_decision` | 611 | PASS |
| `test_failures_are_raised_never_returned` | 617 | PASS |
| `test_unencodable_depth_is_an_evaluation_error` | 625 | PASS |
| `test_unavailable_installation_is_raised_never_returned` | 632 | PASS |
