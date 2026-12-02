// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// Extends ERPNext's Sales Invoice form (loaded via doctype_js in hooks.py).
// was Client Scripts: "Leitura de Contadores na factura", "Aplicar Multa"

// Settings from "CeS Configuracoes" (loaded once per page)
frappe.provide("ces");
ces.get_config =
	ces.get_config ||
	function () {
		if (!ces._config) {
			ces._config = frappe.xcall("ces_app.ces.doctype.ces_configuracoes.ces_configuracoes.get_configuracoes");
		}
		return ces._config;
	};

frappe.ui.form.on("Sales Invoice", {
	refresh(frm) {
		ces_add_multa_button(frm);
	},

	customer(frm) {
		if (!frm.doc.customer) {
			frm.set_value("custom_data_da_ultima_leitura", null);
			frm.set_value("custom_ultima_leitura", null);
			return;
		}

		// última "Leitura De Contador" do cliente
		frappe.db
			.get_list("Leitura De Contador", {
				fields: ["name", "data_da_leitura", "diferenca_das_leituras"],
				filters: [["customer", "=", frm.doc.customer]],
				order_by: "creation desc",
				limit: 1,
			})
			.then((rows) => {
				if (!rows.length) {
					frm.set_value("custom_data_da_ultima_leitura", null);
					frm.set_value("custom_ultima_leitura", null);
					frappe.msgprint(__('No "Leitura De Contador" record found for the selected customer.'));
					return;
				}

				const leitura = rows[0];
				frm.set_value("custom_data_da_ultima_leitura", leitura.data_da_leitura);
				frm.set_value("custom_ultima_leitura", leitura.diferenca_das_leituras);
				ces_add_phased_items(frm, leitura.diferenca_das_leituras);
			});
	},
});

// Divide o consumo pelos escalões (mesma regra de "Criar Facturas", ver CeS Configuracoes)
async function ces_add_phased_items(frm, consumo) {
	if (!consumo || consumo <= 0) {
		frappe.msgprint(__('The value of "custom_ultima_leitura" must be greater than 0.'));
		return;
	}

	const cfg = await ces.get_config();
	const phases = [
		{ max_qty: cfg.consumo_minimo, item_code: cfg.item_escalao_1 },
		{ max_qty: cfg.escalao_2_quantidade, item_code: cfg.item_escalao_2 },
		{ max_qty: Infinity, item_code: cfg.item_escalao_3 },
	];

	let remaining = consumo;
	let item_index = 0;

	for (const phase of phases) {
		if (remaining <= 0) break;
		const qty = phase.max_qty === Infinity ? remaining : Math.min(remaining, phase.max_qty);
		if (qty <= 0) continue;

		// reutiliza a primeira linha vazia, senão adiciona uma nova
		let row = frm.doc.items[item_index];
		if (!row || row.item_code) {
			row = frm.add_child("items");
		}
		await frappe.model.set_value(row.doctype, row.name, "item_code", phase.item_code);
		await frappe.model.set_value(row.doctype, row.name, "qty", qty);

		remaining -= qty;
		item_index++;
	}

	frm.refresh_field("items");
}

async function ces_add_multa_button(frm) {
	const vencida =
		frm.doc.due_date && frappe.datetime.get_diff(frappe.datetime.get_today(), frm.doc.due_date) > 0;

	if (frm.doc.docstatus !== 0 || !vencida || frm.doc.custom_multa_aplicada) return;

	const cfg = await ces.get_config();
	const pct = format_number(cfg.percentagem_multa, null, 0);

	frm.add_custom_button(__("Aplicar Multa ({0}%)", [pct]), () => {
		frappe.confirm(__("Confirma a aplicação da multa de {0}% sobre o valor desta factura?", [pct]), () => {
			frappe.call({
				method: "ces_app.multa.aplicar_multa_manual",
				args: { sales_invoice: frm.doc.name },
				freeze: true,
				freeze_message: __("A aplicar multa..."),
				callback(r) {
					if (r.message && r.message.sucesso) {
						frappe.show_alert({
							message: __("Multa de {0} aplicada com sucesso.", [
								format_currency(r.message.valor_multa, frm.doc.currency),
							]),
							indicator: "green",
						});
						frm.reload_doc();
					}
				},
			});
		});
	}).addClass("btn-danger");
}
