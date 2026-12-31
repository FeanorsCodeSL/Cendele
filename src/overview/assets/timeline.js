(() => {
    const state = window.cendele
    const history = state.history
    const timeline = document.getElementById("monitor")
    const grid = document.querySelector(".spark-grid")
    const cards = new Map(Array.from(document.querySelectorAll(".spark-card"),
        card => [card.dataset.agent, card]))
    const detail = grid ? null : cards.keys().next().value
    const range = timeline.querySelector("input")
    const earlier = document.getElementById("earlier")
    const later = document.getElementById("later")
    const resume = document.getElementById("back-live")
    const timeLabel = document.getElementById("view-time")
    const notice = document.getElementById("selection-notice")
    const coverage = document.getElementById("coverage")
    const reporting = document.getElementById("reporting")
    const links = document.querySelectorAll('.spark-card a, .spark-detail > a[href="/"], .mast a[href="/"]')
    const clock = new Intl.DateTimeFormat("en-GB", {hour: "2-digit", minute: "2-digit", second: "2-digit"})
    const number = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2, notation: "compact"})
    let initial = true
    let ticks = null

    function composeCard(card) {
        const hardware = card.querySelector(".hardware")
        const memory = card.querySelector("[data-memory]")
        const label = memory.previousElementSibling
        const status = card.querySelector(".history-status")
        const graph = card.querySelector(".memory-history")
        const marker = document.createElementNS("http://www.w3.org/2000/svg", "path")
        marker.setAttribute("class", "marker")
        graph.querySelector("svg").append(marker)
        if (detail) {
            const headings = document.getElementById("spark-readings").content.cloneNode(true)
            label.remove()
            headings.querySelector(".reading-head").append(memory)
            timeline.querySelector(".cluster-head").append(status)
            card.prepend(headings)
            card.append(graph, hardware)
            return
        }
        const summary = document.getElementById("spark-summary").content.cloneNode(true)
        summary.querySelector(".spark-heading").append(card.querySelector("h2"), status)
        summary.querySelector(".available").append(label, memory)
        summary.querySelector("details").append(graph, hardware.querySelector("h3"), hardware.querySelector("[data-network]"))
        summary.querySelector(".available").after(hardware)
        card.append(summary)
    }

    if (!cards.size) return
    const heading = document.querySelector("main h1")
    timeline.querySelector(".cluster-title").prepend(heading)
    if (grid) document.querySelector(".mast form").before(document.querySelector(".add-spark"))
    for (const card of cards.values()) composeCard(card)
    const anchor = grid ?? cards.get(detail)
    anchor.before(timeline)
    timeline.hidden = false

    function displayTime(slot) {
        const {now, wall} = state.snapshot
        return clock.format((wall + slot - now) * 1000)
    }

    function selectionQuery() {
        return history.selected === null ? "" : "?at=" + state.snapshot.boot + "." + history.selected
    }

    function syncLinks() {
        const query = selectionQuery()
        for (const link of links) {
            const href = link.pathname + query
            if (link.getAttribute("href") !== href) link.setAttribute("href", href)
        }
        if (location.search !== query) window.history.replaceState(null, "", location.pathname + query + location.hash)
    }

    function restoreSelection() {
        const at = new URLSearchParams(location.search).get("at")
        if (at === null) return
        const [boot, tick] = at.split(".")
        const slot = Number(tick)
        if (boot !== state.snapshot.boot || at !== boot + "." + slot || !history.select(slot)) {
            history.select(null, true)
        }
    }

    function select(slot) {
        if (state.connected) history.select(slot)
    }

    earlier.addEventListener("click", () => select(range.valueAsNumber - 1))
    later.addEventListener("click", () => select(range.valueAsNumber + 1))
    range.addEventListener("input", () => select(range.valueAsNumber))
    range.addEventListener("click", () => {
        if (history.selected === null) select(range.valueAsNumber)
    })
    range.addEventListener("keydown", event => {
        if (history.selected === null && event.key === "End") select(range.valueAsNumber)
    })
    resume.addEventListener("click", () => {
        select(null)
        range.focus({preventScroll: true})
    })

    function controls(connected) {
        const {oldest, now} = state.snapshot
        const slot = history.selected ?? now
        const live = history.selected === null
        const label = !connected ? "Hub disconnected" : live ? "Live" : "Selected"
        timeLabel.textContent = label + " · " + displayTime(slot)
        timeLabel.dataset.live = String(connected && live)
        range.min = oldest
        range.max = now
        range.value = slot
        range.disabled = !connected
        range.setAttribute("aria-valuetext", timeLabel.textContent)
        earlier.disabled = !connected || slot <= oldest
        later.disabled = !connected || slot >= now
        resume.hidden = live || !connected
        syncLinks()
    }

    function position(slot) {
        const {oldest, now} = state.snapshot
        if (now === oldest) return 899
        return Math.round(899 * (slot - oldest) / (now - oldest))
    }

    function trace(target, points, field, peak, identity) {
        let path = ""
        let previous = null
        for (const point of points) {
            const value = point[field]
            if (!Number.isFinite(value)) continue
            const joined = previous && previous.slot + 1 === point.slot && previous[identity] === point[identity]
            const x = position(point.slot)
            const y = Math.round(160 - value / peak * 160)
            path += (joined ? "L" : "M") + x + " " + y
            if (!joined) path += "h0.01"
            previous = point
        }
        target.setAttribute("d", path)
        return !!path
    }

    function roundPeak(max) {
        if (!(max > 0)) return 1
        const step = 10 ** Math.floor(Math.log10(max)) / 5
        return Math.max(.02, Math.ceil(max / step) * step)
    }

    function labelScale(scale, peak) {
        scale.children[0].textContent = number.format(peak)
        scale.children[1].textContent = number.format(peak / 2)
    }

    function drawHardware(points) {
        const scales = timeline.querySelectorAll(".scale")
        let empty = true
        for (const [index, path] of timeline.querySelectorAll("[data-trace]").entries()) {
            const field = path.dataset.trace
            const readings = points.map(point => point[field]).filter(Number.isFinite)
            const peak = field === "gpu_pct" ? 100 : roundPeak(Math.max(...readings))
            labelScale(scales[index], peak)
            if (trace(path, points, field, peak, "generation")) empty = false
        }
        document.getElementById("plot-state").textContent = empty ? "No hardware readings in this window" : ""
    }

    function updateTicks() {
        if (!state.snapshot) return
        const {now, oldest} = state.snapshot
        ticks ??= [...timeline.querySelectorAll(".ticks span")].filter(label => label.getClientRects().length)
        for (const [index, label] of ticks.entries()) {
            const slot = oldest + Math.round(index * (now - oldest) / (ticks.length - 1))
            label.textContent = displayTime(slot).slice(0, 5)
        }
    }

    function hardwarePoints(id) {
        return history.points(id).map(({slot, observation}) => ({
            slot, generation: observation.generation, gpu_pct: observation.measurements.gpu_pct,
            memory_stall_pct: observation.measurements.memory_stall_pct
        }))
    }

    function showReadings(card, agent) {
        const live = history.selected === null
        const offline = live && agent.status === "offline"
        const awaiting = live && agent.status === "awaiting"
        const sample = live ? agent.latest : history.point(agent.id, history.selected)?.observation
        const gap = live ? !offline && !awaiting && agent.age_ms >= 1000 : !sample
        card.classList.toggle("gap", offline || gap)
        for (const cell of card.querySelectorAll('[data-hardware-field^="gpu_"]')) {
            cell.classList.toggle("missing",
                offline || awaiting || gap || !Number.isFinite(sample?.measurements[cell.dataset.hardwareField]))
        }
        const summary = card.querySelector(".port-summary")
        const paths = sample?.measurements.network
        const speed = path => (path.rx_bps ?? 0) + (path.tx_bps ?? 0)
        const port = paths?.reduce((best, path) => !best || speed(path) > speed(best) ? path : best, null)
        if (offline || awaiting || gap || !port) {
            summary.firstElementChild.textContent = "Network"
            summary.lastElementChild.textContent = offline ? "Offline"
                : awaiting ? "Awaiting data"
                : gap ? "Gap" : "Unavailable"
            return
        }
        summary.firstElementChild.textContent = (port.transport === "rdma" ? "RDMA " : "Ethernet ") + port.port
        function rate(field) {
            const bytes = port[field]
            if (bytes == null) return "Gap"
            if (bytes >= 1073741824) return number.format(bytes / 1073741824) + " GiB/s"
            return state.seriesValue(field, bytes)
        }
        summary.lastElementChild.textContent = "↓ " + rate("rx_bps") + "  ↑ " + rate("tx_bps")
    }

    function showCards() {
        const {agents} = state.snapshot
        const fresh = agents.filter(agent => agent.status === "online" && agent.age_ms < 1000).length
        reporting.textContent = fresh + " of " + agents.length + " reporting now"
        reporting.classList.toggle("warning", fresh !== agents.length)
        for (const agent of agents) {
            const card = cards.get(agent.id)
            if (!card) continue
            trace(card.querySelector(".gpu-trend [data-trace]"), hardwarePoints(agent.id), "gpu_pct", 100, "generation")
            showReadings(card, agent)
        }
    }

    function render() {
        const {snapshot, connected} = state
        if (!snapshot) return
        if (initial) {
            initial = false
            restoreSelection()
        }
        controls(connected)
        const selected = history.selected
        if (detail) {
            drawHardware(hardwarePoints(detail))
            const gap = selected !== null && !history.point(detail, selected)
            coverage.textContent = gap ? "Gap · No report at this second" : "Memory stalls show the last 10 seconds."
            coverage.classList.toggle("warning", gap)
        } else {
            showCards()
        }
        updateTicks()
        for (const path of document.querySelectorAll(".marker")) {
            if (selected === null) {
                path.setAttribute("d", "")
                continue
            }
            const memory = Boolean(path.closest(".memory-history"))
            const x = memory ? 899 + selected - snapshot.now : position(selected)
            path.setAttribute("d", "M" + x + " 0V" + (memory ? 96 : 160))
        }
    }

    function showDisconnected() {
        if (state.snapshot) {
            controls(false)
        } else {
            timeLabel.textContent = "Hub disconnected"
            timeLabel.dataset.live = "false"
            range.disabled = true
            range.setAttribute("aria-valuetext", timeLabel.textContent)
            earlier.disabled = true
            later.disabled = true
            resume.hidden = true
        }
        reporting.textContent = ""
        notice.textContent = ""
        document.getElementById("plot-state").textContent = "Hub disconnected · Chart paused"
    }

    state.timeline = Object.freeze({position, roundPeak, labelScale, selectionQuery})

    window.addEventListener("resize", () => {
        ticks = null
        updateTicks()
    })
    document.addEventListener("cendele:history", render)
    document.addEventListener("cendele:selection", event => {
        notice.textContent = event.detail.expired ? "Selection expired. Showing live readings." : ""
        render()
    })
    document.addEventListener("cendele:disconnected", showDisconnected)
    render()
    if (document.documentElement.dataset.connection === "disconnected") showDisconnected()
})()
