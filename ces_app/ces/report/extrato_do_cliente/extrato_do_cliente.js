// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// Extrato do Cliente: statement of account (ces_app/.../extrato_do_cliente.py).
// Print / PDF uses extrato_do_cliente.html, laid out like a bank statement.

frappe.query_reports["Extrato do Cliente"] = {
	filters: [
		{
			fieldname: "customer",
			label: __("Cliente"),
			fieldtype: "Link",
			options: "Customer",
			reqd: 1,
		},
		{
			fieldname: "from_date",
			label: __("De"),
			fieldtype: "Date",
			default: frappe.datetime.month_start(frappe.datetime.add_months(frappe.datetime.get_today(), -11)),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("Até"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
	],

	formatter(value, row, column, data, default_formatter) {
		if (!data) return default_formatter(value, row, column, data);
		// no zeros on empty debit/credit cells
		if ((column.fieldname === "debito" || column.fieldname === "credito") && !data[column.fieldname] && !data.negrito) {
			return "";
		}
		let html = default_formatter(value, row, column, data);
		if (column.fieldname === "saldo" && !data.negrito) {
			html = `<span style="color: var(--${data.saldo > 0 ? "red" : "green"}-600)">${html}</span>`;
		}
		if (column.fieldname === "credito" && data.credito) {
			html = `<span style="color: var(--green-600)">${html}</span>`;
		}
		if (column.fieldname === "descricao" && data.rascunho) {
			html = `<span style="color: var(--orange-600)">${html}</span>`;
		}
		if (data.negrito) html = `<b>${html}</b>`;
		return html;
	},
};
