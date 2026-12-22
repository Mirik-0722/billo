"""Terminal adapters: one class per provider protocol.

An adapter talks to the bank (directly, through the provider cloud or a
local agent) and answers with a plain dict:
``{"state": "approved" | "declined" | "pending", "provider_tx_id", "rrn",
"auth_code", "card_mask", "message"}``. A lost answer raises
:class:`TerminalTimeout` so the attempt becomes "unknown".
"""
import re
import uuid

SENSITIVE_KEYS = re.compile(r"pan|card_?num|cvv|cvc|pin|track|secret|token|password|key", re.I)
LONG_DIGITS = re.compile(r"\d{12,19}")


class TerminalTimeout(Exception):
    """The answer of the bank did not arrive: the result is unknown."""


class TerminalError(Exception):
    """The provider refused the request itself (configuration, protocol)."""


def sanitize(value):
    """Data safe to store: no card number, PIN, CVV or secret."""
    if isinstance(value, dict):
        return {k: ("***" if SENSITIVE_KEYS.search(str(k)) else sanitize(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize(v) for v in value]
    if isinstance(value, str):
        return LONG_DIGITS.sub(lambda m: "*" * (len(m.group()) - 4) + m.group()[-4:], value)
    return value


def mask_card(value):
    digits = re.sub(r"\D", "", value or "")
    return f"**** {digits[-4:]}" if len(digits) >= 4 else ""


class TerminalAdapter:
    code = None
    test_only = False

    def __init__(self, terminal):
        self.terminal = terminal

    def minor(self, amount):
        """Amount in the unit the terminal expects."""
        return int(round(amount * 100)) if self.terminal.amount_unit == "tiyin" else int(round(amount))

    def start(self, payment):
        raise NotImplementedError

    def status(self, payment):
        raise NotImplementedError

    def refund(self, payment):
        raise NotImplementedError


class DemoAdapter(TerminalAdapter):
    """Simulated bank for the test environment (never in production).

    The scenario of the terminal decides the answer: approve, decline,
    timeout then approve (status query), timeout then decline.
    """

    code = "demo"
    test_only = True

    def _answer(self, payment, state):
        tx = f"DEMO-{uuid.uuid5(uuid.NAMESPACE_URL, payment.op_id).hex[:12].upper()}"
        if state == "approved":
            return {"state": "approved", "provider_tx_id": tx, "rrn": tx[-12:], "auth_code": tx[-6:],
                    "card_mask": "**** 0000", "message": "DEMO approved"}
        return {"state": "declined", "provider_tx_id": tx, "message": "DEMO declined: insufficient funds"}

    def start(self, payment):
        scenario = self.terminal.demo_scenario
        if scenario.startswith("timeout"):
            raise TerminalTimeout("DEMO: no answer from the terminal")
        return self._answer(payment, "approved" if scenario == "approve" else "declined")

    def status(self, payment):
        scenario = self.terminal.demo_scenario
        return self._answer(payment, "declined" if scenario in ("decline", "timeout_decline") else "approved")

    def refund(self, payment):
        return self._answer(payment, "approved")


ADAPTERS = {DemoAdapter.code: DemoAdapter}
