from odoo import http
from odoo.http import request


class BilloPlatformWorkerController(http.Controller):
    """The worker of the server asks for jobs and reports results.

    It signs every call with its token (header ``X-Billo-Worker-Token``; the
    database keeps only the hash). Nothing of the calls is written to the log.
    """

    def _env(self):
        env = request.env(su=True)
        env["billo.platform.worker"]._check_token(request.httprequest.headers.get("X-Billo-Worker-Token"))
        return env

    @http.route("/billo/platform/worker/claim", type="jsonrpc", auth="none", methods=["POST"], save_session=False)
    def claim(self, reset=False):
        env = self._env()
        return {"job": env["billo.platform.job"]._worker_claim(reset=bool(reset))}

    @http.route("/billo/platform/worker/done", type="jsonrpc", auth="none", methods=["POST"], save_session=False)
    def done(self, job_id=None, ok=False, output="", data=None):
        env = self._env()
        return {"saved": env["billo.platform.job"]._worker_done(job_id, ok, output, data)}
