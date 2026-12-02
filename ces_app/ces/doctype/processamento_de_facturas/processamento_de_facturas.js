// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// A step panel at the top of the form guides the billing run:
//   1. Leituras  →  2. Clientes sem leitura  →  3. Facturas  →  4. Impressão
// and proposes the next step after each one. The work runs on the server
// (processamento_de_facturas.py / ces_app/facturacao.py); Criar Facturas is a
// background job and the panel refreshes itself when it finishes.
// Invoices are no longer submitted here: fined drafts are submitted
// automatically (ces_app/multa.py).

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
	setup() {
		if (ces._processamento_rt) return;
		ces._processamento_rt = true;
		// sent by the background job when it finishes
		frappe.realtime.on("ces_processamento_actualizado", (d) => {
			const frm = window.cur_frm;
			if (frm && frm.doctype === "Processamento de Facturas" && frm.doc.name === d.name) frm.reload_doc();
		});
	},

	onload(frm) {
		if (frm.is_new() && !frm.doc.minima_leitura) {
			ces.get_config().then((cfg) => frm.set_value("minima_leitura", cfg.consumo_minimo));
		}
	},

	refresh(frm) {
		// Check unusual readings before billing them
		frm.add_custom_button(__("Alertas de Consumo"), () => {
			frappe.set_route("query-report", "Alertas de Consumo", {
				from_date: frm.doc.data_inicio || frappe.datetime.month_start(),
				to_date: frm.doc.data_fim || frappe.datetime.get_today(),
				unidade_de_leitura: frm.doc.unidade_de_leitura || "",
			});
		});
		ces_passos.render(frm);
	},

	// readings of November bill "Outubro 2026" (the month before the readings)
	data_inicio(frm) {
		ces_passos.render_depois(frm);
		if (!frm.doc.data_inicio) return;
		frappe.xcall("ces_app.impressao.get_periodo", { data: frm.doc.data_inicio }).then((periodo) => {
			frm.set_value("periodo_de_facturacao", periodo);
		});
	},
	data_fim: (frm) => ces_passos.render_depois(frm),
	unidade_de_leitura: (frm) => ces_passos.render_depois(frm),

	// the old buttons (hidden) still work if triggered
	processar_leituras: (frm) => ces_passos.processar_leituras(frm),
	processar_clientes: (frm) => ces_passos.adicionar_sem_leitura(frm),
	criar_facturas: (frm) => ces_passos.criar_facturas(frm),
});

