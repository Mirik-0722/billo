"""Payment providers: one adapter class per provider.

A provider declares everything the rest of Billo needs to know about it:

* ``code`` and ``label``;
* ``fields``: the settings of a merchant contract, shown in “Integrations”
  (``secret`` ones are stored on the server and never sent back);
* ``environments`` it can work in: ``demo`` (simulated, no money moves),
  ``test`` (the sandbox of the provider) and ``live``;
* ``start`` / ``status`` / ``refund``, answering like a terminal adapter:
  ``{"state": "approved" | "declined" | "pending", "provider_tx_id",
  "message"}``; a lost answer raises ``TerminalTimeout`` (→ "unknown").

To add a provider: subclass :class:`PayAdapter` and decorate it with
:func:`provider`. No model, view or screen has to change.

Click and Payme are declared with the settings of their merchant cabinets,
but their protocols are not confirmed with the providers yet, so they only
support ``demo``. The real calls go into ``_start`` / ``_status`` /
``_refund`` of each class, together with ``"test"`` and ``"live"`` in
``environments``, after a test with the provider.
"""
import uuid

from odoo.tools.translate import LazyTranslate

from odoo.addons.billo_terminal.models.adapters import TerminalError, TerminalTimeout

_lt = LazyTranslate(__name__)

PROVIDERS = {}

CODE_MIN, CODE_MAX = 6, 256


def provider(cls):
    PROVIDERS[cls.code] = cls
    return cls


class PayAdapter:
    code = None
    label = None
    journal_code = None  # 5 characters at most
    sequence = 100
    amount_unit = "tiyin"
    environments = ("demo",)
    supports_refund = True
    supports_status = True
    #: [{"key", "label", "secret": bool, "required": bool, "help"}]
    fields = ()

    def __init__(self, account, customer_code=""):
        self.account = account
        #: the payment code the customer showed; never stored
        self.customer_code = customer_code
        self._values = None

    # ------------------------------------------------------------ settings
    @classmethod
    def field(cls, key):
        return next((f for f in cls.fields if f["key"] == key), None)

    def value(self, key):
        """A setting of the account (secret or not); server side only."""
        if self._values is None:
            self._values = self.account._values()
        return self._values.get(key) or ""

    def minor(self, amount):
        return int(round(amount * 100)) if self.amount_unit == "tiyin" else int(round(amount))

    # ------------------------------------------------------------ operations
    def start(self, payment):
        """Charge ``payment`` with the payment code the customer showed."""
        if self.account.environment == "demo":
            return self._demo_start(payment)
        return self._start(payment, self.customer_code)

    def status(self, payment):
        if self.account.environment == "demo":
            return self._demo_status(payment)
        return self._status(payment)

    def refund(self, payment):
        if self.account.environment == "demo":
            return self._demo_answer(payment, "approved")
        return self._refund(payment)

    # The real protocol of a provider:
    def _start(self, payment, code):
        raise TerminalError("the protocol of the provider is not connected")

    def _status(self, payment):
        raise TerminalError("the protocol of the provider is not connected")

    def _refund(self, payment):
        raise TerminalError("the protocol of the provider is not connected")

    # ------------------------------------------------------------ DEMO
    def _demo_answer(self, payment, state):
        tx = f"DEMO-{self.code.upper()}-{uuid.uuid5(uuid.NAMESPACE_URL, payment.op_id).hex[:10].upper()}"
        if state == "approved":
            return {"state": "approved", "provider_tx_id": tx, "message": "DEMO approved"}
        return {"state": "declined", "provider_tx_id": tx, "message": "DEMO declined: insufficient funds"}

    def _demo_start(self, payment):
        scenario = self.account.demo_scenario
        if scenario.startswith("timeout"):
            raise TerminalTimeout("DEMO: no answer from the provider")
        return self._demo_answer(payment, "approved" if scenario == "approve" else "declined")

    def _demo_status(self, payment):
        scenario = self.account.demo_scenario
        return self._demo_answer(payment, "declined" if scenario in ("decline", "timeout_decline") else "approved")


@provider
class ClickAdapter(PayAdapter):
    code = "click"
    label = "Click"
    journal_code = "CLICK"
    sequence = 10
    amount_unit = "som"
    fields = (
        {"key": "merchant_id", "label": _lt("Merchant ID"), "secret": False, "required": True},
        {"key": "service_id", "label": _lt("Service ID"), "secret": False, "required": True},
        {"key": "merchant_user_id", "label": _lt("Merchant user ID"), "secret": False, "required": True},
        {"key": "secret_key", "label": _lt("Secret key"), "secret": True, "required": True},
    )


@provider
class PaymeAdapter(PayAdapter):
    code = "payme"
    label = "Payme"
    journal_code = "PAYME"
    sequence = 20
    amount_unit = "tiyin"
    fields = (
        {"key": "merchant_id", "label": _lt("Cash register ID (merchant ID)"), "secret": False, "required": True},
        {"key": "key", "label": _lt("Key"), "secret": True, "required": True},
        {"key": "test_key", "label": _lt("Test key"), "secret": True, "required": False},
    )
