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

    function syncLinks() {
        const selected = history.selected
        const query = selected === null ? "" : "?at=" + state.snapshot.boot + "." + selected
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

    function includedSum(services, field) {
        const counts = services.map(service => service[field]).filter(Number.isFinite)
        const sum = counts.reduce((total, count) => total + count, 0)
        return counts.length && Number.isSafeInteger(sum) ? sum : null
    }

    function aggregate(services, matches, totals) {
        const eligible = []
        const identities = []
        let source = null
        let engine = null
        for (const service of services) {
            const match = matches.find(item => item.head === service.id && item.endpoint === service.endpoint &&
                item.generation === service.generation && item.eligible)
            if (!match) continue
            eligible.push(service)
            identities.push([match.id, match.generation, match.model, match.workers,
                service.engines.filter(row => row.tokens_per_second != null).map(row => row.scope)])
            if (!engine && service.engines.length) {
                source = match
                engine = service.engines[0]
            }
        }
        const excluded = services.length - eligible.length
        const values = totals ?? {
            tokens_per_second: includedSum(eligible, "tokens_per_second"),
            waiting: includedSum(eligible, "waiting"),
            partial: excluded > 0 || eligible.some(row => row.partial)
        }
        return {
            ...values, source, engine, excluded, count: services.length,
            p95_ms: engine?.p95_ms, cache_pct: engine?.cache_pct,
            rateIdentity: JSON.stringify(identities),
            latencyIdentity: engine && JSON.stringify([source.id, source.generation, source.model, source.workers, engine.scope])
        }
    }

    function clusterAt(slot) {
        const services = []
        const matches = []
        for (const {id} of state.snapshot.agents) {
            const point = history.point(id, slot)
            if (!point) continue
            services.push(...point.inference)
            matches.push(...point.membership.filter(match => match.head === id))
        }
        return aggregate(services, matches)
    }

    function showCluster(values) {
        const {count, excluded, source, engine, partial} = values
        const included = count - excluded
        const gap = !count && history.selected !== null
        const missing = gap ? "Gap" : "Unavailable"
        for (const cell of timeline.querySelectorAll("[data-cluster]")) {
            const field = cell.dataset.cluster
            const value = values[field]
            const key = field === "p95_ms" ? "first_token_ms" : field
            const text = Number.isFinite(value) ? state.seriesValue(key, value) : missing
            const [reading, unit] = text.split(" ")
            cell.querySelector("strong").textContent = reading
            cell.querySelector("span").textContent = unit ?? ""
            cell.classList.toggle("missing", !unit)
        }
        const model = count === 1 && source?.model ? source.model : count ? count + (count === 1 ? " service" : " services") : ""
        document.getElementById("source-name").textContent = model
        let scope = ""
        if (engine) {
            const agent = state.snapshot.agents.find(item => item.id === source.head)
            scope = "Latency and cache · " + agent.name + " · " + source.endpoint
            if (engine.scope !== "service") scope += " · Engine " + engine.scope
            if (engine.first_count != null) {
                scope += " · " + engine.first_count + (engine.first_count === 1 ? " first token" : " first tokens") + " in 1 min"
            }
        }
        document.getElementById("engine-source").textContent = scope
        let text = included + " of " + count + (count === 1 ? " service" : " services") + " included"
        if (excluded) text += " · " + excluded + " excluded"
        if (partial) text += " · Partial total"
        coverage.textContent = !count ? (gap ? "Gap · No service readings" : "No service readings") : text
        coverage.classList.toggle("warning", gap || (!!count && partial))
    }

    function xPosition(slot) {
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
            const x = xPosition(point.slot)
            const y = Math.round(160 - value / peak * 160)
            path += (joined ? "L" : "M") + x + " " + y
            if (!joined) path += "h0.01"
            previous = point
        }
        target.setAttribute("d", path)
        return !!path
    }

    function scale(values) {
        const max = Math.max(...values.filter(Number.isFinite))
        if (!(max > 0)) return 1
        const step = 10 ** Math.floor(Math.log10(max)) / 5
        return Math.max(.02, Math.ceil(max / step) * step)
    }

    function drawPlot(points) {
        const scales = timeline.querySelectorAll(".scale")
        const traces = timeline.querySelectorAll("[data-trace]")
        let empty = true
        for (const [index, path] of traces.entries()) {
            const field = path.dataset.trace
            const peak = field === "gpu_pct" ? 100 : scale(points.map(point => point[field]))
            const labels = scales[index].children
            labels[0].textContent = number.format(peak)
            labels[1].textContent = number.format(peak / 2)
            const identity = detail ? "generation" : index ? "latencyIdentity" : "rateIdentity"
            if (trace(path, points, field, peak, identity)) empty = false
        }
        updateTicks()
        document.getElementById("plot-state").textContent = !empty ? ""
            : detail ? "No hardware readings in this window" : "No eligible rates in this window"
    }

    function updateTicks() {
        if (!state.snapshot) return
        const {now, oldest} = state.snapshot
        const labels = [...timeline.querySelectorAll(".ticks span")].filter(label => label.getClientRects().length)
        for (const [index, label] of labels.entries()) {
            const slot = oldest + Math.round(index * (now - oldest) / (labels.length - 1))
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
            const points = hardwarePoints(detail)
            drawPlot(points)
            const gap = selected !== null && !history.point(detail, selected)
            coverage.textContent = gap ? "Gap · No report at this second" : "Memory stalls show the last 10 seconds."
            coverage.classList.toggle("warning", gap)
        } else {
            const points = []
            for (let slot = snapshot.oldest; slot <= snapshot.now; slot++) {
                points.push({slot, ...clusterAt(slot)})
            }
            const values = selected === null
                ? aggregate(snapshot.inference.services, snapshot.membership, snapshot.inference.totals)
                : points[selected - snapshot.oldest]
            showCluster(values)
            drawPlot(points)
            showCards()
        }
        for (const path of document.querySelectorAll(".marker")) {
            if (selected === null) {
                path.setAttribute("d", "")
                continue
            }
            const memory = Boolean(path.closest(".memory-history"))
            const x = memory ? 899 + selected - snapshot.now : xPosition(selected)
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

    window.addEventListener("resize", updateTicks)
    document.addEventListener("cendele:history", render)
    document.addEventListener("cendele:selection", event => {
        notice.textContent = event.detail.expired ? "Selection expired. Showing live readings." : ""
        render()
    })
    document.addEventListener("cendele:disconnected", showDisconnected)
    render()
    if (document.documentElement.dataset.connection === "disconnected") showDisconnected()
})()
