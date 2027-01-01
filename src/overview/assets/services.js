(() => {
    const state = window.cendele
    const {history, timeline} = state
    if (!timeline) return
    const span = 900
    const hues = 8
    const patterns = [0, 1, 2, 0, 1, 0, 2, 0]
    const styles = 24
    const monitor = document.getElementById("monitor")
    const body = monitor.querySelector(".services tbody")
    const panel = monitor.querySelector(".services")
    const rowTemplate = document.getElementById("service-row").content.firstElementChild
    const chart = document.getElementById("service-lines")
    const scale = monitor.querySelector(".scale")
    const plotState = document.getElementById("plot-state")
    const averageLegend = document.getElementById("average-legend")
    const coverage = document.getElementById("coverage")
    const figures = new Map(Array.from(monitor.querySelectorAll("[data-cluster]"), cell => [cell.dataset.cluster, cell]))
    const recorded = new Map()
    const drawn = new Map()
    const reasons = {
        partial: "Both Sparks have not verified the same link.",
        competing: "Another model could own the same worker.",
        stale: "Waiting for fresh readings from every Spark in the group.",
        collecting: "Checking for three matching readings.",
        duplicate: "One address reported conflicting services."
    }
    let hovered = null
    let focused = null

    function counted(count, noun) {
        return count + " " + noun + (count === 1 ? "" : "s")
    }

    function speedOf(service) {
        return service.averaged ? service.average_tokens_per_second : service.tokens_per_second
    }

    function sourceOf(service, observation) {
        return observation?.services.find(row => row.endpoint === service.endpoint && row.generation === service.generation)
    }

    function runOf(agent, service, observation, slot) {
        const key = service.endpoint + "|" + service.generation
        let run = agent.runs.get(key)
        if (!run) {
            run = {
                key, endpoint: service.endpoint, generation: service.generation, kind: null, names: [], named: -1,
                averaged: false, style: null, slots: 0,
                present: new Uint8Array(span), speeds: new Float64Array(span).fill(NaN), scopes: new Array(span).fill("")
            }
            agent.runs.set(key, run)
        }
        const source = sourceOf(service, observation)
        if (source?.names.length && slot >= run.named) {
            run.names = source.names
            run.named = slot
        }
        run.kind = state.engineKind(source) ?? run.kind
        run.averaged ||= Boolean(service.averaged)
        return run
    }

    function record(agent, index, point) {
        agent.points[index] = point
        for (const run of agent.runs.values()) {
            run.slots -= run.present[index]
            run.present[index] = 0
            run.speeds[index] = NaN
        }
        if (!point) return
        for (const service of point.inference) {
            const run = runOf(agent, service, point.observation, point.slot)
            const field = service.averaged ? "average_tokens_per_second" : "tokens_per_second"
            run.slots += 1 - run.present[index]
            run.present[index] = 1
            run.speeds[index] = speedOf(service) ?? NaN
            run.scopes[index] = field + service.engines.filter(engine => engine[field] != null).map(engine => engine.scope).join()
        }
    }

    function readWindow() {
        const {agents, now} = state.snapshot
        const known = new Set(agents.map(agent => agent.id))
        for (const id of recorded.keys()) if (!known.has(id)) recorded.delete(id)
        for (const {id} of agents) {
            const agent = recorded.get(id) ?? {points: new Array(span).fill(null), runs: new Map()}
            recorded.set(id, agent)
            for (let slot = Math.max(0, now - span + 1); slot <= now; slot++) {
                const point = history.point(id, slot)
                if (agent.points[slot % span] !== point) record(agent, slot % span, point)
            }
            for (let index = now + 1; index < span; index++) {
                if (agent.points[index]) record(agent, index, null)
            }
        }
    }

    function shownServices() {
        const {agents, inference, membership} = state.snapshot
        const slot = history.selected
        return agents.map(agent => {
            const point = slot === null ? null : history.point(agent.id, slot)
            const observation = slot === null ? agent.latest : point?.observation
            const services = slot === null ? inference.services.filter(row => row.id === agent.id) : point?.inference ?? []
            const matches = (slot === null ? membership : point?.membership ?? []).filter(row => row.head === agent.id)
            const reporting = slot === null ? agent.status === "online" && agent.age_ms < 1000 : point !== null
            return {agent, reporting, services: services.map(service => {
                const source = sourceOf(service, observation)
                const match = matches.find(row => row.endpoint === service.endpoint && row.generation === service.generation)
                const run = runOf(recorded.get(agent.id), service, observation, slot ?? state.snapshot.now)
                return {service, source, match, run, kind: state.engineKind(source) ?? run.kind}
            })}
        })
    }

    function linesOf({agent, reporting, services}) {
        const {runs} = recorded.get(agent.id)
        const shown = new Map(services.map(item => [item.run, item]))
        const lines = new Map()
        for (const run of runs.values()) {
            if (!run.slots && !shown.has(run)) {
                runs.delete(run.key)
                continue
            }
            const key = [agent.id, run.endpoint, run.kind ?? "vllm", run.names[0] ?? ""].join("|")
            const line = lines.get(key) ?? {key, agent, reporting, endpoint: run.endpoint, runs: [], current: null}
            line.runs.push(run)
            line.current = shown.get(run) ?? line.current
            lines.set(key, line)
        }
        const order = new Intl.Collator("en", {numeric: true})
        const retained = state.retainedRuns(agent)
        return [...lines.values()].filter(line => line.current || line.runs.some(retained))
            .sort((a, b) => order.compare(a.endpoint, b.endpoint) || order.compare(a.key, b.key))
    }

    function assignStyles(lines) {
        const taken = new Set()
        for (const line of lines) {
            line.style = line.runs.find(run => run.style !== null && !taken.has(run.style))?.style ?? null
            if (line.style !== null) taken.add(line.style)
        }
        let next = 0
        for (const line of lines) {
            while (taken.has(next)) next++
            if (line.style === null && next < styles) {
                line.style = next
                taken.add(next)
            }
            for (const run of line.runs) run.style = line.style
        }
    }

    function applyStyle(node, style) {
        const hue = style === null ? "none" : String(style % hues)
        const pattern = style === null ? "0" : String((patterns[style % hues] + Math.floor(style / hues)) % 3)
        if (node.dataset.hue !== hue) node.dataset.hue = hue
        if (node.dataset.pattern !== pattern) node.dataset.pattern = pattern
    }

    function highest(lines) {
        let max = 0
        for (const line of lines) {
            for (const {speeds} of line.runs) {
                for (let index = 0; index < span; index++) if (speeds[index] > max) max = speeds[index]
            }
        }
        return max
    }

    function runPath({speeds, scopes}, peak) {
        const {oldest, now} = state.snapshot
        let path = ""
        let last = -1
        let height = 0
        let held = null
        for (let slot = oldest; slot <= now; slot++) {
            const index = slot % span
            const speed = speeds[index]
            if (Number.isNaN(speed)) continue
            const x = timeline.position(slot)
            const y = Math.round(160 - speed / peak * 160)
            const joined = last === slot - 1 && last >= 0 && scopes[last % span] === scopes[index]
            if (joined && y === height) {
                held = x
            } else {
                if (held !== null) path += "H" + held
                held = null
                path += joined ? "L" + x + " " + y : "M" + x + " " + y + "h0.01"
            }
            last = slot
            height = y
        }
        return held === null ? path : path + "H" + held
    }

    function setPath(path, value) {
        if (path.getAttribute("d") !== value) path.setAttribute("d", value)
    }

    function createLine(key) {
        const group = document.createElementNS("http://www.w3.org/2000/svg", "g")
        group.dataset.line = key
        for (const name of ["average-band", "service-line"]) {
            const path = document.createElementNS("http://www.w3.org/2000/svg", "path")
            path.setAttribute("class", name)
            group.append(path)
        }
        const row = rowTemplate.cloneNode(true)
        row.dataset.serviceRow = key
        return {group, row}
    }

    function reconcile(parent, children) {
        const kept = new Set(children)
        for (const child of [...parent.children]) if (!kept.has(child)) child.remove()
        let next = parent.firstElementChild
        for (const child of children) {
            if (child === next) next = next.nextElementSibling
            else parent.insertBefore(child, next)
        }
    }

    function drawLines(lines) {
        const keys = new Set(lines.map(line => line.key))
        for (const key of drawn.keys()) if (!keys.has(key)) drawn.delete(key)
        const max = highest(lines)
        const peak = timeline.roundPeak(max)
        let empty = true
        let averaged = false
        for (const line of lines) {
            if (!drawn.has(line.key)) drawn.set(line.key, createLine(line.key))
            const {group, row} = drawn.get(line.key)
            const paths = line.runs.map(run => runPath(run, peak))
            const band = paths.filter((path, index) => line.runs[index].averaged).join("")
            const path = paths.join("")
            setPath(group.firstElementChild, band)
            setPath(group.lastElementChild, path)
            applyStyle(group, line.style)
            applyStyle(row, line.style)
            row.toggleAttribute("data-averaged", line.runs.some(run => run.averaged))
            if (path) empty = false
            if (band) averaged = true
        }
        timeline.labelScale(scale, peak)
        averageLegend.hidden = !averaged
        plotState.textContent = empty ? "No speed readings in this window" : ""
        reconcile(chart, lines.map(line => drawn.get(line.key).group))
    }

    function setText(node, text) {
        if (node.textContent !== text) node.textContent = text
    }

    function fill(cell, {value = "", unit = "", note = "", missing = false}) {
        setText(cell.querySelector("strong"), value)
        setText(cell.querySelector("span"), unit)
        const small = cell.querySelector("small")
        if (small) setText(small, note)
        cell.classList.toggle("missing", missing)
    }

    function measured(key, value) {
        const text = state.seriesValue(key, value)
        const split = text.indexOf(" ")
        return {value: text.slice(0, split), unit: text.slice(split + 1)}
    }

    function absent(value, note = "") {
        return {value, note, missing: true}
    }

    function sumReading(kind, service, field) {
        const value = service[field]
        if (value == null) return absent(state.reported(kind, field, service.averaged) ? "Unavailable" : "Not reported")
        const known = service.engines.filter(engine => engine[field] != null).length
        const reading = field === "tokens_per_second" ? measured(field, value) : {value: measured(field, value).value}
        return {...reading, note: known < service.engines.length ? known + " of " + counted(service.engines.length, "engine") : ""}
    }

    function speedReading(kind, service) {
        const averaged = service.averaged || !state.reported(kind, "tokens_per_second")
        if (!averaged) return sumReading(kind, service, "tokens_per_second")
        if (service.average_tokens_per_second != null) {
            return {...measured("average", service.average_tokens_per_second), note: "One-minute average, not live"}
        }
        return service.averaged ? absent("Insufficient data", "Average needs one full minute") : absent("Unavailable")
    }

    function worstReading(service, key, values) {
        const {length} = values
        const count = service.engines.length
        const scope = count === 1 ? "" : "Highest of " + (length < count ? length + " of " : "") + count
        return {...measured(key, Math.max(...values)), note: scope}
    }

    function latencyReading(kind, service) {
        const engines = service.engines
        if (!state.reported(kind, "p95_ms", service.averaged)) return absent("Not reported")
        const values = engines.filter(engine => engine.first_count >= 20 && engine.p95_ms != null).map(engine => engine.p95_ms)
        if (values.length) return worstReading(service, "first_token_ms", values)
        if (!engines.length || engines.some(engine => engine.first_count >= 20)) return absent("Unavailable")
        const counts = engines.map(engine => engine.first_count).filter(Number.isFinite)
        return absent("Insufficient data", counts.length ? Math.max(...counts) + " of 20 first tokens" : "Needs one full minute")
    }

    function cacheReading(kind, service) {
        const values = service.engines.map(engine => engine.cache_pct).filter(Number.isFinite)
        if (values.length) return worstReading(service, "cache_pct", values)
        return absent(state.reported(kind, "cache_pct", service.averaged) ? "Unavailable" : "Not reported")
    }

    function absence({agent, reporting}) {
        if (reporting) return {value: "—", note: "Not running at this moment."}
        if (history.selected === null && agent.status === "offline") return {value: "Offline", note: "The Spark is offline."}
        return {value: "Gap", note: "The Spark did not report at this second."}
    }

    function exclusion({match, source}) {
        if (match?.eligible) return ""
        if (match) return reasons[match.basis] ?? "The worker evidence is incomplete."
        if (source?.available) return "Its group has not been checked yet."
        return state.engineKind(source) === "unidentified" ? "This address answers without saying which engine it runs."
            : "The service is not answering."
    }

    function showNote(node, item, gone) {
        const reason = item ? exclusion(item) : ""
        const empty = item && !reason && !item.service.engines.length
        const review = Boolean(item?.match?.reviewable) && history.selected === null
        const text = gone ? gone.note : reason ? "Excluded from totals. " + reason : empty ? "Running, but it gives no readings. Open its Spark to see why." : ""
        node.hidden = !text
        node.classList.toggle("warning", Boolean(reason))
        const key = text + review
        if (node.dataset.shown === key) return
        node.dataset.shown = key
        node.textContent = text
        if (!review) return
        const link = document.createElement("a")
        link.href = "/matches"
        link.textContent = "Review match"
        node.append(" ", link)
    }

    function showSparks(cell, agent, match) {
        const query = timeline.selectionQuery()
        const workers = match && match.status !== "dismissed" ? match.workers : []
        const possible = match?.status === "unresolved"
        const names = [agent.id, ...workers].map(id => state.snapshot.agents.find(row => row.id === id)?.name ?? "Unknown Spark")
        const key = JSON.stringify([names, workers, possible])
        if (cell.dataset.shown !== key) {
            cell.dataset.shown = key
            cell.replaceChildren(...names.map((name, index) => {
                const entry = document.createElement("div")
                const link = document.createElement("a")
                link.dataset.spark = [agent.id, ...workers][index]
                link.textContent = name
                if (index && possible) entry.append("Possible worker ")
                entry.append(link)
                return entry
            }))
        }
        for (const link of cell.querySelectorAll("a")) {
            const href = "/sparks/" + link.dataset.spark + query
            if (link.getAttribute("href") !== href) link.setAttribute("href", href)
        }
    }

    function showRow(line) {
        const {row} = drawn.get(line.key)
        const {agent, current, runs} = line
        const cell = field => row.querySelector('[data-reading="' + field + '"]')
        const latest = runs.reduce((best, run) => run.named > best.named ? run : best)
        const names = current?.source?.names.length ? current.source.names : latest.names
        const kind = current ? current.kind : latest.kind
        const gone = current ? null : absence(line)
        setText(row.querySelector(".service-name"), names.join(" · ") || "Model name unavailable")
        setText(row.querySelector(".service-engine"), state.engineLabel(kind) + " · " + line.endpoint)
        row.toggleAttribute("data-absent", !current)
        showNote(row.querySelector(".service-note"), current, gone)
        showSparks(cell("sparks"), agent, current?.match)
        const service = current?.service
        const missing = gone && absent(gone.value)
        fill(cell("speed"), missing ?? speedReading(kind, service))
        fill(cell("running"), missing ?? sumReading(kind, service, "running"))
        fill(cell("waiting"), missing ?? sumReading(kind, service, "waiting"))
        fill(cell("first_token"), missing ?? latencyReading(kind, service))
        fill(cell("cache"), missing ?? cacheReading(kind, service))
    }

    function sum(items, field) {
        const counts = items.map(item => item.service[field]).filter(Number.isFinite)
        const total = counts.reduce((all, count) => all + count, 0)
        return counts.length && Number.isSafeInteger(total) ? total : null
    }

    function predatesRunning({service}) {
        return service.running == null && !service.partial
    }

    function selectedTotals(items, included) {
        return {
            tokens_per_second: sum(included, "tokens_per_second"),
            running: included.some(predatesRunning) ? null : sum(included, "running"),
            waiting: sum(included, "waiting"),
            averaged: included.filter(item => item.service.averaged).length,
            partial: included.length < items.length || included.some(item => item.service.partial)
        }
    }

    function unread(line) {
        if (line.current || line.reporting) return false
        const {points} = recorded.get(line.agent.id)
        const {oldest, now} = state.snapshot
        let slot = history.selected ?? now
        while (slot > oldest && !points[slot % span]) slot--
        return line.runs.some(run => run.present[slot % span])
    }

    function sentences(items, included, totals) {
        const silent = included.filter(item => !state.reported(item.kind, "waiting", item.service.averaged)).length
        const notes = [included.length + " of " + counted(items.length, "service") + " included" +
            (included.length < items.length ? " · " + (items.length - included.length) + " excluded" : "") + "."]
        if (!included.length) notes.push("No figure can be added up until a service is included.")
        else if (totals.partial) {
            notes.push(included.some(item => item.service.partial)
                ? "Partial totals: some readings are missing, so the real figures may be higher."
                : "Partial totals: excluded services are not added.")
        }
        if (totals.averaged) {
            notes.push("Live speed leaves out " + counted(totals.averaged, "service") + " that " +
                (totals.averaged === 1 ? "gives" : "give") + " only a one-minute average.")
        }
        if (silent && silent < included.length) {
            notes.push("The queue leaves out " + counted(silent, "service") + " whose engine does not report one.")
        }
        if (included.some(predatesRunning)) {
            notes.push("Requests in progress cannot be added up because an older agent does not send them.")
        }
        return notes.join(" ")
    }

    function showTotals(shown, lines) {
        const items = shown.flatMap(entry => entry.services)
        const included = items.filter(item => item.match?.eligible)
        const reporting = shown.some(entry => entry.reporting)
        const live = history.selected === null
        const totals = (live && state.snapshot.inference.totals) || selectedTotals(items, included)
        for (const [field, cell] of figures) {
            const value = totals[field]
            const given = included.some(item => state.reported(item.kind, field, item.service.averaged))
            if (!items.length) fill(cell, absent(reporting ? "—" : live ? "Unavailable" : "Gap"))
            else if (value == null) fill(cell, absent(included.length && !given ? "Not reported" : "Unavailable"))
            else if (field === "tokens_per_second") fill(cell, measured(field, value))
            else fill(cell, {value: measured(field, value).value, unit: value === 1 ? "request" : "requests"})
        }
        const silent = lines.filter(unread).length
        const summary = items.length ? sentences(items, included, totals)
            : reporting ? "No model is running on the Sparks that report."
            : live ? "No Spark is reporting, so nothing can be read."
            : "Gap · No Spark reported at this second."
        setText(coverage, silent && reporting
            ? summary + (items.length ? " Partial totals: " : " ") + counted(silent, "service") +
                " cannot be read because the Spark is not reporting." : summary)
        coverage.classList.toggle("warning", silent > 0 || (items.length ? totals.partial : !reporting))
    }

    function emphasise() {
        const key = hovered ?? focused
        chart.toggleAttribute("data-emphasis", drawn.has(key))
        for (const [id, {group, row}] of drawn) {
            group.toggleAttribute("data-active", id === key)
            row.toggleAttribute("data-active", id === key)
        }
    }

    function render(changed) {
        if (!state.snapshot?.inference) return
        if (changed || state.snapshot.agents.some(({id}) => !recorded.has(id))) readWindow()
        const shown = shownServices()
        const lines = shown.flatMap(linesOf)
        if (changed || lines.length !== drawn.size || lines.some(line => !drawn.has(line.key))) {
            assignStyles(lines)
            drawLines(lines)
        }
        for (const line of lines) showRow(line)
        reconcile(body, lines.map(line => drawn.get(line.key).row))
        panel.hidden = !lines.length
        showTotals(shown, lines)
        emphasise()
    }

    function serviceAt(event) {
        return event.target.closest("tr")?.dataset.serviceRow ?? null
    }

    for (const type of ["mouseover", "click"]) {
        body.addEventListener(type, event => {
            hovered = serviceAt(event)
            emphasise()
        })
    }
    body.addEventListener("mouseleave", () => {
        hovered = null
        emphasise()
    })
    body.addEventListener("focusin", event => {
        focused = serviceAt(event)
        emphasise()
    })
    body.addEventListener("focusout", () => {
        focused = null
        emphasise()
    })
    document.addEventListener("cendele:history", () => render(true))
    document.addEventListener("cendele:selection", () => render(false))
    render(true)
})()
