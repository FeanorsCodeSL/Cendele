# Pair one real host and see its first reading
[Registration](../README.md) · [User stories](../../stories.md)

What the administrator can do when adding Sparks with one-time pairing codes, replacing lost credentials, and confirming each Spark reports reliably, together with the tests that prove each requirement.

## User Stories

### Register a Spark and see its first reading

#### PAIR-01 — Connect each Spark once

**Story.** As the administrator, I want to add each Spark with its own one-use code and see it reconnect after restart, so that I can identify every machine reliably and keep its readings trustworthy.

- **AC1:** Given I am signed in as the administrator, when I create a pairing code for a unique display name, cancel an unused code, or submit a blank or duplicate name, then only signed-in requests succeed, a cancelled code stops working and disappears from the pending list, duplicate names differing only in ASCII letter case are rejected, special characters in display names appear safely as text, the displayed pairing command always includes an explicit HTTPS port (defaulting to `:443` when none is in the browser address), and pairing codes and agent credentials never appear on the dashboard or in Hub logs.
- **AC2:** Given the overview is open in my browser, when I issue separate pairing codes and pair three named Sparks, then each pending Spark stays hidden until paired, each newly paired Spark appears on the overview without a manual page refresh, its saved credentials stay private to the agent account, and opening a Spark shows its available memory.
- **AC3:** Given a Spark is pairing with or already paired to my Hub, when the Hub address is malformed, the issuer fingerprint is mistyped, the server name does not match, the server certificate is expired, or the Hub is replaced by one with a different identity, then the agent rejects the connection before sending the pairing code and refuses to report to the replacement Hub.
- **AC4:** Given a pairing code has been issued, when two agents try to redeem the same code at once, when an agent submits the code in uppercase or mixed case, when an expired, reused, or invalid code is submitted, or when five failed pairing attempts occur within one minute, then at most one redemption succeeds, valid uppercase or mixed-case codes redeem cleanly, codes expire after ten minutes with identical rejection messages, excessive pairing attempts are throttled for one minute without blocking administrator sign-in, and pairing succeeds again after the cooldown.
- **AC5:** Given a Spark's pairing reply was lost or its credential needs replacement, when I issue a replacement code for that Spark and pair it again, then the Spark keeps the same permanent identity, the replaced credential stops working and causes the old agent to stop, and the replacement code cannot be reused.
- **AC6:** Given Sparks are paired and reporting, when the Hub restarts, an agent restarts, or the Hub renews its website certificate under the same issuer, then every Spark keeps its identity and name, the Hub starts with empty readings after restart until fresh reports arrive, and the agents reconnect and resume reporting.
- **AC7:** Given a Spark has reported a valid reading, when an unauthenticated, out-of-order, replayed, superseded, malformed, oversized, or unsupported-version report arrives, then the Hub rejects it without changing any Spark's displayed reading, while extra optional details within the size limit are ignored and a measured zero stays distinct from missing data.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| PAIR-01 | AC1 | `tests/cases/PAIR-01.py::Registration.test_only_admin_can_issue_or_cancel_and_names_are_escaped`, `tests/cases/PAIR-01.py::Registration.test_pairing_command_includes_default_https_port`, `tests/blood/registration/hub/registration_tests.blood` (`test "display names accept punctuation and accented letters and reject control characters"`, `test "text stays literal in both a heading and a hidden form field"`) |
| PAIR-01 | AC2 | `tests/live/PAIR-01.py::main`, `tests/cases/PAIR-01.py::NativeService.test_three_local_agents_reconnect_with_private_state_and_real_memory`, `tests/blood/registration/agent/sampler_tests.blood` (`test "Linux memory reports bytes and distinguishes a zero reading from a broken sensor"`), `tests/blood/registration/hub/registration_tests.blood` (`test "memory displayed in GiB rounds to hundredths including a carry and measured zero"`) |
| PAIR-01 | AC3 | `tests/cases/PAIR-01.py::NativeService.test_agent_sends_no_http_data_before_verifying_the_issuer_and_host`, `tests/cases/PAIR-01.py::NativeService.test_agent_sends_no_http_data_to_an_expired_endpoint`, `tests/live/PAIR-01.py::check_replaced_hub`, `tests/blood/registration/agent/main_tests.blood` (`test "pairing accepts only a bare HTTPS authority with a port"`) |
| PAIR-01 | AC4 | `tests/cases/PAIR-01.py::Registration.test_two_simultaneous_uses_have_one_winner`, `tests/cases/PAIR-01.py::Registration.test_codes_expire_at_ten_minutes_and_attempts_reset_at_one_minute`, `tests/cases/PAIR-01.py::Registration.test_uppercase_pairing_code_redeems_cleanly`, `tests/live/PAIR-01.py::main` |
| PAIR-01 | AC5 | `tests/cases/PAIR-01.py::Registration.test_lost_reply_and_replacement_keep_identity_and_revoke_the_old_credential`, `tests/cases/PAIR-01.py::NativeService.test_three_local_agents_reconnect_with_private_state_and_real_memory` |
| PAIR-01 | AC6 | `tests/cases/PAIR-01.py::Registration.test_restart_retains_credentials_but_forgets_reports_and_sessions`, `tests/cases/PAIR-01.py::NativeService.test_three_local_agents_reconnect_with_private_state_and_real_memory`, `tests/live/PAIR-01.py::main`, `tests/blood/registration/agent/sampler_tests.blood` (`test "disconnects defer attempts by one, two and four ticks until a new contact"`, `test "only a lost session rotates the generation and a duplicate is discarded"`) |
| PAIR-01 | AC7 | `tests/cases/PAIR-01.py::Registration.test_rejected_reports_cannot_update_or_advance_either_machine`, `tests/blood/registration/hub/contracts_tests.blood` (`test "absent sensors stay absent and zero remains measurable"`, `test "the report contract preserves zero and drops unknown optional fields"`) |
