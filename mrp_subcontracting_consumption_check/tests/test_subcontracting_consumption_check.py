from odoo import Command
from odoo.addons.mrp_subcontracting.tests.common import TestMrpSubcontractingCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestSubcontractingConsumptionCheck(TestMrpSubcontractingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        # Same setup as Biofoods: finished product and components tracked by lot, components
        # sent to the subcontractor with "Resupply Subcontractor on Order" (GU/RES).
        resupply_route = cls.env['stock.route'].search([('name', '=', 'Resupply Subcontractor on Order')])
        cls.finished.tracking = 'lot'
        (cls.comp1 | cls.comp2).write({
            'tracking': 'lot',
            'route_ids': [Command.set(resupply_route.ids)],
        })
        cls.bom.consumption = 'warning'
        cls.finished_lot = cls.env['stock.lot'].create({'name': 'FIN-1', 'product_id': cls.finished.id})
        for component in cls.comp1 | cls.comp2:
            lot = cls.env['stock.lot'].create({'name': 'LOT-%s' % component.name, 'product_id': component.id})
            cls.env['stock.quant']._update_available_quantity(component, cls.warehouse.lot_stock_id, 100, lot_id=lot)
        cls.mrp_manager = new_test_user(
            cls.env, login='sbc_mrp_manager', groups='stock.group_stock_manager,mrp.group_mrp_manager')
        cls.mrp_user = new_test_user(
            cls.env, login='sbc_mrp_user', groups='stock.group_stock_user,mrp.group_mrp_user')

    def _create_receipt(self, qty=10):
        """Subcontracting receipt with the finished lot entered, ready to validate."""
        receipt = self.env['stock.picking'].create({
            'picking_type_id': self.warehouse.in_type_id.id,
            'partner_id': self.subcontractor_partner1.id,
            'move_ids': [Command.create({
                'product_id': self.finished.id,
                'product_uom_qty': qty,
            })],
        })
        receipt.action_confirm()
        with Form.from_action(self.env, receipt.move_ids.action_show_details()) as move_form:
            with move_form.move_line_ids.new() as move_line:
                move_line.lot_id = self.finished_lot
                move_line.quantity = qty
            move_form.move_line_ids.remove(0)
        receipt.move_ids.picked = True
        production = receipt._get_subcontract_production()
        self.assertEqual(len(production), 1)
        return receipt, production

    def _validate_resupply(self, production):
        resupply = production.picking_ids
        self.assertEqual(resupply.picking_type_id, self.warehouse.subcontracting_resupply_type_id)
        resupply.action_assign()
        resupply.move_ids.picked = True
        resupply.button_validate()
        self.assertEqual(resupply.state, 'done')

    def test_receipt_before_resupply_is_blocked(self):
        """GU/SBC/00623-002: the receipt is validated before the components are sent to the
        subcontractor. Without this module the MO is closed and every component is cancelled."""
        receipt, production = self._create_receipt()
        with self.assertRaises(UserError) as error:
            receipt.button_validate()
        message = str(error.exception)
        self.assertIn(production.name, message)
        self.assertIn(self.comp1.display_name, message)
        self.assertIn(self.comp2.display_name, message)
        self.assertIn('GU/RES', message)
        self.assertNotEqual(production.state, 'done')
        self.assertNotEqual(receipt.state, 'done')
        self.assertFalse(production.move_raw_ids.filtered(lambda m: m.state == 'cancel'))

    def test_receipt_after_resupply_passes(self):
        """Components sent and reserved at the subcontracting location: no warning."""
        receipt, production = self._create_receipt()
        self._validate_resupply(production)
        receipt.button_validate()
        self.assertEqual(receipt.state, 'done')
        self.assertEqual(production.state, 'done')
        for move in production.move_raw_ids:
            self.assertEqual(move.state, 'done')
            self.assertEqual(move.quantity, 10)

    def test_demand_changed_on_order_passes(self):
        """The reference is the demand of the order, not the BoM: a component quantity changed
        on the MO (or replaced) and fully reserved is not reported."""
        receipt, production = self._create_receipt()
        comp1_move = production.move_raw_ids.filtered(lambda m: m.product_id == self.comp1)
        comp1_move.product_uom_qty = 8
        self._validate_resupply(production)
        receipt.button_validate()
        self.assertEqual(production.state, 'done')
        self.assertEqual(comp1_move.quantity, 8)
        self.assertEqual(comp1_move.state, 'done')

    def test_manager_can_force(self):
        """A Manufacturing Administrator ticks the force flag: the receipt is validated with the
        standard behaviour and the differences are logged on the MO."""
        receipt, production = self._create_receipt()
        receipt.with_user(self.mrp_manager).subcontracting_force_consumption = True
        receipt.button_validate()
        self.assertEqual(receipt.state, 'done')
        self.assertEqual(production.state, 'done')
        self.assertTrue(all(m.state == 'cancel' for m in production.move_raw_ids))
        note = production.message_ids.filtered(lambda m: receipt.name in (m.body or ''))
        self.assertTrue(note)
        self.assertIn(self.comp1.display_name, note[0].body)

    def test_user_cannot_force(self):
        receipt, _production = self._create_receipt()
        with self.assertRaises(AccessError):
            receipt.with_user(self.mrp_user).write({'subcontracting_force_consumption': True})

    def test_flexible_bom_not_checked(self):
        self.bom.consumption = 'flexible'
        receipt, production = self._create_receipt()
        receipt.button_validate()
        self.assertEqual(production.state, 'done')

    def test_regular_mo_unchanged(self):
        """A regular MO with a consumption difference still gets the standard wizard."""
        product = self.env['product.product'].create({'name': 'Regular', 'is_storable': True})
        bom = self.env['mrp.bom'].create({
            'product_tmpl_id': product.product_tmpl_id.id,
            'consumption': 'warning',
            'bom_line_ids': [Command.create({'product_id': self.comp2comp.id, 'product_qty': 1})],
        })
        self.env['stock.quant']._update_available_quantity(self.comp2comp, self.warehouse.lot_stock_id, 10)
        production = self.env['mrp.production'].create({
            'product_id': product.id,
            'bom_id': bom.id,
            'product_qty': 2,
        })
        production.action_confirm()
        production.action_assign()
        production.qty_producing = 2
        production.move_raw_ids.quantity = 1
        production.move_raw_ids.picked = True
        action = production.button_mark_done()
        self.assertEqual(action.get('res_model'), 'mrp.consumption.warning')
