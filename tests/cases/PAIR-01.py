import html
import json
import re
import secrets
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import datetime
from http.client import HTTPResponse
from threading import Barrier
from typing import Iterator

from agents import (
    NEW_SPARK, PAIR, REPORTS, SESSION, SNAPSHOT, api, issue_code, native_agent,
    pair, readings, report, snapshot,
)
from chromium import IMAGE
from hub import Hub, docker, hold_database_lock, installation, native_arch, wait_until
from web import Client, Reply

STORY = "STORY:PAIR-01"
CANCEL = "/sparks/cancel"
LIMIT = 64 * 1024


class Registration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.hub = cls.enterClassContext(installation(native_arch()))
        cls.now = int(time.time())
        cls.hub.init(now=cls.now)
        cls.hub.start(now=cls.now)

    def setUp(self) -> None:
        type(self).now += 900
        self.hub.set_time(self.now)
        self.admin = Client(self.hub)
        self.admin.sign_in()

    def row(self, name: str) -> dict:
        entries = [item for item in snapshot(self.admin)["agents"] if item["name"] == name]
        self.assertEqual(len(entries), 1)
        return entries[0]

    def test_only_admin_can_issue_or_cancel_and_names_are_escaped(self) -> None:
        anonymous = Client(self.hub)
        anonymous.request(NEW_SPARK).expect(303, "/login")
        anonymous.request(SNAPSHOT).expect(401)
        token = self.admin.request(NEW_SPARK).expect(200).csrf()
        fields = {"name": "Pending", "csrf": token}
        anonymous.request(NEW_SPARK, fields).expect(401)
        self.admin.request(NEW_SPARK, fields, origin="https://other.invalid").expect(403)
        self.admin.request(NEW_SPARK, {"name": "Pending"}).expect(403)
        self.admin.request(NEW_SPARK, {**fields, "name": ""}).expect(400)
        pending = issue_code(self.admin, "Pending")
        self.admin.request(NEW_SPARK, {**fields, "name": "pending"}).expect(409)
        page = self.admin.request(NEW_SPARK).expect(200)
        self.assertFalse(pending in page.text)
        match = re.search(r'name="id" value="([0-9a-f]{64})"', page.text)
        self.assertTrue(match, "Pending code does not have a cancellation action")
        cancel = {"id": match[1], "csrf": page.csrf()}
        anonymous.request(CANCEL, cancel).expect(401)
        self.admin.request(CANCEL, {"id": match[1]}).expect(403)
        self.admin.request(CANCEL, cancel).expect(303)
        api(self.hub, PAIR, {"code": pending}).expect(401)
        self.assertFalse("Pending" in self.admin.request(NEW_SPARK).expect(200).text)

        name = 'East <GPU> & "A"'
        code = issue_code(self.admin, name)
        agent = pair(self.hub, code)
        self.admin.request(NEW_SPARK, {**fields, "name": name}).expect(409)
        self.assertEqual(self.row(name)["id"], agent.id)
        detail = f"/sparks/{agent.id}"
        anonymous.request(detail).expect(303, "/login")
        anonymous.request(SNAPSHOT, token=agent.token).expect(401)
        for route in ("/", detail):
            page = self.admin.request(route).expect(200)
            self.assertTrue(name in html.unescape(page.text))
            self.assertFalse("<GPU>" in page.text)
            self.assertFalse(code in page.text or agent.token in page.text)
        logs = self.hub.logs()
        self.assertFalse(any(value in logs for value in (code, pending, agent.token)))

    def test_codes_expire_at_ten_minutes_and_attempts_reset_at_one_minute(self) -> None:
        valid = issue_code(self.admin, "Just in time")
        late = issue_code(self.admin, "Too late")
        self.hub.set_time(self.now + 599)
        pair(self.hub, valid)
        self.hub.set_time(self.now + 600)
        expired = api(self.hub, PAIR, {"code": late}).expect(401)
        self.assertFalse("Too late" in self.admin.request(NEW_SPARK).expect(200).text)
        new_code = issue_code(self.admin, "Too late")
        for code in (valid, secrets.token_hex(16), "", secrets.token_hex(16)):
            rejection = api(self.hub, PAIR, {"code": code}).expect(401)
            self.assertTrue(expired.text == rejection.text, "Different failure disclosed code state")
        self.hub.set_time(self.now + 659)
        api(self.hub, PAIR, {"code": new_code}).expect(429)
        Client(self.hub).sign_in()
        self.hub.set_time(self.now + 660)
        pair(self.hub, new_code)

    def test_uppercase_pairing_code_redeems_cleanly(self) -> None:
        code = issue_code(self.admin, "Uppercase Spark")
        credential = pair(self.hub, code.upper())
        self.assertEqual(self.row("Uppercase Spark")["id"], credential.id)
        api(self.hub, SESSION, {}, credential.token).expect(201)
        mixed = issue_code(self.admin, "Mixed Case Spark")
        mixed_code = mixed[:16].upper() + mixed[16:].lower()
        reused = api(self.hub, PAIR, {"code": code.upper()}).expect(401)
        for bad in (mixed[:-1].upper(), mixed[:-1].upper() + "G", mixed + "0"):
            rejection = api(self.hub, PAIR, {"code": bad}).expect(401)
            self.assertEqual(rejection.text, reused.text)
        second = pair(self.hub, mixed_code)
        self.assertEqual(self.row("Mixed Case Spark")["id"], second.id)
        api(self.hub, SESSION, {}, second.token).expect(201)

    def test_pairing_command_includes_default_https_port(self) -> None:
        csrf = self.admin.request(NEW_SPARK).expect(200).csrf()
        fingerprint = self.hub.issuer_digest()
        bare = self.admin.request(
            NEW_SPARK, {"name": "Port443Bare", "csrf": csrf}, host=self.hub.name
        ).expect(200)
        self.assertIn(
            f"<code>cendele agent pair --hub https://{self.hub.name}:443 --fingerprint {fingerprint}</code>",
            bare.text,
        )
        explicit_443 = self.admin.request(
            NEW_SPARK, {"name": "Port443Explicit", "csrf": csrf}, host=f"{self.hub.name}:443"
        ).expect(200)
        self.assertIn(
            f"<code>cendele agent pair --hub https://{self.hub.name}:443 --fingerprint {fingerprint}</code>",
            explicit_443.text,
        )
        custom = self.admin.request(
            NEW_SPARK, {"name": "PortCustom", "csrf": csrf}, host=f"{self.hub.name}:{self.hub.port}"
        ).expect(200)
        self.assertIn(
            f"<code>cendele agent pair --hub https://{self.hub.name}:{self.hub.port} --fingerprint {fingerprint}</code>",
            custom.text,
        )

    def test_pairing_waits_through_brief_database_lock(self) -> None:
        csrf = self.admin.request(NEW_SPARK).expect(200).csrf()
        with ThreadPoolExecutor(max_workers=2) as pool:
            with hold_database_lock(self.hub, "IMMEDIATE") as lock:
                pending_issue = pool.submit(
                    self.admin.request, NEW_SPARK, {"name": "BusyLockSpark", "csrf": csrf}
                )
                lock.wait_for_contention()
                self.assertFalse(pending_issue.done())
                lock.release()
                reply = pending_issue.result().expect(200)
            code = re.search(r'<code id="pair-code">([0-9a-f]{32})</code>', reply.text)
            self.assertIsNotNone(code)
            with hold_database_lock(self.hub, "IMMEDIATE") as lock:
                pending_pair = pool.submit(pair, self.hub, code[1])
                lock.wait_for_contention()
                self.assertFalse(pending_pair.done())
                lock.release()
                credential = pending_pair.result()
            self.assertEqual(self.row("BusyLockSpark")["id"], credential.id)
            reader = Client(self.hub)
            reader.sign_in()
            csrf_blocked = self.admin.request(NEW_SPARK).expect(200).csrf()
            with hold_database_lock(self.hub, "IMMEDIATE") as lock:
                blocked_write = pool.submit(
                    self.admin.request, NEW_SPARK, {"name": "ExhaustedLockSpark", "csrf": csrf_blocked}
                )
                lock.wait_for_contention()
                self.assertFalse(blocked_write.done())
                read_start = time.monotonic()
                reader.request(SNAPSHOT).expect(200)
                read_elapsed = time.monotonic() - read_start
                self.assertLess(read_elapsed, 2.8)
                blocked_write.result().expect(503)
                lock.release()
            self.admin.request(NEW_SPARK, {"name": "ExhaustedLockSpark", "csrf": csrf_blocked}).expect(200)

    def test_two_simultaneous_uses_have_one_winner(self) -> None:
        name = "Shared code"
        code = issue_code(self.admin, name)
        barrier = Barrier(2, timeout=5)

        def redeem() -> Reply:
            barrier.wait()
            return api(self.hub, PAIR, {"code": code})

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = [pool.submit(redeem) for _ in range(2)]
            replies = [future.result() for future in outcomes]
        self.assertEqual(sorted(reply.status for reply in replies), [201, 401])
        winner = next(json.loads(reply.text) for reply in replies if reply.status == 201)
        self.assertEqual(self.row(name)["id"], winner["id"])
        api(self.hub, SESSION, {}, winner["token"]).expect(201)

    def test_lost_reply_and_replacement_keep_identity_and_revoke_the_old_credential(self) -> None:
        name = "Lost reply"
        code = issue_code(self.admin, name)
        body = json.dumps({"code": code}).encode()
        with self.hub.connect() as connection:
            connection.sendall(
                f"POST {PAIR} HTTP/1.1\r\nHost: localhost:{self.hub.port}\r\n"
                f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body
            )
            with HTTPResponse(connection) as response:
                response.begin()
                self.assertEqual(response.status, 201)
        api(self.hub, PAIR, {"code": code}).expect(401)
        identity = self.row(name)["id"]
        recovered = pair(self.hub, issue_code(self.admin, name, identity))
        self.assertEqual(recovered.id, identity)
        generation = recovered.session(self.hub)
        replacement = issue_code(self.admin, name, identity)
        recovered.send(self.hub, report(generation, 1)).expect(204)
        current = pair(self.hub, replacement)
        self.assertEqual(current.id, identity)
        self.assertFalse(recovered.token == current.token)
        api(self.hub, SESSION, {}, recovered.token).expect(401)
        recovered.send(self.hub, report(generation, 2)).expect(401)
        api(self.hub, PAIR, {"code": replacement}).expect(401)
        current.send(self.hub, report(current.session(self.hub), 1)).expect(204)
        self.assertEqual(self.row(name)["id"], identity)

    def test_rejected_reports_cannot_update_or_advance_either_machine(self) -> None:
        name = "Ingest"
        agent = pair(self.hub, issue_code(self.admin, name))
        other = pair(self.hub, issue_code(self.admin, "Peer"))
        generation = agent.session(self.hub)
        first = report(generation, 1)
        agent.send(self.hub, first).expect(204)
        self.assertEqual(self.row(name)["latest"], first)
        next_report = report(generation, 2, measurements={"memory_available": 0, "memory_total": 1})
        self.hub.set_time(self.now + 1)
        api(self.hub, SESSION, {}, secrets.token_hex(32)).expect(401)
        api(self.hub, REPORTS, next_report, secrets.token_hex(32)).expect(401)
        self.admin.request(REPORTS, json.dumps(next_report).encode()).expect(401)
        conflict = other.send(self.hub, next_report).expect(409)
        self.assertEqual(json.loads(conflict.text)["error"], "session")
        self.assertIsNone(self.row("Peer")["latest"])
        for field in ("sequence", "tick"):
            repeated = agent.send(self.hub, {**next_report, field: 1}).expect(409)
            self.assertEqual(json.loads(repeated.text)["error"], "sequence")
        for malformed in (
            b"{", b'{"version":1}\x00', json.dumps(next_report).encode() + b"{}",
            {**next_report, "sequence": "2"}, {**next_report, "measurements": []},
            {**next_report, "measurements": {"memory_available": -1}},
            {**next_report, "measurements": {"memory_total": 2**53, "memory_available": 1024}},
            {**next_report, "measurements": {"memory_available": 2**53}},
            {**next_report, "services": [{
                "endpoint": "127.0.0.1:8000", "generation": "run-1", "names": [],
                "engines": [], "available": False, "missing_seconds": 2**53,
            }]},
            {**next_report, "peers": [{}] * 33}, {**next_report, "services": [{}] * 9},
        ):
            agent.send(self.hub, malformed).expect(400)
        agent.send(self.hub, {**next_report, "version": 2}).expect(422)
        encoded = json.dumps({**next_report, "future": ""}).encode()
        full = json.dumps({**next_report, "future": "x" * (LIMIT - len(encoded))}).encode()
        self.assertEqual(len(full), LIMIT)
        agent.send(self.hub, full + b" ").expect(413)
        self.assertEqual(self.row(name)["latest"], first)
        agent.send(self.hub, full).expect(204)
        self.assertEqual(self.row(name)["latest"], next_report)
        fresh = agent.session(self.hub)
        self.assertNotEqual(fresh, generation)
        stale = agent.send(self.hub, report(generation, 3)).expect(409)
        self.assertEqual(json.loads(stale.text)["error"], "session")
        self.assertEqual(self.row(name)["latest"], next_report)
        agent.send(self.hub, report(fresh, 1)).expect(204)
        self.assertEqual(self.row(name)["latest"], report(fresh, 1))
        self.hub.set_time(self.now + 2)
        boundary = report(
            fresh, 2,
            measurements={"memory_total": 2**53 - 1, "memory_available": 2**53 - 1},
            services=[{
                "endpoint": "127.0.0.1:8000", "generation": "run-1", "names": [],
                "engines": [], "available": False, "missing_seconds": 2**53 - 1,
            }],
        )
        agent.send(self.hub, boundary).expect(204)
        self.assertEqual(self.row(name)["latest"], boundary)

    def test_only_disjoint_bounded_stop_markers_survive_admission(self) -> None:
        name = "Service stops"
        agent = pair(self.hub, issue_code(self.admin, name))
        generation = agent.session(self.hub)
        service = {"endpoint": "127.0.0.1:8000", "generation": "run-1", "names": [],
                   "engines": [], "available": False, "missing_seconds": 90}
        legacy = report(generation, 1, services=[service])
        agent.send(self.hub, legacy).expect(204)
        self.assertEqual(self.row(name)["latest"], legacy)
        stops = [f"[::1]:{port}" for port in range(8100, 8108)]
        next_report = report(generation, 2, services=[service])
        for invalid in ("port", [42], [""], ["a/b"], ["x" * 97], [service["endpoint"]], stops[:1] * 2, stops):
            with self.subTest(stopped=invalid):
                agent.send(self.hub, {**next_report, "stopped": invalid}).expect(400)
        self.assertEqual(self.row(name)["latest"], legacy)
        accepted = {**next_report, "stopped": stops[:7]}
        self.hub.set_time(self.now + 1)
        agent.send(self.hub, accepted).expect(204)
        current = self.row(name)
        self.assertEqual(current["latest"], accepted)
        self.assertEqual(current["points"][-1]["observation"], accepted)
        self.hub.set_time(self.now + 2)
        cleared = report(generation, 3)
        agent.send(self.hub, {**cleared, "stopped": []}).expect(204)
        self.assertEqual(self.row(name)["latest"], cleared)

    def test_restart_retains_credentials_but_forgets_reports_and_sessions(self) -> None:
        name = "Persistent"
        agent = pair(self.hub, issue_code(self.admin, name))
        generation = agent.session(self.hub)
        agent.send(self.hub, report(generation, 1)).expect(204)
        self.hub.restart()
        self.assertEqual(self.row(name)["id"], agent.id)
        self.assertIsNone(self.row(name)["latest"])
        lost = agent.send(self.hub, report(generation, 2)).expect(409)
        self.assertEqual(json.loads(lost.text)["error"], "session")
        fresh = agent.session(self.hub)
        self.assertNotEqual(generation, fresh)
        agent.send(self.hub, report(fresh, 1)).expect(204)
        self.assertEqual(self.row(name)["latest"], report(fresh, 1))

    def test_initial_render_distinguishes_tiny_nonzero_memory_from_zero(self) -> None:
        tiny = pair(self.hub, issue_code(self.admin, "Tiny Memory"))
        zero = pair(self.hub, issue_code(self.admin, "Zero Memory"))
        tiny.send(self.hub, report(
            tiny.session(self.hub), 1,
            measurements={"memory_total": 1 << 30, "memory_available": 5368709},
        )).expect(204)
        zero.send(self.hub, report(
            zero.session(self.hub), 1,
            measurements={"memory_total": 1 << 30, "memory_available": 0},
        )).expect(204)
        overview = self.admin.request("/").expect(200).text
        for agent, expected in ((tiny, "&lt;0.01 GiB"), (zero, "0 GiB")):
            detail = self.admin.request(f"/sparks/{agent.id}").expect(200).text
            for page in (overview, detail):
                match = re.search(
                    rf'data-agent="{agent.id}".*?<strong data-memory>([^<]+)</strong>',
                    page, re.S,
                )
                self.assertIsNotNone(match)
                self.assertEqual(match[1], expected)


