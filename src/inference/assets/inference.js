(() => {
    const state = window.cendele
    const panel = document.querySelector("[data-inference]")
    const spark = panel.dataset.inference
    const rows = panel.querySelector("[data-inference-rows]")
    const totals = panel.querySelector("[data-inference-totals]")
    const serviceTemplate = document.getElementById("inference-service")
    const engineTemplate = document.getElementById("inference-engine")
    const fields = ["tokens_per_second", "waiting", "cache_pct", "p95_ms"]

    function waiting(count) {
        return count == null ? "Unavailable" : count + " waiting"
    }

    function summary(node, values) {
        const rate = state.seriesValue("tokens_per_second", values.tokens_per_second)
        const label = values.partial ? "Partial total" : "Total"
        node.toggleAttribute("data-partial", values.partial)
        node.textContent = label + " · " + rate + " · " + waiting(values.waiting)
    }

    function chart(svg, field, points) {
        const {snapshot, history} = state
        let peak = field === "cache_pct" ? 100 : 1
        for (const point of points) peak = Math.max(peak, point.engine[field] ?? 0)
        let path = ""
        let previous = null
        for (const {slot, engine} of points) {
            const value = engine[field]
            if (!Number.isFinite(value)) continue
            const x = 899 + slot - snapshot.now
            const y = Math.round(56 - 52 * (value / peak))
            const connected = previous !== null && previous + 1 === slot
            path += (connected ? "L" : "M") + x + " " + y
            if (!connected) path += "h0.1"
            previous = slot
        }
        const x = 899 + history.selected - snapshot.now
        svg.querySelector(".inference-trend").setAttribute("d", path)
        svg.querySelector(".inference-selection").setAttribute("d", history.selected == null ? "" : "M" + x + " 0V60")
    }

    function matching(service, row) {
        return row.endpoint === service.endpoint && row.generation === service.generation
    }

    function engineCard(service, engine, points, freshness) {
        const card = engineTemplate.content.firstElementChild.cloneNode(true)
        card.dataset.engine = engine.scope
        card.querySelector("h4").textContent = engine.scope === "service" ? "Service" : "Engine " + engine.scope
        const base = "service/" + service.endpoint + "/" + service.generation + "/" + engine.scope + "/"
        function show(key, value, metric) {
            const target = card.querySelector("[data-" + key + "]")
            const age = freshness[base + metric]
            const stale = age >= 3000
            target.textContent = stale ? "Stale · " + Math.floor(age / 1000) + " s" : value
            target.toggleAttribute("data-warning", stale)
        }
        show("rate", state.seriesValue("tokens_per_second", engine.tokens_per_second), "tokens")
        show("waiting", waiting(engine.waiting), "waiting")
        show("cache", state.seriesValue("cache_pct", engine.cache_pct).replace(" %", "%"), "cache")
        const count = engine.first_count
        const insufficient = count == null || count < 20
        show("p95", insufficient ? "Insufficient data" : state.seriesValue("first_token_ms", engine.p95_ms), "buckets")
        card.querySelector("[data-first-count]").textContent = count == null ? "Count unavailable"
            : count + (count === 1 ? " first token" : " first tokens")
        const readings = []
        for (const point of points) {
            const row = point.inference.find(row => matching(service, row))
            const value = row?.engines.find(item => item.scope === engine.scope)
            if (value) readings.push({slot: point.slot, engine: value})
        }
        card.querySelectorAll("svg").forEach((svg, i) => chart(svg, fields[i], readings))
        return card
    }

    function serviceCard(agent, service, observation, points, live) {
        const card = serviceTemplate.content.firstElementChild.cloneNode(true)
        card.dataset.inferenceService = service.endpoint
        const source = observation?.services.find(row => matching(service, row))
        card.querySelector("h3").textContent = source?.names.join(" · ") || "Model name unavailable"
        card.querySelector("[data-inference-source]").textContent = agent.name + " · " + service.endpoint + " · Last 15 min"
        const text = card.querySelector("[data-inference-summary]")
        if (service.engines.length > 1) summary(text, service)
        else if (!service.engines.length) text.textContent = "Service unavailable"
        else text.hidden = true
        for (const engine of service.engines) {
            card.append(engineCard(service, engine, points, live ? agent.freshness : {}))
        }
        return card
    }

    function render() {
        const {snapshot, history} = state
        if (!snapshot?.inference || !history) return
        const live = history.selected == null
        const cards = []
        for (const agent of snapshot.agents) {
            if (spark && agent.id !== spark) continue
            const point = live ? null : history.point(agent.id, history.selected)
            const services = live ? snapshot.inference.services.filter(row => row.id === agent.id) : point?.inference ?? []
            const points = history.points(agent.id)
            if (!services.length && points.some(item => item.inference.length)) {
                const gap = document.createElement("p")
                const missing = live ? agent.age_ms >= 1000 : !point
                gap.textContent = agent.name + (missing ? " · Gap" : " · No service readings")
                cards.push(gap)
            }
            for (const service of services) {
                cards.push(serviceCard(agent, service, live ? agent.latest : point.observation, points, live))
            }
        }
        totals.hidden = !live || !!spark || snapshot.inference.totals == null
        if (!totals.hidden) summary(totals, snapshot.inference.totals)
        rows.replaceChildren(...cards)
        panel.hidden = !cards.length
    }

    document.addEventListener("cendele:history", render)
    document.addEventListener("cendele:selection", render)
    render()
})()
