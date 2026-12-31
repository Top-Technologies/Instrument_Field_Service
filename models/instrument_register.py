from datetime import timedelta
import logging

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from markupsafe import Markup, escape

_logger = logging.getLogger(__name__)


class InstrumentFieldServiceRegister(models.Model):
    _name = "instrument.field.service.register"
    _inherit = ["mail.activity.mixin"]
    _description = "Instrument Field Service Register"
    _rec_name = "customer_name"
    _order = "delivery_date desc, register_no, id desc"

    register_no = fields.Integer(string="No.", index=True)
    customer_name = fields.Char(string="Customer Name", index=True)
    # Keep the former free-text field so existing register values remain intact.
    instrument_model = fields.Char(string="Legacy Instrument Model", index=True)
    product_id = fields.Many2one(
        "product.product",
        string="Instrument Model",
        domain="[('active', '=', True)]",
        index=True,
        ondelete="restrict",
    )
    serial_number = fields.Char(string="Serial Number", index=True)
    block_serial_number = fields.Char(string="Block Serial Number", index=True)
    heated_cover_serial_number = fields.Char(string="Heated Cover Serial Number", index=True)
    region = fields.Char(string="Region", index=True)
    zone = fields.Char(string="Zone", index=True)
    customer_contact_number = fields.Char(string="Customer Contact Number")
    delivery_date = fields.Date(string="Delivery Date")
    delivery_status = fields.Selection(
        [("pending", "Pending"), ("delivered", "Delivered")],
        string="Delivery Status",
        default="pending",
        index=True,
    )
    installation_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("in_progress", "In Progress"),
            ("completed", "Completed"),
            ("not_required", "Not Required"),
        ],
        string="Installation Status",
        default="pending",
        index=True,
    )
    sso_training_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("in_progress", "In Progress"),
            ("completed", "Completed"),
            ("not_required", "Not Required"),
        ],
        string="SSO Training Status",
        default="pending",
        index=True,
    )
    installation_date = fields.Date(string="Installation Date")
    installer_name = fields.Char(string="Installer Name")
    installation_checklist_complete = fields.Boolean(string="Installation Checklist Complete")
    installation_checklist_document = fields.Binary(string="Installation Checklist Document", attachment=True)
    installation_checklist_filename = fields.Char(string="Installation Checklist File Name")
    iq_oq_ipv_complete = fields.Boolean(string="IQ/OQ/IPV Documentation Complete")
    iq_oq_ipv_document = fields.Binary(string="IQ/OQ/IPV Documentation", attachment=True)
    iq_oq_ipv_filename = fields.Char(string="IQ/OQ/IPV File Name")
    sso_training_date = fields.Date(string="SSO Training Date")
    trainer_name = fields.Char(string="Trainer Name")
    calibration_status = fields.Char(string="Calibration Status", index=True)
    last_calibration_date = fields.Date(string="Last Calibration Date")
    next_calibration_date = fields.Date(
        string="Next Scheduled Calibration Date", compute="_compute_next_calibration_date", store=True,
    )
    last_calibration_reminder = fields.Date(readonly=True, copy=False)
    calibration_recipient_ids = fields.Many2many("res.users", string="Notification Recipients", copy=False)
    calibration_history_ids = fields.One2many("instrument.calibration.history", "register_id", string="Calibration History", copy=False)
    installation_document_ids = fields.Many2many(
        "ir.attachment", "instrument_register_installation_attachment_rel", "register_id", "attachment_id",
        string="Installation Documents", copy=False,
    )
    installation_fse_fas = fields.Char(string="Installation FSE / FAS")
    training_participants = fields.Text(string="Training Participants")
    training_participant_ids = fields.One2many(
        "instrument.field.service.participant",
        "register_id",
        string="Training Participants",
        copy=True,
    )
    site_city = fields.Char(string="Site / City", index=True)
    remarks_next_action = fields.Text(string="Remarks / Next Action")
    last_updated = fields.Date(string="Last Updated")

    # Stored measure for the graph and pivot views: each register row counts once.
    record_count = fields.Integer(string="Records", default=1, readonly=True, copy=False)

    @api.depends("last_calibration_date")
    def _compute_next_calibration_date(self):
        for record in self:
            record.next_calibration_date = (
                record.last_calibration_date + relativedelta(years=2) if record.last_calibration_date else False
            )

    def action_calibration_complete(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "name": _("Complete Calibration"),
                "res_model": "instrument.calibration.complete", "view_mode": "form",
                "target": "new", "context": {"default_register_id": self.id}}

    def write(self, vals):
        if "last_calibration_date" in vals:
            changed = self.filtered(lambda r: r.last_calibration_date != fields.Date.to_date(vals["last_calibration_date"]))
            History = self.env["instrument.calibration.history"]
            for record in changed:
                if record.last_calibration_date and not record.calibration_history_ids.filtered(
                    lambda h: h.completion_date == record.last_calibration_date
                ):
                    History.create({"register_id": record.id, "completion_date": record.last_calibration_date,
                                    "next_date": record.next_calibration_date})
            result = super().write(vals)
            if changed:
                super(InstrumentFieldServiceRegister, changed).write({"last_calibration_reminder": False})
                for record in changed:
                    if record.last_calibration_date and not record.calibration_history_ids.filtered(
                        lambda h: h.completion_date == record.last_calibration_date
                    ):
                        History.create({"register_id": record.id, "completion_date": record.last_calibration_date,
                                        "next_date": record.next_calibration_date, "completed_by": self.env.user.id})
                if "calibration_status" not in vals:
                    completed = changed.filtered(lambda r: (r.calibration_status or "").strip().lower() == "done")
                    if completed:
                        super(InstrumentFieldServiceRegister, completed).write({"calibration_status": "Pending"})
            return result
        return super().write(vals)

    @api.model
    def _cron_calibration_reminders(self):
        today = fields.Date.today()
        records = self.search([("next_calibration_date", "!=", False)])
        for record in records:
            # Serialize competing cron executions before checking the reminder date.
            self.env.cr.execute("SELECT id FROM instrument_field_service_register WHERE id = %s FOR UPDATE SKIP LOCKED", [record.id])
            if not self.env.cr.fetchone():
                continue
            record.invalidate_recordset(["last_calibration_reminder", "calibration_status", "next_calibration_date"])
            if (record.calibration_status or "").strip().lower() == "done":
                continue
            first = record.next_calibration_date - relativedelta(months=5)
            if today < first:
                continue
            if record.last_calibration_reminder and today < record.last_calibration_reminder + timedelta(days=14):
                continue
            recipients = record.calibration_recipient_ids or record.create_uid
            recipients = recipients.filtered("active")
            if not recipients:
                continue
            for user in recipients:
                record.sudo().activity_schedule(
                    "mail.mail_activity_data_todo", user_id=user.id, date_deadline=today,
                    summary=_("Calibration reminder"),
                    note=Markup("<p>%s</p><p>%s</p>") % (
                        escape(_("Calibration is scheduled for %s.", record.next_calibration_date)),
                        escape(_("Instrument: %s", record.display_name)),
                    ),
                )
            record.last_calibration_reminder = today


