import json
import unittest
from hashlib import sha256

from agents import report
from chromium import IMAGE
from history import HistoryCase
from hub import docker, native_arch
from web import Client

STORY = "STORY:GROUP-02"
HEAD, NORTH, SOUTH = NODES = ("Orion", "Lyra", "Vega")
PRIMARY = "127.0.0.1:8000"
SECOND = "127.0.0.1:8100"
THIRD = "127.0.0.1:8200"


def digest(text: str) -> str:
    return sha256(text.encode()).hexdigest()


def compact(value: object) -> str:
    return json.dumps(value, separators=(",", ":"))


class DeploymentCase(HistoryCase):
    def setUp(self) -> None:
        self.nodes = {name: self.register(f"{name} {self.id().split('.')[-1]}"[:60]) for name in NODES}
        self.connect()

    def connect(self) -> None:
        self.sessions = {name: node.session(self.hub) for name, node in self.nodes.items()}
        self.sender = self.channel(Client(self.hub))
        self.viewer = self.channel(self.admin)
        initial = self.viewer.snapshot(0)
        self.start = initial["now"] + 1000
        self.subnet = len(initial["agents"])
        self.tick = 0
        self.stop_everything()

    def stop_everything(self, deployment: str = "") -> None:
        self.deployment = deployment
        self.services: dict[str, dict[str, dict]] = {name: {} for name in NODES}
        self.sockets: dict[str, list[dict]] = {name: [] for name in NODES}

    def address(self, name: str) -> str:
        return f"10.1.{self.subnet}.{1 + NODES.index(name)}"

    def serve(self, name: str, endpoint: str, rate: int, **fields: object) -> None:
        self.services[name][endpoint] = {"rate": rate, "fields": fields}

    def run_id(self, name: str, endpoint: str) -> str:
        return digest(name + endpoint + self.deployment)

    def join(self, worker: str, head: str, port: int, *, kind: str | None = None, reciprocal: bool = True,
             serving: dict | None = None) -> None:
        local = 40000 + len(self.sockets[worker])
        label = {"kind": kind} if kind else {}
        self.sockets[worker].append({"local_ip": self.address(worker), "local_port": local,
                                     "remote_ip": self.address(head), "remote_port": port, "worker": True, **label})
        if reciprocal:
            self.sockets[head].append({"local_ip": self.address(head), "local_port": port,
                                       "remote_ip": self.address(worker), "remote_port": local,
                                       "worker": False, **(serving or {})})

    def send(self, count: int = 1, *, stopped: dict[str, list[str]] | None = None) -> dict:
        for _ in range(count):
            self.tick += 1
            for name, node in self.nodes.items():
                services = [{
                    "endpoint": endpoint, "generation": self.run_id(name, endpoint), "names": ["Atlas"], "available": True,
                    "engines": [{"scope": "0", "tokens": self.tick * service["rate"], "waiting": 1,
                                 **({"running": 1} if "kind" in service["fields"] else {})}],
                    **service["fields"],
                } for endpoint, service in self.services[name].items()]
                sample = report(self.sessions[name], self.tick, services=services, peers=self.sockets[name])
                sample["addresses"] = [self.address(name)]
                if stopped and name in stopped:
                    sample["stopped"] = stopped[name]
                self.sender.send((self.start + self.tick) * 1000, node, sample)
        return self.view()

    def view(self) -> dict:
        return self.viewer.snapshot((self.start + self.tick) * 1000)

    def matches(self, view: dict) -> dict[tuple[str, str], dict]:
        names = {node.id: name for name, node in self.nodes.items()}
        return {(names[row["head"]], row["endpoint"]): row for row in view["membership"] if row["head"] in names}

    def assert_match(self, view: dict, head: str, endpoint: str, status: str, *workers: str) -> dict:
        row = self.matches(view)[head, endpoint]
        self.assertEqual((row["status"], row["eligible"]), (status, status != "unresolved"), row["basis"])
        self.assertCountEqual(row["workers"], [self.nodes[name].id for name in workers])
        return row

    def assert_totals(self, view: dict, rate: int, partial: bool = False) -> None:
        totals = view["inference"]["totals"]
        self.assertEqual((totals["tokens_per_second"], totals["partial"]), (rate, partial))

    def recorded_rate(self, view: dict, tick: int) -> int:
        eligible, rates = [], {}
        for node in self.nodes.values():
            agent, = [row for row in view["agents"] if row["id"] == node.id]
            point, = [row for row in agent["points"] if row["slot"] == self.start + tick]
            eligible += [(row["head"], row["endpoint"]) for row in point["membership"]
                         if row["head"] == node.id and row["eligible"]]
            rates.update({(row["id"], row["endpoint"]): row["tokens_per_second"] for row in point["inference"]})
        self.assertEqual(len(eligible), len(set(eligible)))
        return sum(rates[key] for key in eligible)

    def decide(self, match: dict, verb: str, status: int = 200) -> dict:
        csrf = self.admin.request("/matches").expect(200).csrf()
        reply = self.admin.request(f"/api/v1/matches/{match['id']}/{verb}",
                                   {"csrf": csrf, "revision": match["revision"]}).expect(status)
        return json.loads(reply.text)


