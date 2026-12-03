// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// was Client Scripts: "Calculo de Leituras", "Leitura do Contador", "Validacoes Leitura"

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

frappe.ui.form.on("Leitura De Contador", {
	refresh(frm) {
		mostrar_alertas(frm);
	},

	nova_leitura(frm) {
		calcular_diferenca(frm);
	},

	leitura_previa(frm) {
		calcular_diferenca(frm);
	},

	// estimates use the minimum consumption (CeS Configuracoes)
	estimar(frm) {
		if (!frm.doc.estimar || frm.doc.valor_a_estimar) return;
		ces.get_config().then((cfg) => frm.set_value("valor_a_estimar", cfg.consumo_minimo));
	},

	valor_a_estimar(frm) {
		frm.set_value("nova_leitura", (frm.doc.valor_a_estimar || 0) + (frm.doc.leitura_previa || 0));
	},

	customer(frm) {
		check_existing_reading(frm, "customer");
	},

	data_da_leitura(frm) {
		check_existing_reading(frm, "data_da_leitura");
	},
});

function calcular_diferenca(frm) {
	if (!frm.doc.nova_leitura || !frm.doc.leitura_previa) return;

	if (frm.doc.nova_leitura < frm.doc.leitura_previa) {
		frappe.msgprint(__('A "Nova Leitura" deve ser maior ou igual a "Leitura Prévia".'), __("Erro"));
		frm.set_value("nova_leitura", null);
	} else {
		frm.set_value("diferenca_das_leituras", frm.doc.nova_leitura - frm.doc.leitura_previa);
	}
}

// Avisa se já existe uma leitura para o cliente nos N dias anteriores (CeS Configuracoes)
async function check_existing_reading(frm, trigger_field) {
	if (!frm.doc.customer || !frm.doc.data_da_leitura) return;

	// evita verificações duplicadas
	if (frm.last_triggered_field === trigger_field) return;
	frm.last_triggered_field = trigger_field;

	const cfg = await ces.get_config();
	const data_minima = frappe.datetime.add_days(frm.doc.data_da_leitura, -cfg.dias_verificacao_leitura);
	const data_maxima = frm.doc.data_da_leitura;

	frappe.db
		.get_list("Leitura De Contador", {
			filters: [
				["customer", "=", frm.doc.customer],
				["data_da_leitura", "between", [data_minima, data_maxima]],
				["name", "!=", frm.doc.name],
			],
			fields: ["name", "data_da_leitura"],
			limit: 1,
		})
		.then((rows) => {
			if (!rows.length) return;

			const customer_name = frm.doc.customer_name || frm.doc.customer;
			frappe.confirm(
				__("Já existe uma leitura registada para o cliente <b>{0}</b> entre {1} e {2}. Deseja continuar?", [
					customer_name,
					data_minima,
					data_maxima,
				]),
				() => {},
				() => {
					frm.set_value("customer", "");
					frappe.msgprint({
						title: __("Cancelado"),
						message: __("O campo Cliente foi limpo porque já existe um registo para esta data."),
						indicator: "red",
					});
				}
			);
		});
}

// Consumption alerts (ces_app/alertas.py): high consumption, stopped meter, repeated estimates, meter state
function mostrar_alertas(frm) {
	frm.set_intro("");
	if (frm.is_new() || !frm.doc.customer) return;

	frappe.xcall("ces_app.alertas.alertas_da_leitura", { name: frm.doc.name }).then((alertas) => {
		if (!alertas || !alertas.length) return;
		const html = alertas
			.map((a) => `<b>${frappe.utils.escape_html(__(a.alerta))}:</b> ${frappe.utils.escape_html(a.detalhe)}`)
			.join("<br>");
		frm.set_intro(html, alertas.some((a) => a.alerta === "Consumo alto") ? "red" : "orange");
	});
}
