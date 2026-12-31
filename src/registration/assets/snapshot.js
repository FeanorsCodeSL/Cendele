(() => {
    const target = document.querySelector("main")
    const warning = document.createElement("p")
    warning.id = "connection-warning"
    warning.setAttribute("role", "alert")
    warning.hidden = true
    target.prepend(warning)
    const display = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2})
    const fields = Object.freeze({
        memory_available: ["GiB", 1073741824],
        memory_total: ["GiB", 1073741824],
        agent_memory: ["MiB", 1048576],
        memory_stall_pct: ["%", 1],
        gpu_pct: ["%", 1],
        gpu_watts: ["W", 1],
        gpu_celsius: ["°C", 1],
        system_celsius: ["°C", 1],
        rx_bps: ["MiB/s", 1048576],
        tx_bps: ["MiB/s", 1048576],
        tokens_per_second: ["tokens/s", 1],
        first_token_ms: ["ms", 1],
        average: ["tokens/s", 1],
        running: ["in progress", 1],
        waiting: ["queued", 1],
        cache_pct: ["%", 1]
    })

    function seriesValue(key, value) {
        if (!Object.hasOwn(fields, key) || !Number.isFinite(value)) return "Unavailable"
        const [unit, scale] = fields[key]
        const scaled = value / scale
        if (scaled > 0 && scaled < 0.005) return "<" + display.format(0.01) + " " + unit
        return display.format(scaled) + " " + unit
    }

    const state = window.cendele = {
        snapshot: null,
        connected: false,
        lastUpdate: null,
        seriesValue,
        fields
    }

    function disconnect() {
        const last = state.lastUpdate ? " Last update at " + state.lastUpdate.toLocaleTimeString() + "." : ""
        warning.textContent = "Hub disconnected. Retrying." + last
        warning.hidden = false
        const wasDisconnected = document.documentElement.dataset.connection === "disconnected"
        document.documentElement.dataset.connection = "disconnected"
        const wasConnected = state.connected
        state.connected = false
        if (wasConnected || !wasDisconnected) document.dispatchEvent(new CustomEvent("cendele:disconnected"))
    }

    async function refresh() {
        const start = performance.now()
        const previous = state.connected && state.snapshot?.cursor
        const url = "/api/v1/snapshot" + (previous ? "?cursor=" + encodeURIComponent(previous) : "")
        const controller = new AbortController()
        const deadline = setTimeout(() => controller.abort(), 3000)
        try {
            const response = await fetch(url, {cache: "no-store", signal: controller.signal})
            if (response.status === 401) {
                location.replace("/login")
                return
            }
            if (!response.ok) throw new Error("Snapshot unavailable")
            const snapshot = await response.json()
            if (!Array.isArray(snapshot.agents)) throw new Error("Invalid roster")
            state.snapshot = snapshot
            state.connected = true
            state.lastUpdate = new Date()
            warning.hidden = true
            document.documentElement.dataset.connection = "connected"
            document.dispatchEvent(new CustomEvent("cendele:snapshot", {detail: snapshot}))
        } catch {
            disconnect()
        } finally {
            clearTimeout(deadline)
        }
        const elapsed = performance.now() - start
        setTimeout(refresh, state.connected ? Math.max(100, 1000 - elapsed) : 1000)
    }

    window.addEventListener("offline", disconnect)
    window.addEventListener("pageshow", event => {
        if (event.persisted) location.reload()
    })
    refresh()
})()