class SeveralGroups(DeploymentCase):
    def test_groups_on_shared_sparks_are_recognised_on_their_own_ports(self) -> None:
        self.serve(HEAD, PRIMARY, 11, kind="vllm", coordination=29501)
        self.serve(HEAD, SECOND, 13, kind="tensorfold", coordination=29583)
        self.serve(HEAD, THIRD, 17, kind="vllm")
        self.serve(NORTH, PRIMARY, 19, kind="llamacpp")
        self.serve(SOUTH, PRIMARY, 23, kind="nim-sglang", coordination=50000)
        for worker in (NORTH, SOUTH):
            self.join(worker, HEAD, 29501, kind="vllm", serving={"worker": True, "kind": "vllm"})
        self.join(NORTH, HEAD, 29583, kind="tensorfold", serving={"worker": True, "kind": "tensorfold"})
        for worker in (HEAD, NORTH):
            self.join(worker, SOUTH, 50000, kind="sglang", serving={"worker": True, "kind": "sglang"})
        collecting = self.send(2)
        self.assert_match(collecting, HEAD, PRIMARY, "unresolved", NORTH, SOUTH)
        self.assert_totals(collecting, 17 + 19, partial=True)
        view = self.send()
        self.assert_match(view, HEAD, PRIMARY, "inferred", NORTH, SOUTH)
        self.assert_match(view, HEAD, SECOND, "inferred", NORTH)
        self.assert_match(view, HEAD, THIRD, "independent")
        self.assert_match(view, NORTH, PRIMARY, "independent")
        self.assert_match(view, SOUTH, PRIMARY, "inferred", HEAD, NORTH)
        self.assert_totals(view, 11 + 13 + 17 + 19 + 23)
        later = self.send()
        self.assertEqual([self.recorded_rate(later, tick) for tick in (2, 3)], [17 + 19, 83])

    def test_a_worker_of_another_engine_or_port_does_not_join(self) -> None:
        cases = (("tensorfold", 29501, "vllm", 29501), ("sglang", None, "tensorfold", 29501),
                 ("vllm", 29500, "vllm", 29501), ("ollama", None, "vllm", 29501), (None, None, "sglang", 29501))
        for kind, coordination, worker_kind, port in cases:
            with self.subTest(kind=kind, worker=worker_kind):
                self.stop_everything()
                fields = {key: value for key, value in (("kind", kind), ("coordination", coordination)) if value}
                self.serve(HEAD, PRIMARY, 11, **fields)
                self.join(NORTH, HEAD, port, kind=worker_kind)
                view = self.send(3)
                self.assert_match(view, HEAD, PRIMARY, "independent")
                self.assert_totals(view, 11)

    def test_a_second_engine_starts_and_stops_while_the_group_holds(self) -> None:
        declared = {"kind": "vllm", "coordination": 29501}
        for reason, head, serving, kind, engines in (
            ("older agents", {}, None, None, ((NORTH, {}),)),
            ("older worker", declared, "vllm", None, ((HEAD, {"kind": "vllm"}), (NORTH, {}))),
            ("older serving Spark", {}, None, "vllm", ((NORTH, {"kind": "vllm"}), (SOUTH, {"kind": "sglang"}))),
            ("current agents", declared, "vllm", "vllm", ((HEAD, {"kind": "vllm"}), (NORTH, {"kind": "vllm"}),
                                                        (SOUTH, {"kind": "ollama"}))),
        ):
            for name, fields in engines:
                with self.subTest(reason=reason, spark=name):
                    self.stop_everything()
                    self.serve(HEAD, PRIMARY, 11, **head)
                    label = {"worker": True, **({"kind": serving} if serving else {})}
                    for worker in (NORTH, SOUTH):
                        self.join(worker, HEAD, 29501, kind=kind, serving=label)
                    group = self.assert_match(self.send(3), HEAD, PRIMARY, "inferred", NORTH, SOUTH)
                    first = self.tick
                    self.serve(name, SECOND, 23, **fields)
                    for step in range(3):
                        view = self.send()
                        self.assertEqual(self.matches(view)[HEAD, PRIMARY], group)
                        self.assert_match(view, name, SECOND, "independent")
                        if step:
                            self.assert_totals(view, 34)
                    del self.services[name][SECOND]
                    for _ in range(2):
                        view = self.send()
                        self.assertEqual(self.matches(view)[HEAD, PRIMARY], group)
                        self.assert_totals(view, 11)
                    recorded = [self.recorded_rate(view, first + step) for step in (0, 2, 3, 4)]
                    self.assertEqual(recorded, [11, 34, 34, 11])

    def test_stopped_head_releases_its_port_and_a_new_run_needs_a_new_decision(self) -> None:
        self.serve(HEAD, PRIMARY, 11, kind="vllm", coordination=29501)
        self.serve(HEAD, SECOND, 13, kind="vllm")
        self.serve(SOUTH, THIRD, 17, kind="sglang")
        self.join(NORTH, HEAD, 29501, kind="vllm", reciprocal=False)
        before = self.send(3)
        owner = self.assert_match(before, HEAD, PRIMARY, "unresolved", NORTH)
        self.assert_match(before, HEAD, SECOND, "independent")
        self.assertEqual(self.decide(owner, "confirm")["status"], "confirmed")
        self.assert_totals(self.send(), 41)

        del self.services[HEAD][PRIMARY]
        stopped = self.send(stopped={HEAD: [PRIMARY]})
        self.assertNotIn((HEAD, PRIMARY), self.matches(stopped))
        self.assert_match(stopped, HEAD, SECOND, "unresolved", NORTH)
        self.assert_totals(stopped, 17, partial=True)
        self.assertEqual({row["endpoint"] for row in stopped["inference"]["services"]}, {SECOND, THIRD})

        self.serve(HEAD, PRIMARY, 23, kind="vllm", coordination=29501, generation="new-run")
        returned = self.send()
        replacement = self.assert_match(returned, HEAD, PRIMARY, "unresolved", NORTH)
        self.assertEqual(replacement["generation"], "new-run")
        self.assert_match(returned, HEAD, SECOND, "independent")
        self.assert_totals(returned, 30, partial=True)
        self.assertEqual(self.decide(replacement, "confirm")["status"], "confirmed")
        after = self.send()
        self.assert_totals(after, 53)
        self.assertEqual([self.recorded_rate(after, tick) for tick in (4, 5)], [41, 17])

    def test_two_possible_owners_stay_out_of_the_totals_until_decided(self) -> None:
        for coordination in ({}, {"coordination": 29501}):
            with self.subTest(coordination=coordination):
                self.stop_everything(compact(coordination))
                self.serve(HEAD, PRIMARY, 11, kind="vllm", **coordination)
                self.serve(HEAD, SECOND, 13, kind="vllm", **coordination)
                self.serve(NORTH, PRIMARY, 19, kind="sglang")
                self.join(NORTH, HEAD, 29501, kind="vllm", serving={"worker": True, "kind": "vllm"})
                view = self.send(4)
                first = self.assert_match(view, HEAD, PRIMARY, "unresolved", NORTH)
                second = self.assert_match(view, HEAD, SECOND, "unresolved", NORTH)
                self.assertEqual({first["basis"], second["basis"]}, {"competing"})
                self.assert_totals(view, 19, partial=True)
                self.assertEqual(self.decide(first, "confirm")["status"], "confirmed")
                self.assertEqual(self.decide(second, "confirm", 409)["status"], "unresolved")
                self.assert_totals(self.view(), 30, partial=True)
                self.assertEqual(self.decide(second, "dismiss")["status"], "dismissed")
                self.assert_totals(self.send(), 43)


