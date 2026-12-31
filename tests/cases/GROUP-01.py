import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from agents import report, require_private
from chromium import IMAGE
from history import HistoryCase
from hub import docker, hold_database_lock, installation, native_arch
from web import Client

STORY = "STORY:GROUP-01"
HEAD = "Orion"
NORTH = "Lyra"
SOUTH = "Vega"
OTHER = "Rigel"
NODES = (HEAD, NORTH, SOUTH)
FOUR_NODES = (HEAD, NORTH, SOUTH, OTHER)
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


def build_observations(nodes: tuple[str, ...], subnet: int, sessions: dict[str, str],
                       ticks: dict[str, int], links: tuple[Link, ...], *,
                       heads: tuple[str, ...], model: str, generation: str,
                       order: tuple[str, ...]) -> list[tuple[str, dict]]:
    service = {"endpoint": ENDPOINT, "generation": generation, "names": [model],
               "engines": [], "available": True}
    addresses = {name: f"10.1.{subnet}.{index}" for index, name in enumerate(nodes, 1)}
    sockets = {name: [] for name in nodes}
    for link in links:
        port = 50000 + nodes.index(link.worker) * 10 + nodes.index(link.head)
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
    batch = []
    for name in order:
        sample = report(sessions[name], ticks[name], peers=sockets[name],
                        services=[service] if name in heads else [])
        sample["addresses"] = [f"10.2.{subnet}.{1 + nodes.index(name)}", addresses[name]]
        batch.append((name, sample))
    return batch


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
        ticks = {name: self.tick for name in NODES}
        for name, sample in build_observations(NODES, self.subnet, self.sessions, ticks, links,
                                               heads=heads, model=model, generation=generation, order=order):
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
                lock.wait_for_contention()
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
            lock.wait_for_contention()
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
        self.hub.restart()
        self.sender = self.channel(Client(self.hub))
        self.viewer = self.channel(self.admin)
        restarted_base = (self.viewer.snapshot(0)["now"] + 1000) * 1000
        head_after = head.session(self.hub)
        worker_after = worker.session(self.hub)
        h_back = report(head_after, 1, tick=1, services=[atlas], peers=[])
        h_back["addresses"] = [head_ip]
        w_back = report(worker_after, 1, tick=1, services=[], peers=[worker_peer])
        w_back["addresses"] = [worker_ip]
        self.sender.send(restarted_base + 100, head, h_back)
        self.sender.send(restarted_base + 100, worker, w_back)
        after_restart = self.viewer.snapshot(restarted_base + 100)
        returned, = [item for item in after_restart["membership"] if item["head"] == head.id]
        self.assertEqual((returned["model"], returned["status"], returned["eligible"]),
                         ("Atlas", "unresolved", False))


class FourNodeMembershipCase(HistoryCase):
    subnet_offset = 50

    def setUp(self) -> None:
        self.nodes = {name: self.register(name + " " + self.id().split(".")[-1]) for name in FOUR_NODES}
        self.connect()

    def connect(self) -> None:
        self.sessions = {name: node.session(self.hub) for name, node in self.nodes.items()}
        self.sender = self.channel(Client(self.hub))
        self.viewer = self.channel(self.admin)
        initial = self.viewer.snapshot(0)
        self.start = (initial["now"] + 1000) * 1000
        self.subnet = len(initial["agents"]) + self.subnet_offset
        self.ticks = {name: 0 for name in FOUR_NODES}

    def send_at(self, offset_ms: int, *links: Link, heads: tuple[str, ...] = (HEAD,),
                model: str = "Atlas", generation: str = RUN, order: tuple[str, ...] = NODES) -> None:
        for name in order:
            self.ticks[name] += 1
        for name, sample in build_observations(FOUR_NODES, self.subnet, self.sessions, self.ticks, links,
                                               heads=heads, model=model, generation=generation, order=order):
            self.sender.send(self.start + offset_ms, self.nodes[name], sample)

    def decide(self, offset_ms: int, verb: str = "confirm", head: str = HEAD, status: int = 200) -> dict | str:
        rows = self.viewer.snapshot(self.start + offset_ms)["membership"]
        match, = [item for item in rows if item["head"] == self.nodes[head].id]
        path = f"/api/v1/matches/{match['id']}/{verb}"
        csrf = self.admin.request("/matches").expect(200).csrf()
        reply = self.admin.request(path, {"csrf": csrf, "revision": match["revision"]}).expect(status)
        return json.loads(reply.text) if status == 200 else reply.text

    def head_row(self, offset_ms: int, head: str = HEAD) -> dict:
        rows = self.viewer.snapshot(self.start + offset_ms)["membership"]
        match, = [item for item in rows if item["head"] == self.nodes[head].id]
        return match


