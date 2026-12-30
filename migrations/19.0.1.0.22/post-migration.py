from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    payments = env["maintenance.payment.request"].search([("state", "=", "draft")])
    payments.line_ids._sync_repaired_quantity()
    payments.line_ids._compute_amounts()
    payments.line_ids._compute_sheet2_total()
    payments._sync_region_summary()
    for record in env["instrument.field.service.register"].search([("last_calibration_date", "!=", False)]):
        if not record.calibration_history_ids:
            env["instrument.calibration.history"].create({
                "register_id": record.id, "completion_date": record.last_calibration_date,
                "next_date": record.next_calibration_date,
            })
