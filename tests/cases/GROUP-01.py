import json
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from agents import report, require_private
from history import HistoryCase
from hub import hold_database_lock, native_arch
from web import Client

STORY = "STORY:GROUP-01"
HEAD = "Orion"
NORTH = "Lyra"
SOUTH = "Vega"
NODES = (HEAD, NORTH, SOUTH)
ENDPOINT = "127.0.0.1:8000"
RUN = "1" * 64
NEXT_RUN = "2" * 64


@dataclass(frozen=True)
class Link:
    worker: str
    head: str = HEAD
    reciprocal: bool = True
    signal: bool = True
    port_mismatch: bool = False


FULL = (Link(NORTH), Link(SOUTH))
PARTIAL = (Link(NORTH), Link(SOUTH, reciprocal=False))


class Membership(HistoryCase):
    def setUp(self) -> None:
        self.nodes = {name: self.register(name + " " + self.id().split(".")[-1]) for name in NODES}
        self.connect()

    def connect(self) -> None:
        self.sessions = {name: node.session(self.hub) for name, node in self.nodes.items()}
        self.sender = self.channel(Client(self.hub))
        self.viewer = self.channel(self.admin)
        initial = self.viewer.snapshot(0)
        self.start = (initial["now"] + 1000) * 1000
        self.subnet = len(initial["agents"])
        self.tick = 0

    def snapshot(self, cursor: str = "") -> dict:
        return self.viewer.snapshot(self.start + self.tick * 1000, cursor)

    def send(self, *links: Link, heads: tuple[str, ...] = (HEAD,), model: str = "Atlas",
             generation: str = RUN, order: tuple[str, ...] = NODES, step: int = 1) -> None:
        self.tick += step
        service = {"endpoint": ENDPOINT, "generation": generation, "names": [model],
                   "engines": [], "available": True}
        addresses = {name: f"10.1.{self.subnet}.{index}" for index, name in enumerate(NODES, 1)}
        sockets = {name: [] for name in NODES}
        for link in links:
            port = 50000 + NODES.index(link.worker) * 10 + NODES.index(link.head)
            sockets[link.worker].append({
                "local_ip": addresses[link.worker], "local_port": port,
                "remote_ip": addresses[link.head], "remote_port": 29501, "worker": link.signal,
            })
            if link.reciprocal:
                sockets[link.head].append({
                    "local_ip": addresses[link.head], "local_port": 29501,
                    "remote_ip": addresses[link.worker], "remote_port": port + int(link.port_mismatch),
                    "worker": False,
                })
        for name in order:
            sample = report(self.sessions[name], self.tick, peers=sockets[name],
                            services=[service] if name in heads else [])
            sample["addresses"] = [f"10.2.{self.subnet}.{1 + NODES.index(name)}", addresses[name]]
            self.sender.send(self.start + self.tick * 1000, self.nodes[name], sample)

    def group(self, status: str, *workers: str, head: str = HEAD, generation: str = RUN) -> dict:
        rows = self.snapshot()["membership"]
        match, = [item for item in rows if item["head"] == self.nodes[head].id]
        self.assertEqual(match["endpoint"], ENDPOINT)
        self.assertEqual(match["generation"], generation)
        self.assertEqual(match["status"], status)
        self.assertIs(match["eligible"], status != "unresolved")
        self.assertCountEqual(match["workers"], [self.nodes[name].id for name in workers])
        return match

    def action(self, match: dict, verb: str, status: int = 200) -> dict | None:
        path = f"/api/v1/matches/{match['id']}/{verb}"
        fields = {"csrf": self.admin.request("/matches").expect(200).csrf(), "revision": match["revision"]}
        response = self.admin.request(path, fields).expect(status)
        require_private(response)
        return json.loads(response.text)

    def test_same_name_and_unmarked_links_do_not_join_independent_services(self) -> None:
        for links in ((), (Link(NORTH, signal=False),)):
            for _ in range(3):
                self.send(*links, heads=(HEAD, NORTH))
            self.assertEqual(len(self.snapshot()["membership"]), 2)
            first = self.group("independent")
            second = self.group("independent", head=NORTH)
            self.assertNotEqual(first["id"], second["id"])
        for _ in range(3):
            self.send(Link(NORTH, signal=False))
        self.assertEqual(len(self.snapshot()["membership"]), 1)
        self.group("independent")

    def test_three_matching_ticks_then_a_second_head_preserve_the_inferred_slot(self) -> None:
        for _ in range(2):
            self.send(*FULL)
            for _ in range(3):
                self.group("unresolved", NORTH, SOUTH)
        self.send(*FULL, order=(SOUTH, NORTH))
        half = self.snapshot()
        self.send(*FULL, order=(HEAD,), step=0)
        original = self.group("inferred", NORTH, SOUTH)
        corrected = self.snapshot(half["cursor"])
        self.assertFalse(corrected["reset"])
        self.assert_group_at(corrected, half["now"], original)
        self.send(Link(NORTH), Link(NORTH, head=SOUTH), heads=(HEAD, SOUTH))
        self.group("unresolved", NORTH)
        self.group("unresolved", NORTH, head=SOUTH)
        self.assert_group_at(self.snapshot(), half["now"], original)

    def assert_group_at(self, current: dict, slot: int, expected: dict) -> None:
        for name, agent in self.nodes.items():
            node, = [row for row in current["agents"] if row["id"] == agent.id]
            points = [point for point in node["points"] if point["slot"] == slot]
            self.assertEqual(len(points), 1, f"Missing or duplicate point for {name} at {slot}")
            self.assertIn(expected, points[0]["membership"], name)

    def test_wrong_port_and_skipped_ticks_break_reciprocal_agreement(self) -> None:
        for _ in range(3):
            self.send(Link(NORTH, port_mismatch=True))
        self.group("unresolved", NORTH)
        for step in (1, 1, 2, 1):
            self.send(Link(NORTH), step=step)
            self.group("unresolved", NORTH)
        self.send(Link(NORTH))
        self.group("inferred", NORTH)

    def test_expired_peer_addresses_do_not_block_new_workers(self) -> None:
        self.send(*PARTIAL)
        previous = self.group("unresolved", NORTH, SOUTH)
        self.action(previous, "confirm")
        self.tick += 900
        self.assertEqual(self.snapshot()["membership"], [])
        self.nodes = {name: self.register("Replacement " + name) for name in NODES}
        self.sessions = {name: node.session(self.hub) for name, node in self.nodes.items()}
        self.send(*PARTIAL)
        replacement = self.group("unresolved", NORTH, SOUTH)
        self.assertNotEqual(replacement["id"], previous["id"])
        for _ in range(3):
            self.send(*FULL)
        self.group("inferred", NORTH, SOUTH)

    def test_review_requires_an_administrator_and_a_current_revision(self) -> None:
        self.send(*PARTIAL)
        proposal = self.group("unresolved", NORTH, SOUTH)
        client = Client(self.hub)
        client.request("/matches").expect(303, "/login")
        page = self.admin.request("/matches").expect(200)
        require_private(page)
        fields = {"csrf": page.csrf(), "revision": proposal["revision"]}
        for verb in ("confirm", "dismiss"):
            path = f"/api/v1/matches/{proposal['id']}/{verb}"
            client.request(path, fields).expect(401)
            self.admin.request(path, fields, origin="https://other.invalid").expect(403)
            self.admin.request(path, {**fields, "csrf": "forged"}).expect(403)
            self.admin.request(path, {"csrf": fields["csrf"]}).expect(400)
        self.assertEqual(self.group("unresolved", NORTH, SOUTH), proposal)
        self.send(*PARTIAL, model="Birch")
        current = self.group("unresolved", NORTH, SOUTH)
        self.assertEqual(current["id"], proposal["id"])
        self.assertNotEqual(current["revision"], proposal["revision"])
        for verb in ("confirm", "dismiss"):
            self.assertEqual(self.action(proposal, verb, 409), current)
        confirmed = self.action(current, "confirm")
        self.assertEqual(confirmed, self.group("confirmed", NORTH, SOUTH))
        self.assertEqual(self.action(current, "dismiss", 409), confirmed)
        self.send(*PARTIAL, model="Cedar")
        withdrawn = self.group("unresolved", NORTH, SOUTH)
        self.send(*PARTIAL, heads=())
        self.assertEqual(self.snapshot()["membership"], [])
        self.assertIsNone(self.action(withdrawn, "confirm", 409))

    def test_a_conflicting_head_revokes_the_previous_confirmation(self) -> None:
        one_sided = Link(NORTH, reciprocal=False)
        self.send(one_sided)
        self.action(self.group("unresolved", NORTH), "confirm")
        self.group("confirmed", NORTH)
        self.send(one_sided, Link(NORTH, head=SOUTH), heads=(HEAD, SOUTH))
        self.group("unresolved", NORTH)
        self.group("unresolved", NORTH, head=SOUTH)
        self.send(one_sided)
        self.group("unresolved", NORTH)

    def test_confirmation_requires_fresh_evidence_after_restart_or_lapse(self) -> None:
        self.send(*PARTIAL)
        proposal = self.group("unresolved", NORTH, SOUTH)
        self.action(proposal, "confirm")
        self.send(*PARTIAL)
        self.group("confirmed", NORTH, SOUTH)
        self.hub.restart()
        self.connect()
        self.assertEqual(self.snapshot()["membership"], [])
        self.send(*PARTIAL, order=(HEAD,))
        self.assertFalse(any(row["status"] == "confirmed" for row in self.snapshot()["membership"]))
        self.send(*PARTIAL)
        self.group("confirmed", NORTH, SOUTH)
        self.tick += 10
        self.assertEqual(self.snapshot()["membership"], [])
        self.send(*PARTIAL)
        self.group("confirmed", NORTH, SOUTH)
        self.send(*PARTIAL, generation=NEXT_RUN)
        self.group("unresolved", NORTH, SOUTH, generation=NEXT_RUN)

    def test_dismissal_keeps_workers_separate_until_the_evidence_changes(self) -> None:
        self.send(*PARTIAL)
        proposal = self.group("unresolved", NORTH, SOUTH)
        dismissed = self.action(proposal, "dismiss")
        self.assertEqual(dismissed["status"], "dismissed")
        self.assertIs(dismissed["eligible"], True)
        for _ in range(3):
            self.send(*PARTIAL)
            self.assertEqual(self.snapshot()["membership"], [dismissed])
        self.send(Link(SOUTH, reciprocal=False))
        candidate = self.group("unresolved", SOUTH)
        self.action(candidate, "confirm")
        self.group("confirmed", SOUTH)
        self.send(*PARTIAL)
        self.group("unresolved", NORTH, SOUTH)

    def test_match_decision_waits_through_brief_database_lock(self) -> None:
        self.send(*PARTIAL)
        proposal = self.group("unresolved", NORTH, SOUTH)
        csrf = self.admin.request("/matches").expect(200).csrf()
        path = f"/api/v1/matches/{proposal['id']}/confirm"
        with ThreadPoolExecutor(max_workers=1) as pool:
            with hold_database_lock(self.hub, "IMMEDIATE") as lock:
                pending = pool.submit(
                    self.admin.request, path, {"csrf": csrf, "revision": proposal["revision"]}
                )
                time.sleep(0.3)
                self.assertFalse(pending.done())
                lock.release()
                reply = pending.result().expect(200)
        require_private(reply)
        confirmed = json.loads(reply.text)
        self.assertEqual(confirmed["status"], "confirmed")
        self.assertEqual(confirmed, self.group("confirmed", NORTH, SOUTH))
        self.send(*PARTIAL, model="Cedar")
        updated = self.group("unresolved", NORTH, SOUTH)
        csrf_dismiss = self.admin.request("/matches").expect(200).csrf()
        dismiss_path = f"/api/v1/matches/{updated['id']}/dismiss"
        with hold_database_lock(self.hub, "IMMEDIATE") as lock:
            self.admin.request(
                dismiss_path, {"csrf": csrf_dismiss, "revision": updated["revision"]}
            ).expect(503)
            lock.release()
        dismissed = json.loads(
            self.admin.request(
                dismiss_path, {"csrf": csrf_dismiss, "revision": updated["revision"]}
            ).expect(200).text
        )
        self.assertEqual(dismissed["status"], "dismissed")


