"""Fiscal provider adapters.

``register(document)`` answers ``{"state": "registered", "fiscal_sign",
"receipt_no", "terminal_id", "qr_url", "test"}`` or ``{"state":
"rejected", "message"}`` (wrong data, the provider refused it). A lost
answer raises :class:`FiscalTimeout`. ``status(document)`` answers
``registered`` (with the same data) or ``not_found``.
"""
import hashlib


class FiscalTimeout(Exception):
    """The provider did not answer: the document may or may not be registered."""


class FiscalAdapter:
    code = None
    test_only = False

    def __init__(self, config):
        self.config = config

    def register(self, document):
        raise NotImplementedError

    def status(self, document):
        raise NotImplementedError


class DemoFiscalAdapter(FiscalAdapter):
    """Simulated provider of the test environment. Its answers say TEST and carry no QR."""

    code = "demo"
    test_only = True

    def _registered(self, document):
        digest = hashlib.sha256(document.op_id.encode()).hexdigest()
        return {
            "state": "registered",
            "fiscal_sign": "TEST-" + str(int(digest[:10], 16))[:12],
            "receipt_no": str(int(digest[10:16], 16) % 1000000),
            "terminal_id": self.config.device_id or "TEST",
            "qr_url": "",
            "test": True,
        }

    def register(self, document):
        scenario = self.config.demo_scenario
        if scenario == "reject":
            return {"state": "rejected", "message": "DEMO: the provider refused the receipt"}
        if scenario in ("timeout_registered", "timeout_lost") and not document.attempts:
            raise FiscalTimeout("DEMO: no answer from the provider")
        return self._registered(document)

    def status(self, document):
        if self.config.demo_scenario == "timeout_lost":
            return {"state": "not_found"}
        return self._registered(document)


ADAPTERS = {DemoFiscalAdapter.code: DemoFiscalAdapter}
