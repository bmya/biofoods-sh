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
        # Same rule as the standard consumption warning (ignores "flexible" BoMs).
        issues = productions.with_context(skip_consumption=False)._get_consumption_issues()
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
