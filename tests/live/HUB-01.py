from pathlib import Path

from chromium import dashboard
from hub import installation, native_arch

STORY = "STORY:HUB-01"
OUTPUT = Path(".artifacts/HUB-01")


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with installation(native_arch()) as hub:
        hub.init()
        with dashboard(hub) as browser:
            browser.sign_in(hub)
            if not browser.visible("No Sparks connected"):
                raise AssertionError("Expected the empty dashboard")
            browser.screenshot(OUTPUT / "dashboard.png")
            hub.restart()
            browser.visit()
            if not browser.visible("No Sparks connected") or not browser.visible("Sign out"):
                raise AssertionError("Session did not survive the Hub restart")
            browser.click('form[action="/logout"] button')
            browser.expect_login()
            browser.visit()
            browser.expect_login()
            browser.screenshot(OUTPUT / "signed-out.png")
            browser.record(hub, OUTPUT, story=STORY, empty_dashboard=True,
                           retained_session_after_restart=True, login_required_after_logout=True)


if __name__ == "__main__":
    main()
