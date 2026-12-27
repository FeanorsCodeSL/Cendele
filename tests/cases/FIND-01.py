from collections.abc import Callable

from agents import issue_code, snapshot
from discovery import ADDITIONAL, HOST, PRIMARY, configured_agent, local_service, primary, worker_connection
from hub import installation, native_arch, wait_until
from web import Client

STORY = "STORY:FIND-01"


def reading(admin: Client, check: Callable[[dict], bool], description: str, after: int = 0) -> dict:
    result = {}

    def ready() -> bool:
        row = snapshot(admin)["agents"][0]["latest"]
        if not row or row["tick"] <= after:
            return False
        if row["measurements"].get("memory_available") is None:
            raise AssertionError("A local service failure suppressed hardware readings")
        if "private" in str(row["services"]):
            raise AssertionError("Unexpected disclosure from model inventory or labels")
        if not check(primary(row)):
            return False
        result.update(row)
        return True

    wait_until(ready, description, timeout=22)
    return result


def main() -> None:
    with installation(native_arch()) as hub:
        hub.init()
        hub.start()
        admin = Client(hub)
        admin.sign_in()
        with local_service(hub) as source, configured_agent(hub.network) as agent:
            agent.pair(issue_code(admin, HOST), hub.issuer_digest())
            agent.start()
            original = reading(admin, lambda s: s.get("names") == ["Original"], "Discovering the first model")
            endpoints = [entry["endpoint"] for entry in original["services"]]
            if endpoints != [PRIMARY, ADDITIONAL]:
                raise AssertionError("The configured binding or canonical endpoint identity is incorrect")
            initial = primary(original)
            if initial["engines"] != [{
                "scope": "0", "tokens": 42, "cache": 0.125, "waiting": 0, "first_count": 24,
                "buckets": [{"upper_seconds": 0.5, "count": 21}, {"upper_seconds": None, "count": 24}],
            }]:
                raise AssertionError("Unexpected typed metrics from the shared scrape")
            source.change("Original", "Alias", "Alias")
            alias = reading(admin, lambda s: s.get("names") == ["Original", "Alias"],
                            "Refreshing the unchanged model inventory")
            if primary(alias)["generation"] != initial["generation"]:
                raise AssertionError("An alias addition changed the run identity")
            calls = [r["path"] for r in source.requests() if r["port"] == 8000]
            boundaries = [i for i, path in enumerate(calls) if path == "/v1/models"]
            if boundaries != [1, 17] or alias["tick"] - original["tick"] != 15:
                raise AssertionError("Expected 15 metrics reads per inventory interval with no second scrape")

            source.change("Replacement", "Replica")
            replaced = reading(admin, lambda s: s.get("names") == ["Replacement", "Replica"],
                               "Detecting a model change before the scheduled refresh")
            if primary(replaced)["generation"] == initial["generation"] or replaced["tick"] >= alias["tick"] + 15:
                raise AssertionError("The model change did not refresh the service promptly")
            if "Replica" not in admin.request("/").expect(200).text:
                raise AssertionError("Initial dashboard omitted the replacement inventory")

            for fault in ("deny", "redirect", "broken", "large"):
                label = "Public-" + fault
                source.change(label, "private", inventory=fault)
                reading(admin, lambda s: s.get("names") == [label], "Retaining the metrics label on " + fault)
            source.change("/private/model", inventory="deny")
            reading(admin, lambda s: s.get("available") and not s["names"], "Suppressing an unsafe label")

            for fault in ("deny", "redirect", "broken", "large", "slow"):
                name = "Valid-" + fault
                source.change(name)
                before = reading(admin, lambda s: s.get("names") == [name], "Rediscovering a permitted service")
                source.change(name, metrics=fault)
                missing = reading(admin, lambda s: s.get("available") is False,
                                  "Suppressing a " + fault + " response", before["tick"])
                if primary(missing)["names"] or primary(missing)["engines"]:
                    raise AssertionError("Exposed stale service data while metrics were invalid")
                if not any(s["endpoint"] == ADDITIONAL and s["available"] for s in missing["services"]):
                    raise AssertionError("A failing endpoint suppressed the independent local service")
            for request in source.requests():
                if request["auth"] or request["port"] not in (8000, 8100) or request["path"] not in ("/metrics", "/v1/models"):
                    raise AssertionError("The reader followed a redirect, left the allowlist or sent credentials")
            source.stop()
            stopped = reading(admin, lambda s: s.get("missing_seconds", 0) >= 3, "Flagging a withdrawn service")
            if stopped["tick"] <= missing["tick"] or "Service unavailable" not in admin.request("/").expect(200).text:
                raise AssertionError("Withdrawal did not leave a warning alongside fresh hardware")
            with worker_connection(hub, agent) as connection:
                def linked(worker: bool = True, after: int = 0) -> bool:
                    row = snapshot(admin)["agents"][0]["latest"]
                    expected = dict(connection.peer, worker=worker)
                    return (row["tick"] > after and row["peers"] == [expected]
                            and expected["local_ip"] in row["addresses"])

                wait_until(linked, "Observing the worker signal and established coordination socket")
                start = snapshot(admin)["agents"][0]["latest"]["tick"]
                scans = connection.unrelated_reads()
                wait_until(lambda: linked(after=start + 2), "Checking a stable worker on consecutive reports")
                if connection.unrelated_reads() > scans:
                    raise AssertionError("Stable worker detection repeatedly read unrelated process names")
                connection.withdraw_worker()
                wait_until(lambda: linked(False), "Withdrawing worker evidence while the socket remains open")
            wait_until(lambda: not snapshot(admin)["agents"][0]["latest"]["peers"],
                       "Dropping withdrawn worker evidence")
            if "private" in agent.logs() or "private" in hub.logs():
                raise AssertionError("Sensitive service data was logged")
    print(STORY, "verified local discovery, inventory changes, service isolation and bounded requests")


if __name__ == "__main__":
    main()
