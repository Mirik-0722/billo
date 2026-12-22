import logging

import werkzeug.urls

from odoo import http
from odoo.exceptions import AccessDenied, AccessError, ValidationError
from odoo.http import request

from odoo.addons.web.controllers.home import Home
from odoo.addons.web.controllers.utils import ensure_db

LANG_COOKIE = "billo_login_lang"
DEFAULT_LOGIN_LANG = "uz_UZ"
# Languages offered on the login page, in this order, with their own names.
LOGIN_LANGS = {"uz_UZ": "O‘zbekcha", "ru_RU": "Русский"}
BILLO_HOME = "/odoo/billo"
PIN_PATH = "/web/login/pin"
DEVICE_COOKIE_AGE = 2 * 365 * 24 * 3600

_logger = logging.getLogger(__name__)


class BilloHome(Home):

    def _billo_login_langs(self):
        installed = dict(request.env["res.lang"].sudo().get_installed())
        return [(code, label) for code, label in LOGIN_LANGS.items() if code in installed]

    def _billo_login_lang(self, codes):
        """Language of the login page: ``?lang=`` (validated), then the
        cookie of a previous choice, then Uzbek."""
        requested = request.params.get("lang")
        if requested in codes:
            return requested
        stored = request.cookies.get(LANG_COOKIE)
        if stored in codes:
            return stored
        return DEFAULT_LOGIN_LANG if DEFAULT_LOGIN_LANG in codes else None

    def _billo_prepare_lang(self):
        """Apply the login language; return (lang, langs)."""
        langs = self._billo_login_langs()
        lang = self._billo_login_lang([code for code, _label in langs])
        if lang:
            request.update_context(lang=lang)
        return lang, langs

    def _billo_lang_links(self, path, lang, langs, keep=None):
        keep = keep or {}
        return [
            {
                "code": code,
                "label": label,
                "active": code == lang,
                "url": path + "?" + werkzeug.urls.url_encode({**keep, "lang": code}),
            }
            for code, label in langs
        ]

    def _billo_remember_lang(self, response, lang):
        if lang and request.params.get("lang") == lang:
            response.set_cookie(LANG_COOKIE, lang, max_age=365 * 24 * 3600, httponly=True, samesite="Lax")

    @http.route()
    def web_login(self, redirect=None, **kw):
        ensure_db()
        lang, langs = self._billo_prepare_lang()
        response = super().web_login(redirect=redirect, **kw)
        if getattr(response, "qcontext", None) is not None:
            keep = {"redirect": redirect} if redirect else {}
            response.qcontext["billo_langs"] = self._billo_lang_links("/web/login", lang, langs, keep)
            response.qcontext["billo_pin_url"] = PIN_PATH + (
                "?" + werkzeug.urls.url_encode(keep) if keep else "")
        self._billo_remember_lang(response, lang)
        return response

    # ------------------------------------------------------------------
    # PIN sign-in on a registered cash desk device (design screen 01A)
    # ------------------------------------------------------------------
    @http.route(PIN_PATH, type="http", auth="none", methods=["GET", "POST"], readonly=False)
    def billo_pin_login(self, redirect=None, **kw):
        ensure_db()
        if request.httprequest.method == "GET" and request.session.uid:
            return request.redirect(self._login_redirect(request.session.uid, redirect=redirect))
        if request.env.uid is None:
            # Public user, as on /web/login, so templates and translations work.
            request.env["ir.http"]._auth_method_public()
        lang, langs = self._billo_prepare_lang()
        keep = {"redirect": redirect} if redirect else {}
        token = request.httprequest.cookies.get("billo_device")
        device = request.env["billo.device"]._billo_from_token(token)
        values = {
            "billo_langs": self._billo_lang_links(PIN_PATH, lang, langs, keep),
            "billo_login_url": "/web/login" + ("?" + werkzeug.urls.url_encode(keep) if keep else ""),
            "device": device,
            "redirect": redirect,
            "error": None,
            "locked_minutes": device._billo_lock_remaining() if device else 0,
        }
        if request.httprequest.method == "POST" and device and not values["locked_minutes"]:
            pin = (kw.get("pin") or "").strip()
            user = request.env["res.users"]._billo_user_from_pin(pin)
            uid = None
            if user:
                credential = {"type": "billo_pin", "login": user.login, "pin": pin, "device_token": token}
                try:
                    uid = request.session.authenticate(request.env, credential)["uid"]
                except AccessDenied:
                    uid = None
            if uid:
                device._billo_register_success()
                # A cashier always opens his cash desk, also when this page was
                # reached after a sign-out (which adds "redirect=/odoo").
                url = device.sudo()._billo_after_pin_url(request.env["res.users"].browse(uid))
                response = request.redirect(url or self._login_redirect(uid, redirect=redirect))
                # Work in the branch of this cash desk.
                response.set_cookie("cids", str(device.company_id.id))
                return response
            left = device._billo_register_failure()
            _logger.info("Billo PIN sign-in failed on device %s (%s attempts left)", device.id, left)
            if left:
                values["error"] = request.env._(
                    "Wrong PIN. Attempts left: %(count)s.", count=left)
            else:
                values["locked_minutes"] = device._billo_lock_remaining()
        response = request.render("billo_brand.pin_login", values)
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Cache-Control"] = "no-store"
        self._billo_remember_lang(response, lang)
        return response

    @http.route("/billo/device/register", type="jsonrpc", auth="user")
    def billo_device_register(self, name, company_id):
        """Register this browser as a cash desk (managers)."""
        device, token = request.env["billo.device"].billo_register(name, company_id)
        request.future_response.set_cookie(
            "billo_device", token, max_age=DEVICE_COOKIE_AGE, httponly=True, samesite="Lax",
            secure=request.httprequest.scheme == "https",
        )
        return device._billo_info()

    @http.route("/billo/device/forget", type="jsonrpc", auth="user")
    def billo_device_forget(self):
        """Switch off the device of this browser and remove its cookie."""
        device = request.env["billo.workspace"]._billo_current_device()
        if device:
            try:
                request.env["billo.device"].browse(device.id).billo_unregister()
            except (AccessError, ValidationError):
                raise
        request.future_response.set_cookie("billo_device", "", max_age=0, httponly=True, samesite="Lax")
        return True

    def _login_redirect(self, uid, redirect=None):
        url = super()._login_redirect(uid, redirect=redirect)
        # Billo users start in the Billo app, never on the Odoo home screen.
        if not redirect and url == "/odoo":
            user = request.env["res.users"].sudo().browse(uid)
            if user.has_group("billo_core.group_billo_user"):
                return BILLO_HOME
        return url
