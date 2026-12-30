from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    lines = env["maintenance.payment.request.line"].search([
        ("payment_id.state", "=", "draft"),
        "|", ("maintenance_request_ids", "!=", False), ("breakdown_ids", "!=", False),
    ])
    lines._sync_repaired_quantity()
    lines._compute_amounts()
    lines._compute_sheet2_total()
