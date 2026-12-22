import logging

from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.http import request

_logger = logging.getLogger(__name__)


class BilloTerminalController(http.Controller):
    @http.route("/billo/terminal/callback/<int:terminal_id>", type="http", auth="none", methods=["POST"],
                csrf=False, save_session=False)
    def callback(self, terminal_id, **kw):
        raw = request.httprequest.get_data(cache=False)
        signature = request.httprequest.headers.get("X-Billo-Signature", "")
        try:
            env = request.env(su=True)
            state = env["billo.terminal.payment"]._callback(terminal_id, raw, signature)
        except AccessError:
            return request.make_json_response({"ok": False, "error": "signature"}, status=403)
        except (UserError, ValueError):
            return request.make_json_response({"ok": False, "error": "operation"}, status=404)
        return request.make_json_response({"ok": True, "state": state})
