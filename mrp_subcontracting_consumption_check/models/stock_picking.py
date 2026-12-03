from odoo import fields, models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    subcontracting_force_consumption = fields.Boolean(
        string="Force subcontracting consumption",
        copy=False,
        tracking=True,
        groups='mrp.group_mrp_manager',
        help="Validate this receipt even if the subcontracting orders it closes would consume "
             "different component quantities than expected (or cancel components). "
             "The differences are logged on each manufacturing order.",
    )
