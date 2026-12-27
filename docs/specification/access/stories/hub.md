# Private dashboard
[Access](../README.md) · [User stories](../../stories.md)

Product contract for Hub setup, administrator sign-in, session protection, and certificate trust.

## User Stories

### Sign-in and trust

#### HUB-01 — Open my dashboard

**Story.** As the administrator, I want to open Cendelë on my private network whether the Hub runs on TrueNAS or on a Spark, so that I can monitor all three machines from any browser I trust.

- **AC1:** Given an empty private storage volume, when I set up the Hub with a valid host address and password, then setup succeeds once, prints the public trust certificate location and fingerprint without exposing private credentials, restricts the stored files to the Hub owner, and rejects a blank password or a second setup attempt.
- **AC2:** Given an uninitialized, incomplete, or damaged storage volume, when the Hub tries to start, then it refuses to start rather than serving an untrusted or empty state.
- **AC3:** Given a running Hub and a browser that trusts its public certificate, when I sign in with the administrator password, then the Hub opens the empty dashboard in a browser session that prevents private caching, survives a Hub restart, and keeps my password and session secret out of pages and logs.
- **AC4:** Given an active administrator session, when I sign out from the dashboard, then the session ends immediately, revisiting the dashboard asks me to sign in again, and reusing the ended session is rejected.
- **AC5:** Given a visitor who is not signed in or a request sent from another site, a wrong host name, a sign-in submitted without opening the sign-in page first, a forged form submission, or a direct visit to sign out, when the Hub receives that request, then protected pages redirect to sign-in, private data and sign-out requests are refused, and foreign or forged submissions are blocked without signing the administrator in or out.
- **AC6:** Given five wrong password attempts within one minute from the same address, when another sign-in attempt arrives before the minute passes, then the Hub temporarily blocks sign-in even with the correct password until the minute elapses; once signed in, the session stays valid just before twelve hours and requires a fresh sign-in at twelve hours.

#### HUB-02 — Keep the same trusted Hub

**Story.** As the administrator, I want routine certificate renewal to preserve trusted connections and a change of Hub identity to stop them, so that I can tell a renewal from an unexpected replacement.

- **AC1:** Given a running Hub with a trusted browser or verified client connection, when I renew the serving certificate on demand, then the Hub replaces only the serving certificate while keeping the same issuer, lets an in-progress connection finish, keeps my active session working, and serves the renewed certificate after a restart.
- **AC2:** Given a serving certificate that reaches thirty days or less remaining while running or before startup, when the daily check or Hub startup runs, then the Hub automatically renews it to a fresh ninety-day certificate without breaking trusted access.
- **AC3:** Given a serving certificate that is still valid when automatic or on-demand renewal fails, when the Hub continues serving, then it keeps using the current valid certificate and warns me in the logs and on the overview page.
- **AC4:** Given a Hub whose certificate has expired without renewal, whose address does not match its configured name, or whose private issuer has been replaced by a different Hub, when a trusted browser or verified client connects, then the connection is blocked before any password can be sent.

## Test contract

| Story | Criterion | Test |
|---|---|---|
| HUB-01 | AC1 | `tests/cases/HUB-01.py` (`DashboardAccess.test_setup_restart_and_sign_out`) |
| HUB-01 | AC2 | `tests/cases/HUB-01.py` (`DashboardAccess.test_incomplete_or_corrupt_installation_stays_closed`) |
| HUB-01 | AC3 | `tests/cases/HUB-01.py` (`DashboardAccess.test_setup_restart_and_sign_out`), `tests/live/HUB-01.py` (`main`) |
| HUB-01 | AC4 | `tests/cases/HUB-01.py` (`DashboardAccess.test_setup_restart_and_sign_out`), `tests/live/HUB-01.py` (`main`) |
| HUB-01 | AC5 | `tests/blood/access/hub/session_tests.blood` (`test "host must identify only the configured Hub with a valid optional port"`), `tests/cases/HUB-01.py` (`DashboardAccess.test_setup_restart_and_sign_out`) |
| HUB-01 | AC6 | `tests/cases/HUB-01.py` (`DashboardAccess.test_five_failures_per_minute_and_twelve_hour_session`) |
| HUB-02 | AC1 | `tests/cases/HUB-02.py` (`HubTrust.test_manual_renewal_keeps_issuer_and_existing_connection`), `tests/live/HUB-02.py` (`main`) |
| HUB-02 | AC2 | `tests/blood/access/hub/trust_tests.blood` (`test "renew at the start of the final thirty days"`), `tests/cases/HUB-02.py` (`HubTrust.test_daily_check_renews_at_thirty_days_remaining`, `HubTrust.test_startup_renews_an_overdue_certificate`) |
| HUB-02 | AC3 | `tests/cases/HUB-02.py` (`HubTrust.test_failed_renewal_warns_and_preserves_a_valid_certificate`) |
| HUB-02 | AC4 | `tests/cases/HUB-02.py` (`HubTrust.test_expired_endpoint_fails_tls_without_sending_credentials`, `HubTrust.test_only_the_installed_name_and_issuer_are_accepted`), `tests/live/HUB-02.py` (`main`) |
