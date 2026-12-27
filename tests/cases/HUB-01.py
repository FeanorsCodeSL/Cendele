import secrets
import time
import unittest

from hub import Hub, installation
from web import Client

STORY = "STORY:HUB-01"
ARCHITECTURES = ("amd64", "arm64")
SESSION = "__Host-cendele"


class DashboardAccess(unittest.TestCase):
    def test_setup_restart_and_sign_out(self) -> None:
        for arch in ARCHITECTURES:
            with self.subTest(arch=arch), installation(arch) as hub:
                hub.console("hub", "init", "--name", "localhost", stdin="\n", reject=True)
                hub.init()
                hub.console("hub", "init", "--name", "localhost",
                            stdin=secrets.token_urlsafe(27) + "\n", reject=True)
                modes = hub.shell("stat -c %a /data /data/issuer.key /data/active.pem /data/hub.db")
                for mode in modes.splitlines():
                    self.assertEqual(int(mode, 8) & 0o077, 0)
                hub.start()
                self.check_session(hub)
                print(f"{STORY} linux/{arch} sign-in, restart and sign-out verified")

    def check_session(self, hub: Hub) -> None:
        client = Client(hub)
        client.request("/").expect(303, "/login")
        client.request("/api/v1/snapshot").expect(401)
        client.request("/logout", {}).expect(401)
        client.request("/login", host="other.invalid").expect(403)
        sign_in = client.request("/login").expect(200)
        fields = {"password": hub.password, "csrf": sign_in.csrf()}
        for origin in ("", "null", "https://other.invalid", f"http://localhost:{hub.port}",
                       f"https://localhost:{hub.port + 1}"):
            client.request("/login", fields, origin=origin).expect(403)
        client.request("/login", {**fields, "csrf": "forged"}).expect(403)
        Client(hub).request("/login", fields).expect(403)
        client.request("/").expect(303, "/login")

        login = client.request("/login", fields).expect(303, "/")
        session = login.cookies()[SESSION]
        self.assertTrue(session.value and session["secure"] and session["httponly"])
        self.assertIn(session["samesite"].lower(), ("strict", "lax"))
        self.assertEqual(session["path"], "/")
        self.assertFalse(session["domain"])
        page = client.request("/").expect(200)
        self.assertIn("no-store", page.headers.get("Cache-Control", "").lower())
        self.assertTrue("No Sparks connected" in page.text)
        self.assertFalse(hub.password in page.text or session.value in page.text)

        hub.restart()
        page = client.request("/").expect(200)
        logout = {"csrf": page.csrf()}
        client.request("/logout").expect(405)
        client.request("/logout", logout, origin="https://other.invalid").expect(403)
        client.request("/logout", {}).expect(403)
        client.request("/logout", {"csrf": "forged"}).expect(403)
        client.request("/").expect(200)
        client.request("/logout", logout).expect(303, "/login")
        client.request("/").expect(303, "/login")
        client.cookies[SESSION] = session.value
        client.request("/").expect(303, "/login")
        logs = hub.logs()
        self.assertFalse(any(value in logs for value in (hub.password, session.value, page.csrf())))

    def test_five_failures_per_minute_and_twelve_hour_session(self) -> None:
        for arch in ARCHITECTURES:
            with self.subTest(arch=arch), installation(arch) as hub:
                now = int(time.time())
                hub.init(now=now)
                hub.start(now=now)
                client = Client(hub)
                token = client.request("/login").expect(200).csrf()
                for _ in range(5):
                    client.request("/login", {"csrf": token, "password": "incorrect-password"}).expect(401)
                client.request("/").expect(303, "/login")
                hub.set_time(now + 59)
                fresh = Client(hub)
                token = fresh.request("/login").expect(200).csrf()
                fresh.request("/login", {"csrf": token, "password": hub.password}).expect(429)
                signed_in = now + 60
                hub.set_time(signed_in)
                client.sign_in()
                hub.set_time(signed_in + 12 * 3600 - 1)
                client.request("/").expect(200)
                hub.set_time(signed_in + 12 * 3600)
                client.request("/").expect(303, "/login")

    def test_incomplete_or_corrupt_installation_stays_closed(self) -> None:
        for arch in ARCHITECTURES:
            with self.subTest(arch=arch), installation(arch) as hub:
                hub.expect_refused_start()
                hub.init()
                hub.shell("mv /data/hub.db /data/saved.db")
                hub.expect_refused_start()
                hub.console("hub", "init", "--name", "localhost", stdin=hub.password + "\n", reject=True)
                hub.shell("umask 077 && printf corrupt > /data/hub.db")
                hub.expect_refused_start()
                hub.shell("mv /data/saved.db /data/hub.db && mv /data/issuer.key /data/saved.key")
                hub.expect_refused_start()


if __name__ == "__main__":
    unittest.main(verbosity=2)
