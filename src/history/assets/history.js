(() => {
    const state = window.cendele
    const windows = new Map()
    const cards = new Map()
    let selected = null
    let boot = null

    for (const card of document.querySelectorAll(".spark-card[data-agent]")) {
        card.append(document.querySelector("#memory-history").content.cloneNode(true))
        cards.set(card.dataset.agent, {
            reading: card.querySelector("[data-memory]"),
            status: card.querySelector(".history-status"),
            path: card.querySelector(".history-line"),
            end: card.querySelector(".history-end")
        })
    }

    state.history = Object.freeze({
        get selected() { return selected },
        point(id, slot) { return windows.get(id)?.get(slot) ?? null },
        points(id) { return Object.freeze([...windows.get(id)?.values() ?? []].sort((a, b) => a.slot - b.slot)) },
        select
    })

    function notify(name, detail) {
        document.dispatchEvent(new CustomEvent("cendele:" + name, {detail}))
    }

    function select(slot, expired = false) {
        if (slot !== null && (!Number.isSafeInteger(slot) || !state.snapshot ||
            slot < state.snapshot.oldest || slot > state.snapshot.now)) return false
        selected = slot
        if (state.snapshot) render(state.snapshot)
        notify("selection", {slot, expired})
        return true
    }

    function receive(snapshot) {
        const restart = boot !== null && boot !== snapshot.boot
        boot = snapshot.boot
        if (snapshot.reset || restart) windows.clear()
        for (const agent of snapshot.agents) {
            const slots = windows.get(agent.id) ?? new Map()
            for (const slot of slots.keys()) if (slot < snapshot.oldest) slots.delete(slot)
            for (const point of agent.points) slots.set(point.slot, Object.freeze(point))
            windows.set(agent.id, slots)
        }
        if (snapshot.reset || restart) notify("reset", snapshot)
        if (selected !== null && (restart || selected < snapshot.oldest)) select(null, true)
        render(snapshot)
        notify("history", snapshot)
    }

    function trace(id, now) {
        const slots = windows.get(id)
        let scale = 1
        for (const {observation: {measurements}} of slots.values()) {
            scale = Math.max(scale, measurements.memory_total ?? measurements.memory_available ?? 0)
        }
        let path = ""
        let connected = false
        for (let x = 0; x < 900; x++) {
            const bytes = slots.get(now - 899 + x)?.observation.measurements.memory_available
            if (Number.isFinite(bytes)) {
                const y = Math.round(92 - 88 * bytes / scale)
                path += (connected ? "L" : "M") + x + " " + y
                if (!connected) path += "h0.1"
            }
            connected = Number.isFinite(bytes)
        }
        return path
    }

    function render(snapshot) {
        const time = new Date(snapshot.wall * 1000).toLocaleTimeString()
        for (const agent of snapshot.agents) {
            const card = cards.get(agent.id)
            if (!card) continue
            const {id, status, age_ms, freshness} = agent
            const live = selected === null
            const stale = agent.memory_status === "stale"
            let statusText = "Online"
            if (status === "offline") statusText = "Offline · last report " + Math.floor(age_ms / 1000) + " s ago"
            if (status === "awaiting") statusText = "Awaiting data"
            if (status === "online" && stale) {
                statusText += " · Memory stale · " + Math.floor(freshness.memory_available / 1000) + " s ago"
            }
            const observation = live
                ? (age_ms < 1000 ? agent.latest : null)
                : state.history.point(id, selected)?.observation
            let reading = state.seriesValue("memory_available", observation?.measurements.memory_available)
            if (!live && reading === "Unavailable") reading = "Gap"
            if (live && status === "awaiting") reading = "Awaiting data"
            if (live && status === "offline") reading = "—"
            card.reading.textContent = reading
            card.status.textContent = state.connected ? statusText : "Hub disconnected"
            card.status.dataset.warning = String(stale || status === "offline" || !state.connected)
            card.path.setAttribute("d", trace(id, snapshot.now))
            card.end.textContent = time
        }
    }

    function showDisconnected() {
        for (const card of cards.values()) {
            card.status.textContent = "Hub disconnected"
            card.status.dataset.warning = "true"
        }
    }

    document.addEventListener("cendele:snapshot", event => receive(event.detail))
    document.addEventListener("cendele:disconnected", showDisconnected)
    if (state.snapshot) receive(state.snapshot)
    if (document.documentElement.dataset.connection === "disconnected") showDisconnected()
})()