class PendingMembership(HistoryCase):
    def test_reanchored_head_revises_held_future_slot_membership(self) -> None:
        head = self.agent
        head_session = self.generation
        worker = self.register("Held worker")
        worker_session = worker.session(self.hub)
        service = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Atlas"], "engines": [], "available": True}
        head_ip = "10.1.99.1"
        worker_ip = "10.1.99.2"
        head_peer = {"local_ip": head_ip, "local_port": 29501,
                     "remote_ip": worker_ip, "remote_port": 50010, "worker": False}
        worker_peer = {"local_ip": worker_ip, "local_port": 50010,
                       "remote_ip": head_ip, "remote_port": 29501, "worker": True}
        for seq, tick, offset in ((1, 1, 750), (2, 2, 880), (3, 5, 920)):
            sample = report(head_session, seq, tick=tick, services=[service], peers=[head_peer])
            sample["addresses"] = [head_ip]
            self.sender.send(self.start + offset, head, sample)
        worker_sample = report(worker_session, 1, tick=1, services=[], peers=[worker_peer])
        worker_sample["addresses"] = [worker_ip]
        self.sender.send(self.start + 1000, worker, worker_sample)
        view = self.viewer.snapshot(self.start + 1000)
        expected, = [item for item in view["membership"] if item["head"] == head.id]
        self.assertEqual(expected["status"], "unresolved")
        self.assertFalse(expected["eligible"])
        slot1 = self.start // 1000 + 1
        head_node, = [row for row in view["agents"] if row["id"] == head.id]
        worker_node, = [row for row in view["agents"] if row["id"] == worker.id]
        head_point, = [point for point in head_node["points"] if point["slot"] == slot1]
        worker_point, = [point for point in worker_node["points"] if point["slot"] == slot1]
        self.assertEqual(head_point["membership"], worker_point["membership"])
        self.assertEqual(len(head_point["membership"]), 1)
        row = head_point["membership"][0]
        for field in ("id", "head", "endpoint", "generation", "model", "workers", "status", "basis", "eligible", "reviewable"):
            self.assertEqual(row[field], expected[field], field)

    def test_reanchored_head_dropping_service_preserves_held_future_slot_membership(self) -> None:
        for order_b in (False, True):
            with self.subTest(snapshot_before_worker=order_b):
                head = self.register(f"Drop head {int(order_b)}")
                head_session = head.session(self.hub)
                worker = self.register(f"Drop worker {int(order_b)}")
                worker_session = worker.session(self.hub)
                initial = self.viewer.snapshot(0)
                base = (initial["now"] + 1000) * 1000
                service = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Atlas"], "engines": [], "available": True}
                subnet = 120 + int(order_b)
                head_ip = f"10.1.{subnet}.1"
                worker_ip = f"10.1.{subnet}.2"
                head_peer = {"local_ip": head_ip, "local_port": 29501,
                             "remote_ip": worker_ip, "remote_port": 50010, "worker": False}
                worker_peer = {"local_ip": worker_ip, "local_port": 50010,
                               "remote_ip": head_ip, "remote_port": 29501, "worker": True}
                for seq, tick, offset, services, peers in (
                    (1, 1, 750, [service], [head_peer]),
                    (2, 2, 880, [service], [head_peer]),
                    (3, 5, 920, [], []),
                ):
                    sample = report(head_session, seq, tick=tick, services=services, peers=peers)
                    sample["addresses"] = [head_ip]
                    self.sender.send(base + offset, head, sample)
                if order_b:
                    early = self.viewer.snapshot(base + 1000)
                    self.assertFalse(any(item["head"] == head.id for item in early["membership"]))
                worker_sample = report(worker_session, 1, tick=1, services=[], peers=[worker_peer])
                worker_sample["addresses"] = [worker_ip]
                worker_ms = base + (1050 if order_b else 1000)
                self.sender.send(worker_ms, worker, worker_sample)
                view = self.viewer.snapshot(worker_ms)
                self.assertFalse(any(item["head"] == head.id for item in view["membership"]))
                slot0 = base // 1000
                slot1 = slot0 + 1
                head_node, = [row for row in view["agents"] if row["id"] == head.id]
                worker_node, = [row for row in view["agents"] if row["id"] == worker.id]
                head_slot0, = [point for point in head_node["points"] if point["slot"] == slot0]
                head_slot1, = [point for point in head_node["points"] if point["slot"] == slot1]
                worker_slot1, = [point for point in worker_node["points"] if point["slot"] == slot1]
                self.assertEqual(head_slot0["membership"], [])
                self.assertEqual(len(head_slot1["membership"]), 1)
                row = head_slot1["membership"][0]
                self.assertEqual((row["head"], row["model"], row["status"], row["workers"], row["eligible"]),
                                 (head.id, "Atlas", "unresolved", [worker.id], False))
                self.assertEqual(worker_slot1["membership"], [row])
                self.assertEqual(head_node["latest"]["sequence"], 3)

    def test_late_report_for_preceding_slot_does_not_mix_later_worker_state(self) -> None:
        head = self.register("Late head")
        head_session = head.session(self.hub)
        worker = self.register("Late worker")
        worker_session = worker.session(self.hub)
        bystander = self.register("Late bystander")
        bystander_session = bystander.session(self.hub)
        initial = self.viewer.snapshot(0)
        base = (initial["now"] + 1000) * 1000
        slot1 = base // 1000 + 1
        service = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Atlas"], "engines": [], "available": True}
        head_ip = "10.1.130.1"
        worker_ip = "10.1.130.2"
        head_peer = {"local_ip": head_ip, "local_port": 29501,
                     "remote_ip": worker_ip, "remote_port": 50010, "worker": False}
        worker_peer = {"local_ip": worker_ip, "local_port": 50010,
                       "remote_ip": head_ip, "remote_port": 29501, "worker": True}
        self.sender.send(base + 500, bystander, report(bystander_session, 1, tick=1))
        for seq, tick, offset in ((1, 1, 750), (2, 2, 880), (3, 5, 920)):
            sample = report(head_session, seq, tick=tick, services=[service], peers=[head_peer])
            sample["addresses"] = [head_ip]
            self.sender.send(base + offset, head, sample)
        worker_slot1 = report(worker_session, 1, tick=1, services=[], peers=[worker_peer])
        worker_slot1["addresses"] = [worker_ip]
        self.sender.send(base + 1000, worker, worker_slot1)
        worker_slot2 = report(worker_session, 2, tick=2, services=[], peers=[])
        worker_slot2["addresses"] = [worker_ip]
        self.sender.send(base + 2000, worker, worker_slot2)
        self.sender.send(base + 2100, bystander, report(bystander_session, 2, tick=2))
        view = self.viewer.snapshot(base + 2100)
        head_node, = [row for row in view["agents"] if row["id"] == head.id]
        worker_node, = [row for row in view["agents"] if row["id"] == worker.id]
        head_point, = [point for point in head_node["points"] if point["slot"] == slot1]
        worker_point, = [point for point in worker_node["points"] if point["slot"] == slot1]
        self.assertEqual(head_point["membership"], worker_point["membership"])
        self.assertEqual(len(head_point["membership"]), 1)
        row = head_point["membership"][0]
        self.assertEqual((row["status"], row["workers"], row["eligible"]), ("unresolved", [worker.id], False))
        live_row, = [item for item in view["membership"] if item["head"] == head.id]
        self.assertEqual((live_row["status"], live_row["workers"], live_row["eligible"]), ("independent", [], True))


