from collections import defaultdict

from markupsafe import Markup
from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools.misc import formatLang


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    def pre_button_mark_done(self):
        # mrp_subcontracting calls the standard method with skip_consumption=True, so the
        # consumption of subcontracting orders is never checked and the components that are not
        # picked are cancelled in _post_inventory. Check it here, once the components to consume
        # are final and before anything is posted.
        res = super().pre_button_mark_done()
        if res is True:
            self._check_subcontracting_consumption()
        return res

    def _check_subcontracting_consumption(self):
        if self.env.context.get('skip_subcontracting_consumption_check'):
            return
        productions = self.filtered(lambda p: p._get_subcontract_move())
        if not productions:
            return
        issues = productions._get_subcontracting_consumption_issues()
        if not issues:
            return
        forced = productions.filtered(
            lambda p: any(p.sudo()._get_subcontract_move().picking_id.mapped('subcontracting_force_consumption'))
        )
        blocking = [issue for issue in issues if issue[0] not in forced]
        if blocking:
            raise UserError(_(
                "The receipt cannot be validated: the subcontracting orders would not consume "
                "the expected components.\n\n%(lines)s\n\n"
                "What to do:\n"
                "- First validate the components delivery to the subcontractor (e.g. GU/RES), so "
                "the components are reserved at the subcontracting location, and then validate "
                "this receipt again.\n"
                "- Or use \"Check availability\" on the subcontracting order (or on the delivery "
                "to the subcontractor) to reserve the components.\n"
                "- If this consumption is correct, a Manufacturing Administrator can tick "
                "\"Force subcontracting consumption\" on the receipt (Additional Info tab) and "
                "validate it again.",
                lines="\n".join("- %s" % line for line in self._subcontracting_consumption_lines(blocking)),
            ))
        for production in forced:
            lines = self._subcontracting_consumption_lines([i for i in issues if i[0] == production])
            if lines:
                production.message_post(body=Markup("%s<ul>%s</ul>") % (
                    _("Closed with forced subcontracting consumption (receipt %(receipt)s):",
                      receipt=", ".join(production._get_subcontract_move().picking_id.mapped('name'))),
                    Markup().join(Markup("<li>%s</li>") % line for line in lines),
                ))

    def _get_subcontracting_consumption_issues(self):
        """Compare, per component, the quantity that will be consumed (picked) with the demand
        of the order proportional to the quantity produced, i.e. the quantity that
        _set_qty_producing would set. Unlike _get_consumption_issues, the reference is the
        order itself and not the BoM exploded again, so components replaced on the order and
        rounding differences of the BoM are not reported.

        :return: list of (production, product, consumed_qty, expected_qty), quantities in the
            product UoM, like _get_consumption_issues
        """
        issues = []
        for production in self:
            if production.consumption == 'flexible':
                continue
            expected_by_product = defaultdict(float)
            done_by_product = defaultdict(float)
            for move in production.move_raw_ids.filtered(lambda m: m.state not in ('done', 'cancel')):
                product = move.product_id
                expected = move.product_uom.round(
                    (production.qty_producing - production.qty_produced) * move.unit_factor)
                expected_by_product[product] += move.product_uom._compute_quantity(expected, product.uom_id)
                if move.picked:
                    done_by_product[product] += move.product_uom._compute_quantity(
                        move._get_picked_quantity(), product.uom_id)
            for product, expected in expected_by_product.items():
                done = done_by_product[product]
                if product.uom_id.compare(expected, done) != 0:
                    issues.append((production, product, done, expected))
        return issues

    def _subcontracting_consumption_lines(self, issues):
        lines = []
        for production, product, done_qty, expected_qty in issues:
            uom = product.uom_id
            line = _(
                "%(production)s, %(product)s: expected %(expected)s %(uom)s, recorded %(done)s %(uom)s",
                production=production.name,
                product=product.display_name,
                expected=formatLang(self.env, expected_qty, dp='Product Unit'),
                done=formatLang(self.env, done_qty, dp='Product Unit'),
                uom=uom.name,
            )
            if uom.is_zero(done_qty):
                line += " " + _("(it would be cancelled)")
            lines.append(line)
        return lines