class CalibrationHistory(models.Model):
    _name = "instrument.calibration.history"
    _description = "Instrument Calibration History"
    _order = "completion_date desc, id desc"
    _unique_completion = models.Constraint("unique(register_id, completion_date)", "Calibration already recorded for this date.")

    register_id = fields.Many2one("instrument.field.service.register", required=True, ondelete="cascade", index=True)
    completion_date = fields.Date(required=True, readonly=True)
    next_date = fields.Date(readonly=True)
    completed_by = fields.Many2one("res.users", readonly=True)


class CalibrationComplete(models.TransientModel):
    _name = "instrument.calibration.complete"
    _description = "Complete Instrument Calibration"

    register_id = fields.Many2one("instrument.field.service.register", required=True, readonly=True)
    completion_date = fields.Date(required=True, default=fields.Date.context_today)

    def action_confirm(self):
        self.ensure_one()
        record = self.register_id
        record.check_access("write")
        self.env.cr.execute("SELECT id FROM instrument_field_service_register WHERE id = %s FOR UPDATE", [record.id])
        record.invalidate_recordset()
        if self.completion_date > fields.Date.context_today(self):
            raise UserError(_("Completion date cannot be in the future."))
        if record.last_calibration_date and self.completion_date < record.last_calibration_date:
            raise UserError(_("Completion date cannot precede the last calibration."))
        if self.env["instrument.calibration.history"].search_count([
            ("register_id", "=", record.id), ("completion_date", "=", self.completion_date),
        ]):
            raise UserError(_("Calibration has already been recorded for this date."))
        if record.last_calibration_date and not record.calibration_history_ids and record.last_calibration_date != self.completion_date:
            self.env["instrument.calibration.history"].create({
                "register_id": record.id, "completion_date": record.last_calibration_date,
                "next_date": record.next_calibration_date,
            })
        self.env["instrument.calibration.history"].create({
            "register_id": record.id, "completion_date": self.completion_date,
            "next_date": self.completion_date + relativedelta(years=2), "completed_by": self.env.user.id,
        })
        record.write({"last_calibration_date": self.completion_date, "calibration_status": "Pending",
                      "last_calibration_reminder": False})
        return {"type": "ir.actions.act_window_close"}


