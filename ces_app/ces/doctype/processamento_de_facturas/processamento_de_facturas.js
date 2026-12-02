// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// was Client Scripts: "Processamento de Facturas", "Processamento de Clientes",
// "Criar facturas", "Submeter Facturas"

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
	onload(frm) {
		if (frm.is_new() && !frm.doc.minima_leitura) {
			ces.get_config().then((cfg) => frm.set_value("minima_leitura", String(cfg.consumo_minimo)));
		}
	},

	// ---------------------------------------------------------------- Processar Leituras
	processar_leituras(frm) {
		if (!frm.doc.data_inicio || !frm.doc.data_fim) {
			frappe.msgprint(__("Por favor, selecione a Data de Início e a Data de Fim."));
			return;
		}

		const filters = [
			["data_da_leitura", ">=", frm.doc.data_inicio],
			["data_da_leitura", "<=", frm.doc.data_fim],
			["docstatus", "=", 1], // apenas leituras submetidas
		];
		if (frm.doc.unidade_de_leitura) {
			filters.push(["unidade_de_leitura", "=", frm.doc.unidade_de_leitura]);
		}

		frappe.call({
			method: "frappe.client.get_list",
			args: {
				doctype: "Leitura De Contador",
				fields: ["customer", "diferenca_das_leituras", "data_da_leitura"],
				filters: filters,
				limit_page_length: 1000,
			},
			callback(r) {
				if (!r.message || !r.message.length) {
					frappe.msgprint(__("Nenhuma leitura válida encontrada para o período selecionado."));
					return;
				}

				frm.clear_table("leituras_table");
				r.message.forEach((leitura) => {
					if (!leitura.customer) return;
					const row = frm.add_child("leituras_table");
					row.customer = leitura.customer;
					row.diferenca_das_leituras = leitura.diferenca_das_leituras;
					row.data_da_leitura = leitura.data_da_leitura;
				});
				frm.refresh_field("leituras_table");
				frappe.msgprint(
					__("Tabela de Leituras preenchida com sucesso. Total de registros: ") + r.message.length
				);
			},
		});
	},

	// ---------------------------------------------------------------- Processar Clientes Sem Facturas
	async processar_clientes(frm) {
		if (!frm.doc.data_inicio || !frm.doc.data_fim) {
			frappe.msgprint(__("Por favor, seleccione a Data de Início e a Data de Fim."));
			return;
		}

		frappe.dom.freeze(__("A verificar clientes..."));
		let all_customers_res, leituras_res;
		try {
			all_customers_res = await frappe.call({
				method: "frappe.client.get_list",
				args: { doctype: "Customer", fields: ["name"], limit_page_length: 5000 },
			});
			leituras_res = await frappe.call({
				method: "frappe.client.get_list",
				args: {
					doctype: "Leitura De Contador",
					filters: [
						["data_da_leitura", ">=", frm.doc.data_inicio],
						["data_da_leitura", "<=", frm.doc.data_fim],
					],
					fields: ["customer"],
					limit_page_length: 5000,
				},
			});
		} finally {
			frappe.dom.unfreeze();
		}

		const all_customers = [...new Set(all_customers_res.message.map((c) => c.name))];
		const leitura_customers = new Set(leituras_res.message.map((l) => l.customer));
		const in_table = new Set((frm.doc.leituras_table || []).map((r) => r.customer));

		const missing = all_customers.filter((c) => !leitura_customers.has(c) && !in_table.has(c)).sort();

		if (!missing.length) {
			frappe.msgprint(__("Todos os clientes já têm leituras registadas ou já estão na tabela."));
			return;
		}

		const cfg = await ces.get_config();
		if (missing.length > cfg.limite_confirmacao_clientes) {
			frappe.confirm(
				__("Está prestes a adicionar {0} clientes com leitura igual a 0. Deseja continuar?", [missing.length]),
				() => add_customers_to_table(frm, missing),
				() => frappe.msgprint(__("Operação cancelada."))
			);
		} else {
			add_customers_to_table(frm, missing);
		}
	},

	// ---------------------------------------------------------------- Criar Facturas
	criar_facturas(frm) {
		if (!frm.doc.leituras_table || !frm.doc.leituras_table.length) {
			frappe.msgprint(__("A tabela de leituras está vazia. Por favor, preencha-a antes de criar faturas."));
			return;
		}

		frappe.confirm(
			__("Tem certeza de que deseja criar as faturas?"),
			() => criar_facturas(frm),
			() => frappe.msgprint(__("Criação de faturas cancelada."))
		);
	},

	// ---------------------------------------------------------------- Submeter Facturas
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
			() => submeter_facturas(frm, cfg),
			() => frappe.msgprint(__("Submissão cancelada."))
		);
	},
});

function add_customers_to_table(frm, customers) {
	customers.forEach((cust) => {
		const row = frm.add_child("leituras_table");
		row.customer = cust;
		row.diferenca_das_leituras = 0;
		row.data_da_leitura = frm.doc.data_inicio;
	});
	frm.refresh_field("leituras_table");
	frappe.msgprint(__("✅ {0} clientes adicionados com leitura = 0.", [customers.length]));
}

