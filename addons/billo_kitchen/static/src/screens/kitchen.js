/* Billo kitchen screen: tickets of the paid fast-food orders, moved with one tap. */
(function () {
    "use strict";
    const config = JSON.parse(document.body.dataset.config);
    const labels = config.labels;
    const LATE_MINUTES = 10; // a ticket waiting longer turns amber
    const VERY_LATE_MINUTES = 20; // and then red
    const FORWARD = { new: "cooking", cooking: "ready", ready: "served" };
    const BACKWARD = { cooking: "new", ready: "cooking" };
    const ACTION = { new: labels.start, cooking: labels.done, ready: labels.served };

    const offline = document.querySelector(".billo-screen__offline");
    const clock = document.querySelector(".billo-screen__clock");
    const soundButton = document.querySelector(".billo-screen__sound");
    let orders = [];
    let skew = 0; // server clock minus this device's clock, seconds
    let known = null; // ids seen so far: a new one rings
    let audio = null;
    let busy = false;

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) {
            node.className = className;
        }
        if (text !== undefined) {
            node.textContent = text;
        }
        return node;
    }
    function elapsed(order) {
        const from = order.state === "ready" ? order.since : order.created;
        return Math.max(0, Math.floor(Date.now() / 1000 + skew - from));
    }
    function clockText(seconds) {
        const minutes = Math.floor(seconds / 60);
        const tail = ":" + String(seconds % 60).padStart(2, "0");
        if (minutes < 60) {
            return minutes + tail;
        }
        // an hour and more: "3:31:32", not "211:32"
        return Math.floor(minutes / 60) + ":" + String(minutes % 60).padStart(2, "0") + tail;
    }
    function ring() {
        if (!audio) {
            return;
        }
        const osc = audio.createOscillator();
        const gain = audio.createGain();
        osc.frequency.value = 880;
        gain.gain.setValueAtTime(0.2, audio.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + 0.5);
        osc.connect(gain).connect(audio.destination);
        osc.start();
        osc.stop(audio.currentTime + 0.5);
    }
    function ticket(order) {
        const node = el("article", "billo-ticket");
        node.dataset.id = order.id;
        const head = el("div", "billo-ticket__head");
        head.append(el("span", "billo-ticket__number", order.number));
        if (order.type) {
            head.append(el("span", "billo-ticket__type billo-ticket__type--" + order.type, labels[order.type] || order.type));
        }
        const time = el("span", "billo-ticket__time");
        time.dataset.timer = "1";
        head.append(time);
        node.append(head);
        const lines = el("ul", "billo-ticket__lines");
        for (const line of order.lines) {
            const item = el("li");
            item.append(el("span", "billo-ticket__qty", line.qty + " ×"));
            const name = el("span", "", line.name);
            if (line.note) {
                name.append(el("span", "billo-ticket__note", line.note));
            }
            item.append(name);
            lines.append(item);
        }
        node.append(lines);
        if (order.note) {
            node.append(el("p", "billo-ticket__order-note", order.note));
        }
        const actions = el("div", "billo-ticket__actions");
        if (BACKWARD[order.state]) {
            const back = el("button", "billo-ticket__btn billo-ticket__btn--back", labels.back);
            back.type = "button";
            back.addEventListener("click", () => move(order, BACKWARD[order.state]));
            actions.append(back);
        }
        const forward = el("button", "billo-ticket__btn", ACTION[order.state]);
        forward.type = "button";
        forward.addEventListener("click", () => move(order, FORWARD[order.state]));
        actions.append(forward);
        node.append(actions);
        return node;
    }
    function tick() {
        const now = new Date();
        clock.textContent = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
        for (const order of orders) {
            const node = document.querySelector('.billo-ticket[data-id="' + order.id + '"]');
            if (!node) {
                continue;
            }
            const seconds = elapsed(order);
            node.querySelector("[data-timer]").textContent = clockText(seconds);
            const waiting = order.state !== "ready";
            node.classList.toggle("billo-ticket--late", waiting && seconds >= LATE_MINUTES * 60 && seconds < VERY_LATE_MINUTES * 60);
            node.classList.toggle("billo-ticket--very-late", waiting && seconds >= VERY_LATE_MINUTES * 60);
        }
    }
    function render() {
        for (const column of document.querySelectorAll(".billo-kds__col")) {
            const state = column.dataset.state;
            const list = column.querySelector(".billo-kds__list");
            const mine = orders.filter((o) => o.state === state);
            column.querySelector(".billo-kds__count").textContent = mine.length;
            list.replaceChildren(...(mine.length ? mine.map(ticket) : [el("p", "billo-kds__empty", labels.empty)]));
        }
        tick();
    }
    function apply(data) {
        skew = data.now - Date.now() / 1000;
        orders = data.orders || [];
        const ids = new Set(orders.filter((o) => o.state === "new").map((o) => o.id));
        if (known && [...ids].some((id) => !known.has(id))) {
            ring();
        }
        known = new Set([...(known || []), ...ids]);
        render();
    }
    async function load() {
        if (busy) {
            return;
        }
        try {
            const response = await fetch(config.data_url, { cache: "no-store", referrerPolicy: "no-referrer" });
            if (!response.ok) {
                throw new Error(response.status);
            }
            apply(await response.json());
            offline.hidden = true;
        } catch {
            offline.hidden = false;
        }
    }
    async function move(order, state) {
        if (busy) {
            return;
        }
        busy = true;
        for (const button of document.querySelectorAll('.billo-ticket[data-id="' + order.id + '"] button')) {
            button.disabled = true;
        }
        try {
            const response = await fetch(config.set_url, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ order_id: order.id, state }),
                referrerPolicy: "no-referrer",
            });
            const data = await response.json();
            if (data.orders) {
                apply(data);
            }
            offline.hidden = true;
        } catch {
            offline.hidden = false;
        } finally {
            busy = false;
        }
    }
    soundButton.addEventListener("click", () => {
        if (audio) {
            audio.close();
            audio = null;
        } else {
            audio = new (window.AudioContext || window.webkitAudioContext)();
            ring();
        }
        soundButton.setAttribute("aria-pressed", audio ? "true" : "false");
    });
    load();
    setInterval(load, config.poll * 1000);
    setInterval(tick, 1000);
})();
