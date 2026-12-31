import unittest

from agents import report
from history import HistoryCase
from hub import native_arch
from overview import RetentionWindow


STORY = "STORY:LIVE-01"


class BrowserRetention(unittest.TestCase):
    def test_setup_time_counts_towards_both_retention_checks(self) -> None:
        window = RetentionWindow("boot", 1200)
        opened = 1215
        before = opened + window.remaining(opened, expired=False)
        self.assertEqual(before, 2085)
        self.assertEqual(before + window.remaining(before, expired=True), 2100)
        self.assertEqual(window.remaining(2099, expired=False), 0)
        self.assertEqual(window.remaining(2101, expired=True), 0)
        with self.assertRaises(AssertionError):
            window.remaining(1199, expired=False)

    def test_reading_is_required_through_slot_899_and_forbidden_at_900(self) -> None:
        window = RetentionWindow("boot", 1200)
        before = {"boot": "boot", "now": 2099, "oldest": 1200, "chart": True, "readings": [[1200], [1201]]}
        after = {**before, "now": 2100, "oldest": 1201, "readings": [[1201]]}
        window.check(before, expired=False)
        window.check(after, expired=True)
        for view, expired in ((before, True), (after, False), ({**before, "readings": [[1201]]}, False),
                              ({**after, "readings": before["readings"]}, True), ({**after, "oldest": 1200}, True),
                              ({**after, "boot": "restarted"}, True)):
            with self.subTest(view=view, expired=expired), self.assertRaises(AssertionError):
                window.check(view, expired=expired)