// Divide o consumo pelos escalões (ver CeS Configuracoes):
// Escalão 1 até à leitura mínima, Escalão 2 até à sua quantidade, Escalão 3 o resto
function generate_phased_items(consumo, minima_leitura, cfg) {
	const phases = [
		{ max_qty: minima_leitura, item_code: cfg.item_escalao_1 },
		{ max_qty: cfg.escalao_2_quantidade, item_code: cfg.item_escalao_2 },
		{ max_qty: Infinity, item_code: cfg.item_escalao_3 },
	];

	const items = [];
	let remaining = consumo;
	for (const phase of phases) {
		if (remaining <= 0) break;
		const qty = phase.max_qty === Infinity ? remaining : Math.min(remaining, phase.max_qty);
		items.push({ item_code: phase.item_code, qty: qty });
		remaining -= qty;
	}
	return items;
}

async function criar_facturas(frm) {
	const cfg = await ces.get_config();
	frappe.dom.freeze(__("Criando faturas... Por favor, aguarde."));

	const minima_leitura = cint(frm.doc.minima_leitura) || cfg.consumo_minimo;
	const due_date = frappe.datetime.add_days(frappe.datetime.get_today(), cfg.dias_vencimento);
	const existing_invoices = [];
	const created_invoices = [];
	const failed = [];

	try {
		const rows = frm.doc.leituras_table.filter((row) => row.customer);

		// facturas já existentes para (cliente, data da leitura)
		const existing = await frappe.call({
			method: "frappe.client.get_list",
			args: {
				doctype: "Sales Invoice",
				filters: {
					customer: ["in", rows.map((r) => r.customer)],
					custom_data_da_ultima_leitura: ["in", rows.map((r) => r.data_da_leitura)],
				},
				fields: ["customer", "custom_data_da_ultima_leitura"],
				limit_page_length: 0,
			},
		});
		const existing_keys = new Set(
			(existing.message || []).map((i) => `${i.customer}-${i.custom_data_da_ultima_leitura}`)
		);

		await Promise.all(
			rows.map(async (row) => {
				if (existing_keys.has(`${row.customer}-${row.data_da_leitura}`)) {
					existing_invoices.push(`• ${row.customer} (Data: ${row.data_da_leitura})`);
					return;
				}

				const consumo = Math.max(cint(row.diferenca_das_leituras), minima_leitura);
				const items = generate_phased_items(consumo, minima_leitura, cfg);
				items.push({ item_code: cfg.item_taxa_fixa, qty: 1 });

				try {
					const r = await frappe.call({
						method: "frappe.client.insert",
						args: {
							doc: {
								doctype: "Sales Invoice",
								customer: row.customer,
								due_date: due_date,
								custom_ultima_leitura: consumo,
								custom_data_da_ultima_leitura: row.data_da_leitura,
								taxes_and_charges: cfg.modelo_impostos,
								taxes: [
									{
										charge_type: "On Net Total",
										account_head: cfg.conta_iva,
										rate: cfg.taxa_iva,
										description: cfg.descricao_iva,
									},
								],
								items: items,
							},
						},
					});
					if (r.message) {
						created_invoices.push(
							`• <a href="/app/sales-invoice/${r.message.name}" target="_blank">${r.message.name}</a>`
						);
					}
				} catch (e) {
					failed.push(`• ${row.customer}`);
				}
			})
		);
	} finally {
		frappe.dom.unfreeze();
	}

	let message = "";
	if (existing_invoices.length) {
		message += `<b>Faturas já existentes:</b><br>${existing_invoices.join("<br>")}<br><br>`;
	}
	if (created_invoices.length) {
		message += `<b>Faturas criadas:</b><br>${created_invoices.join("<br>")}<br><br>`;
	}
	if (failed.length) {
		message += `<b>Faturas com erro:</b><br>${failed.join("<br>")}<br><br>`;
	}
	message += `<br><a href="/app/sales-invoice" target="_blank" style="font-weight:bold;">➡ Ir para lista de facturas</a>`;

	frappe.msgprint({ title: __("Resumo do Processamento"), message: message, indicator: "blue" });
}

async function submeter_facturas(frm, cfg) {
	frappe.dom.freeze(__("A submeter faturas... Por favor, aguarde."));

	const submitted = [];
	const failed = [];

	try {
		const res = await frappe.call({
			method: "frappe.client.get_list",
			args: {
				doctype: "Sales Invoice",
				filters: [
					["docstatus", "=", 0],
					["posting_date", ">=", frm.doc.data_inicio],
					["posting_date", "<=", frm.doc.data_fim],
					["grand_total", "<=", cfg.limite_submissao],
				],
				fields: ["name"],
				limit_page_length: 1000,
			},
		});

		for (const inv of res.message || []) {
			try {
				const full = await frappe.call({
					method: "frappe.client.get",
					args: { doctype: "Sales Invoice", name: inv.name },
				});
				await frappe.call({ method: "frappe.client.submit", args: { doc: full.message } });
				submitted.push(`• <a href="/app/sales-invoice/${inv.name}" target="_blank">${inv.name}</a>`);
			} catch (err) {
				failed.push(`• ${inv.name}: ${err.message || err}`);
			}
		}
	} catch (e) {
		frappe.msgprint(__("Erro ao buscar faturas: ") + (e.message || e));
	} finally {
		frappe.dom.unfreeze();
	}

	let message = "";
	if (submitted.length) message += `<b>Faturas submetidas:</b><br>${submitted.join("<br>")}<br><br>`;
	if (failed.length) message += `<b>Faturas com erro:</b><br>${failed.join("<br>")}<br><br>`;
	message += `<a href="/app/sales-invoice" target="_blank" style="font-weight:bold;">➡ Ver lista de faturas</a>`;

	frappe.msgprint({
		title: __("Resultado da Submissão"),
		message: message,
		indicator: submitted.length ? "green" : "red",
	});
}
