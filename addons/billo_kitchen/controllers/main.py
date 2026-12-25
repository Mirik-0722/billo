import json

from odoo import http
from odoo.exceptions import ValidationError
from odoo.http import request

from odoo.addons.billo_kitchen.models.kitchen import POLL_SECONDS


class BilloKitchenController(http.Controller):
    """Kitchen screen and order board of a fast-food branch.

    Both open by the secret link of the branch (no sign-in: a tablet in the
    kitchen, a TV in the hall). The link decides the branch; the pages show
    order numbers and dishes only.
    """

    def _company(self, kind, token):
        company = request.env["billo.kitchen"].sudo()._company_by_token(kind, token)
        if not company:
            raise request.not_found()
        return company

    def _apply_lang(self):
        installed = [code for code, _name in request.env["res.lang"].sudo().get_installed()]
        lang = request.params.get("lang")
        if lang not in installed:
            lang = "uz_UZ" if "uz_UZ" in installed else installed[0]
        request.update_context(lang=lang)
        return lang

    def _page(self, kind, token, urls):
        company = self._company(kind, token)
        lang = self._apply_lang()
        kitchen = request.env["billo.kitchen"].sudo().with_context(lang=lang)
        config = {"labels": kitchen._labels(kind), "poll": POLL_SECONDS, **urls}
        response = request.render(f"billo_kitchen.{kind}_page", {
            "company": company, "lang": lang.replace("_", "-"), "config_json": json.dumps(config),
            "labels": config["labels"],
        })
        # The link is a secret: it must not leak through the Referer header or a cache.
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    def _json(self, data, status=200):
        response = request.make_json_response(data, status=status)
        response.headers["Cache-Control"] = "no-store"
        return response

    # ---------------------------------------------------------------- kitchen
    @http.route("/billo/kitchen/<string:token>", type="http", auth="public", methods=["GET"], readonly=True)
    def kitchen_page(self, token, **kw):
        return self._page("kitchen", token, {
            "data_url": f"/billo/kitchen/{token}/data", "set_url": f"/billo/kitchen/{token}/set"})

    @http.route("/billo/kitchen/<string:token>/data", type="http", auth="public", methods=["GET"], readonly=True)
    def kitchen_data(self, token, **kw):
        company = self._company("kitchen", token)
        return self._json(request.env["billo.kitchen"].sudo()._kitchen_data(company))

    @http.route("/billo/kitchen/<string:token>/set", type="http", auth="public", methods=["POST"], csrf=False)
    def kitchen_set(self, token, **kw):
        # No session and no cookie take part: the secret link itself is the right to move a ticket.
        company = self._company("kitchen", token)
        self._apply_lang()
        kitchen = request.env["billo.kitchen"].sudo()
        try:
            body = json.loads(request.httprequest.get_data(as_text=True) or "{}")
            return self._json(kitchen._set_state(company, body.get("order_id"), body.get("state")))
        except (ValueError, TypeError, AttributeError):
            return self._json({"error": "bad request"}, status=400)
        except ValidationError as error:
            return self._json({"error": str(error.args[0]), **kitchen._kitchen_data(company)}, status=409)

    # ---------------------------------------------------------------- board
    @http.route("/billo/board/<string:token>", type="http", auth="public", methods=["GET"], readonly=True)
    def board_page(self, token, **kw):
        return self._page("board", token, {"data_url": f"/billo/board/{token}/data"})

    @http.route("/billo/board/<string:token>/data", type="http", auth="public", methods=["GET"], readonly=True)
    def board_data(self, token, **kw):
        company = self._company("board", token)
        return self._json(request.env["billo.kitchen"].sudo()._board_data(company))
