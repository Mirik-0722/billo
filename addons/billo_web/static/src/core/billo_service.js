import { reactive } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { router } from "@web/core/browser/router";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";

const WAREHOUSE_STORAGE_KEY = "billo.warehouse";

/**
 * Shared Billo session state: bootstrap data from the server (companies,
 * warehouses, roles, languages, visible sections), the active warehouse and
 * the open section.
 *
 * Navigation is client-side: while the Billo shell is mounted, opening a
 * section only swaps the page component and updates the URL (no new Odoo
 * action, no reload). The URL stays the section's own path
 * (/odoo/billo-products) so reload, bookmarks and back/forward keep working.
 *
 * The active warehouse is a UI preference stored in the browser. It is never
 * trusted by the server: every server method re-validates the id it receives.
 */
export const billoService = {
    dependencies: ["orm", "action", "title"],
    start(env, { orm, action, title }) {
        const state = reactive({
            status: "idle", // idle | loading | ready | error
            data: null,
            error: null,
            warehouseId: false,
            refreshing: false,
            page: null, // key of the open section (billo_pages)
            shellMounted: false,
            // Bumped when the company scope changes: pages are re-created.
            epoch: 0,
        });
        let pending = null;

        const storageKey = () => `${WAREHOUSE_STORAGE_KEY}.${user.userId}`;

        function pickWarehouse(data) {
            const warehouses = data.warehouses || [];
            const stored = Number(browser.localStorage.getItem(storageKey()));
            const found =
                warehouses.find((w) => w.id === stored) ||
                warehouses.find((w) => w.company_id === data.main_company_id) ||
                warehouses[0];
            return found ? found.id : false;
        }

        function load({ force = false } = {}) {
            if (state.status === "ready" && !force) {
                return Promise.resolve(state.data);
            }
            if (pending && !force) {
                return pending;
            }
            // A forced reload (e.g. company switch) keeps the shell on screen.
            const refresh = force && state.status === "ready";
            if (!refresh) {
                state.status = "loading";
            }
            state.refreshing = refresh;
            state.error = null;
            pending = orm
                .call("billo.workspace", "get_bootstrap", [])
                .then(
                    (data) => {
                        state.data = data;
                        state.warehouseId = pickWarehouse(data);
                        state.status = "ready";
                        return data;
                    },
                    (error) => {
                        state.status = "error";
                        state.error = error;
                        throw error;
                    }
                )
                .finally(() => {
                    pending = null;
                    state.refreshing = false;
                });
            return pending;
        }

        return {
            state,
            load,
            get data() {
                return state.data;
            },
            get warehouses() {
                return state.data?.warehouses || [];
            },
            get warehouse() {
                return this.warehouses.find((w) => w.id === state.warehouseId) || null;
            },
            get companies() {
                return state.data?.companies || [];
            },
            get allowedCompanies() {
                return state.data?.allowed_companies || [];
            },
            get mainCompany() {
                const data = state.data;
                return data ? this.companies.find((c) => c.id === data.main_company_id) : null;
            },
            get menus() {
                return state.data?.menus || [];
            },
            hasRole(role) {
                return Boolean(state.data?.roles?.[role]);
            },
            isPageAllowed(page) {
                return this.menus.some((m) => m.page === page);
            },
            setWarehouse(warehouseId) {
                if (!this.warehouses.some((w) => w.id === warehouseId)) {
                    return;
                }
                browser.localStorage.setItem(storageKey(), String(warehouseId));
                state.warehouseId = warehouseId;
            },
            /**
             * Switch active companies without reloading the browser: the user
             * context (``allowed_company_ids`` + ``cids`` cookie) is updated,
             * then the bootstrap is reloaded and the page re-created.
             */
            async setCompanies(companyIds) {
                await user.activateCompanies(companyIds, {
                    includeChildCompanies: false,
                    reload: false,
                });
                await load({ force: true });
                state.epoch++;
            },
            menuFor(page) {
                return this.menus.find((m) => m.page === page);
            },
            /**
             * Open a Billo section. Inside the shell this is a client-side
             * page switch; from elsewhere it falls back to the Odoo action.
             */
            async openPage(page) {
                const menu = this.menuFor(page);
                if (!menu) {
                    return;
                }
                if (!state.shellMounted) {
                    await action.doAction(menu.action_id, { clearBreadcrumbs: true });
                    return;
                }
                if (state.page === page) {
                    return;
                }
                state.page = page;
                const actionKey = menu.path || menu.action_id;
                router.pushState(
                    { actionStack: [{ action: actionKey, displayName: menu.name }], action: actionKey },
                    { replace: true }
                );
                title.setParts({ action: menu.name });
            },
            async setLanguage(code) {
                await orm.call("billo.workspace", "set_user_language", [code]);
                browser.location.reload();
            },
        };
    },
};

registry.category("services").add("billo", billoService);