class InstrumentFieldServiceParticipant(models.Model):
    _name = "instrument.field.service.participant"
    _description = "Instrument SSO Training Participant"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    register_id = fields.Many2one(
        "instrument.field.service.register",
        string="Instrument Register Entry",
        required=True,
        ondelete="cascade",
        index=True,
    )
    participant_name = fields.Char(string="Participant Name", required=True)
    role_or_organization = fields.Char(string="Role / Organization")
    training_confirmation = fields.Binary(
        string="Training Confirmation",
        attachment=True,
    )
    training_confirmation_filename = fields.Char(string="Training Confirmation File Name")

    def action_open_training_confirmation(self):
        self.ensure_one()
        if not self.training_confirmation:
            return False
        filename = self.training_confirmation_filename or "training_confirmation.pdf"
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/instrument.field.service.participant/{self.id}/training_confirmation/{filename}",
            "target": "new",
        }


class FieldServiceTaskMaintenance(models.Model):
    _inherit = "project.task"

    is_field_service_task = fields.Boolean(
        string="Is Field Service Task",
        related="project_id.is_fsm",
    )
    customer_contact_number = fields.Char(string="Customer Contact Number")
    spare_parts_used = fields.Boolean(string="Spare Parts Used")
    spare_part_line_ids = fields.One2many(
        "project.task.spare.part",
        "task_id",
        string="Spare Part Lines",
        copy=True,
    )
    distance_travelled = fields.Float(string="Distance Travelled (km)", digits=(16, 2))
    actual_maintenance_date = fields.Date(string="Actual Maintenance Date")
    picture_ids = fields.Many2many(
        "ir.attachment", "field_service_task_picture_rel", "task_id", "attachment_id", string="Pictures", copy=False,
    )
    service_invoice_document = fields.Binary(string="Invoice Document", attachment=True, copy=False)
    service_invoice_filename = fields.Char(string="Invoice File Name")
    service_invoice_submitted = fields.Boolean(string="Invoice Submitted to Company")
    service_invoice_id = fields.Many2one("account.move", string="Finance Invoice", readonly=True, copy=False, ondelete="set null")
    service_invoice_product_id = fields.Many2one("product.product", string="Invoice Product")
    service_invoice_amount = fields.Monetary(string="Invoice Unit Price", currency_field="service_invoice_currency_id")
    service_invoice_currency_id = fields.Many2one("res.currency", related="company_id.currency_id", readonly=True)

    def action_create_service_invoice(self):
        self.ensure_one()
        if self.service_invoice_id:
            return self.action_open_service_invoice()
        if not self.partner_id or not self.service_invoice_product_id:
            raise UserError(_("Select a customer and an invoice product first."))
        invoice = self.env["account.move"].with_company(self.company_id or self.env.company).create({
            "move_type": "out_invoice",
            "company_id": self.company_id.id or self.env.company.id,
            "partner_id": self.partner_id.id,
            "invoice_origin": self.display_name,
            "invoice_line_ids": [fields.Command.create({
                "product_id": self.service_invoice_product_id.id,
                "name": self.service_invoice_product_id.display_name,
                "quantity": 1,
                "price_unit": self.service_invoice_amount,
            })],
        })
        self.service_invoice_id = invoice
        return self.action_open_service_invoice()

    def action_open_service_invoice(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "res_model": "account.move", "res_id": self.service_invoice_id.id,
                "view_mode": "form", "target": "current"}

    def write(self, vals):
        candidates = self.filtered(lambda t: t.is_field_service_task and t.state != "1_done") if "state" in vals else self.browse()
        result = super().write(vals)
        if candidates:
            candidates.filtered(lambda t: t.state == "1_done")._notify_service_finance_done()
        return result

    def _notify_service_finance_done(self):
        for task in self:
            self.env["instrument.service.finance.notification"]._queue(task.display_name, task.company_id or self.env.company)


