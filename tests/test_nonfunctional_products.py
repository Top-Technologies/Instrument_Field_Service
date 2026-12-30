from odoo import fields
from odoo.exceptions import ValidationError, UserError
from odoo.tests import TransactionCase, tagged
from psycopg2 import IntegrityError


@tagged("post_install", "-at_install")
class TestNonfunctionalProducts(TransactionCase):
    def test_classification_is_separate_from_stock(self):
        project = self.env["project.project"].create({"name": "FSM test", "is_fsm": True})
        task = self.env["project.task"].create({"name": "Task", "project_id": project.id})
        product = self.env["product.product"].create({"name": "Spare part", "type": "consu"})
        line = self.env["fsm.nonfunctional.product"].create({
            "task_id": task.id, "product_id": product.id, "quantity": 2,
        })
        self.assertEqual(line.return_status, "not_returned")
        self.assertEqual(task.nonfunctional_product_count, 1)
        with self.assertRaises(UserError):
            line.action_return_product()
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            line.write({"quantity": -1})

    def test_non_fsm_task_rejected(self):
        project = self.env["project.project"].create({"name": "Regular project"})
        task = self.env["project.task"].create({"name": "Task", "project_id": project.id})
        product = self.env["product.product"].create({"name": "Part", "type": "consu"})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env["fsm.nonfunctional.product"].create({"task_id": task.id, "product_id": product.id})
