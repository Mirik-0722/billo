import { registry } from "@web/core/registry";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";
import { odooExceptionTitleMap } from "@web/core/errors/error_dialogs";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";

/**
 * The cash desk never names Odoo. These two handlers run before the ones of
 * the Odoo cash screen and say the same in Billo's words: the connection is
 * lost (once), and an error the server answered with.
 */
function billoOfflineHandler(env, error, originalError) {
    if (!(originalError instanceof ConnectionLostError)) {
        return false;
    }
    const network = env.services.pos?.data?.network;
    if (!network) {
        return false;
    }
    if (!network.warningTriggered) {
        env.services.dialog.add(AlertDialog, {
            title: _t("No connection"),
            body: _t("The cash desk keeps working: sales are saved on this computer and sent when the connection is back."),
            confirmLabel: _t("Continue"),
        });
        network.warningTriggered = true;
    }
    return true;
}

function billoServerErrorHandler(env, error, originalError) {
    if (!(originalError instanceof RPCError) || !env.services.pos) {
        return false;
    }
    if (odooExceptionTitleMap.has(originalError.exceptionName) || odoo.debug === "assets") {
        return false; // a message for the user, or a developer's traceback: unchanged
    }
    env.services.dialog.add(AlertDialog, {
        title: _t("The server could not do this"),
        body: originalError.data?.message || _t("Try again. If it repeats, tell the manager."),
    });
    return true;
}

registry.category("error_handlers").add("billo-pos-offline", billoOfflineHandler, { sequence: 1 });
registry.category("error_handlers").add("billo-pos-server-error", billoServerErrorHandler, { sequence: 2 });
