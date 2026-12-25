from odoo import models


class StockMove(models.Model):
    _inherit = "stock.move"

    # "Movements" of stock counts: a few rows among every sale and receipt
    # (Odoo writes a boolean condition as "IS TRUE": the predicate must say the same)
    _billo_inventory_idx = models.Index("(date) WHERE is_inventory IS TRUE")

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        done = moves.filtered(lambda m: m.state == "done")
        if done:
            # Receipts, sales, transfers, write-offs, stock counts: all of them
            # end here, so stock on the screens follows every movement.
            locations = done.location_id | done.location_dest_id
            self.env["billo.live"]._billo_stock_changed(locations.warehouse_id, done.company_id)
        return moves
