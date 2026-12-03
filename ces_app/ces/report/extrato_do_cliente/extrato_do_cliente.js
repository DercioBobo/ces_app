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
		{
			fieldname: "vista",
			label: __("Vista"),
			fieldtype: "Select",
			options: ["Por factura", "Movimentos"],
			default: "Por factura",
			reqd: 1,
		},
		{
			fieldname: "estado",
			label: __("Estado"),
			fieldtype: "MultiSelectList",
			depends_on: "eval:doc.vista == 'Por factura'",
			get_data(txt) {
				txt = (txt || "").toLowerCase();
				return ["Paga", "A vencer", "Vencida", "Por submeter"]
					.filter((v) => v.toLowerCase().includes(txt))
					.map((v) => ({ value: v, description: __(v) }));
			},
		},
	],

	formatter(value, row, column, data, default_formatter) {
		if (!data) return default_formatter(value, row, column, data);
		// no zeros on empty debit/credit cells
		if ((column.fieldname === "debito" || column.fieldname === "credito") && !data[column.fieldname] && !data.negrito) {
			return "";
		}
		let html = default_formatter(value, row, column, data);
		if (column.fieldname === "saldo" && !data.negrito && data.estado === "Paga") return "";
		if (column.fieldname === "saldo" && !data.negrito) {
			html = `<span style="color: var(--${data.saldo > 0 ? "red" : "green"}-600)">${html}</span>`;
		}
		if (column.fieldname === "estado" && data.estado) {
			const cor = { Paga: "green", Vencida: "red", "A vencer": "blue", "Por submeter": "orange" }[data.estado] || "gray";
			html = `<span class="indicator-pill ${cor}">${__(data.estado)}</span>`;
		}
		if ((column.fieldname === "credito" && data.credito) || (column.fieldname === "pago" && data.pago && !data.negrito)) {
			html = `<span style="color: var(--green-600)">${html}</span>`;
		}
		if (column.fieldname === "descricao" && data.rascunho) {
			html = `<span style="color: var(--orange-600)">${html}</span>`;
		}
		if (data.negrito) html = `<b>${html}</b>`;
		return html;
	},
};
