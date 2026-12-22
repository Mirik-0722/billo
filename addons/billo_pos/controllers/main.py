from odoo import http
from odoo.http import request

from odoo.addons.billo_brand.controllers.main import DEVICE_COOKIE_AGE


class BilloPosController(http.Controller):
    @http.route("/billo/pos/connect", type="jsonrpc", auth="user")
    def billo_pos_connect(self, config_id):
        """Connect this computer to a cash desk: cashiers then sign in here
        with their PIN and the cash desk opens."""
        current = request.env["billo.workspace"]._billo_current_device()
        device, token = request.env["billo.pos"].connect_device(int(config_id), current or None)
        if token:
            request.future_response.set_cookie(
                "billo_device", token, max_age=DEVICE_COOKIE_AGE, httponly=True, samesite="Lax",
                secure=request.httprequest.scheme == "https",
            )
        return device._billo_info()
