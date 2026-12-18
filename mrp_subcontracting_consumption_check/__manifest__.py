{
    'name': 'Subcontracting Consumption Check',
    'version': '19.0.1.0.0',
    'summary': 'Block closing subcontracting MOs whose component consumption does not match the BoM',
    'description': '''
When a subcontracting receipt is validated, Odoo closes the subcontracting manufacturing
orders without checking the component consumption (mrp_subcontracting forces
skip_consumption), and cancels the components that are not fully reserved at the
subcontracting location.

This module checks the consumption of those orders before they are closed, with the same
rule as the standard consumption warning, and blocks the validation when a component would
be cancelled or consumed in a different quantity than expected, unless the BoM consumption
is "Allowed" (flexible).

A Manufacturing Administrator can tick "Force subcontracting consumption" on the receipt
to validate it anyway; the differences are then logged on each manufacturing order.''',
    'license': 'OPL-1',
    'category': 'Manufacturing/Manufacturing',
    'author': 'Blanco Martín & Asociados',
    'website': 'http://blancomartin.cl',
    'depends': ['mrp_subcontracting'],
    'data': [
        'views/stock_picking_views.xml',
    ],
    'installable': True,
}
