from odoo import models


class StockMove(models.Model):
    _inherit = "stock.move"

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        done = moves.filtered(lambda m: m.state == "done")
        if done:
            # Receipts, sales, transfers, write-offs, stock counts: all of them
            # end here, so stock on the screens follows every movement.
            locations = done.location_id | done.location_dest_id
            self.env["billo.live"]._billo_stock_changed(locations.warehouse_id, done.company_id)
        return moves
