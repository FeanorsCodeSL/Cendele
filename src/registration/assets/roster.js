(() => {
    const cards = new Map(Array.from(document.querySelectorAll("[data-agent]"),
        card => [card.dataset.agent, card.querySelector("[data-memory]")]))
    const overview = document.getElementById("overview")

    function render({agents}) {
        if (overview && (cards.size !== agents.length || agents.some(agent => !cards.has(agent.id)))) {
            location.reload()
            return
        }
        for (const {id, latest} of agents) {
            const reading = cards.get(id)
            if (!reading) continue
            const text = latest
                ? window.cendele.seriesValue("memory_available", latest.measurements.memory_available)
                : "Awaiting data"
            if (text !== reading.textContent) reading.textContent = text
        }
    }

    document.addEventListener("cendele:snapshot", event => render(event.detail))
    if (window.cendele.snapshot) render(window.cendele.snapshot)
})()