class SavedChoices(DeploymentCase):
    def saved(self, replacement: str = "") -> list[dict]:
        return json.loads(docker(
            "run", "--rm", "-i", "--network", "none", "-v", f"{self.hub.volume}:/data",
            "--user", self.hub.shell("id -u"), "--entrypoint", "python3", IMAGE, "-c", """
import sqlite3, sys
with sqlite3.connect('/data/hub.db') as db:
    data = sys.stdin.read()
    if data:
        db.execute('UPDATE membership SET choices=? WHERE id=1', (data,))
    print(db.execute('SELECT choices FROM membership WHERE id=1').fetchone()[0])
""", stdin=replacement))

    def partial_group(self) -> None:
        self.serve(HEAD, PRIMARY, 11)
        self.join(NORTH, HEAD, 29501, reciprocal=False)

    def test_a_choice_survives_other_engines_and_a_restart(self) -> None:
        for verb, status in (("confirm", "confirmed"), ("dismiss", "dismissed")):
            with self.subTest(verb=verb):
                self.connect()
                self.partial_group()
                saved = self.decide(self.assert_match(self.send(), HEAD, PRIMARY, "unresolved", NORTH), verb)
                self.serve(HEAD, SECOND, 13, kind="sglang")
                self.serve(NORTH, PRIMARY, 19)
                self.assertEqual(self.matches(self.send())[HEAD, PRIMARY], saved)
                self.assert_totals(self.send(), 43)
                self.hub.restart()
                self.connect()
                self.partial_group()
                self.assert_match(self.send(), HEAD, PRIMARY, status, NORTH)
                self.serve(SOUTH, PRIMARY, 23)
                self.join(NORTH, SOUTH, 29501, reciprocal=False)
                view = self.send()
                self.assert_match(view, HEAD, PRIMARY, "unresolved", NORTH)
                self.assert_match(view, SOUTH, PRIMARY, "unresolved", NORTH)

    def whole_spark_choice(self, status: str) -> dict:
        def evidence(name: str) -> str:
            services = [{"endpoint": endpoint, "generation": self.run_id(name, endpoint), "model": "Atlas"}
                        for endpoint in self.services[name]]
            return digest(compact(services) + compact([self.address(name)]) + compact(self.sockets[name]))

        head, worker = self.nodes[HEAD].id, self.nodes[NORTH].id
        match = digest(f"{head}|{PRIMARY}")
        other = digest(f"{digest(f'{worker}|{PRIMARY}')}|{self.run_id(NORTH, PRIMARY)}|Atlas")
        links = "".join(sorted([evidence(HEAD), f"{worker}|{evidence(NORTH)}"]))
        competing = digest("true|" + evidence(NORTH))
        return {
            "id": match, "head": head, "identity": digest(f"{match}|{self.run_id(HEAD, PRIMARY)}|Atlas"),
            "evidence": digest(digest("false|" + links) + f"{other}|{competing}"),
            "workers": [worker], "status": status, "conflicts": [f"{other[:24]}:2"], "rivals": [],
        }

    def test_a_choice_saved_for_whole_sparks_is_checked_before_it_applies(self) -> None:
        for status, changed in (("confirmed", False), ("dismissed", False), ("confirmed", True)):
            with self.subTest(status=status, changed=changed):
                self.connect()
                self.partial_group()
                self.serve(NORTH, PRIMARY, 19)
                choice = self.whole_spark_choice(status)
                self.assertEqual(self.saved(compact([choice])), [choice])
                self.hub.restart()
                services, sockets, subnet = self.services, self.sockets, self.subnet
                self.connect()
                self.services, self.sockets, self.subnet = services, sockets, subnet
                self.assertEqual(self.saved(), [choice])
                if changed:
                    self.sockets[NORTH][0]["local_port"] += 1
                view = self.send()
                self.assert_match(view, NORTH, PRIMARY, "independent")
                if changed:
                    self.assertTrue(self.assert_match(view, HEAD, PRIMARY, "unresolved", NORTH)["reviewable"])
                    self.assertEqual(self.saved(), [])
                    continue
                self.assert_match(view, HEAD, PRIMARY, status, NORTH)
                renewed, = self.saved()
                self.assertEqual((renewed["id"], renewed["status"], renewed["conflicts"]), (choice["id"], status, []))
                self.assertNotEqual(renewed["evidence"], choice["evidence"])
                del self.services[NORTH][PRIMARY]
                self.assert_match(self.send(), HEAD, PRIMARY, status, NORTH)


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