class NativeService(unittest.TestCase):
    def test_three_local_agents_reconnect_with_private_state_and_real_memory(self) -> None:
        with installation(native_arch()) as hub, ExitStack() as stack:
            hub.init()
            hub.start()
            admin = Client(hub)
            admin.sign_in()
            names = ["Local Hub", "Compute", "Storage"]
            agents = [stack.enter_context(native_agent(hub.network)) for _ in names]
            for index, (agent, name) in enumerate(zip(agents, names)):
                code = issue_code(admin, name)
                agent.pair(code.upper() if index == 1 else code, hub.issuer_digest())
                agent.start()
            before = readings(lambda: snapshot(admin), names)
            first = agents[0]
            state = docker("exec", first.container, "sh", "-ec",
                           "stat -c '%u:%a' /var/lib/cendele /var/lib/cendele/*").splitlines()
            self.assertEqual(state[0], "10501:700")
            self.assertGreater(len(state), 1)
            self.assertTrue(all(mode == "10501:600" for mode in state[1:]))
            memory = docker("exec", first.container, "cat", "/proc/meminfo")
            total = int(re.search(r"MemTotal:\s+([0-9]+) kB", memory)[1]) * 1024
            self.assertEqual(before[names[0]]["latest"]["measurements"]["memory_total"], total)
            first.stop()
            hub.renew()
            first.start()
            after = readings(lambda: snapshot(admin), names, before, restarted=names[0])
            identity = after[names[0]]["id"]
            pair(hub, issue_code(admin, names[0], identity))
            wait_until(lambda: docker("inspect", "-f", "{{.State.Status}}", first.container) == "exited",
                       "Revoked agent must stop")
            self.assertEqual(docker("inspect", "-f", "{{.State.ExitCode}}", first.container), "1")
            self.assertTrue("pair again" in first.logs().lower())

    def test_agent_sends_no_http_data_before_verifying_the_issuer_and_host(self) -> None:
        with installation(native_arch()) as hub:
            hub.init()
            with receiver(hub) as server, native_agent(server) as agent:
                code = secrets.token_hex(16)
                for pin, host in ((secrets.token_hex(32), "localhost"), (hub.issuer_digest(), "127.0.0.1")):
                    before = docker("logs", server).splitlines().count("connected")
                    agent.pair(code, pin, origin=f"https://{host}:8443", reject=True)
                    events = docker("logs", server).splitlines()
                    self.assertGreater(events.count("connected"), before)
                    self.assertNotIn("request", events)
                agent.pair(code, hub.issuer_digest(), reject=True)
                self.assertEqual(docker("logs", server).splitlines().count("request"), 1)

    def test_agent_sends_no_http_data_to_an_expired_endpoint(self) -> None:
        with installation(native_arch()) as hub:
            hub.init(now=int(time.time()) - 91 * 86400)
            with receiver(hub) as server, native_agent(server) as agent:
                agent.pair(secrets.token_hex(16), hub.issuer_digest(), reject=True)
                self.assertNotIn("request", docker("logs", server))

    def test_native_agent_replacement_handles_lock_over_one_second_and_timeout_exhaustion(self) -> None:
        with installation(native_arch()) as hub:
            hub.init()
            hub.start()
            admin = Client(hub)
            admin.sign_in()
            with native_agent(hub.server) as agent, ThreadPoolExecutor(max_workers=4) as pool:
                agent.pair(issue_code(admin, "Contended Spark"), hub.issuer_digest())
                agent.start()
                initial = readings(lambda: snapshot(admin), ["Contended Spark"])
                identity = initial["Contended Spark"]["id"]
                agent.stop()
                replacement = issue_code(admin, "Contended Spark", identity)
                pair_cid = docker(
                    "create", "-i", *agent.options, agent.image, "agent", "pair",
                    "--hub", "https://localhost:8443", "--fingerprint", hub.issuer_digest(),
                )
                try:
                    with hold_database_lock(hub, "IMMEDIATE", minimum_wait=1.15) as lock:
                        pending = pool.submit(docker, "start", "-ai", pair_cid, stdin=replacement + "\n")
                        lock.wait_for_contention()
                        lock.release()
                        pending.result()
                    self.assertNotIn(replacement, docker("logs", pair_cid))
                finally:
                    docker("rm", "-fv", pair_cid)
                agent.start()
                replaced = readings(lambda: snapshot(admin), ["Contended Spark"], initial, restarted="Contended Spark")
                self.assertEqual(replaced["Contended Spark"]["id"], identity)
                agent.stop()
                hub.restart()
                admin = Client(hub)
                admin.sign_in()
                reader = Client(hub)
                reader.sign_in()
                queued_a = issue_code(admin, "Queued Spark A")
                queued_b = issue_code(admin, "Queued Spark B")
                second = issue_code(admin, "Contended Spark", identity)
                queued_cid = docker(
                    "create", "-i", *agent.options, agent.image, "agent", "pair",
                    "--hub", "https://localhost:8443", "--fingerprint", hub.issuer_digest(),
                )
                try:
                    with hold_database_lock(hub, "IMMEDIATE") as lock:
                        writer_a = pool.submit(api, hub, PAIR, {"code": queued_a})
                        lock.wait_for_contention()
                        writer_b = pool.submit(api, hub, PAIR, {"code": queued_b})
                        queued_agent = pool.submit(
                            docker, "start", "-ai", queued_cid, stdin=second + "\n", reject=True
                        )
                        read_start = time.monotonic()
                        reader.request(SNAPSHOT).expect(200)
                        read_elapsed = time.monotonic() - read_start
                        self.assertLess(read_elapsed, 2.8)
                        writer_a.result().expect(503)
                        writer_b.result().expect(503)
                        queued_agent.result()
                        times = docker("inspect", "-f", "{{.State.StartedAt}} {{.State.FinishedAt}}", queued_cid)
                        started, finished = map(datetime.fromisoformat, times.split())
                        self.assertGreater(finished, started)
                        self.assertLess((finished - started).total_seconds(), 3.5)
                        self.assertIn("no confirmation from the hub", docker("logs", queued_cid).lower())
                        lock.release()
                finally:
                    docker("rm", "-fv", queued_cid)
                agent.start()
                preserved = readings(lambda: snapshot(admin), ["Contended Spark"], replaced, restarted="Contended Spark")
                self.assertEqual(preserved["Contended Spark"]["id"], identity)
                agent.stop()
                agent.pair(second, hub.issuer_digest())
                agent.start()
                recovered = readings(lambda: snapshot(admin), ["Contended Spark"], preserved, restarted="Contended Spark")
                self.assertEqual(recovered["Contended Spark"]["id"], identity)