class PendingChoices(FourNodeMembershipCase):
    subnet_offset = 50

    def test_promotion_during_admission_retries_a_locked_revocation_before_restart(self) -> None:
        self.send_at(1000, *PARTIAL)
        confirmed = self.decide(1000)
        self.assertEqual(confirmed["status"], "confirmed")
        self.send_at(1800, *PARTIAL, model="Birch", order=(HEAD,))
        self.sender.send(self.start + 1900, self.nodes[OTHER], {"version": 1, "tick": "bad"}, expected=400)
        self.assertEqual(self.head_row(1900), confirmed)
        with hold_database_lock(self.hub, "IMMEDIATE") as lock:
            self.send_at(2000, *PARTIAL, order=(OTHER,))
            lock.wait_for_contention()
        promoted = self.head_row(2000)
        self.assertEqual((promoted["model"], promoted["status"]), ("Birch", "unresolved"))
        self.hub.restart()
        self.connect()
        self.send_at(1000, *PARTIAL)
        self.assertEqual(self.head_row(1000)["status"], "unresolved")

    def test_future_pending_model_change_keeps_live_choice_until_its_slot_and_survives_restart(self) -> None:
        for verb, expected_status in (("confirm", "confirmed"), ("dismiss", "dismissed")):
            with self.subTest(verb=verb):
                self.connect()
                self.send_at(1000, *PARTIAL, model="Atlas")
                self.assertEqual(self.decide(1000, verb)["status"], expected_status)
                self.send_at(1800, *PARTIAL, model="Birch", order=(HEAD,))
                before = self.head_row(1900)
                self.assertEqual((before["model"], before["status"], before["eligible"]),
                                 ("Atlas", expected_status, True))
                self.hub.restart()
                self.connect()
                self.send_at(1000, *PARTIAL, model="Atlas")
                restored = self.head_row(1000)
                self.assertEqual((restored["model"], restored["status"], restored["eligible"]),
                                 ("Atlas", expected_status, True))
                self.send_at(1800, *PARTIAL, model="Birch", order=(HEAD,))
                self.assertEqual(self.head_row(1900)["status"], expected_status)
                promoted = self.head_row(2000)
                self.assertEqual((promoted["model"], promoted["status"], promoted["reviewable"]),
                                 ("Birch", "unresolved", True))
                self.hub.restart()
                self.connect()
                self.send_at(1000, *PARTIAL, model="Atlas")
                returned = self.head_row(1000)
                self.assertEqual((returned["model"], returned["status"]), ("Atlas", "unresolved"))

    def test_future_pending_competing_head_revokes_only_at_assigned_slot(self) -> None:
        one_sided = Link(NORTH, reciprocal=False)
        self.send_at(1000, one_sided, heads=(HEAD,))
        self.assertEqual(self.decide(1000)["status"], "confirmed")
        self.send_at(1800, one_sided, Link(NORTH, head=SOUTH), heads=(HEAD, SOUTH), order=(NORTH, SOUTH))
        before_snap = self.viewer.snapshot(self.start + 1900)
        before, = [item for item in before_snap["membership"] if item["head"] == self.nodes[HEAD].id]
        self.assertEqual((before["status"], before["eligible"]), ("confirmed", True))
        slot1 = before_snap["now"]
        delta = self.viewer.snapshot(self.start + 2000, before_snap["cursor"])
        self.assertFalse(delta["reset"])
        by_head = {row["head"]: row for row in delta["membership"]}
        self.assertEqual((by_head[self.nodes[HEAD].id]["status"], by_head[self.nodes[HEAD].id]["basis"],
                          by_head[self.nodes[HEAD].id]["reviewable"]), ("unresolved", "competing", True))
        self.assertEqual((by_head[self.nodes[SOUTH].id]["status"], by_head[self.nodes[SOUTH].id]["basis"],
                          by_head[self.nodes[SOUTH].id]["reviewable"]), ("unresolved", "competing", True))
        for name in (NORTH, SOUTH):
            agent, = [a for a in delta["agents"] if a["id"] == self.nodes[name].id]
            promoted, = agent["points"]
            self.assertEqual((promoted["slot"], promoted["receipt_ms"]), (slot1 + 1, self.start + 1800))
            expected = (HEAD, SOUTH) if name == NORTH else (SOUTH,)
            self.assertCountEqual(promoted["membership"], [by_head[self.nodes[head].id] for head in expected])
        unchanged, = [a for a in delta["agents"] if a["id"] == self.nodes[HEAD].id]
        self.assertEqual(unchanged["points"], [])
        self.send_at(3000, one_sided, heads=(HEAD,))
        self.assertEqual(self.head_row(3000)["status"], "unresolved")

    def test_pending_competing_head_revokes_confirmation_even_when_another_worker_is_stale(self) -> None:
        links = (Link(NORTH, reciprocal=False), Link(NORTH, head=OTHER, reciprocal=False),
                 Link(SOUTH, reciprocal=False))
        self.send_at(1000, *links, heads=(HEAD,), order=FOUR_NODES)
        self.assertEqual(self.decide(1000)["status"], "confirmed")
        for ms in (2000, 3000):
            self.send_at(ms, *links, heads=(HEAD,), order=(HEAD, NORTH, OTHER))
        self.send_at(3800, *links, heads=(HEAD, OTHER), order=(OTHER,))
        before = self.head_row(3900)
        self.assertEqual((before["status"], before["eligible"]), ("confirmed", True))
        at_slot = self.head_row(4000)
        self.assertEqual((at_slot["status"], at_slot["basis"], at_slot["eligible"]),
                         ("unresolved", "competing", False))
        self.send_at(5000, *links, heads=(HEAD,), order=FOUR_NODES)
        recovered = self.head_row(5000)
        self.assertEqual((recovered["status"], recovered["eligible"]), ("unresolved", False))

    def test_intervening_competing_head_reconciles_pending_future_point_on_promotion(self) -> None:
        links = (Link(NORTH, reciprocal=False), Link(NORTH, head=SOUTH, reciprocal=False))
        self.send_at(1000, *links, heads=(HEAD,), order=(HEAD, NORTH))
        self.assertEqual(self.decide(1000)["status"], "confirmed")
        self.send_at(1800, *links, heads=(HEAD,), order=(HEAD,))
        self.send_at(1900, *links, heads=(HEAD, SOUTH), order=(SOUTH,))
        before_snap = self.viewer.snapshot(self.start + 1900)
        delta = self.viewer.snapshot(self.start + 2000, before_snap["cursor"])
        self.assertFalse(delta["reset"])
        head_live, = [row for row in delta["membership"] if row["head"] == self.nodes[HEAD].id]
        self.assertEqual((head_live["status"], head_live["basis"], head_live["eligible"]),
                         ("unresolved", "competing", False))
        head_agent, = [a for a in delta["agents"] if a["id"] == self.nodes[HEAD].id]
        slot2, = [p for p in head_agent["points"] if p["slot"] == delta["now"]]
        point_row, = [row for row in slot2["membership"] if row["head"] == self.nodes[HEAD].id]
        self.assertEqual((point_row["status"], point_row["basis"], point_row["eligible"]),
                         ("unresolved", "competing", False))
        self.assertFalse(any(p["slot"] == before_snap["now"] for p in head_agent["points"]))

    def test_pending_change_prunes_saved_choice_even_after_clock_jump(self) -> None:
        self.send_at(1000, *PARTIAL, model="Atlas")
        self.assertEqual(self.decide(1000)["status"], "confirmed")
        self.send_at(1800, *PARTIAL, model="Birch", order=(HEAD,))
        self.assertEqual(self.head_row(1900)["status"], "confirmed")
        self.assertEqual(self.viewer.snapshot(self.start + 6000)["membership"], [])
        self.send_at(7000, *PARTIAL, model="Atlas")
        after = self.head_row(7000)
        self.assertEqual((after["model"], after["status"]), ("Atlas", "unresolved"))

    def test_choice_saved_while_competing_survives_subsequent_reports(self) -> None:
        links = (Link(NORTH, reciprocal=False), Link(NORTH, head=SOUTH, reciprocal=False))
        for verb, expected_status, model in (("confirm", "confirmed", "Atlas"), ("dismiss", "dismissed", "Cedar")):
            with self.subTest(verb=verb):
                self.connect()
                self.send_at(1000, *links, heads=(HEAD, SOUTH), model=model, order=(HEAD, NORTH, SOUTH))
                before = self.head_row(1000)
                self.assertEqual((before["status"], before["basis"], before["reviewable"]),
                                 ("unresolved", "competing", True))
                saved = self.decide(1000, verb)
                self.assertEqual((saved["status"], saved["eligible"]), (expected_status, True))
                self.send_at(1500, *links, heads=(HEAD, SOUTH), model=model, order=(OTHER,))
                after_other = self.head_row(1500)
                self.assertEqual((after_other["status"], after_other["eligible"]), (expected_status, True))
                self.send_at(2000, *links, heads=(HEAD, SOUTH), model=model, order=(HEAD, NORTH, SOUTH))
                after_refresh = self.head_row(2000)
                self.assertEqual((after_refresh["status"], after_refresh["eligible"]), (expected_status, True))

    def test_choice_saved_while_competing_recovers_after_worker_lapse(self) -> None:
        links = (Link(NORTH, reciprocal=False), Link(NORTH, head=OTHER, reciprocal=False),
                 Link(SOUTH, reciprocal=False))
        for verb, expected_status, model in (("confirm", "confirmed", "Atlas"), ("dismiss", "dismissed", "Cedar")):
            with self.subTest(verb=verb):
                self.connect()
                self.send_at(1000, *links, heads=(HEAD, OTHER), model=model, order=FOUR_NODES)
                before = self.head_row(1000)
                self.assertEqual((before["status"], before["basis"], before["reviewable"]),
                                 ("unresolved", "competing", True))
                self.assertEqual(self.decide(1000, verb)["status"], expected_status)
                for ms in (2000, 3000):
                    self.send_at(ms, *links, heads=(HEAD, OTHER), model=model, order=(HEAD, NORTH, OTHER))
                self.send_at(3800, *links, heads=(HEAD, OTHER), model=model, order=(OTHER,))
                during_pending = self.head_row(3900)
                self.assertEqual((during_pending["status"], during_pending["eligible"]), (expected_status, True))
                lapsed = self.head_row(4000)
                self.assertEqual((lapsed["status"], lapsed["basis"], lapsed["eligible"], lapsed["reviewable"]),
                                 ("unresolved", "stale", False, False))
                self.send_at(5000, *links, heads=(HEAD, OTHER), model=model, order=FOUR_NODES)
                recovered = self.head_row(5000)
                self.assertEqual((recovered["status"], recovered["eligible"]), (expected_status, True))
                for ms in (6000, 7000):
                    self.send_at(ms, *links, heads=(HEAD, OTHER), model=model, order=(HEAD, NORTH, OTHER))
                self.send_at(7800, *links, heads=(HEAD, OTHER), model="Birch", order=(OTHER,))
                self.assertEqual(self.head_row(7900)["status"], expected_status)
                changed = self.head_row(8000)
                self.assertEqual((changed["status"], changed["basis"], changed["eligible"]),
                                 ("unresolved", "competing", False))
                self.send_at(9000, *links, heads=(HEAD, OTHER), model=model, order=FOUR_NODES)
                after_changed = self.head_row(9000)
                self.assertEqual((after_changed["status"], after_changed["eligible"]), ("unresolved", False))


