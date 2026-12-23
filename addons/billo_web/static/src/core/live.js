import { EventBus, onWillDestroy, status, useComponent } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";

/** "Something changed" messages of the server (model ``billo.live``). */
export const billoLiveBus = new EventBus();

export const billoLiveService = {
    dependencies: ["bus_service"],
    start(env, { bus_service }) {
        bus_service.subscribe("billo.live", (payload) => billoLiveBus.trigger("change", payload));
        bus_service.start();
    },
};
registry.category("services").add("billo_live", billoLiveService);

/**
 * Reload a page when the server says one of ``topics`` changed in an active
 * branch: "sales", "stock", "products", "shifts". Several messages in a row
 * give one reload; nothing is reloaded while the tab is hidden (it is done
 * when the tab is shown again).
 *
 * @param {string[]} topics
 * @param {Function} callback called with the component as ``this``
 */
export function useBilloLive(topics, callback, { delay = 700 } = {}) {
    const component = useComponent();
    const billo = useService("billo");
    let timer = null;
    let waiting = false;
    const run = () => {
        waiting = false;
        if (status(component) !== "destroyed") {
            callback.call(component);
        }
    };
    const schedule = () => {
        if (document.hidden) {
            waiting = true;
            return;
        }
        browser.clearTimeout(timer);
        timer = browser.setTimeout(run, delay);
    };
    useBus(billoLiveBus, "change", ({ detail }) => {
        if (!detail || !(detail.topics || []).some((topic) => topics.includes(topic))) {
            return;
        }
        const active = billo.companies.map((company) => company.id);
        if (detail.company_id && active.length && !active.includes(detail.company_id)) {
            return;
        }
        schedule();
    });
    const onVisible = () => {
        if (!document.hidden && waiting) {
            schedule();
        }
    };
    document.addEventListener("visibilitychange", onVisible);
    onWillDestroy(() => {
        browser.clearTimeout(timer);
        document.removeEventListener("visibilitychange", onVisible);
    });
}
