# Access
[System specification](../README.md)

## What it owns

The Hub executable, console setup, HTTPS identity, administrator sign-in, session lifetime and protected page shell.

## How it behaves

[Hub trust and sessions](hub.md) defines the sequence from an empty state volume to an authenticated page.

## Where to change it

Change the command dispatcher in `src/access/main.blood`, the policy in `session.blood` and `trust.blood`, and the protected shell in `dashboard.blood`. The native boundary is in `src/access/native/`. The [engineering conventions](../engineering/README.md) define build composition.

## Source and verification

[Access sources](../../../src/access/package.blood) and [container definition](../../../deploy/hub/Dockerfile) implement the [Hub contract](stories/hub.md). See the [verification playbook](../../agents/verify.md) for executable checks.

## Outcomes to preserve

A foreign site cannot sign an administrator in or out. An invalid identity blocks service. A routine renewal preserves the issuer, trusted browser access and stored session verifiers.

## Surface

| Entry | Result |
|---|---|
| `cendele hub init --name HOST` | Read a password privately, initialize once and print the public issuer location and SHA-256 fingerprint |
| `cendele hub serve` | Open validated state and serve HTTPS on port 8443 |
| `cendele hub renew` | Publish a validated serving certificate for the same host |
| `GET /login`, `GET /assets/base.css` | Show the sign-in form and public style sheet |
| `POST /login`, `POST /logout` | Start or revoke the browser session |
| `GET /`, `GET /assets/{file}` | Return the authenticated overview and local assets |

## Architectural decisions

- [Keep a local issuer and one administrator](../../adr/0001-local-hub-trust.md)

## Topics

- [Hub trust and sessions](hub.md)
- [Browser requests and sessions](sessions.md): HTTP dispatch, origin and CSRF protection, sign-in rate limits, and session cookies.
- [Hub product contract](stories/hub.md)