class PersistedMatchStartup(unittest.TestCase):
    def test_refuses_invalid_choices_without_rewriting_them_and_recovers(self) -> None:
        choice = {
            "id": "1" * 64, "head": "2" * 64, "identity": "3" * 64, "evidence": "4" * 64,
            "workers": ["5" * 64], "status": "confirmed", "conflicts": ["6" * 24 + ":2"],
            "rivals": ["7" * 64],
        }
        valid = json.dumps([choice])
        limit = 1024 * 1024
        at_limit = valid[:-1].ljust(limit - 1) + "]"
        invalid = {
            "one byte over": at_limit[:-1] + " ]",
            "duplicate match": json.dumps([choice, choice]),
            "unknown worker bit": json.dumps([dict(choice, conflicts=["6" * 24 + ":4"])]),
            "worker also a rival": json.dumps([dict(choice, rivals=choice["workers"])]),
        }
        with installation(native_arch()) as hub:
            hub.init()
            hub.start()
            hub.stop()
            uid = hub.shell("id -u")

            def choices(value: str = "") -> str:
                return docker("run", "--rm", "-i", "--network", "none", "-v", f"{hub.volume}:/data",
                              "--user", uid, "--entrypoint", "python3", IMAGE, "-c", """
import sqlite3, sys
with sqlite3.connect('/data/hub.db') as db:
    assert db.execute('PRAGMA user_version').fetchone()[0] == 3
    data = sys.stdin.read()
    if data:
        db.execute('UPDATE membership SET choices=? WHERE id=1', (data,))
    print(db.execute('SELECT choices FROM membership WHERE id=1').fetchone()[0])
""", stdin=value)

            self.assertEqual(choices(at_limit), at_limit)
            hub.start()
            hub.stop()
            for reason, payload in invalid.items():
                with self.subTest(reason=reason):
                    self.assertEqual(choices(payload), payload)
                    try:
                        hub.expect_refused_start()
                    finally:
                        hub.stop()
                    self.assertEqual(choices(), payload)
            self.assertEqual(choices(valid), valid)
            hub.start()
            Client(hub).sign_in()


