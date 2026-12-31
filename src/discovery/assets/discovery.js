(() => {
    const panel = document.querySelector("[data-discovery]")
    const list = panel.querySelector("ul")
    const spark = panel.dataset.discovery
    const state = window.cendele
    let previous

    const metricsOption = {
        sglang: "Start it with --enable-metrics to see its speed and first token.",
        trtllm: "Set return_perf_metrics and enable_iter_perf_stats to true in its options to see its readings.",
        ollama: "Update Ollama to 0.41 or later to see its readings."
    }
    const limits = {
        "metrics-off": kind => "Metrics are off. " + (metricsOption[kind?.replace("nim-", "")] ?? "Turn them on in its start command to see its readings."),
        "slots-off": () => "Start it without --no-slots to see its speed and requests in progress.",
        "sleep-enabled": () => "Started with --sleep-idle-seconds. Reading it would wake the model, so only its name is shown.",
        upgrade: () => "Update SGLang to 1.0.1 or later to see its speed. Reading the metrics of this version would interrupt its answers.",
        "runner-unreachable": () => "Its model processes run inside a container, so live speed is not visible. Run it on the host to see it.",
        denied: kind => kind
            ? "It refuses readings without a key, so only its name is shown."
            : "This address answers without saying which engine it runs. Add its kind to /etc/cendele/agent.json.",
        unconfirmed: () => "Its start command is not visible. Reading it could wake a sleeping model, so only its name is shown."
    }

    function card({source, label, available, hint}) {
        const item = document.createElement("li")
        item.dataset.service = available ? "available" : "missing"
        const title = document.createElement("p")
        title.textContent = source
        const names = document.createElement("strong")
        names.textContent = label
        item.append(title, names)
        if (hint) {
            const note = document.createElement("p")
            note.dataset.limited = ""
            note.textContent = hint
            item.append(note)
        }
        return item
    }

    function display(service) {
        if (service.available) return service.names.join(" · ") || "Model name unavailable"
        if (service.limited === "denied") return "Engine not identified"
        return (service.missing_seconds ?? 3) < 3 ? "Waiting for metrics" : "Service unavailable"
    }

    function engineName(service) {
        if (!service.kind && service.limited === "denied") return "Unknown engine"
        return state.engineLabel?.(service.kind)
    }

    function render() {
        if (!state.snapshot) return
        const rows = []
        const slot = state.history?.selected
        let observed = false
        for (const agent of state.snapshot.agents) {
            if (spark && agent.id !== spark) continue
            const reading = slot == null ? agent.latest : state.history.point(agent.id, slot)?.observation
            if (!reading || (slot == null && agent.age_ms >= 1000)) continue
            observed = true
            for (const service of reading.services) {
                rows.push({
                    source: [agent.name, engineName(service), service.endpoint].filter(Boolean).join(" · "),
                    label: display(service),
                    hint: limits[service.limited]?.(service.kind),
                    available: service.available
                })
            }
        }
        panel.hidden = !observed
        const current = JSON.stringify(rows)
        if (previous === current) return
        previous = current
        list.replaceChildren(...rows.map(card))
    }

    document.addEventListener("cendele:snapshot", render)
    document.addEventListener("cendele:history", render)
    document.addEventListener("cendele:selection", render)
    render()
})()
