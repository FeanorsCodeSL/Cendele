# Discover serving endpoints from bounded local evidence

A Hub on TrueNAS may have no route to a model endpoint. A worker can take part in inference without exposing a server. Read the local inventory and one shared metrics response on an agent, with an explicit allowlist for additional local bindings. Identify a deployment by reporting machine, canonical endpoint and observed service generation. Use socket metadata and a worker name signal for peer evidence. Network sweeps, privileged Docker inspection and mandatory launcher changes would require access beyond a read-only agent. A model name alone cannot identify a deployment.

Enumerating the whole TCP table each second exceeds the CPU budget on a Spark. Keep socket identifiers and one process path locally to request fresh evidence directly. Periodic inventories trade bounded discovery delay for lower cost without extending the life of a lost connection.

Governs [Discovery](../specification/discovery/README.md), [Local models and metrics](../specification/discovery/models.md) and [local evidence](../../src/discovery/local.blood), [peer checks](../../src/discovery/native/peers.c), [model inventory](../../src/discovery/inventory.blood) and [metrics](../../src/discovery/metrics.blood).
