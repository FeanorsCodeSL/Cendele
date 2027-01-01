(() => {
    const state = window.cendele
    const panel = document.querySelector("[data-inference]")
    const spark = panel.dataset.inference
    const rows = panel.querySelector("[data-inference-rows]")
    const totals = panel.querySelector("[data-inference-totals]")
    const serviceTemplate = document.getElementById("inference-service")
    const engineTemplate = document.getElementById("inference-engine")
    const fields = ["tokens_per_second", "average_tokens_per_second", "running", "waiting", "cache_pct", "p95_ms"]
    const engines = Object.freeze({
        vllm: "vLLM",
        sglang: "SGLang",
        tensorfold: "TensorFold",
        llamacpp: "llama.cpp",
        ollama: "Ollama",
        trtllm: "TensorRT-LLM",
        "nim-vllm": "NIM (vLLM)",
        "nim-sglang": "NIM (SGLang)"
    })
    const averaging = ["ollama", "trtllm"]
    const unreported = Object.freeze({
        llamacpp: ["waiting", "cache_pct", "first_count", "p95_ms"],
        ollama: ["cache_pct"],
        trtllm: ["tokens_per_second"]
    })
    const slotReads = ["waiting", "first_count", "p95_ms"]

    function engineLabel(kind) {
        const key = kind ?? "vllm"
        return Object.hasOwn(engines, key) ? engines[key] : "Unknown engine"
    }

    function engineKind(source) {
        return source?.kind ?? (source?.limited === "denied" ? "unidentified" : null)
    }

    function reported(kind, field, averaged = false) {
        const key = kind ?? "vllm"
        if (field === "average_tokens_per_second") return averaging.includes(key)
        if (averaged && field === "tokens_per_second") return false
        if (!averaged && key === "ollama" && slotReads.includes(field)) return false
        return !(Object.hasOwn(unreported, key) && unreported[key].includes(field))
    }

    state.engineKind = engineKind
    state.engineLabel = engineLabel
    state.reported = reported

    function retainedRuns(agent, points = state.history.points(agent.id)) {
        const selected = state.history.selected
        const marked = new Set()
        const runs = new Map()
        const latest = new Map()
        function observe(observation, included) {
            for (const endpoint of observation.stopped ?? []) {
                marked.add(endpoint)
                if (included) {
                    runs.delete(endpoint)
                    latest.delete(endpoint)
                }
            }
            if (!included) return
            for (const {endpoint, generation, available} of observation.services) {
                latest.set(endpoint, generation)
                if (!available) continue
                if (!runs.has(endpoint)) runs.set(endpoint, new Set())
                runs.get(endpoint).add(generation)
            }
        }
        for (const {slot, observation} of points) observe(observation, selected === null || slot <= selected)
        if (selected === null && agent.latest) observe(agent.latest, true)
        return ({endpoint, generation}) => !marked.has(endpoint) ||
            latest.get(endpoint) === generation || runs.get(endpoint)?.has(generation)
    }

    state.retainedRuns = retainedRuns

    function hasRetainedService(agent, points) {
        const retained = retainedRuns(agent, points)
        return points.some(point => point.inference.some(retained))
    }

    function absent(kind, field, averaged) {
        return reported(kind, field, averaged) ? "Unavailable" : "Not reported"
    }

    function amount(count, unit, name, missing) {
        return count == null ? name + " " + missing : count + " " + unit
    }

    function summary(node, values, speed) {
        const missing = values.partial ? "unavailable" : "not reported"
        const parts = [values.partial ? "Partial total" : "Total"]
        parts.push(speed ?? (values.tokens_per_second == null ? "Speed " + missing
            : state.seriesValue("tokens_per_second", values.tokens_per_second)))
        if (values.running !== undefined) parts.push(amount(values.running, "in progress", "In progress", "unavailable"))
        parts.push(amount(values.waiting, "waiting", "Queue", missing))
        node.toggleAttribute("data-partial", values.partial)
        node.textContent = parts.join(" · ")
    }

    function clusterSummary(values) {
        summary(totals, values)
        if (values.averaged) {
            totals.textContent += " · " + values.averaged + " averaged " +
                (values.averaged === 1 ? "service" : "services") + " left out of speed"
        }
    }

    function averageSpeed(service) {
        if (!service.averaged) return undefined
        if (service.average_tokens_per_second == null) return "Averaged speed needs one full minute"
        return state.seriesValue("average", service.average_tokens_per_second) + " averaged over 1 min"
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

    function engineCard(service, source, engine, points, freshness) {
        const kind = source?.kind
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
        function value(key, field) {
            return engine[field] == null ? absent(kind, field, engine.averaged) : state.seriesValue(key, engine[field])
        }
        show("rate", value("tokens_per_second", "tokens_per_second"), "tokens")
        show("average", engine.averaged && engine.average_tokens_per_second == null ? "Insufficient data"
            : value("average", "average_tokens_per_second"), "completed")
        card.querySelector("[data-average]").parentElement.hidden = !engine.averaged && reported(kind, "tokens_per_second")
        show("running", value("running", "running"), "running")
        show("waiting", engine.waiting == null ? absent(kind, "waiting", engine.averaged) : engine.waiting + " waiting", "waiting")
        show("cache", value("cache_pct", "cache_pct").replace(" %", "%"), "cache")
        const count = engine.first_count
        const insufficient = count == null || count < 20
        const measuresFirst = reported(kind, "p95_ms", engine.averaged)
        show("p95", !measuresFirst ? "Not reported" : insufficient ? "Insufficient data"
            : state.seriesValue("first_token_ms", engine.p95_ms), "buckets")
        card.querySelector("[data-first-count]").textContent = !measuresFirst ? "" : count == null ? "Count unavailable"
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
        card.querySelector("[data-inference-source]").textContent = [
            agent.name, ...source ? [engineLabel(engineKind(source))] : [], service.endpoint, "Last 15 min"
        ].join(" · ")
        const text = card.querySelector("[data-inference-summary]")
        if (service.engines.length > 1) summary(text, service, averageSpeed(service))
        else if (!service.engines.length) {
            text.textContent = source?.available ? "No readings"
                : engineKind(source) === "unidentified" ? "Engine not identified" : "Service unavailable"
        }
        else text.hidden = true
        for (const engine of service.engines) {
            card.append(engineCard(service, source, engine, points, live ? agent.freshness : {}))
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
            if (!services.length && hasRetainedService(agent, points)) {
                const gap = document.createElement("p")
                const missing = live ? agent.age_ms >= 1000 : !point
                gap.textContent = agent.name + (missing ? " · Gap" : " · No service readings")
                cards.push(gap)
            }
            for (const service of services) {
                cards.push(serviceCard(agent, service, live ? agent.latest : point.observation, points, live))
            }
        }
        totals.hidden = !live || !!spark || !snapshot.inference.services.length || snapshot.inference.totals == null
        if (!totals.hidden) clusterSummary(snapshot.inference.totals)
        rows.replaceChildren(...cards)
        panel.hidden = !cards.length
    }

    document.addEventListener("cendele:history", render)
    document.addEventListener("cendele:selection", render)
    render()
})()
