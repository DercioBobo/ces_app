// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

frappe.query_reports["Alertas de Consumo"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("De"),
			fieldtype: "Date",
			default: frappe.datetime.month_start(),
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
			fieldname: "unidade_de_leitura",
			label: __("Unidade de Leitura"),
			fieldtype: "Link",
			options: "Unidade De Leitura",
		},
		{
			fieldname: "customer",
			label: __("Cliente"),
			fieldtype: "Link",
			options: "Customer",
		},
		{
			fieldname: "tipo",
			label: __("Alerta"),
			fieldtype: "Select",
			options: ["", "Consumo alto", "Contador parado", "Estimativas seguidas", "Estado do contador"],
		},
	],

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "alerta" && data) {
			const cor = {
				"Consumo alto": "red",
				"Contador parado": "orange",
				"Estimativas seguidas": "orange",
				"Estado do contador": "blue",
			}[data.alerta] || "gray";
			value = `<span class="indicator-pill ${cor}">${value}</span>`;
		}
		if (column.fieldname === "consumo" && data && data.alerta === "Consumo alto") {
			value = `<b style="color: var(--red-600)">${value}</b>`;
		}
		return value;
	},
};
