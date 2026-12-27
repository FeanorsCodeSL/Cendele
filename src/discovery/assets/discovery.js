(() => {
    const panel = document.querySelector("[data-discovery]")
    const list = panel.querySelector("ul")
    const spark = panel.dataset.discovery
    const state = window.cendele
    let previous

    function card({source, label, available}) {
        const item = document.createElement("li")
        item.dataset.service = available ? "available" : "missing"
        const title = document.createElement("p")
        title.textContent = source
        const names = document.createElement("strong")
        names.textContent = label
        item.append(title, names)
        return item
    }

    function display(service) {
        if (service.available) return service.names.join(" · ") || "Model name unavailable"
        return (service.missing_seconds ?? 3) < 3 ? "Waiting for metrics" : "Service unavailable"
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
                    source: agent.name + " · " + service.endpoint,
                    label: display(service),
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
