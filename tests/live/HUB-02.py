from pathlib import Path

from chromium import UntrustedCertificate, dashboard
from hub import installation, native_arch, wait_until

STORY = "STORY:HUB-02"
OUTPUT = Path(".artifacts/HUB-02")


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    arch = native_arch()
    with installation(arch) as hub:
        hub.init()
        with dashboard(hub) as browser:
            browser.command("/goog/cdp/execute", {"cmd": "Network.enable", "params": {}})
            browser.sign_in(hub)
            before = browser.verified_chain(hub)
            if browser.leaf_digest() != before["leaf_sha256"]:
                raise AssertionError("Browser did not receive the initial certificate")
            hub.renew()
            after = browser.verified_chain(hub)
            if before["issuer_sha256"] != after["issuer_sha256"] or before["leaf_sha256"] == after["leaf_sha256"]:
                raise AssertionError("Expected only the serving certificate to change")
            browser.visit()
            if not browser.visible("Sign out"):
                raise AssertionError("Renewal interrupted the administrator session")
            hub.restart()
            browser.visit()
            if not browser.visible("Sign out") or browser.leaf_digest() != after["leaf_sha256"]:
                raise AssertionError("Trusted browser could not reopen after renewal")
            browser.screenshot(OUTPUT / "renewed.png")
            hub.stop()
            with installation(arch) as replacement:
                replacement.init()
                replacement.start(network=browser.container)
                if replacement.issuer_digest() == before["issuer_sha256"]:
                    raise AssertionError("Expected a new issuer on a different volume")
                try:
                    browser.visit()
                except UntrustedCertificate:
                    pass
                warning = "NET::ERR_CERT_AUTHORITY_INVALID"
                wait_until(lambda: browser.visible(warning), "Waiting for Chromium to reject the issuer")
                browser.screenshot(OUTPUT / "warning.png")
                browser.record(hub, OUTPUT, story=STORY, before=before, renewed=after,
                               signed_in_after_renewal=True, browser_received_new_leaf_after_restart=True,
                               replacement_issuer_sha256=replacement.issuer_digest(), warning=warning)


if __name__ == "__main__":
    main()
