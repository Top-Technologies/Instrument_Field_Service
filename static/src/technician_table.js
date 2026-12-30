/** @odoo-module **/
import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { x2ManyField } from "@web/views/fields/x2many/x2many_field";

class TechnicianTable extends Component {
    static template = "instrument_field_service.TechnicianTable";
    static props = ["*"];
    get rows() { return this.props.record.data[this.props.name].records; }
    get regions() {
        return [...new Set(this.rows.flatMap(row => Object.keys(row.data.region_counts || {})))].sort((a, b) => a.localeCompare(b));
    }
    count(row, region) { return row.data.region_counts?.[region] || 0; }
    regionTotal(region) { return this.rows.reduce((sum, row) => sum + this.count(row, region), 0); }
    money(value) { return Number(value || 0).toFixed(2); }
    total(region) {
        return this.rows.reduce((sum, row) => {
            const d = row.data;
            const qty = d.quantity_repaired || 0;
            const payment = qty * (d.unit_price || 0);
            return sum + (region === "quantity" ? qty : region === "price" ? d.unit_price || 0 :
                region === "payment" ? payment : region === "advance" ? d.advance || 0 :
                region === "net" ? payment - (d.advance || 0) : this.count(row, region));
        }, 0);
    }
    async change(row, field, ev) {
        const value = Number(ev.target.value);
        if (Number.isFinite(value)) {
            await row.update({ [field]: value });
        }
    }
}
registry.category("fields").add("technician_dynamic_table", { ...x2ManyField, component: TechnicianTable });
