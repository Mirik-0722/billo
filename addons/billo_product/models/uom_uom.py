from odoo import api, models

# Shop wording of the reference unit (Figma: "84 dona"). Odoo's own
# translation is the generic "Birliklar" / "Единицы".
UNIT_NAMES = {"uz_UZ": "dona", "ru_RU": "шт"}


class UomUom(models.Model):
    _inherit = "uom.uom"

    @api.model
    def _billo_set_unit_names(self):
        unit = self.env.ref("uom.product_uom_unit", raise_if_not_found=False)
        if not unit:
            return
        active = set(self.env["res.lang"].search([]).mapped("code"))
        for lang, name in UNIT_NAMES.items():
            if lang in active:
                unit.with_context(lang=lang).name = name