@contextmanager
def receiver(hub: Hub) -> Iterator[str]:
    script = """
import socket
import ssl
from pathlib import Path
from tempfile import NamedTemporaryFile

tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
with NamedTemporaryFile() as chain:
    chain.write(Path('/data/active.pem').read_bytes() + Path('/data/issuer.crt').read_bytes())
    chain.flush()
    tls.load_cert_chain(chain.name)
with socket.create_server(('127.0.0.1', 8443)) as server:
    print('ready')
    while True:
        connection, _ = server.accept()
        print('connected')
        with connection:
            connection.settimeout(4)
            try:
                with tls.wrap_socket(connection, server_side=True) as channel:
                    if channel.recv(1):
                        print('request')
                        channel.sendall(b'HTTP/1.1 401 Unauthorized\\r\\nContent-Length: 0\\r\\n\\r\\n')
            except OSError:
                print('closed')
"""
    server = docker("run", "-d", "--network", "none", "-v", f"{hub.volume}:/data:ro",
                    "--user", hub.shell("id -u"), "--entrypoint", "python3", IMAGE, "-u", "-c", script)
    try:
        wait_until(lambda: "ready" in docker("logs", server), "Waiting for TLS receiver")
        yield server
        if "connected" not in docker("logs", server):
            raise AssertionError("Agent never reached the TLS receiver")
    finally:
        docker("rm", "-fv", server)


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