const ces_passos = {
	// ------------------------------------------------------------ data
	estado(frm) {
		return frm.call({ method: "get_estado", doc: frm.doc }).then((r) => r.message);
	},

	render_depois(frm) {
		clearTimeout(frm._ces_render);
		frm._ces_render = setTimeout(() => ces_passos.render(frm), 400);
	},

	tem_datas(frm) {
		return frm.doc.data_inicio && frm.doc.data_fim;
	},

	// ------------------------------------------------------------ panel
	async render(frm) {
		clearTimeout(frm._ces_poll);
		const doc = frm.doc;
		let e;
		try {
			e = await this.estado(frm);
		} catch (err) {
			return;
		}
		if (frm.doc !== doc) return;

		const rascunho = doc.docstatus === 0;
		const passos = [];

		// 1. readings
		if (!this.tem_datas(frm)) {
			passos.push(this.passo(1, __("Leituras"), "activo", __("Escolha a Data de Início e a Data de Fim das leituras do mês.")));
		} else if (e.linhas) {
			passos.push(this.passo(1, __("Leituras"), "feito",
				__("{0} clientes na tabela · {1} abaixo do mínimo (cobrados {2} m³)", [e.linhas, e.abaixo_minimo, e.minimo]),
				rascunho ? [{ id: "leituras", label: __("Carregar de novo"), sec: true }] : []));
		} else {
			passos.push(this.passo(1, __("Leituras"), "activo", __("Carregar as leituras submetidas entre as datas escolhidas."),
				[{ id: "leituras", label: __("Processar leituras") }]));
		}

		// 2. customers without a reading
		if (!rascunho) {
			passos.push(this.passo(2, __("Clientes sem leitura"), "feito", __("Incluídos na tabela com o mínimo de {0} m³.", [e.minimo])));
		} else if (e.sem_leitura == null || !e.linhas) {
			passos.push(this.passo(2, __("Clientes sem leitura"), "espera", __("Depois das leituras.")));
		} else if (e.sem_leitura > 0) {
			passos.push(this.passo(2, __("Clientes sem leitura"), "activo",
				__("{0} clientes sem leitura neste período. Serão cobrados o mínimo de {1} m³.", [e.sem_leitura, e.minimo]),
				[{ id: "sem_leitura", label: __("Adicionar {0} clientes", [e.sem_leitura]) }]));
		} else {
			passos.push(this.passo(2, __("Clientes sem leitura"), "feito", __("Todos os clientes já estão na tabela.")));
		}

		// 3. invoices
		const periodo = doc.periodo_de_facturacao ? ` · ${__("período")} <b>${frappe.utils.escape_html(doc.periodo_de_facturacao)}</b>` : "";
		if (e.a_criar) {
			passos.push(this.passo(3, __("Facturas"), "a-correr",
				__("A criar facturas em segundo plano… {0} de {1} criadas. Pode continuar a trabalhar.", [e.facturas, e.linhas])));
			frm._ces_poll = setTimeout(() => this.render(frm), 10000);
		} else if (!e.linhas) {
			passos.push(this.passo(3, __("Facturas"), "espera", __("Depois de preencher a tabela.")));
		} else if (e.por_criar > 0) {
			const texto = e.facturas
				? __("{0} facturas criadas · faltam {1}.", [e.facturas, e.por_criar])
				: __("{0} facturas por criar{1}.", [e.por_criar, periodo]);
			// customers without a reading still to add: that is the next step, creating stays possible
			const falta_passo_2 = rascunho && e.sem_leitura > 0;
			passos.push(this.passo(3, __("Facturas"), falta_passo_2 ? "pendente" : "activo", texto,
				[{
					id: "criar",
					label: rascunho ? __("Confirmar e criar {0} facturas", [e.por_criar]) : __("Criar {0} facturas", [e.por_criar]),
					sec: falta_passo_2,
				}]));
		} else {
			passos.push(this.passo(3, __("Facturas"), "feito",
				__("{0} facturas criadas · {1}{2}", [e.facturas || e.ja_facturadas, format_currency(e.valor), periodo])
				+ (e.facturas_submetidas ? " · " + __("{0} já submetidas", [e.facturas_submetidas]) : "")));
		}

		// 4. printing
		if (e.facturas && !e.a_criar) {
			passos.push(this.passo(4, __("Impressão"), "activo",
				e.impressao ? __("Pronta: {0}", [`<a href="/app/impressao-de-facturas/${encodeURIComponent(e.impressao)}">${frappe.utils.escape_html(e.impressao)}</a>`])
					: __("As facturas estão prontas para imprimir."),
				[{ id: "imprimir", label: __("Imprimir facturas") }]));
		} else {
			passos.push(this.passo(4, __("Impressão"), "espera", __("Depois de criar as facturas.")));
		}

		const html = `${this.css()}<div class="cp-passos">${passos.join("")}</div>`;
		const $w = this.wrapper(frm);
		$w.html(html);
		$w.find("[data-passo]").on("click", (ev) => {
			const id = $(ev.currentTarget).attr("data-passo");
			({
				leituras: () => this.processar_leituras(frm),
				sem_leitura: () => this.adicionar_sem_leitura(frm),
				criar: () => this.criar_facturas(frm),
				imprimir: () => this.imprimir(frm),
			})[id]();
		});
	},

	wrapper(frm) {
		if (!frm._ces_passos || !document.body.contains(frm._ces_passos[0])) {
			frm._ces_passos = $('<div class="cp-wrapper"></div>').prependTo(frm.layout.wrapper);
		}
		return frm._ces_passos;
	},

	passo(n, titulo, estado, texto, botoes = []) {
		const icone = { feito: "✓", "a-correr": '<span class="cp-spin"></span>' }[estado] || n;
		return `<div class="cp-passo cp-${estado}">
			<div class="cp-num">${icone}</div>
			<div class="cp-corpo"><div class="cp-titulo">${titulo}</div><div class="cp-texto">${texto}</div>
				${botoes.length ? `<div class="cp-botoes">${botoes.map((b) =>
					`<button class="btn btn-xs ${b.sec ? "btn-default" : "btn-primary"}" data-passo="${b.id}">${b.label}</button>`).join("")}</div>` : ""}
			</div></div>`;
	},

	css() {
		return `<style>
			.cp-wrapper { margin-bottom: var(--margin-md, 16px); }
			.cp-passos { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; }
			.cp-passo { display: flex; gap: 10px; border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); padding: 12px; background: var(--card-bg); }
			.cp-num { width: 26px; height: 26px; border-radius: 13px; flex: none; display: grid; place-items: center; font-weight: 700; font-size: 13px;
				background: var(--gray-100); color: var(--text-muted); }
			.cp-titulo { font-weight: 600; }
			.cp-texto { font-size: var(--text-sm); color: var(--text-muted); margin-top: 2px; }
			.cp-botoes { margin-top: 8px; display: flex; gap: 6px; flex-wrap: wrap; }
			.cp-feito .cp-num { background: var(--green-100, #e4f5e9); color: var(--green-600, #2f9d58); }
			.cp-activo { border-color: var(--primary); box-shadow: 0 0 0 1px var(--primary); }
			.cp-activo .cp-num { background: var(--primary); color: #fff; }
			.cp-a-correr { border-color: var(--orange-400, #f8a35c); }
			.cp-a-correr .cp-num { background: var(--orange-100, #fff1e1); }
			.cp-espera { opacity: .6; }
			.cp-spin { width: 14px; height: 14px; border-radius: 50%; border: 2px solid var(--orange-300, #fbbf76); border-top-color: var(--orange-600, #e86c13);
				animation: cp-girar .8s linear infinite; }
			@keyframes cp-girar { to { transform: rotate(360deg); } }
		</style>`;
	},

	// ------------------------------------------------------------ actions
	async antes_de_alterar(frm) {
		if (!this.tem_datas(frm)) {
			frappe.msgprint(__('Por favor, selecione a "Data de Início" e "Data de Fim".'));
			return false;
		}
		if (frm.is_dirty() || frm.is_new()) await frm.save();
		return !frm.is_new() && !frm.is_dirty(); // false when the save failed
	},

	async processar_leituras(frm) {
		if (!(await this.antes_de_alterar(frm))) return;
		await frm.call({ method: "processar_leituras", doc: frm.doc, freeze: true, freeze_message: __("A carregar leituras...") });
		this.propor_proximo(frm);
	},

	async adicionar_sem_leitura(frm) {
		if (!(await this.antes_de_alterar(frm))) return;
		const r = await frm.call({ method: "contar_clientes_sem_leitura", doc: frm.doc, freeze: true, freeze_message: __("A verificar clientes...") });
		const { total } = r.message || {};
		if (!total) {
			frappe.show_alert({ message: __("Todos os clientes já estão na tabela."), indicator: "green" });
			return this.propor_proximo(frm);
		}
		await frm.call({
			method: "adicionar_clientes_sem_leitura",
			doc: frm.doc,
			freeze: true,
			freeze_message: __("A adicionar {0} clientes com o mínimo...", [total]),
		});
		this.propor_proximo(frm);
	},

	// after each step, propose the next one
	async propor_proximo(frm) {
		const e = await this.estado(frm);
		if (frm.doc.docstatus === 0 && e.sem_leitura > 0) {
			frappe.confirm(
				__("Há <b>{0}</b> clientes sem leitura neste período. Adicioná-los à tabela com o mínimo de {1} m³?", [e.sem_leitura, e.minimo]),
				() => this.adicionar_sem_leitura(frm)
			);
		} else if (e.linhas && e.por_criar > 0 && !e.a_criar) {
			this.criar_facturas(frm, e);
		}
	},

	async criar_facturas(frm, e) {
		e = e || (await this.estado(frm));
		if (!e.linhas) {
			frappe.msgprint(__("A tabela de leituras está vazia. Comece por Processar leituras."));
			return;
		}
		if (!e.por_criar) {
			frappe.show_alert({ message: __("Todas as facturas desta tabela já foram criadas."), indicator: "green" });
			return;
		}
		const periodo = frm.doc.periodo_de_facturacao ? __(" do período <b>{0}</b>", [frappe.utils.escape_html(frm.doc.periodo_de_facturacao)]) : "";
		const submeter = frm.doc.docstatus === 0
			? "<br><br>" + __("O processamento será submetido (deixa de poder ser alterado).")
			: "";
		frappe.confirm(
			__("Criar <b>{0}</b> facturas{1}?", [e.por_criar, periodo]) +
				(e.abaixo_minimo ? "<br>" + __("{0} clientes serão cobrados o mínimo de {1} m³.", [e.abaixo_minimo, e.minimo]) : "") +
				submeter,
			async () => {
				if (frm.doc.docstatus === 0) await frm.save("Submit");
				if (frm.doc.docstatus !== 1) return; // submit failed (the error was already shown)
				const r = await frm.call({ method: "criar_facturas", doc: frm.doc, freeze: true });
				if (r.message) frappe.show_alert({ message: r.message, indicator: "blue" }, 10);
				this.render(frm);
			}
		);
	},

	imprimir(frm) {
		frappe
			.xcall("ces_app.impressao.abrir_impressao", { processamento: frm.doc.name })
			.then((nome) => frappe.set_route("Form", "Impressao de Facturas", nome));
	},
};
