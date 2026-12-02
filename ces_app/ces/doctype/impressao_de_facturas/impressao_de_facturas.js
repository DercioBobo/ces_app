// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// was Client Script "Impressao de facturas"

frappe.ui.form.on("Impressao de Facturas", {
	listar_facturas(frm) {
		const tem_datas = frm.doc.from_date && frm.doc.to_date;
		const tem_modificacao = frm.doc.modified_from && frm.doc.modified_to;

		if (!tem_datas && !tem_modificacao) {
			frappe.msgprint(
				__('Por favor, selecione a "Data Inicial" e "Data Final" ou a "Data de Modificação Inicial" e "Data de Modificação Final".')
			);
			return;
		}

		const filters = [["docstatus", "=", 0]];

		if (tem_datas) {
			filters.push(["posting_date", ">=", frm.doc.from_date]);
			filters.push(["posting_date", "<=", frm.doc.to_date]);
		}
		if (tem_modificacao) {
			filters.push(["modified", ">=", frm.doc.modified_from + " 00:00:00"]);
			filters.push(["modified", "<=", frm.doc.modified_to + " 23:59:59"]);
		}
		if (frm.doc.unidade_de_leitura) {
			filters.push(["custom_unidade_de_leitura", "=", frm.doc.unidade_de_leitura]);
		}

		frappe.call({
			method: "frappe.client.get_list",
			args: {
				doctype: "Sales Invoice",
				filters: filters,
				fields: ["name", "customer", "posting_date", "grand_total"],
				order_by: "posting_date asc",
				limit_page_length: 1000,
			},
			callback(r) {
				if (!r.message || !r.message.length) {
					frappe.msgprint(__("Nenhuma fatura encontrada para os filtros selecionados."));
					return;
				}

				frm.clear_table("invoice_list_table");
				r.message.forEach((invoice) => {
					const row = frm.add_child("invoice_list_table");
					row.invoice = invoice.name;
					row.customer = invoice.customer;
					row.posting_date = invoice.posting_date;
					row.grand_total = invoice.grand_total;
				});
				frm.refresh_field("invoice_list_table");
				frappe.msgprint(__("Faturas listadas com sucesso."));
			},
		});
	},
});
