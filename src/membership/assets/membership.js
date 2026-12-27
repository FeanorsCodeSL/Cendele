(() => {
    const state = window.cendele
    const list = document.querySelector("[data-matches]")
    const panel = document.querySelector("#membership")
    const feedback = document.querySelector("#review [role=status]")
    const controls = document.querySelector("#match-controls")
    const descriptions = {
        partial: "A worker reported a link that both Sparks haven't verified.",
        competing: "The evidence points to more than one serving endpoint.",
        stale: "Waiting for fresh readings from all participants.",
        collecting: "Checking for three consecutive matching readings.",
        reciprocal: "The Sparks reported matching connections three times.",
        duplicate: "The same endpoint reported conflicting services."
    }
    let previous
    let pending = false
    let savedRevision = null

    function element(tag, text) {
        const node = document.createElement(tag)
        node.textContent = text
        return node
    }

    function decide(form, match, verb) {
        form.action = "/api/v1/matches/" + match.id + "/" + verb
        form.addEventListener("submit", async event => {
            event.preventDefault()
            if (pending || !state.connected) return
            pending = true
            updateButtons()
            savedRevision = null
            feedback.textContent = "Saving your decision…"
            try {
                const response = await fetch(form.action, {
                    method: "POST",
                    body: new URLSearchParams({
                        csrf: document.querySelector('input[name="csrf"]').value,
                        revision: match.revision
                    })
                })
                if (response.status === 401) return location.replace("/login")
                if (!response.ok && response.status !== 409) throw new Error("Cannot save match")
                const updated = await response.json()
                if (response.ok) savedRevision = updated.revision
                feedback.textContent = response.ok
                    ? "Decision saved."
                    : "The evidence changed. Review the current match before deciding."
                const records = state.snapshot.membership
                const index = records.findIndex(row => row.revision === match.revision)
                if (index >= 0) {
                    records.splice(index, 1, ...(updated ? [updated] : []))
                    render()
                }
            } catch {
                feedback.textContent = "Could not verify the decision. Check the current match before trying again."
            } finally {
                pending = false
                updateButtons()
            }
        })
    }

    function updateButtons() {
        for (const button of list.querySelectorAll("button")) button.disabled = pending || !state.connected
    }

    function participant(name, label) {
        const card = document.createElement("article")
        card.append(element("p", label), element("strong", name))
        return card
    }

    function service(match, names) {
        const section = document.createElement("section")
        section.dataset.match = match.status
        const title = element(panel ? "h3" : "h2", match.model || "Model name unavailable")
        const label = match.status[0].toUpperCase() + match.status.slice(1)
        title.append(element("span", label))
        const head = names.get(match.head)
        const workers = match.workers.map(id => names.get(id))
        section.append(title, element("p", head + " · " + match.endpoint))
        if (match.status === "inferred" || match.status === "confirmed") {
            section.append(element("p", "Workers · " + workers.join(", ")))
        } else if (workers.length && !panel) {
            const cards = document.createElement("div")
            cards.className = "match-peers"
            cards.append(participant(head, "Serving Spark"))
            for (const worker of workers) {
                cards.append(participant(worker, match.status === "dismissed" ? "Separate Spark" : "Possible worker"))
            }
            section.append(cards)
        }
        if (match.status === "unresolved") {
            const reason = descriptions[match.basis] || "The worker evidence is incomplete."
            section.append(element("p", reason + " Excluded from totals."))
            if (!panel && match.reviewable) {
                const actions = controls.content.cloneNode(true)
                const [confirm, dismiss] = actions.querySelectorAll("form")
                decide(confirm, match, "confirm")
                decide(dismiss, match, "dismiss")
                section.append(actions)
            }
        }
        return section
    }

    function render() {
        if (!state.snapshot) return
        const {membership, agents} = state.snapshot
        const names = new Map(agents.map(agent => [agent.id, agent.name]))
        const slot = state.history?.selected
        const records = slot == null ? membership : agents.flatMap(agent =>
            state.history.point(agent.id, slot)?.membership.filter(row => row.head === agent.id) ?? [])
        const rows = records.filter(row => row.status !== "independent")
        if (panel) panel.hidden = !rows.length
        if (savedRevision && !rows.some(row => row.revision === savedRevision)) {
            feedback.textContent = ""
            savedRevision = null
        }
        const key = JSON.stringify(rows)
        if (key !== previous) {
            previous = key
            list.replaceChildren(...rows.map(match => service(match, names)))
            if (!panel && !rows.length) list.append(element("p", "No worker matches to review."))
        }
        updateButtons()
    }

    document.addEventListener("cendele:snapshot", render)
    document.addEventListener("cendele:history", render)
    document.addEventListener("cendele:selection", render)
    document.addEventListener("cendele:disconnected", () => {
        for (const button of list.querySelectorAll("button")) button.disabled = true
    })
    render()
})()
