// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// Invoices are listed on the server (ces_app/impressao.py): no 1000 limit,
// drafts and submitted, in delivery route order. An Impressao is also created
// automatically when Criar Facturas finishes.

frappe.ui.form.on("Impressao de Facturas", {
	listar_facturas(frm) {
		frm.call({
			method: "listar_facturas",
			doc: frm.doc,
			freeze: true,
			freeze_message: __("A listar facturas..."),
		}).then(() => frm.dirty());
	},

	processamento_de_facturas(frm) {
		if (!frm.doc.processamento_de_facturas) return;
		frappe.db
			.get_value("Processamento de Facturas", frm.doc.processamento_de_facturas, [
				"data_inicio",
				"data_fim",
				"unidade_de_leitura",
				"periodo_de_facturacao",
			])
			.then(({ message: p }) => {
				if (!p) return;
				frm.set_value({
					from_date: p.data_inicio,
					to_date: p.data_fim,
					unidade_de_leitura: p.unidade_de_leitura,
					periodo_de_facturacao: p.periodo_de_facturacao,
				});
			});
	},
});