class FieldServiceSparePart(models.Model):
    _name = "project.task.spare.part"
    _description = "Field Service Spare Part Used"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    task_id = fields.Many2one(
        "project.task",
        string="Field Service Task",
        required=True,
        ondelete="cascade",
        index=True,
    )
    part_name = fields.Char(string="Part Name", required=True)
    part_number = fields.Char(string="Part Number", index=True)
    condition = fields.Selection([
        ("used", "Used"), ("non_functional", "Non Functional"), ("returned", "Returned"),
    ], string="Part Status", required=True, default="used", index=True)


class ServiceAttachment(models.Model):
    _inherit = "ir.attachment"

    def action_preview_service_document(self):
        self.ensure_one()
        self.check_access("read")
        return {"type": "ir.actions.act_url", "url": f"/web/content/{self.id}?download=false", "target": "new"}


class ServiceFinanceNotification(models.AbstractModel):
    _name = "instrument.service.finance.notification"
    _description = "Service Finance Notification"

    @api.model
    def _queue(self, name, company):
        address = self.env["ir.config_parameter"].sudo().get_param("instrument_field_service.finance_email")
        if not address:
            group = self.env.ref("account.group_account_invoice")
            users = self.env["res.users"].sudo().search([
                ("all_group_ids", "in", group.id), ("company_ids", "in", company.id),
                ("active", "=", True), ("share", "=", False),
            ])
            address = ",".join(set(filter(None, users.mapped("partner_id.email"))))
        if not address:
            _logger.warning("No Finance email configured for completed service %s", name)
            return
        self.env["mail.mail"].sudo().create({
            "subject": _("Service completed: %s", name),
            "email_to": address,
            "body_html": Markup("<p>%s</p>") % escape(_("Service or maintenance completed: %s", name)),
        })


class MaintenanceRequestFinance(models.Model):
    _inherit = "maintenance.request"

    def write(self, vals):
        candidates = self.filtered(lambda r: not r.done) if "stage_id" in vals else self.browse()
        result = super().write(vals)
        for request in candidates.filtered("done"):
            self.env["instrument.service.finance.notification"]._queue(
                request.display_name, request.company_id or self.env.company,
            )
        return result
