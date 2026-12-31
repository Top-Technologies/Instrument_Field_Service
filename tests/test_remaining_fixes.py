from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged
from odoo.exceptions import UserError


@tagged("post_install", "-at_install")
class TestRemainingFixes(TransactionCase):
    def test_calibration_completion_history_and_recipients(self):
        today = fields.Date.today()
        register = self.env["instrument.field.service.register"].create({
            "customer_name": "Calibration history test",
            "last_calibration_date": today - relativedelta(years=2),
            "calibration_recipient_ids": [fields.Command.link(self.env.user.id)],
        })
        wizard = self.env["instrument.calibration.complete"].create({
            "register_id": register.id, "completion_date": today,
        })
        wizard.action_confirm()
        self.assertEqual(register.last_calibration_date, today)
        self.assertEqual(register.next_calibration_date, today + relativedelta(years=2))
        self.assertEqual(len(register.calibration_history_ids), 2)
        with self.assertRaises(UserError):
            wizard.action_confirm()

    def test_reminder_interval(self):
        today = fields.Date.today()
        self.env.user.partner_id.email = "recipient-test@example.com"
        register = self.env["instrument.field.service.register"].create({
            "customer_name": "Reminder interval test",
            "last_calibration_date": today - relativedelta(years=2),
            "calibration_recipient_ids": [fields.Command.link(self.env.user.id)],
        })
        register._cron_calibration_reminders()
        register.invalidate_recordset()
        self.assertEqual(register.last_calibration_reminder, today)
        activities = register.activity_ids.filtered(
            lambda activity: activity.activity_type_id == self.env.ref("mail.mail_activity_data_todo")
            and activity.user_id == self.env.user
        )
        self.assertEqual(len(activities), 1)
        register.last_calibration_reminder = today - timedelta(days=13)
        register._cron_calibration_reminders()
        self.assertEqual(register.last_calibration_reminder, today - timedelta(days=13))
        self.assertEqual(register.activity_ids, activities)

    def test_historical_payment_not_repaired(self):
        payment = self.env["maintenance.payment.request"].create({})
        employee = self.env["hr.employee"].create({"name": "Payment test technician"})
        line = self.env["maintenance.payment.request.line"].create({
            "payment_id": payment.id, "technician_id": employee.id, "quantity_repaired": 7,
        })
        payment.write({"state": "approved"})
        line._sync_repaired_quantity()
        payment._sync_region_summary()
        self.assertEqual(line.quantity_repaired, 7)
        self.assertEqual(payment.state, "approved")
