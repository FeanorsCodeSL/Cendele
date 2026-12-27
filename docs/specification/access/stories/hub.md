# Private dashboard

The [Hub](../README.md) lets one administrator open the dashboard from a trusted browser.

## User Stories

### Sign-in and trust

#### HUB-01 — Open my dashboard

As the administrator, I want to open Cendelë on my private network whether the Hub runs on TrueNAS or on a Spark, so I can monitor all three machines from any browser I trust.

- Setup lets me choose a password once. After a restart I can still open the dashboard.
- Signing out prevents the next visitor from opening the protected page.
- Incorrect passwords, too many attempts and requests from other sites fail.

#### HUB-02 — Keep the same trusted Hub

As the administrator, I want routine certificate renewal to preserve trusted connections and a change of Hub identity to stop them, so I can tell a renewal from an unexpected replacement.

- A renewed certificate keeps my trusted browser connected to the same Hub.
- A failed renewal warns me while the current certificate works.
- An expired certificate, a different issuer or the wrong address prevents a trusted connection.

## Test contract

| Story | Automated | Browser |
|---|---|---|
| HUB-01 | [Setup, session and rejection checks](../../../../tests/cases/HUB-01.py) | [Sign in, restart, sign out](../../../../tests/live/HUB-01.py) |
| HUB-02 | [Renewal boundaries and identity failures](../../../../tests/cases/HUB-02.py) | [Renewal and replacement warning](../../../../tests/live/HUB-02.py) |