class DecisionBoundaries(HistoryCase):
    def setUp(self) -> None:
        self.sender = self.channel(Client(self.hub))
        self.viewer = self.channel(self.admin)

    def test_confirmation_after_slot_does_not_retroactively_change_earlier_slot(self) -> None:
        head = self.register("Confirm head")
        head_session = head.session(self.hub)
        worker = self.register("Confirm worker")
        worker_session = worker.session(self.hub)
        bystander = self.register("Confirm bystander")
        bystander_session = bystander.session(self.hub)
        initial = self.viewer.snapshot(0)
        base = (initial["now"] + 1000) * 1000
        slot1 = base // 1000 + 1
        service = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Atlas"], "engines": [], "available": True}
        head_ip = "10.1.131.1"
        worker_ip = "10.1.131.2"
        head_peer = {"local_ip": head_ip, "local_port": 29501,
                     "remote_ip": worker_ip, "remote_port": 50010, "worker": False}
        worker_peer = {"local_ip": worker_ip, "local_port": 50010,
                       "remote_ip": head_ip, "remote_port": 29501, "worker": True}
        self.sender.send(base + 500, bystander, report(bystander_session, 1, tick=1))
        for seq, tick, offset in ((1, 1, 750), (2, 2, 880), (3, 5, 920)):
            sample = report(head_session, seq, tick=tick, services=[service], peers=[head_peer])
            sample["addresses"] = [head_ip]
            self.sender.send(base + offset, head, sample)
        worker_slot1 = report(worker_session, 1, tick=1, services=[], peers=[worker_peer])
        worker_slot1["addresses"] = [worker_ip]
        self.sender.send(base + 1000, worker, worker_slot1)
        at_slot2 = self.viewer.snapshot(base + 2000)
        proposal, = [item for item in at_slot2["membership"] if item["head"] == head.id]
        self.assertEqual((proposal["status"], proposal["eligible"]), ("unresolved", False))
        csrf = self.admin.request("/matches").expect(200).csrf()
        reply = self.admin.request(
            f"/api/v1/matches/{proposal['id']}/confirm",
            {"csrf": csrf, "revision": proposal["revision"]},
        ).expect(200)
        confirmed = json.loads(reply.text)
        self.assertEqual((confirmed["status"], confirmed["eligible"]), ("confirmed", True))
        self.sender.send(base + 2100, bystander, report(bystander_session, 2, tick=2))
        view = self.viewer.snapshot(base + 2100)
        live_row, = [item for item in view["membership"] if item["head"] == head.id]
        self.assertEqual((live_row["status"], live_row["eligible"]), ("confirmed", True))
        head_node, = [row for row in view["agents"] if row["id"] == head.id]
        worker_node, = [row for row in view["agents"] if row["id"] == worker.id]
        head_point, = [point for point in head_node["points"] if point["slot"] == slot1]
        worker_point, = [point for point in worker_node["points"] if point["slot"] == slot1]
        self.assertEqual(head_point["membership"], worker_point["membership"])
        self.assertEqual(len(head_point["membership"]), 1)
        row = head_point["membership"][0]
        self.assertEqual((row["status"], row["workers"], row["eligible"]), ("unresolved", [worker.id], False))
        self.assertEqual(head_node["latest"]["sequence"], 3)

    def test_revocation_after_slot_does_not_retroactively_unconfirm_earlier_slot(self) -> None:
        head = self.register("Revoke head")
        head_session = head.session(self.hub)
        rival = self.register("Revoke rival")
        rival_session = rival.session(self.hub)
        worker = self.register("Revoke worker")
        worker_session = worker.session(self.hub)
        bystander = self.register("Revoke bystander")
        bystander_session = bystander.session(self.hub)
        initial = self.viewer.snapshot(0)
        base = (initial["now"] + 1000) * 1000
        slot1 = base // 1000 + 1
        service = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Atlas"], "engines": [], "available": True}
        head_ip = "10.1.132.1"
        worker_ip = "10.1.132.2"
        rival_ip = "10.1.132.3"
        head_peer = {"local_ip": head_ip, "local_port": 29501,
                     "remote_ip": worker_ip, "remote_port": 50010, "worker": False}
        worker_peer = {"local_ip": worker_ip, "local_port": 50010,
                       "remote_ip": head_ip, "remote_port": 29501, "worker": True}
        rival_peer = {"local_ip": worker_ip, "local_port": 50020,
                      "remote_ip": rival_ip, "remote_port": 29501, "worker": True}
        self.sender.send(base + 500, bystander, report(bystander_session, 1, tick=1))
        for seq, tick, offset in ((1, 1, 500), (2, 2, 1000)):
            hs = report(head_session, seq, tick=tick, services=[service], peers=[head_peer])
            hs["addresses"] = [head_ip]
            ws = report(worker_session, seq, tick=tick, services=[], peers=[worker_peer])
            ws["addresses"] = [worker_ip]
            self.sender.send(base + offset, head, hs)
            self.sender.send(base + offset, worker, ws)
            if seq == 1:
                at_slot0 = self.viewer.snapshot(base + 500)
                proposal, = [item for item in at_slot0["membership"] if item["head"] == head.id]
                csrf = self.admin.request("/matches").expect(200).csrf()
                self.admin.request(
                    f"/api/v1/matches/{proposal['id']}/confirm",
                    {"csrf": csrf, "revision": proposal["revision"]},
                ).expect(200)
        rival_sample = report(rival_session, 1, tick=1, services=[service], peers=[])
        rival_sample["addresses"] = [rival_ip]
        worker_slot2 = report(worker_session, 3, tick=3, services=[], peers=[worker_peer, rival_peer])
        worker_slot2["addresses"] = [worker_ip]
        self.sender.send(base + 2000, rival, rival_sample)
        self.sender.send(base + 2000, worker, worker_slot2)
        self.sender.send(base + 2100, bystander, report(bystander_session, 2, tick=2))
        view = self.viewer.snapshot(base + 2100)
        live_row, = [item for item in view["membership"] if item["head"] == head.id]
        self.assertEqual((live_row["status"], live_row["eligible"]), ("unresolved", False))
        head_node, = [row for row in view["agents"] if row["id"] == head.id]
        worker_node, = [row for row in view["agents"] if row["id"] == worker.id]
        head_point, = [point for point in head_node["points"] if point["slot"] == slot1]
        worker_point, = [point for point in worker_node["points"] if point["slot"] == slot1]
        self.assertEqual(head_point["membership"], worker_point["membership"])
        self.assertEqual(len(head_point["membership"]), 1)
        row = head_point["membership"][0]
        self.assertEqual((row["status"], row["workers"], row["eligible"]), ("confirmed", [worker.id], True))

    def test_late_report_after_owner_expiry_preserves_confirmed_earlier_slot(self) -> None:
        head = self.register("Expiry head")
        head_session = head.session(self.hub)
        worker = self.register("Expiry worker")
        worker_session = worker.session(self.hub)
        duplicate = self.register("Expiry duplicate")
        duplicate_session = duplicate.session(self.hub)
        bystander = self.register("Expiry bystander")
        bystander_session = bystander.session(self.hub)
        initial = self.viewer.snapshot(0)
        base = (initial["now"] + 1000) * 1000
        slot2 = base // 1000 + 2
        service = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Atlas"], "engines": [], "available": True}
        head_ip = "10.1.133.1"
        worker_ip = "10.1.133.2"
        head_peer = {"local_ip": head_ip, "local_port": 29501,
                     "remote_ip": worker_ip, "remote_port": 50010, "worker": False}
        worker_peer = {"local_ip": worker_ip, "local_port": 50010,
                       "remote_ip": head_ip, "remote_port": 29501, "worker": True}
        dup_sample = report(duplicate_session, 1, tick=1)
        dup_sample["addresses"] = [worker_ip]
        self.sender.send(base + 50, duplicate, dup_sample)
        self.sender.send(base + 1500, bystander, report(bystander_session, 1, tick=1))
        for seq, tick, offset in ((1, 1, 1500), (2, 2, 2000)):
            hs = report(head_session, seq, tick=tick, services=[service], peers=[head_peer])
            hs["addresses"] = [head_ip]
            ws = report(worker_session, seq, tick=tick, services=[], peers=[worker_peer])
            ws["addresses"] = [worker_ip]
            self.sender.send(base + offset, head, hs)
            self.sender.send(base + offset, worker, ws)
            if seq == 1:
                at_slot1 = self.viewer.snapshot(base + 1500)
                proposal, = [item for item in at_slot1["membership"] if item["head"] == head.id]
                self.assertEqual((proposal["status"], proposal["basis"]), ("unresolved", "partial"))
                csrf = self.admin.request("/matches").expect(200).csrf()
                self.admin.request(
                    f"/api/v1/matches/{proposal['id']}/confirm",
                    {"csrf": csrf, "revision": proposal["revision"]},
                ).expect(200)
        self.sender.send(base + 3100, bystander, report(bystander_session, 2, tick=2))
        view = self.viewer.snapshot(base + 3100)
        head_node, = [row for row in view["agents"] if row["id"] == head.id]
        worker_node, = [row for row in view["agents"] if row["id"] == worker.id]
        head_point, = [point for point in head_node["points"] if point["slot"] == slot2]
        worker_point, = [point for point in worker_node["points"] if point["slot"] == slot2]
        self.assertEqual(head_point["membership"], worker_point["membership"])
        self.assertEqual(len(head_point["membership"]), 1)
        row = head_point["membership"][0]
        self.assertEqual((row["status"], row["workers"], row["eligible"]), ("confirmed", [worker.id], True))

    def test_retired_confirmation_does_not_downgrade_reanchored_independent_slot(self) -> None:
        head = self.register("Retire head")
        head_session = head.session(self.hub)
        worker = self.register("Retire worker")
        worker_session = worker.session(self.hub)
        initial = self.viewer.snapshot(0)
        base = (initial["now"] + 1000) * 1000
        slot1 = base // 1000 + 1
        service = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Atlas"], "engines": [], "available": True}
        head_ip = "10.1.134.1"
        worker_ip = "10.1.134.2"
        head_peer = {"local_ip": head_ip, "local_port": 29501,
                     "remote_ip": worker_ip, "remote_port": 50010, "worker": False}
        worker_peer = {"local_ip": worker_ip, "local_port": 50010,
                       "remote_ip": head_ip, "remote_port": 29501, "worker": True}
        for seq, tick, offset in ((1, 1, 500), (2, 2, 1000)):
            hs = report(head_session, seq, tick=tick, services=[service], peers=[head_peer])
            hs["addresses"] = [head_ip]
            ws = report(worker_session, seq, tick=tick, services=[], peers=[worker_peer])
            ws["addresses"] = [worker_ip]
            self.sender.send(base + offset, head, hs)
            self.sender.send(base + offset, worker, ws)
            if seq == 1:
                at_slot0 = self.viewer.snapshot(base + 500)
                proposal, = [item for item in at_slot0["membership"] if item["head"] == head.id]
                csrf = self.admin.request("/matches").expect(200).csrf()
                self.admin.request(
                    f"/api/v1/matches/{proposal['id']}/confirm",
                    {"csrf": csrf, "revision": proposal["revision"]},
                ).expect(200)
        future_disconnect = report(worker_session, 3, tick=3, services=[], peers=[])
        future_disconnect["addresses"] = [worker_ip]
        self.sender.send(base + 1680, worker, future_disconnect)
        reanchored_disconnect = report(worker_session, 4, tick=5, services=[], peers=[])
        reanchored_disconnect["addresses"] = [worker_ip]
        self.sender.send(base + 1950, worker, reanchored_disconnect)
        view = self.viewer.snapshot(base + 1950)
        live_row, = [item for item in view["membership"] if item["head"] == head.id]
        self.assertEqual((live_row["status"], live_row["workers"], live_row["eligible"]), ("independent", [], True))
        head_node, = [row for row in view["agents"] if row["id"] == head.id]
        head_point, = [point for point in head_node["points"] if point["slot"] == slot1]
        self.assertEqual(len(head_point["membership"]), 1)
        row = head_point["membership"][0]
        self.assertEqual((row["status"], row["workers"], row["eligible"]), ("independent", [], True))

    def test_overlapping_confirmation_is_rejected_while_retired_choice_is_still_effective(self) -> None:
        head_a = self.register("Overlap head A")
        session_a = head_a.session(self.hub)
        head_b = self.register("Overlap head B")
        session_b = head_b.session(self.hub)
        worker = self.register("Overlap worker")
        session_w = worker.session(self.hub)
        initial = self.viewer.snapshot(0)
        base = (initial["now"] + 1000) * 1000
        ip_a, ip_b, ip_w = "10.1.135.1", "10.1.135.2", "10.1.135.3"
        service_a = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Atlas"], "engines": [], "available": True}
        service_a2 = {"endpoint": ENDPOINT, "generation": NEXT_RUN, "names": ["Atlas"], "engines": [], "available": True}
        service_b = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Birch"], "engines": [], "available": True}
        peers_w = [
            {"local_ip": ip_w, "local_port": 50010, "remote_ip": ip_a, "remote_port": 29501, "worker": True},
            {"local_ip": ip_w, "local_port": 50020, "remote_ip": ip_b, "remote_port": 29501, "worker": True},
        ]
        sample_a = report(session_a, 1, tick=1, services=[service_a], peers=[])
        sample_a["addresses"] = [ip_a]
        sample_b = report(session_b, 1, tick=1, services=[service_b], peers=[])
        sample_b["addresses"] = [ip_b]
        sample_w = report(session_w, 1, tick=1, services=[], peers=peers_w)
        sample_w["addresses"] = [ip_w]
        self.sender.send(base + 100, head_a, sample_a)
        self.sender.send(base + 100, head_b, sample_b)
        self.sender.send(base + 100, worker, sample_w)
        at_100 = self.viewer.snapshot(base + 100)
        row_a, = [item for item in at_100["membership"] if item["head"] == head_a.id]
        csrf = self.admin.request("/matches").expect(200).csrf()
        self.admin.request(
            f"/api/v1/matches/{row_a['id']}/confirm",
            {"csrf": csrf, "revision": row_a["revision"]},
        ).expect(200)
        future_a = report(session_a, 2, tick=2, services=[service_a2], peers=[])
        future_a["addresses"] = [ip_a]
        self.sender.send(base + 200, head_a, future_a)
        at_300 = self.viewer.snapshot(base + 300)
        row_a_live, = [item for item in at_300["membership"] if item["head"] == head_a.id]
        row_b_live, = [item for item in at_300["membership"] if item["head"] == head_b.id]
        self.assertEqual(row_a_live["status"], "confirmed")
        self.assertEqual(row_b_live["status"], "unresolved")
        csrf_b = self.admin.request("/matches").expect(200).csrf()
        self.admin.request(
            f"/api/v1/matches/{row_b_live['id']}/confirm",
            {"csrf": csrf_b, "revision": row_b_live["revision"]},
        ).expect(409)
        after = self.viewer.snapshot(base + 300)
        confirmed = [item for item in after["membership"] if item["head"] in (head_a.id, head_b.id) and item["status"] == "confirmed"]
        self.assertEqual([item["head"] for item in confirmed], [head_a.id])

    def test_replacing_confirmation_after_expiry_preserves_confirmed_earlier_slot(self) -> None:
        head = self.register("Replace head")
        head_session = head.session(self.hub)
        worker = self.register("Replace worker")
        worker_session = worker.session(self.hub)
        duplicate = self.register("Replace duplicate")
        duplicate_session = duplicate.session(self.hub)
        bystander = self.register("Replace bystander")
        bystander_session = bystander.session(self.hub)
        initial = self.viewer.snapshot(0)
        base = (initial["now"] + 1000) * 1000
        slot2 = base // 1000 + 2
        service = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Atlas"], "engines": [], "available": True}
        head_ip, worker_ip = "10.1.136.1", "10.1.136.2"
        head_peer = {"local_ip": head_ip, "local_port": 29501,
                     "remote_ip": worker_ip, "remote_port": 50010, "worker": False}
        worker_peer = {"local_ip": worker_ip, "local_port": 50010,
                       "remote_ip": head_ip, "remote_port": 29501, "worker": True}
        dup_sample = report(duplicate_session, 1, tick=1)
        dup_sample["addresses"] = [worker_ip]
        self.sender.send(base + 50, duplicate, dup_sample)
        self.sender.send(base + 1500, bystander, report(bystander_session, 1, tick=1))
        for seq, tick, offset in ((1, 1, 1500), (2, 2, 2000)):
            hs = report(head_session, seq, tick=tick, services=[service], peers=[head_peer])
            hs["addresses"] = [head_ip]
            ws = report(worker_session, seq, tick=tick, services=[], peers=[worker_peer])
            ws["addresses"] = [worker_ip]
            self.sender.send(base + offset, head, hs)
            self.sender.send(base + offset, worker, ws)
            if seq == 1:
                at_slot1 = self.viewer.snapshot(base + 1500)
                proposal, = [item for item in at_slot1["membership"] if item["head"] == head.id]
                csrf = self.admin.request("/matches").expect(200).csrf()
                self.admin.request(
                    f"/api/v1/matches/{proposal['id']}/confirm",
                    {"csrf": csrf, "revision": proposal["revision"]},
                ).expect(200)
        at_3060 = self.viewer.snapshot(base + 3060)
        collecting, = [item for item in at_3060["membership"] if item["head"] == head.id]
        self.assertEqual((collecting["status"], collecting["basis"], collecting["reviewable"]),
                         ("unresolved", "collecting", True))
        csrf2 = self.admin.request("/matches").expect(200).csrf()
        self.admin.request(
            f"/api/v1/matches/{collecting['id']}/confirm",
            {"csrf": csrf2, "revision": collecting["revision"]},
        ).expect(200)
        self.sender.send(base + 3100, bystander, report(bystander_session, 2, tick=2))
        view = self.viewer.snapshot(base + 3100)
        head_node, = [row for row in view["agents"] if row["id"] == head.id]
        worker_node, = [row for row in view["agents"] if row["id"] == worker.id]
        head_point, = [point for point in head_node["points"] if point["slot"] == slot2]
        worker_point, = [point for point in worker_node["points"] if point["slot"] == slot2]
        self.assertEqual(head_point["membership"], worker_point["membership"])
        self.assertEqual(len(head_point["membership"]), 1)
        row = head_point["membership"][0]
        self.assertEqual((row["status"], row["workers"], row["eligible"]), ("confirmed", [worker.id], True))

    def test_pending_model_switch_clears_confirmation_on_promotion(self) -> None:
        head = self.register("Switch head")
        head_session = head.session(self.hub)
        worker = self.register("Switch worker")
        worker_session = worker.session(self.hub)
        initial = self.viewer.snapshot(0)
        base = (initial["now"] + 1000) * 1000
        head_ip, worker_ip = "10.1.137.1", "10.1.137.2"
        atlas = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Atlas"], "engines": [], "available": True}
        birch = {"endpoint": ENDPOINT, "generation": RUN, "names": ["Birch"], "engines": [], "available": True}
        worker_peer = {"local_ip": worker_ip, "local_port": 50010,
                       "remote_ip": head_ip, "remote_port": 29501, "worker": True}
        h1 = report(head_session, 1, tick=1, services=[atlas], peers=[])
        h1["addresses"] = [head_ip]
        w1 = report(worker_session, 1, tick=1, services=[], peers=[worker_peer])
        w1["addresses"] = [worker_ip]
        self.sender.send(base + 100, head, h1)
        self.sender.send(base + 100, worker, w1)
        h2 = report(head_session, 2, tick=2, services=[birch], peers=[])
        h2["addresses"] = [head_ip]
        self.sender.send(base + 200, head, h2)
        at_300 = self.viewer.snapshot(base + 300)
        proposal, = [item for item in at_300["membership"] if item["head"] == head.id]
        self.assertEqual((proposal["model"], proposal["status"]), ("Atlas", "unresolved"))
        csrf = self.admin.request("/matches").expect(200).csrf()
        self.admin.request(
            f"/api/v1/matches/{proposal['id']}/confirm",
            {"csrf": csrf, "revision": proposal["revision"]},
        ).expect(200)
        at_1000 = self.viewer.snapshot(base + 1000)
        promoted, = [item for item in at_1000["membership"] if item["head"] == head.id]
        self.assertEqual((promoted["model"], promoted["status"]), ("Birch", "unresolved"))
        h3 = report(head_session, 3, tick=3, services=[atlas], peers=[])
        h3["addresses"] = [head_ip]
        self.sender.send(base + 2100, head, h3)
        at_2100 = self.viewer.snapshot(base + 2100)
        returned, = [item for item in at_2100["membership"] if item["head"] == head.id]
        self.assertEqual((returned["model"], returned["status"], returned["eligible"]),
                         ("Atlas", "unresolved", False))


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
