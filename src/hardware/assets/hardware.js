(() => {
    const {seriesValue} = window.cendele
    const template = document.getElementById("hardware-card")
    const portTemplate = document.getElementById("hardware-port")
    const panels = new Map()
    const byPort = new Intl.Collator(undefined, {numeric: true})
    for (const card of document.querySelectorAll("article[data-agent]")) {
        const panel = template.content.firstElementChild.cloneNode(true)
        card.append(panel)
        panels.set(card.dataset.agent, {
            driver: panel.querySelector("[data-gpu-driver]"),
            sensors: panel.querySelectorAll("[data-hardware-field]"),
            network: panel.querySelector("[data-network]")
        })
    }

    function reading(field, value, age, unavailable) {
        if (age >= 3000) return "Stale · " + Math.floor(age / 1000) + " s"
        if (value == null) return age == null ? unavailable : "Gap"
        return field === "link" ? value : seriesValue(field, value)
    }

    function update(target, text) {
        if (target.textContent !== text) target.textContent = text
        target.toggleAttribute("data-stale", text.startsWith("Stale"))
    }

    const driverSupport = {unverified: "not yet verified", unsupported: "unsupported driver"}
    const driverSource = {
        shared: "read directly from the driver",
        nvml: "read through NVIDIA's management library",
        none: "GPU activity and power not available"
    }

    function showDriver(target, driver) {
        const text = driver
            ? ["Driver " + driver.version, driverSupport[driver.support], driverSource[driver.source]].filter(Boolean).join(" · ")
            : ""
        if (target.textContent !== text) target.textContent = text
        target.hidden = !text
    }

    function showPorts(target, paths, freshness, unavailable) {
        const ports = new Map()
        for (const path of paths ?? []) ports.set(path.transport + "/" + path.port, path)
        for (const key of Object.keys(freshness)) {
            const [group, transport, port] = key.split("/")
            if (group !== "network" || !port) continue
            const id = transport + "/" + port
            if (!ports.has(id)) ports.set(id, {transport, port})
        }
        if (!ports.size) {
            target.textContent = unavailable
            return
        }
        const rows = document.createDocumentFragment()
        for (const id of [...ports.keys()].sort(byPort.compare)) {
            const path = ports.get(id)
            const row = portTemplate.content.firstElementChild.cloneNode(true)
            row.dataset.networkPort = path.port
            row.dataset.transport = path.transport
            const rdma = path.transport === "rdma"
            row.querySelector("[data-network-name]").textContent = (rdma ? "RDMA " : "Ethernet ") + path.port
            for (const element of row.querySelectorAll("[data-network-field]")) {
                const field = element.dataset.networkField
                if (field === "link" && !rdma) {
                    element.remove()
                    continue
                }
                const age = freshness["network/" + id + "/" + field]
                const missing = field === "link" ? unavailable : "Gap"
                update(element, reading(field, path[field], age, missing))
            }
            rows.append(row)
        }
        target.replaceChildren(rows)
    }

    function render() {
        const {snapshot, history} = window.cendele
        if (!snapshot) return
        const selected = history?.selected
        for (const agent of snapshot.agents) {
            const panel = panels.get(agent.id)
            if (!panel) continue
            const live = selected == null
            const offline = live && agent.status === "offline"
            const latest = live ? agent.latest : history.point(agent.id, selected)?.observation
            const gap = live ? agent.age_ms >= 1000 : !latest
            const measurements = offline || gap ? null : latest?.measurements
            const freshness = live && !offline ? agent.freshness ?? {} : {}
            const missing = offline ? "Offline" : gap ? "Gap" : !latest ? "Awaiting data" : "Unavailable"
            showDriver(panel.driver, offline ? null : latest?.driver)
            for (const element of panel.sensors) {
                const field = element.dataset.hardwareField
                update(element, reading(field, measurements?.[field], freshness[field], missing))
            }
            showPorts(panel.network, measurements?.network, freshness, missing)
        }
    }

    document.addEventListener("cendele:snapshot", () => {
        if (!window.cendele.history) render()
    })
    document.addEventListener("cendele:history", render)
    document.addEventListener("cendele:selection", render)
    render()
})()