class ConflictRetention(FourNodeMembershipCase):
    subnet_offset = 100

    def update_choices_db(self, script: str) -> None:
        docker("run", "--rm", "--network", "none", "-v", f"{self.hub.volume}:/data",
               "--user", self.hub.shell("id -u"), "--entrypoint", "python3",
               IMAGE, "-c", script)

    def test_competing_choice_survives_restart_in_either_report_order(self) -> None:
        links = (Link(NORTH, reciprocal=False), Link(NORTH, head=SOUTH, reciprocal=False))
        for verb, expected_status, model in (("confirm", "confirmed", "Atlas"), ("dismiss", "dismissed", "Cedar")):
            with self.subTest(verb=verb):
                self.connect()
                self.send_at(1000, *links, heads=(HEAD, SOUTH), model=model, order=(HEAD, NORTH, SOUTH))
                self.assertEqual(self.decide(1000, verb)["status"], expected_status)
                self.hub.restart()
                self.connect()
                self.send_at(1000, *links, heads=(HEAD, SOUTH), model=model, order=(HEAD, NORTH))
                waiting = self.head_row(1000)
                self.assertEqual((waiting["status"], waiting["basis"], waiting["eligible"], waiting["reviewable"]),
                                 ("unresolved", "stale", False, False))
                self.send_at(1000, *links, heads=(HEAD, SOUTH), model=model, order=(SOUTH,))
                restored = self.head_row(1000)
                self.assertEqual((restored["status"], restored["eligible"]), (expected_status, True))
                self.hub.restart()
                self.connect()
                self.send_at(1000, *links, heads=(HEAD, SOUTH), model=model, order=(SOUTH, NORTH))
                before_head = self.viewer.snapshot(self.start + 1000)["membership"]
                self.assertFalse(any(row["head"] == self.nodes[HEAD].id for row in before_head))
                self.send_at(1000, *links, heads=(HEAD, SOUTH), model=model, order=(HEAD,))
                restored_reverse = self.head_row(1000)
                self.assertEqual((restored_reverse["status"], restored_reverse["eligible"]), (expected_status, True))
                self.send_at(2000, Link(NORTH, reciprocal=False), heads=(HEAD,), model=model,
                             order=(HEAD, NORTH, SOUTH))
                cleared = self.head_row(2000)
                self.assertEqual((cleared["status"], cleared["basis"], cleared["reviewable"]),
                                 ("unresolved", "partial", True))

    def test_known_competitor_claiming_second_worker_during_lapse_revokes_choice(self) -> None:
        initial_links = (Link(NORTH, reciprocal=False), Link(SOUTH, reciprocal=False),
                         Link(SOUTH, head=OTHER, reciprocal=False))
        expanded_links = (Link(NORTH, reciprocal=False), Link(NORTH, head=OTHER, reciprocal=False),
                          Link(SOUTH, reciprocal=False), Link(SOUTH, head=OTHER, reciprocal=False))
        self.send_at(1000, *initial_links, heads=(HEAD, OTHER), order=FOUR_NODES)
        self.assertEqual(self.decide(1000)["status"], "confirmed")
        for ms in (2000, 3000):
            self.send_at(ms, *initial_links, heads=(HEAD, OTHER), order=(HEAD, NORTH, OTHER))
        self.send_at(4000, *expanded_links, heads=(HEAD, OTHER), order=(HEAD, NORTH, OTHER))
        revoked = self.head_row(4000)
        self.assertEqual((revoked["status"], revoked["basis"], revoked["eligible"]),
                         ("unresolved", "competing", False))
        self.send_at(5000, *initial_links, heads=(HEAD, OTHER), order=FOUR_NODES)
        after = self.head_row(5000)
        self.assertEqual((after["status"], after["eligible"]), ("unresolved", False))

    def test_schema_v2_upgrade_clears_pre_upgrade_choices_atomically(self) -> None:
        links = (Link(NORTH, reciprocal=False), Link(NORTH, head=OTHER, reciprocal=False),
                 Link(SOUTH, reciprocal=False))
        self.send_at(1000, *links, heads=(HEAD, OTHER), model="Atlas", order=FOUR_NODES)
        self.assertEqual(self.decide(1000, "confirm")["status"], "confirmed")
        self.update_choices_db(
            "import json, sqlite3\n"
            "c = sqlite3.connect('/data/hub.db')\n"
            "rows = json.loads(c.execute('SELECT choices FROM membership WHERE id=1').fetchone()[0])\n"
            "for r in rows:\n"
            "    r.pop('conflicts', None)\n"
            "    r.pop('rivals', None)\n"
            "c.execute('UPDATE membership SET choices=? WHERE id=1', (json.dumps(rows),))\n"
            "c.execute('PRAGMA user_version=2')\n"
            "c.commit()\n"
        )
        self.hub.restart()
        self.connect()
        self.update_choices_db(
            "import sqlite3\n"
            "c = sqlite3.connect('/data/hub.db')\n"
            "assert c.execute('PRAGMA user_version').fetchone()[0] == 3\n"
            "assert c.execute('SELECT choices FROM membership WHERE id=1').fetchone()[0] == '[]'\n"
        )
        self.send_at(1000, *links, heads=(HEAD, OTHER), model="Atlas", order=FOUR_NODES)
        after_upgrade = self.head_row(1000)
        self.assertEqual((after_upgrade["status"], after_upgrade["basis"], after_upgrade["reviewable"]),
                         ("unresolved", "competing", True))
        self.assertEqual(self.decide(1000, "confirm")["status"], "confirmed")
        self.hub.restart()
        self.connect()
        self.send_at(1000, *links, heads=(HEAD, OTHER), model="Atlas", order=(HEAD, NORTH, SOUTH, OTHER))
        restarted = self.head_row(1000)
        self.assertEqual((restarted["status"], restarted["eligible"]), ("confirmed", True))

    def test_persisted_choices_enforces_one_mib_startup_budget(self) -> None:
        def reset_choices() -> None:
            self.update_choices_db(
                "import sqlite3\n"
                "c = sqlite3.connect('/data/hub.db')\n"
                "c.execute(\"UPDATE membership SET choices='[]' WHERE id=1\")\n"
                "c.commit()\n"
            )
            self.hub.restart()

        self.addCleanup(reset_choices)
        self.update_choices_db(
            "import json, sqlite3\n"
            "c = sqlite3.connect('/data/hub.db')\n"
            "rows = []\n"
            "workers = [f'{w:064x}' for w in range(1, 32)]\n"
            "conflicts = [f'{k:024x}:7' for k in range(1, 140)]\n"
            "i = 1\n"
            "while len(rows) < 250:\n"
            "    item = {'id': f'{i:064x}', 'head': f'{(i+1000):064x}', 'identity': f'{i:064x}', "
            "'evidence': f'{i:064x}', 'workers': workers, 'status': 'dismissed', 'conflicts': conflicts}\n"
            "    if len(json.dumps(rows + [item], separators=(',', ':'))) > 1048500:\n"
            "        break\n"
            "    rows.append(item)\n"
            "    i += 1\n"
            "tail = {'id': f'{i:064x}', 'head': f'{(i+1000):064x}', 'identity': f'{i:064x}', "
            "'evidence': f'{i:064x}', 'workers': workers[:1], 'status': 'dismissed', 'conflicts': []}\n"
            "while len(json.dumps(rows + [tail], separators=(',', ':'))) <= 1048450:\n"
            "    tail['conflicts'].append(f'{len(tail[\"conflicts\"])+1:024x}:1')\n"
            "tail['conflicts'].pop()\n"
            "rows.append(tail)\n"
            "blob = json.dumps(rows, separators=(',', ':'))\n"
            "assert 1048350 <= len(blob) <= 1048576, len(blob)\n"
            "c.execute('UPDATE membership SET choices=? WHERE id=1', (blob,))\n"
            "c.commit()\n"
        )
        self.hub.restart()
        self.connect()
        links = (Link(NORTH, reciprocal=False), Link(SOUTH, reciprocal=False))
        self.send_at(1000, *links, heads=(HEAD,), order=(HEAD, NORTH, SOUTH))
        self.decide(1000, "confirm", status=503)
        self.hub.restart()
        self.connect()
        self.assertEqual(self.viewer.snapshot(self.start + 1000)["membership"], [])


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
