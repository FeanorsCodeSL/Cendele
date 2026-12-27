# Verification playbook

Use these commands at the repository root for deterministic checks and independent live proof.

## Prerequisites and environment setup/teardown

Use Git, Python 3.11+, Docker with Linux containers, the Compose plugin and buildx. Enable emulation for the other Linux architecture. The initial build downloads Ubuntu packages, a checksum-verified Blood archive and the live Chromium image. Test containers use random loopback ports and disposable volumes. The runners remove their containers and volumes, retaining Docker build cache and local evidence under `.artifacts/<ID>/`. Use a checkout on local storage.

## Fast per-ticket / per-bug live checks

- `python scripts/live.py HUB-01` opens the production Hub in Chromium with an isolated trust store, signs in, restarts the server and signs out. Inspect the dashboard and signed-out images and the redacted evidence.
- `python scripts/live.py HUB-02` exercises serving certificate renewal and a replacement issuer. Check the fingerprints and Chromium warning capture. Do not bypass an interstitial.
- `python scripts/live.py all` runs every delivered browser journey. Repeat the deployment checks on authorized physical hosts before claiming compatibility on those machines.

## Human-gated full sweeps

Changes to live machines and full Tengwar cluster sweeps require direct user authorization. A local architecture check verifies an image and a process, without establishing hardware compatibility.

## Gate 1 deterministic checks reference

- `python scripts/check.py HUB-01` verifies console setup, private state, authentication and sign-out on amd64 and arm64.
- `python scripts/check.py HUB-02` exercises the certificate clock, renewal failures and identity checks.
- `python scripts/check.py all` selects all contracted cases. Each run checks documentation, validates Compose, stages sources, runs Blood check and native tests, builds the executable and runs the selected cases. Docker may reuse an identical build layer.
- `python scripts/docs/check_knowledge_base.py` runs the documentation check alone.
