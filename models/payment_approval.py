from odoo import _, api, fields, models
from odoo.exceptions import UserError
from markupsafe import Markup


class TechnicianPaymentApproval(models.Model):
    _inherit = "maintenance.payment.request"

    name = fields.Char(string="Technician Payment Reference")
    payment_request_number = fields.Selection(
        [(f"Payment {i}", f"Payment {i}") for i in range(1, 21)],
        string="Payment Request #", index=True, tracking=True, copy=False,
    )
    approval_request_id = fields.Many2one("approval.request", string="Approval Request", readonly=True, copy=False,
                                          ondelete="restrict")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals["name"] == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("instrument.technician.payment") or "New"
        return super().create(vals_list)

    def action_submit(self):
        for payment in self:
            if payment.state != "draft":
                raise UserError(_("Only draft payments can be submitted."))
            company = self.env.company
            category = self.env["approval.category"].search([
                ("name", "=", "Technician Payments"), ("company_id", "=", company.id),
            ], limit=1)
            if not category or not category.approver_ids and not category.manager_approval:
                raise UserError(_("Configure a Technician Payments approval category and its approvers in Approvals first."))
            if payment.approval_request_id:
                raise UserError(_("This payment already has an approval request."))
            approval = self.env["approval.request"].create({
                "name": _("Technician Payment: %s (%s)", payment.name, payment.payment_request_number)
                        if payment.payment_request_number else _("Technician Payment: %s", payment.name),
                "category_id": category.id,
                "request_owner_id": self.env.user.id,
                "reference": payment.name,
                "amount": payment.total_net_payment,
                "reason": _("Technician payment for period %s to %s", payment.date_from or "", payment.date_to or ""),
            })
            approval.action_confirm()
            payment.approval_request_id = approval
        result = super().action_submit()
        return self.action_open_approval() if len(self) == 1 else result

    def action_approve(self):
        if any(p.approval_request_id and p.approval_request_id.request_status != "approved" for p in self):
            raise UserError(_("Approve this payment in the Approvals app."))
        return super().action_approve()

    def action_draft(self):
        for payment in self:
            if payment.approval_request_id:
                payment.approval_request_id.active = False
                payment.approval_request_id = False
        return super().action_draft()

    def action_open_approval(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "res_model": "approval.request", "res_id": self.approval_request_id.id,
                "view_mode": "form", "view_id": self.env.ref("instrument_field_service.approval_technician_payment_details").id,
                "target": "current"}


class ApprovalRequestPayment(models.Model):
    _inherit = "approval.request"

    technician_payment_ids = fields.One2many("maintenance.payment.request", "approval_request_id", readonly=True)
    technician_payment_details = fields.Html(compute="_compute_technician_payment_details", compute_sudo=True)

    def action_open_technician_payment(self):
        self.ensure_one()
        payment = self.technician_payment_ids[:1]
        if not payment:
            raise UserError(_("This approval is not linked to a technician payment request."))
        payment.check_access("read")
        return {
            "type": "ir.actions.act_window",
            "name": _("Technician Payment Request"),
            "res_model": "maintenance.payment.request",
            "res_id": payment.id,
            "view_mode": "form",
            "target": "current",
        }

    @api.depends("technician_payment_ids", "technician_payment_ids.line_ids",
                 "technician_payment_ids.line_ids.unit_price", "technician_payment_ids.line_ids.advance",
                 "technician_payment_ids.line_ids.quantity_repaired", "technician_payment_ids.payment_request_number")
    def _compute_technician_payment_details(self):
        for request in self:
            payment = request.technician_payment_ids[:1]
            if not payment:
                request.technician_payment_details = False
                continue
            rows = [Markup("<p><b>Payment request:</b> {}<br/><b>Period:</b> {} – {}<br/>"
                           "<b>Requested by:</b> {}</p>").format(
                payment.payment_request_number or "", payment.date_from or "", payment.date_to or "",
                payment.requested_by_id.name or "",
            ), Markup("<table class='table table-sm'><thead><tr><th>Technician</th><th>Repaired</th>"
                      "<th>Unit price</th><th>Payment</th><th>Advance</th><th>Net</th></tr></thead><tbody>")]
            for line in payment.line_ids:
                rows.append(Markup("<tr><td>{}</td><td>{}</td><td>{:.2f}</td><td>{:.2f}</td>"
                                   "<td>{:.2f}</td><td>{:.2f}</td></tr>").format(
                    line.technician_id.name or "", line.quantity_repaired, line.unit_price,
                    line.total_payment, line.advance, line.net_payment,
                ))
            rows.append(Markup("</tbody></table>"))
            request.technician_payment_details = Markup("").join(rows)

    def _sync_technician_payment(self):
        payments = self.env["maintenance.payment.request"].sudo().search([
            ("approval_request_id", "in", self.ids), ("state", "=", "submitted"),
        ])
        for payment in payments:
            if payment.approval_request_id.request_status == "approved":
                payment.action_approve()

    def action_approve(self, approver=None):
        result = super().action_approve(approver)
        self._sync_technician_payment()
        return result

    def _action_force_approval(self):
        result = super()._action_force_approval()
        self._sync_technician_payment()
        return result
