from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestServiceWorkflows(TransactionCase):
    def test_calibration_reminders(self):
        today = fields.Date.today()
        self.env.user.partner_id.email = "calibration-test@example.com"
        register = self.env["instrument.field.service.register"].create({
            "customer_name": "Reminder test",
            "last_calibration_date": today - relativedelta(years=2) + relativedelta(months=4),
        })
        self.assertEqual(register.next_calibration_date, register.last_calibration_date + relativedelta(years=2))
        mails = self.env["mail.mail"].search([("email_to", "=", "calibration-test@example.com")])
        register._cron_calibration_reminders()
        self.assertEqual(register.last_calibration_reminder, today)
        self.assertEqual(self.env["mail.mail"].search_count([
            ("email_to", "=", "calibration-test@example.com"),
        ]), len(mails) + 1)
        register._cron_calibration_reminders()
        self.assertEqual(self.env["mail.mail"].search_count([
            ("email_to", "=", "calibration-test@example.com"),
        ]), len(mails) + 1)
        register.last_calibration_reminder = today - timedelta(days=14)
        register._cron_calibration_reminders()
        self.assertEqual(register.last_calibration_reminder, today)
        register.write({"calibration_status": "Done"})
        register.last_calibration_reminder = False
        register._cron_calibration_reminders()
        self.assertFalse(register.last_calibration_reminder)
        register.write({"last_calibration_date": today})
        self.assertEqual(register.calibration_status, "Pending")
        self.assertEqual(register.next_calibration_date, today + relativedelta(years=2))
        register._cron_calibration_reminders()
        self.assertFalse(register.last_calibration_reminder)

    def test_overdue_calibration_reminders_continue(self):
        today = fields.Date.today()
        self.env.user.partner_id.email = "overdue-calibration-test@example.com"
        register = self.env["instrument.field.service.register"].create({
            "customer_name": "Overdue calibration",
            "last_calibration_date": today - relativedelta(years=3),
        })
        register._cron_calibration_reminders()
        self.assertEqual(register.last_calibration_reminder, today)

    def test_finance_completion(self):
        self.env["ir.config_parameter"].sudo().set_param(
            "instrument_field_service.finance_email", "finance-test@example.com",
        )
        mail_domain = [("email_to", "=", "finance-test@example.com")]
        project = self.env["project.project"].create({"name": "Service test", "is_fsm": True})
        task = self.env["project.task"].create({"name": "Service test", "project_id": project.id})
        count = self.env["mail.mail"].search_count(mail_domain)
        task.write({"state": "1_done"})
        self.assertEqual(self.env["mail.mail"].search_count(mail_domain), count + 1)
        task.write({"state": "1_done"})
        self.assertEqual(self.env["mail.mail"].search_count(mail_domain), count + 1)
        stage = self.env["maintenance.stage"].create({"name": "Test done", "done": True})
        request = self.env["maintenance.request"].create({"name": "Maintenance test"})
        request.write({"stage_id": stage.id})
        self.assertEqual(self.env["mail.mail"].search_count(mail_domain), count + 2)
        request.write({"stage_id": stage.id})
        self.assertEqual(self.env["mail.mail"].search_count(mail_domain), count + 2)
