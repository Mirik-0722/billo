from odoo.tests import TransactionCase, tagged

from ..models.res_currency import UZS_BILLO_SYMBOL, UZS_ODOO_SYMBOL


@tagged("post_install", "-at_install", "billo")
class TestBilloCurrency(TransactionCase):
    def test_uzs_symbol_is_som(self):
        self.assertEqual(self.env.ref("base.UZS").symbol, UZS_BILLO_SYMBOL)

    def test_fix_replaces_only_odoo_default(self):
        uzs = self.env.ref("base.UZS")
        uzs.symbol = UZS_ODOO_SYMBOL
        self.env["res.currency"]._billo_fix_uzs_symbol()
        self.assertEqual(uzs.symbol, UZS_BILLO_SYMBOL)
        uzs.symbol = "UZS"
        self.env["res.currency"]._billo_fix_uzs_symbol()
        self.assertEqual(uzs.symbol, "UZS", "a symbol set by hand must be kept")
