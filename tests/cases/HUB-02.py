import ssl
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPResponse

from hub import Hub, docker, hold_database_lock, installation, native_arch, wait_until
from web import Client

STORY = "STORY:HUB-02"
DAY = 86400


def remaining(hub: Hub, now: int) -> float:
    with hub.connect() as connection:
        return ssl.cert_time_to_seconds(connection.getpeercert()["notAfter"]) - now


class HubTrust(unittest.TestCase):
    def test_manual_renewal_keeps_issuer_and_existing_connection(self) -> None:
        with installation(native_arch()) as hub:
            hub.init()
            hub.start()
            with hub.connect() as held:
                held.sendall(b"GET /login HTTP/1.1\r\nHost: localhost\r\n")
                replacement = hub.renew()
                held.sendall(b"Connection: close\r\n\r\n")
                with HTTPResponse(held) as response:
                    response.begin()
                    self.assertEqual(response.status, 200)
            self.assertEqual(hub.shell("cat /data/issuer.crt"), hub.issuer)
            hub.restart()
            self.assertEqual(hub.leaf_digest(), replacement)
            Client(hub).sign_in()

    def test_daily_check_renews_at_thirty_days_remaining(self) -> None:
        with installation(native_arch()) as hub:
            now = int(time.time())
            hub.init(now=now - 60 * DAY)
            hub.start(now=now - DAY)
            prior = hub.leaf_digest()
            self.assertEqual(remaining(hub, now - DAY), 31 * DAY)
            hub.set_time(now)
            wait_until(lambda: hub.leaf_digest() != prior, "Waiting for scheduled renewal")
            self.assertEqual(remaining(hub, now), 90 * DAY)
            Client(hub).request("/login").expect(200)

    def test_startup_renews_an_overdue_certificate(self) -> None:
        with installation(native_arch()) as hub:
            now = int(time.time())
            hub.init(now=now - 61 * DAY)
            hub.start(now=now)
            self.assertEqual(remaining(hub, now), 90 * DAY)

    def test_failed_renewal_warns_and_preserves_a_valid_certificate(self) -> None:
        with installation(native_arch()) as hub:
            now = int(time.time())
            hub.init(now=now - 61 * DAY)
            hub.start(now=now - 2 * DAY)
            prior = hub.leaf_digest()
            hub.stop()
            hub.start(now=now, fail_renew=True)
            self.assertEqual(hub.leaf_digest(), prior)
            client = Client(hub)
            client.sign_in()
            page = client.request("/").expect(200)
            warning = "certificate renewal failed"
            self.assertTrue(warning in hub.logs().lower())
            self.assertTrue(warning in page.text.lower())
            hub.console("hub", "renew", options=("-e", "CENDELE_TEST_FAIL_RENEW=1"), reject=True)
            self.assertEqual(hub.leaf_digest(), prior)
            self.assertTrue(Client(hub).request("/login").expect(200).csrf())

    def test_expired_endpoint_fails_tls_without_sending_credentials(self) -> None:
        with installation(native_arch()) as hub:
            now = int(time.time())
            hub.init(now=now - 91 * DAY)
            with self.assertRaises(ssl.SSLCertVerificationError) as failure:
                hub.start(now=now, fail_renew=True)
            self.assertEqual(failure.exception.verify_code, 10)

    def test_only_the_installed_name_and_issuer_are_accepted(self) -> None:
        arch = native_arch()
        with installation(arch) as other:
            other.init()
            for name in ("hub.test", "127.0.0.1", "::1"):
                with self.subTest(name=name), installation(arch) as hub:
                    hub.init(name=name)
                    hub.start()
                    with self.assertRaises(ssl.SSLCertVerificationError) as mismatch:
                        hub.connect(name="different.test")
                    self.assertEqual(mismatch.exception.verify_code, 62)
                    with self.assertRaises(ssl.SSLCertVerificationError):
                        hub.connect(trust=other.trust)

    def test_write_lock_rejects_a_hub_that_stopped_before_acknowledging_the_timer(self) -> None:
        with installation(native_arch()) as hub:
            hub.init()
            hub.start()
            docker("stop", "-t", "1", hub.server)
            with self.assertRaisesRegex(RuntimeError, "Hub did not pause scheduled maintenance"):
                with hold_database_lock(hub, "IMMEDIATE"):
                    self.fail("Write lock armed without a timer acknowledgement")

    def test_concurrent_database_lock_waits_for_renewal_login_and_startup(self) -> None:
        with installation(native_arch()) as hub:
            hub.init()
            hub.start()
            signed_in = Client(hub)
            signed_in.sign_in()
            before = hub.leaf_digest()
            with hold_database_lock(hub, "EXCLUSIVE") as lock:
                renew_cid = docker("run", "-d", *hub.common, hub.image, "hub", "renew")
                try:
                    lock.wait_for_contention()
                    lock.release()
                    wait_until(
                        lambda: docker("inspect", "-f", "{{.State.Status}}", renew_cid) == "exited",
                        "Waiting for hub renew to finish after lock release",
                    )
                    self.assertEqual(docker("inspect", "-f", "{{.State.ExitCode}}", renew_cid), "0")
                finally:
                    docker("rm", "-fv", renew_cid)
            wait_until(lambda: hub.leaf_digest() != before, "Serving the renewed certificate")
            with ThreadPoolExecutor(max_workers=2) as pool:
                with hold_database_lock(hub, "EXCLUSIVE") as lock:
                    with self.assertRaises(TimeoutError):
                        lock.wait_for_contention(timeout=0)
                    pending_read = pool.submit(signed_in.request, "/api/v1/snapshot")
                    lock.wait_for_contention()
                    self.assertFalse(pending_read.done())
                    lock.release()
                    pending_read.result().expect(200)
                visitor = Client(hub)
                csrf = visitor.request("/login").expect(200).csrf()
                with hold_database_lock(hub, "IMMEDIATE") as lock:
                    pending_login = pool.submit(
                        visitor.request, "/login", {"csrf": csrf, "password": hub.password}
                    )
                    lock.wait_for_contention()
                    self.assertFalse(pending_login.done())
                    lock.release()
                    pending_login.result().expect(303, "/")
                exhausted = Client(hub)
                csrf_exhausted = exhausted.request("/login").expect(200).csrf()
                with hold_database_lock(hub, "IMMEDIATE") as lock:
                    exhausted.request("/login", {"csrf": csrf_exhausted, "password": hub.password}).expect(503)
                    lock.wait_for_contention()
                    lock.release()
                exhausted.request("/login", {"csrf": csrf_exhausted, "password": hub.password}).expect(303, "/")
            hub.stop()
            with hold_database_lock(hub, "EXCLUSIVE") as lock:
                cid = docker("run", "-d", *hub.common, "-p", "127.0.0.1::8443", hub.image, "hub", "serve")
                hub.server = cid
                hub.network = cid
                lock.wait_for_contention()
                lock.release()
                hub.wait_ready()
            Client(hub).sign_in()

    def test_busy_budget_recovers_under_steady_traffic_after_exhaustion(self) -> None:
        with installation(native_arch()) as hub:
            hub.init()
            hub.start()
            signed_in = Client(hub)
            signed_in.sign_in()
            visitor = Client(hub)
            csrf = visitor.request("/login").expect(200).csrf()
            with hold_database_lock(hub, "IMMEDIATE") as lock:
                visitor.request("/login", {"csrf": csrf, "password": hub.password}).expect(503)
                lock.wait_for_contention()
                lock.release()
            stop_traffic = threading.Event()
            traffic_errors: list[Exception] = []

            def steady_traffic() -> None:
                reader = Client(hub)
                while not stop_traffic.is_set():
                    try:
                        reader.request("/assets/base.css").expect(200)
                    except Exception as exc:
                        traffic_errors.append(exc)
                        return
                    stop_traffic.wait(0.03)

            driver = threading.Thread(target=steady_traffic, daemon=True)
            driver.start()
            try:
                time.sleep(2.0)
                with ThreadPoolExecutor(max_workers=1) as pool:
                    with hold_database_lock(hub, "EXCLUSIVE") as lock:
                        stop_traffic.set()
                        pending = pool.submit(signed_in.request, "/api/v1/snapshot")
                        lock.wait_for_contention()
                        self.assertFalse(pending.done())
                        lock.release()
                        pending.result().expect(200)
                driver.join(timeout=5)
                self.assertEqual(traffic_errors, [])
            finally:
                stop_traffic.set()
                driver.join(timeout=5)


if __name__ == "__main__":
    print(f"{STORY} verified TLS on linux/{native_arch()}")
    unittest.main(verbosity=2)
