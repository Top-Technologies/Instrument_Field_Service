from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools.float_utils import float_compare


class TaskNonfunctionalProducts(models.Model):
    _inherit = "project.task"

    nonfunctional_product_ids = fields.One2many("fsm.nonfunctional.product", "task_id", string="Non Functional Products")
    nonfunctional_product_count = fields.Integer(compute="_compute_nonfunctional_count")

    @api.depends("nonfunctional_product_ids.quantity")
    def _compute_nonfunctional_count(self):
        for task in self:
            task.nonfunctional_product_count = len(task.nonfunctional_product_ids)

    def action_nonfunctional_products(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": _("Non Functional"),
            "res_model": "fsm.nonfunctional.product", "view_mode": "list,form",
            "domain": [("task_id", "=", self.id)],
            "context": {"default_task_id": self.id, "default_company_id": self.company_id.id or self.env.company.id},
        }


class NonfunctionalProduct(models.Model):
    _name = "fsm.nonfunctional.product"
    _description = "Field Service Non Functional Product"
    _check_company_auto = True

    task_id = fields.Many2one("project.task", required=True, index=True, ondelete="cascade",
                              domain="[('is_fsm', '=', True)]", check_company=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    product_id = fields.Many2one("product.product", required=True, domain="[('type', '!=', 'service')]")
    quantity = fields.Float(required=True, default=1, digits="Product Unit")
    move_id = fields.Many2one("stock.move", string="Original Stock Move", check_company=True,
                              domain="[('state', '=', 'done'), ('product_id', '=', product_id), ('company_id', '=', company_id)]",
                              ondelete="restrict")
    returned_quantity = fields.Float(compute="_compute_return_status", digits="Product Unit")
    return_status = fields.Selection([("not_returned", "Not Returned"), ("partial", "Partially Returned"),
                                     ("returned", "Returned")], compute="_compute_return_status")

    _move_unique = models.Constraint("unique(move_id)", "This stock movement is already classified as non-functional.")
    _positive_quantity = models.Constraint("check(quantity > 0)", "Quantity must be positive.")

    @api.depends("quantity", "move_id.returned_move_ids.state", "move_id.returned_move_ids.quantity")
    def _compute_return_status(self):
        for line in self:
            moves = line.move_id.returned_move_ids.filtered(lambda m: m.state == "done")
            qty = sum(moves.mapped("quantity"))
            line.returned_quantity = qty
            line.return_status = "returned" if qty >= line.quantity else "partial" if qty else "not_returned"

    @api.constrains("move_id", "product_id", "quantity", "company_id", "task_id")
    def _check_move(self):
        for line in self:
            if not line.task_id.is_fsm or line.task_id.company_id and line.task_id.company_id != line.company_id:
                raise ValidationError(_("Select a Field Service task in the same company."))
            line.task_id.check_access("read")
            if line.move_id and (line.move_id.state != "done" or line.move_id.product_id != line.product_id
                                 or line.quantity > line.move_id.quantity):
                raise ValidationError(_("The original move must be done and match the product and quantity."))
            if line.move_id and not (
                line.move_id.sale_line_id.task_id == line.task_id
                or line.task_id.sale_order_id and line.move_id.sale_line_id.order_id == line.task_id.sale_order_id
            ):
                raise ValidationError(_("The stock movement must belong to this task's sales order."))

    def write(self, vals):
        if {"move_id", "product_id", "quantity", "task_id"}.intersection(vals):
            if any(line.move_id.returned_move_ids.filtered(lambda m: m.state != "cancel") for line in self):
                raise UserError(_("A classification with stock returns cannot be changed."))
        return super().write(vals)

    def action_return_product(self):
        self.ensure_one()
        move = self.move_id
        if not move or not move.picking_id or move.state != "done":
            raise UserError(_("Link a completed stock movement before returning this product."))
        if not self.env.user.has_group("stock.group_stock_user"):
            raise UserError(_("Inventory access is required to return stock."))
        reserved = sum(move.returned_move_ids.filtered(lambda m: m.state != "cancel").mapped("product_uom_qty"))
        remaining = min(self.quantity, move.quantity) - reserved
        if float_compare(remaining, 0, precision_rounding=move.product_uom.rounding) <= 0:
            raise UserError(_("There is no remaining quantity to return."))
        wizard = self.env["stock.return.picking"].with_context(
            active_model="stock.picking", active_id=move.picking_id.id, active_ids=move.picking_id.ids,
        ).create({"picking_id": move.picking_id.id})
        for line in wizard.product_return_moves:
            line.quantity = remaining if line.move_id == move else 0
        return {"type": "ir.actions.act_window", "name": _("Return Products"), "res_model": "stock.return.picking",
                "res_id": wizard.id, "view_mode": "form", "target": "new"}


class StockReturnPicking(models.TransientModel):
    _inherit = "stock.return.picking"

    def _create_return(self):
        # Recheck at confirmation, including pending returns made after opening the wizard.
        for wizard in self:
            for line in wizard.product_return_moves.filtered(lambda l: l.move_id and l.quantity > 0):
                classification = self.env["fsm.nonfunctional.product"].search([("move_id", "=", line.move_id.id)], limit=1)
                if classification:
                    self.env.cr.execute("SELECT id FROM stock_move WHERE id = %s FOR UPDATE", [line.move_id.id])
                    used = sum(line.move_id.returned_move_ids.filtered(lambda m: m.state != "cancel").mapped("product_uom_qty"))
                    if float_compare(used + line.quantity, classification.quantity,
                                     precision_rounding=line.uom_id.rounding) > 0:
                        raise UserError(_("This non-functional quantity has already been returned or reserved for return."))
        return super()._create_return()
