from collections import Counter
import base64
import io

import xlsxwriter

from odoo import api, fields, models


class TechnicianPaymentLine(models.Model):
    _inherit = "maintenance.payment.request.line"

    region_counts = fields.Json(compute="_compute_region_counts")

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._sync_repaired_quantity()
        return lines

    def write(self, vals):
        result = super().write(vals)
        if "maintenance_request_ids" in vals:
            self._sync_repaired_quantity()
            self.mapped("payment_id")._sync_region_summary()
        return result

    def _sync_repaired_quantity(self):
        for line in self.filtered(lambda r: r.payment_id.state == "draft" and r.maintenance_request_ids):
            line.quantity_repaired = len(line.maintenance_request_ids)
        for line in self.filtered(lambda r: r.payment_id.state == "draft" and not r.maintenance_request_ids and r.breakdown_ids and not r.quantity_repaired):
            line.quantity_repaired = sum(line.breakdown_ids.mapped("quantity"))

    @api.depends("quantity_repaired", "maintenance_request_ids", "maintenance_request_ids.equipment_region",
                 "breakdown_ids.region", "breakdown_ids.quantity")
    def _compute_region_counts(self):
        for line in self:
            if line.maintenance_request_ids:
                line.region_counts = dict(Counter(
                    (request.equipment_region or "").strip() or "Unspecified"
                    for request in line.maintenance_request_ids
                ))
            else:
                counts = {
                    item.region: item.quantity for item in line.breakdown_ids if item.region
                }
                missing = line.quantity_repaired - sum(counts.values())
                if missing > 0:
                    counts["Unspecified"] = counts.get("Unspecified", 0) + missing
                line.region_counts = counts

    @api.depends("advance", "fuel_cash_1", "fuel_cash_2", "fuel_total_paid",
                 "quantity_repaired", "unit_price", "maintenance_request_ids")
    def _compute_amounts(self):
        super()._compute_amounts()


class TechnicianPayment(models.Model):
    _inherit = "maintenance.payment.request"

    def action_compute_repairs(self):
        result = super().action_compute_repairs()
        self._sync_region_summary()
        return result

    def _sync_region_summary(self):
        for payment in self.filtered(lambda r: r.state == "draft"):
            regions, rows = payment._matrix_data()
            existing = {line.region: line for line in payment.region_line_ids}
            for region, line in existing.items():
                if region not in regions:
                    line.quantity_repaired = 0
            for index, region in enumerate(regions):
                quantity = sum(counts[index] for _, counts in rows)
                if region in existing:
                    existing[region].quantity_repaired = quantity
                else:
                    self.env["maintenance.payment.region.line"].create({
                        "payment_id": payment.id, "region": region, "quantity_repaired": quantity,
                    })

    def _matrix_data(self):
        regions = sorted({region for line in self.line_ids for region in (line.region_counts or {})}, key=str.casefold)
        return regions, [(line, [(line.region_counts or {}).get(region, 0) for region in regions])
                         for line in self.line_ids]

    def action_export_matrix(self):
        self.ensure_one()
        regions, rows = self._matrix_data()
        output = io.BytesIO()
        book = xlsxwriter.Workbook(output, {"in_memory": True})
        sheet = book.add_worksheet("Work Done per Technician")
        money = book.add_format({"num_format": "#,##0.00"})
        bold = book.add_format({"bold": True})
        total_money = book.add_format({"bold": True, "num_format": "#,##0.00"})
        headers = ["Technician Name", *regions, "Total Repaired", "Unit Price", "Total Payment", "Advance", "Net Payment"]
        sheet.write_row(0, 0, headers, bold)
        totals = [0] * (len(headers) - 1)
        for row, (line, counts) in enumerate(rows, 1):
            quantity = line.quantity_repaired
            values = [*counts, quantity, line.unit_price, line.total_payment, line.advance, line.net_payment]
            sheet.write_string(row, 0, line.technician_id.name or "")
            for col, value in enumerate(values, 1):
                sheet.write_number(row, col, value, money if col > len(regions) + 1 else None)
                totals[col - 1] += value
        row = len(rows) + 1
        sheet.write_string(row, 0, "Total", bold)
        for col, value in enumerate(totals, 1):
            if col == len(regions) + 2:  # Unit price has no meaningful sum.
                continue
            sheet.write_number(row, col, value, total_money if col > len(regions) + 1 else bold)
        sheet.set_column(0, len(headers) - 1, 20)
        sheet.freeze_panes(1, 1)
        regional = book.add_worksheet("Work Done per Region")
        regional.write_row(0, 0, ["Region", "Total Repaired", "Unit Price", "Total Payment"], bold)
        for row, line in enumerate(self.region_line_ids, 1):
            regional.write_string(row, 0, line.region or "")
            regional.write_number(row, 1, line.quantity_repaired)
            regional.write_number(row, 2, line.unit_price, money)
            regional.write_number(row, 3, line.total_payment, money)
        last = len(self.region_line_ids) + 1
        regional.write_string(last, 0, "Total", bold)
        regional.write_number(last, 1, sum(self.region_line_ids.mapped("quantity_repaired")), bold)
        regional.write_number(last, 3, sum(self.region_line_ids.mapped("total_payment")), total_money)
        regional.set_column(0, 3, 20)
        book.close()
        attachment = self.env["ir.attachment"].create({
            "name": "%s.xlsx" % self.name, "type": "binary",
            "datas": base64.b64encode(output.getvalue()), "res_model": self._name, "res_id": self.id,
        })
        return {"type": "ir.actions.act_url", "url": "/web/content/%s?download=true" % attachment.id, "target": "self"}