class RollingWindow(HistoryCase):
    def test_selected_slot_has_one_time_label_across_ticks_cursors_and_viewers(self) -> None:
        first = self.viewer.snapshot(self.start + 990)
        next_second = self.viewer.snapshot(self.start + 1010, first["cursor"])
        reopened = self.channel(self.admin).snapshot(self.start + 7215)
        for view in (next_second, reopened):
            self.assertEqual(view["boot"], first["boot"])
            self.assertGreater(view["now"], first["now"])
            label = view["wall"] - (view["now"] - first["now"])
            self.assertEqual(label, first["wall"])

    def test_jitter_future_reports_replacement_and_stale_generation(self) -> None:
        self.observe(1, 750)
        first = self.viewer.snapshot(self.start + 750)
        self.observe(2, 880)
        pending = self.at(990, first["cursor"])
        self.assertEqual(pending["points"], [])
        self.assertEqual(pending["latest"]["sequence"], 1)
        self.assertEqual(pending["age_ms"], 110)
        self.assertEqual(pending["freshness"]["memory_available"], 240)
        due = self.at(1000, first["cursor"])
        self.assertEqual(due["points"][0]["slot"], first["now"] + 1)
        self.assertEqual(due["latest"]["sequence"], 2)
        self.assertEqual(due["freshness"]["memory_available"], 120)
        self.observe(3, 3020)
        self.observe(4, 4900)
        before = self.viewer.snapshot(self.start + 4900)
        self.observe(5, 4950, tick=6)
        replacement = self.at(4950, before["cursor"])
        self.assertEqual(len(replacement["points"]), 1)
        self.assertEqual(replacement["points"][0]["slot"], first["now"] + 4)
        after = self.at(4950)
        self.assertEqual([(point["slot"] - first["now"], point["observation"]["sequence"])
                          for point in after["points"]], [(0, 1), (1, 2), (2, 3), (4, 5)])
        self.observe(5, 5000, tick=6, expected=409)
        self.observe(2, 5000, expected=409)
        fresh = self.agent.session(self.hub)
        self.observe(6, 5000, tick=7, expected=409)
        self.assertEqual(self.at(5500)["age_ms"], 550)
        self.sender.send(self.start + 5520, self.agent, report(fresh, 1))
        self.assertEqual(self.at(5520)["latest"]["sequence"], 1)
        self.assertTrue(self.viewer.snapshot(self.start + 5520, "invalid")["reset"])

    def test_reanchored_report_preserves_held_future_slot(self) -> None:
        self.observe(1, 750, measurements={"memory_total": 8 << 30, "memory_available": 4 << 30})
        first = self.viewer.snapshot(self.start + 750)
        self.observe(2, 880, measurements={"memory_total": 8 << 30, "memory_available": 3 << 30})
        self.observe(3, 920, tick=5, measurements={"memory_total": 8 << 30, "memory_available": 0})
        before = self.at(920)
        self.assertEqual([(point["slot"] - first["now"], point["observation"]["sequence"])
                          for point in before["points"]], [(0, 3)])
        promoted = self.at(1000)
        self.assertEqual([(point["slot"] - first["now"], point["observation"]["sequence"])
                          for point in promoted["points"]], [(0, 3), (1, 2)])
        self.assertEqual(promoted["latest"]["sequence"], 3)
        self.assertEqual(promoted["latest"]["measurements"]["memory_available"], 0)
        self.assertEqual(promoted["memory_status"], "fresh")
        self.assertEqual(promoted["freshness"]["memory_available"], 80)

        self.observe(4, 2750, tick=10, measurements={"memory_total": 8 << 30, "memory_available": 3 << 30})
        self.observe(5, 2880, tick=11, measurements={"memory_total": 8 << 30, "memory_available": 3 << 30})
        restarted = self.agent.session(self.hub)
        self.sender.send(self.start + 2880, self.agent, report(
            restarted, 1, tick=1, measurements={"memory_total": 8 << 30},
        ))
        after_restart = self.at(3000)
        self.assertEqual(after_restart["latest"]["generation"], restarted)
        self.assertEqual(after_restart["latest"]["sequence"], 1)
        self.assertNotIn("memory_available", after_restart["latest"]["measurements"])
        self.assertEqual(after_restart["memory_status"], "missing")
        self.assertEqual(after_restart["freshness"]["memory_available"], 120)

        self.sender.send(self.start + 4750, self.agent, report(restarted, 2, tick=10))
        self.sender.send(self.start + 4880, self.agent, report(restarted, 3, tick=11))
        self.sender.send(self.start + 4920, self.agent, report(restarted, 4, tick=20))
        self.sender.send(self.start + 4960, self.agent, report(restarted, 5, tick=21))
        replaced = self.at(5000)
        tail = [(point["slot"] - first["now"], point["observation"]["sequence"])
                for point in replaced["points"] if point["slot"] >= first["now"] + 4]
        self.assertEqual(tail, [(4, 4), (5, 5)])

        peer = self.register("Revision peer")
        peer_session = peer.session(self.hub)
        service = {"endpoint": "127.0.0.1:8000", "generation": "1" * 64, "names": ["Atlas"], "engines": [], "available": True}
        head_ip = "10.2.99.1"
        peer_ip = "10.2.99.2"
        head_peer = {"local_ip": head_ip, "local_port": 29501, "remote_ip": peer_ip, "remote_port": 50010, "worker": False}
        worker_peer = {"local_ip": peer_ip, "local_port": 50010, "remote_ip": head_ip, "remote_port": 29501, "worker": True}
        for seq, tick, offset, services, peers in (
            (6, 30, 6750, [service], [head_peer]),
            (7, 31, 6880, [service], [head_peer]),
            (8, 40, 6920, [], []),
        ):
            sample = report(restarted, seq, tick=tick, services=services, peers=peers)
            sample["addresses"] = [head_ip]
            self.sender.send(self.start + offset, self.agent, sample)
        worker_sample = report(peer_session, 1, tick=1, services=[], peers=[worker_peer])
        worker_sample["addresses"] = [peer_ip]
        self.sender.send(self.start + 7000, peer, worker_sample)
        revised = self.at(7000)
        slot7, = [point for point in revised["points"] if point["slot"] == first["now"] + 7]
        self.assertEqual(len(slot7["membership"]), 1)
        self.assertEqual(slot7["membership"][0]["workers"], [peer.id])
        self.assertEqual(revised["latest"]["sequence"], 8)

    def test_rolling_window_is_shared_bounded_and_volatile(self) -> None:
        self.register("Awaiting")
        before = self.hub.shell("sha256sum /data/*")
        peers = [self.viewer, self.channel(self.admin)]
        cursors = ["", ""]
        sequences = [[], []]
        for offset in range(901):
            self.observe(offset + 1, offset * 1000)
            if offset == 0:
                opening = self.viewer.snapshot(self.start)
                cursors[0] = opening["cursor"]
                continue
            viewers = (offset - 1) // 300
            for index in range(viewers):
                update = peers[index].snapshot(self.start + offset * 1000, cursors[index])
                cursors[index] = update["cursor"]
                points = self.agent_row(update)["points"]
                sequences[index].extend(point["observation"]["sequence"] for point in points)
                self.assertEqual(points[-1]["slot"], opening["now"] + offset)
                if offset not in (301, 601):
                    self.assertFalse(update["reset"])
                    self.assertEqual(len(points), 1)
        self.assertEqual(sequences[0], list(range(2, 902)))
        self.assertEqual(sequences[1], list(range(1, 902)))
        at_end = self.start + 900000
        expired = self.viewer.snapshot(at_end, opening["cursor"])
        self.assertTrue(expired["reset"])
        self.assertEqual(expired["oldest"], opening["now"] + 1)
        current = self.agent_row(expired)
        self.assertEqual([point["observation"]["sequence"] for point in current["points"]], list(range(2, 902)))
        self.assertEqual(self.at(900000, expired["cursor"])["points"], [])
        self.assertTrue(self.hub.shell("sha256sum /data/*") == before, "A volume file changed during collection")
        self.assertNotIn(self.generation, self.hub.logs())
        self.hub.restart()
        self.viewer = self.channel(self.admin)
        restarted = self.viewer.snapshot(at_end, expired["cursor"])
        self.assertTrue(restarted["reset"])
        self.assertNotEqual(restarted["boot"], expired["boot"])
        names = lambda response: {(agent["id"], agent["name"]) for agent in response["agents"]}
        self.assertEqual(names(expired), names(restarted))
        for agent in restarted["agents"]:
            self.assertEqual(agent["status"], "awaiting")
            self.assertIsNone(agent["latest"])
            self.assertEqual(agent["points"], [])
        self.agent.send(self.hub, report(self.generation, 902)).expect(409)
        self.assertTrue(self.agent.session(self.hub))

    def test_slow_consumer_cannot_hold_up_reports_or_force_an_unbounded_response(self) -> None:
        network = [{"port": "p" * 61 + str(index), "transport": "ethernet", "rx_bps": 123456789,
                    "tx_bps": 456789123, "link": "up"} for index in range(32)]
        for sequence in range(1, 901):
            self.observe(sequence, sequence * 1000, measurements={"network": network})
        stalled = self.channel(self.admin)
        stalled.stall()
        self.observe(901, 901000)
        page = self.viewer.snapshot(self.start + 901000)
        self.assertTrue(page["more"])
        self.assertEqual(self.agent_row(page)["latest"]["sequence"], 901)
        items = self.agent_row(page)["points"]
        self.assertLess(len(items), 900)
        while page["more"]:
            page = self.viewer.snapshot(self.start + 901000, page["cursor"])
            self.assertFalse(page["reset"])
            next_items = self.agent_row(page)["points"]
            self.assertTrue(next_items)
            items.extend(next_items)
        self.assertEqual([point["observation"]["sequence"] for point in items], list(range(2, 902)))


if __name__ == "__main__":
    print(f"{STORY} on linux/{native_arch()}")
    unittest.main(verbosity=2)
