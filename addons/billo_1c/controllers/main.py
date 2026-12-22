from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request


class BilloOnecController(http.Controller):
    @http.route("/billo/1c/package/<int:package_id>", type="http", auth="user", methods=["GET"])
    def download(self, package_id, **kw):
        package = request.env["billo.onec.package"].sudo().browse(package_id).exists()
        if not package:
            raise request.not_found()
        try:
            content = package.with_user(request.env.user)._download()
        except AccessError:
            raise request.not_found() from None
        return request.make_response(content, headers=[
            ("Content-Type", "application/zip"),
            ("Content-Disposition", f'attachment; filename="{package.name}.zip"'),
        ])
