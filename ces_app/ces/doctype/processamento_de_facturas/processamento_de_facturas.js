// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// The work runs on the server (processamento_de_facturas.py / ces_app/facturacao.py):
// no row limits, and Criar / Submeter Facturas run as background jobs with a
// progress bar, so closing the browser does not stop them half way.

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

frappe.ui.form.on("Processamento de Facturas", {
	refresh(frm) {
		// Check unusual readings before billing them
		frm.add_custom_button(__("Alertas de Consumo"), () => {
			frappe.set_route("query-report", "Alertas de Consumo", {
				from_date: frm.doc.data_inicio || frappe.datetime.month_start(),
				to_date: frm.doc.data_fim || frappe.datetime.get_today(),
				unidade_de_leitura: frm.doc.unidade_de_leitura || "",
			});
		});

		if (!frm.is_new()) {
			frm.add_custom_button(__("Impressão de Facturas"), () => {
				frappe
					.xcall("ces_app.impressao.abrir_impressao", { processamento: frm.doc.name })
					.then((nome) => frappe.set_route("Form", "Impressao de Facturas", nome));
			});
		}
	},

	// readings of November bill "Outubro 2026" (the month before the readings)
	data_inicio(frm) {
		if (!frm.doc.data_inicio) return;
		frappe.xcall("ces_app.impressao.get_periodo", { data: frm.doc.data_inicio }).then((periodo) => {
			frm.set_value("periodo_de_facturacao", periodo);
		});
	},

	onload(frm) {
		if (frm.is_new() && !frm.doc.minima_leitura) {
			ces.get_config().then((cfg) => frm.set_value("minima_leitura", cfg.consumo_minimo));
		}
	},

	processar_leituras(frm) {
		frm.call({
			method: "processar_leituras",
			doc: frm.doc,
			freeze: true,
			freeze_message: __("A carregar leituras..."),
		});
	},

	processar_clientes(frm) {
		frm.call({
			method: "contar_clientes_sem_leitura",
			doc: frm.doc,
			freeze: true,
			freeze_message: __("A verificar clientes..."),
		}).then((r) => {
			const { total, limite_confirmacao } = r.message || {};
			if (!total) {
				frappe.msgprint(__("Todos os clientes já têm leituras registadas ou já estão na tabela."));
				return;
			}

			const adicionar = () =>
				frm.call({
					method: "adicionar_clientes_sem_leitura",
					doc: frm.doc,
					freeze: true,
					freeze_message: __("A adicionar clientes com leitura = 0..."),
				});

			if (total > limite_confirmacao) {
				frappe.confirm(
					__("Está prestes a adicionar {0} clientes com leitura igual a 0. Deseja continuar?", [total]),
					adicionar,
					() => frappe.msgprint(__("Operação cancelada."))
				);
			} else {
				adicionar();
			}
		});
	},

	criar_facturas(frm) {
		if (!frm.doc.leituras_table || !frm.doc.leituras_table.length) {
			frappe.msgprint(__("A tabela de leituras está vazia. Por favor, preencha-a antes de criar faturas."));
			return;
		}

		frappe.confirm(
			__("Tem certeza de que deseja criar as faturas?"),
			() => ces_iniciar_job(frm, "criar_facturas"),
			() => frappe.msgprint(__("Criação de faturas cancelada."))
		);
	},

	async submeter_facturas(frm) {
		if (!frm.doc.data_inicio || !frm.doc.data_fim) {
			frappe.msgprint(__('Por favor, selecione a "Data de Início" e "Data de Fim".'));
			return;
		}

		const cfg = await ces.get_config();
		frappe.confirm(
			__("Deseja submeter todas as faturas criadas entre {0} e {1} com total até {2} MZN?", [
				frm.doc.data_inicio,
				frm.doc.data_fim,
				format_number(cfg.limite_submissao),
			]),
			() => ces_iniciar_job(frm, "submeter_facturas"),
			() => frappe.msgprint(__("Submissão cancelada."))
		);
	},
});

function ces_iniciar_job(frm, method) {
	frm.call({ method: method, doc: frm.doc, freeze: true }).then((r) => {
		if (r.message) {
			frappe.show_alert({ message: r.message, indicator: "blue" }, 10);
		}
	});
}
