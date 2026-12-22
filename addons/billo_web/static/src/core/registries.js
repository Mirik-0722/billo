import { registry } from "@web/core/registry";

/**
 * Billo pages registry.
 *
 * Business modules register their pages here, the shell never imports them:
 *
 *   billoPages.add("products", {
 *       component: ProductsPage,
 *       icon: "fa-cube",
 *   });
 *
 * The page is reachable when the server lists a menu whose client action has
 * ``params = {'page': '<key>'}`` (see billo.workspace._billo_menus).
 */
export const billoPages = registry.category("billo_pages");
