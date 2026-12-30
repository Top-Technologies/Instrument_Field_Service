from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPaymentApproval(TransactionCase):
    def test_submit_creates_linked_approval(self):
        approver = self.env["res.users"].create({
            "name": "Payment Approver", "login": "payment-approval-test",
        })
        category = self.env.ref("instrument_field_service.category_technician_payment")
        category.write({"approver_ids": [fields.Command.create({"user_id": approver.id, "required": True})]})
        payment = self.env["maintenance.payment.request"].create({"payment_request_number": "Payment 2"})
        payment.action_submit()
        self.assertEqual(payment.state, "submitted")
        self.assertEqual(payment.approval_request_id.request_status, "pending")
        self.assertIn("Payment 2", payment.approval_request_id.name)
        payment.approval_request_id.with_user(approver).action_approve()
        self.assertEqual(payment.state, "approved")
