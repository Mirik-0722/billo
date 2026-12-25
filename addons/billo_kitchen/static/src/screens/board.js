/* Billo order board: the numbers being prepared and the numbers that are ready. */
(function () {
    "use strict";
    const config = JSON.parse(document.body.dataset.config);
    const offline = document.querySelector(".billo-screen__offline");
    const clock = document.querySelector(".billo-screen__clock");
    const hint = document.querySelector(".billo-board__hint");
    let ready = null; // numbers shown as ready so far: a new one flashes

    function fill(name, numbers, fresh) {
        const list = document.querySelector('[data-list="' + name + '"]');
        list.replaceChildren(...numbers.map((number) => {
            const node = document.createElement("span");
            node.className = "billo-board__number" + (fresh.has(number) ? " billo-board__number--fresh" : "");
            node.textContent = number;
            return node;
        }));
    }
    function apply(data) {
        const fresh = new Set(ready ? data.ready.filter((n) => !ready.has(n)) : []);
        fill("cooking", data.cooking, new Set());
        fill("ready", data.ready, fresh);
        hint.hidden = data.ready.length > 0;
        ready = new Set(data.ready);
    }
    async function load() {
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
    function tick() {
        const now = new Date();
        clock.textContent = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
    }
    tick();
    load();
    setInterval(load, config.poll * 1000);
    setInterval(tick, 10000);
})();
