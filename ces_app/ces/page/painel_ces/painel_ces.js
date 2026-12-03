// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// Painel do Gestor: the whole month of the business on one page (data: ces_app/painel.py)

const MESES_PT = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"];

frappe.pages["painel-ces"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Painel do Gestor"), single_column: true });
	wrapper.painel = new PainelCeS(page);
};

frappe.pages["painel-ces"].on_page_show = function (wrapper) {
	$(document.body).addClass("full-width");
	if (wrapper.painel && wrapper.painel.carregado) wrapper.painel.carregar();
};

frappe.pages["painel-ces"].on_page_hide = function () {
	// back to the user's own full-width choice on other pages
	frappe.ui.toolbar.set_fullwidth_if_enabled();
};

class PainelCeS {
	constructor(page) {
		this.page = page;
		this.$corpo = $('<div class="painel-ces"></div>').appendTo(page.main);
		this.graficos = [];
		this.montar_filtros();
		this.montar_accoes();
		this.carregar();
	}

	// ------------------------------------------------------------ toolbar
	montar_filtros() {
		const hoje = new Date();
		const opcoes = [];
		for (let i = 0; i < 24; i++) {
			const d = new Date(hoje.getFullYear(), hoje.getMonth() - i, 1);
			const valor = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
			opcoes.push({ value: valor, label: `${MESES_PT[d.getMonth()]} ${d.getFullYear()}` });
		}
		this.f_mes = this.page.add_field({
			fieldname: "mes",
			label: __("Mês"),
			fieldtype: "Select",
			options: opcoes,
			default: opcoes[0].value,
			change: () => this.carregar(),
		});
		this.f_unidade = this.page.add_field({
			fieldname: "unidade",
			label: __("Unidade de Leitura"),
			fieldtype: "Link",
			options: "Unidade De Leitura",
			change: () => this.carregar(),
		});
		this.page.set_primary_action(__("Actualizar"), () => this.carregar(), "refresh");
	}

	montar_accoes() {
		const grupo = __("Acções");
		const p = this.page;
		p.add_inner_button(__("Novo Processamento de Facturas"), () => frappe.new_doc("Processamento de Facturas"), grupo);
		p.add_inner_button(__("Nova Leitura em Massa"), () => frappe.new_doc("Leitura Em Massa"), grupo);
		p.add_inner_button(__("Alertas de Consumo"), () => this.abrir_alertas(), grupo);
		p.add_inner_button(__("Leituras"), () => frappe.set_route("List", "Leitura De Contador"), grupo);
		p.add_inner_button(__("Facturas"), () => frappe.set_route("List", "Sales Invoice"), grupo);
		p.add_inner_button(__("Leitores"), () => frappe.set_route("List", "Leitor de Contador"), grupo);
		p.add_inner_button(__("Configurações"), () => frappe.set_route("Form", "CeS Configuracoes"), grupo);
	}

	// ------------------------------------------------------------ data
	async carregar() {
		const mes = this.f_mes.get_value();
		const unidade = this.f_unidade.get_value() || "";
		const chave = mes + "|" + unidade;
		this.chave = chave;
		if (!this.carregado) this.$corpo.html(`<div class="pc-carregar">${__("A carregar…")}</div>`);
		else this.$corpo.addClass("pc-a-carregar");

		try {
			const d = await frappe.xcall("ces_app.painel.get_painel", { mes, unidade });
			if (chave !== this.chave) return;
			this.d = d;
			this.carregado = true;
			this.render();
		} catch (e) {
			this.$corpo.html(`<div class="pc-carregar">${__("Não foi possível carregar o painel.")}</div>`);
		} finally {
			this.$corpo.removeClass("pc-a-carregar");
		}
	}

	// ------------------------------------------------------------ helpers
	moeda(v) {
		return format_currency(v || 0, this.d.moeda, 0);
	}
	num(v) {
		return format_number(v || 0, null, 0);
	}
	pct(a, b) {
		return b ? Math.round((a * 100) / b) : 0;
	}
	nome_mes(m) {
		const [a, n] = m.split("-");
		return `${MESES_PT[parseInt(n, 10) - 1].slice(0, 3)} ${a.slice(2)}`;
	}
	filtros_periodo() {
		return ["between", [this.d.periodo.inicio, this.d.periodo.fim]];
	}
	abrir_alertas(tipo) {
		const p = (this.d && this.d.periodo) || {};
		frappe.set_route("query-report", "Alertas de Consumo", {
			from_date: p.inicio || frappe.datetime.month_start(),
			to_date: p.fim || frappe.datetime.get_today(),
			unidade_de_leitura: this.f_unidade.get_value() || "",
			tipo: tipo || "",
		});
	}

	// ------------------------------------------------------------ render
	render() {
		const d = this.d;
		const esc = frappe.utils.escape_html;
		const L = d.leituras, F = d.facturacao, C = d.cobranca, D = d.divida;
		const titulo_mes = this.f_mes.$input.find("option:selected").text();
		const unidade = d.periodo.unidade;

		// "Para fazer"
		const tarefas = [];
		const tarefa = (n, texto, cor, accao) => n > 0 && tarefas.push({ n, texto, cor, accao });
		tarefa(L.por_ler, __("clientes por ler este mês"), "orange", "por_ler");
		tarefa(L.rascunho, __("leituras em rascunho"), "orange", "leituras_rascunho");
		const total_alertas = d.alertas.reduce((s, a) => s + a.total, 0);
		tarefa(total_alertas, __("alertas de consumo para verificar"), "red", "alertas");
		tarefa(F.rascunhos, __("facturas em rascunho ({0})", [this.moeda(F.valor_rascunhos)]), "blue", "facturas_rascunho");
		tarefa(D.clientes_vencido, __("clientes com facturas vencidas"), "red", "vencidas");
		if (!F.processamentos.length && L.lidos > 0) tarefas.push({ n: "!", texto: __("facturação do mês ainda não iniciada"), cor: "blue", accao: "processar" });

		const html_tarefas = tarefas.length
			? tarefas.map((t) => `<button class="pc-tarefa pc-${t.cor}" data-accao="${t.accao}"><b>${t.n === "!" ? "!" : this.num(t.n)}</b><span>${t.texto}</span></button>`).join("")
			: `<div class="pc-tudo-ok">✓ ${__("Tudo em dia")}</div>`;

		// KPI cards
		const cartao = (rotulo, valor, sub, opts = {}) => `
			<div class="pc-kpi ${opts.accao ? "pc-clicavel" : ""}" ${opts.accao ? `data-accao="${opts.accao}"` : ""}>
				<div class="pc-kpi-rot">${rotulo}</div>
				<div class="pc-kpi-val" ${opts.cor ? `style="color: var(--${opts.cor}-600)"` : ""}>${valor}</div>
				${opts.barra != null ? `<div class="pc-barra"><div style="width:${Math.min(opts.barra, 100)}%; background: var(--${opts.cor_barra || "green"}-500)"></div></div>` : ""}
				<div class="pc-kpi-sub">${sub}</div>
			</div>`;
		const pct_lidos = this.pct(L.lidos, L.clientes);
		const kpis = [
			cartao(__("Leituras"), `${pct_lidos}%`, __("{0} de {1} clientes · {2} estimadas", [this.num(L.lidos), this.num(L.clientes), this.num(L.estimadas)]),
				{ barra: pct_lidos, cor_barra: pct_lidos >= 90 ? "green" : "orange", accao: "leituras" }),
			cartao(__("Facturado"), this.moeda(F.valor),
				__("{0} facturas · {1} m³", [this.num(F.facturas), this.num(F.m3)]) + (F.rascunhos ? "<br>" + __("{0} em rascunho", [this.num(F.rascunhos)]) : ""),
				{ accao: "facturas_mes" }),
			cartao(__("Cobrado"), this.moeda(C.valor), C.taxa == null ? __("{0} pagamentos", [this.num(C.pagamentos)]) : __("{0}% do facturado · {1} pagamentos", [C.taxa, this.num(C.pagamentos)]),
				{ barra: C.taxa == null ? null : C.taxa, cor_barra: C.taxa >= 80 ? "green" : "orange", accao: "pagamentos_mes" }),
			cartao(__("Dívida total (hoje)"), this.moeda(D.total),
				__("{0} clientes", [this.num(D.clientes)]) + (D.em_rascunho ? "<br>" + __("{0} em facturas por submeter", [this.moeda(D.em_rascunho)]) : ""),
				{ cor: D.total > 0 ? "red" : null, accao: "divida" }),
			cartao(__("Vencido (hoje)"), this.moeda(D.vencido), __("{0} clientes · a vencer {1}", [this.num(D.clientes_vencido), this.moeda(D.a_vencer)]), { cor: D.vencido > 0 ? "red" : null, accao: "vencidas" }),
			cartao(__("Multas do mês"), this.num(F.multas), this.moeda(F.valor_multas), { cor: F.multas ? "orange" : null }),
		].join("");

		// aging
		const faixas = [
			[__("1–30 dias"), D.d30, "yellow"],
			[__("31–60 dias"), D.d60, "orange"],
			[__("61–90 dias"), D.d90, "red"],
			[__("+90 dias"), D.mais90, "red"],
		];
		const max_faixa = Math.max(...faixas.map((f) => f[1]), 1);
		const html_aging = faixas.map(([r, v, cor]) => `
			<div class="pc-faixa"><span class="pc-faixa-rot">${r}</span>
				<div class="pc-faixa-barra"><div style="width:${(v * 100) / max_faixa}%; background: var(--${cor}-500)"></div></div>
				<span class="pc-faixa-val">${this.moeda(v)}</span></div>`).join("");

		const tabela = (cab, linhas, vazio) => linhas.length
			? `<table class="table table-sm pc-tabela"><thead><tr>${cab.map((c) => `<th class="${c[1] || ""}">${c[0]}</th>`).join("")}</tr></thead><tbody>${linhas.join("")}</tbody></table>`
			: `<div class="pc-vazio">${vazio}</div>`;
		const link = (dt, n, texto) => `<a href="/app/${frappe.router.slug(dt)}/${encodeURIComponent(n)}">${esc(texto || n)}</a>`;

		const html_unidades = tabela(
			[[__("Unidade")], [__("Lidos"), "text-right"], [__("Progresso")]],
			d.unidades.map((u) => {
				const p = this.pct(u.lidos, u.total);
				return `<tr><td>${esc(u.unidade)}</td><td class="text-right">${this.num(u.lidos)}/${this.num(u.total)}</td>
					<td style="width:40%"><div class="pc-barra pc-barra-linha"><div style="width:${p}%; background: var(--${p >= 90 ? "green" : p >= 50 ? "orange" : "red"}-500)"></div></div><small>${p}%</small></td></tr>`;
			}),
			__("Sem clientes.")
		);

		const html_div_unidade = tabela(
			[[__("Unidade")], [__("Clientes"), "text-right"], [__("Dívida"), "text-right"], [__("Vencido"), "text-right"]],
			d.divida_por_unidade.map((u) => `<tr><td>${esc(u.unidade)}</td><td class="text-right">${this.num(u.clientes)}</td>
				<td class="text-right">${this.moeda(u.total)}</td><td class="text-right pc-vermelho">${this.moeda(u.vencido)}</td></tr>`),
			__("Sem dívidas.")
		);

		const html_devedores = tabela(
			[[__("Cliente")], [__("Unidade")], [__("Telefone")], [__("Facturas"), "text-right"], [__("Desde")], [__("Vencido"), "text-right"], [__("Total"), "text-right"]],
			d.maiores_devedores.map((c) => `<tr>
				<td>${link("Customer", c.customer, c.customer_name || c.customer)}</td><td>${esc(c.unidade || "")}</td>
				<td>${c.telefone ? `<a href="tel:${esc(c.telefone)}">${esc(c.telefone)}</a>` : ""}</td>
				<td class="text-right">${this.num(c.facturas)}</td><td>${c.mais_antiga ? frappe.datetime.str_to_user(c.mais_antiga) : ""}</td>
				<td class="text-right pc-vermelho">${this.moeda(c.vencido)}</td><td class="text-right"><b>${this.moeda(c.total)}</b></td></tr>`),
			__("Sem dívidas.")
		);

		const html_leitores = tabela(
			[[__("Leitor")], [__("Leituras"), "text-right"], [__("Estimadas"), "text-right"], [__("Dias"), "text-right"], [__("Média/dia"), "text-right"], [__("Última")]],
			d.leitores.map((l) => `<tr><td>${esc(l.nome)}</td><td class="text-right"><b>${this.num(l.leituras)}</b></td>
				<td class="text-right">${this.num(l.estimadas)} <small class="text-muted">(${this.pct(l.estimadas, l.leituras)}%)</small></td>
				<td class="text-right">${this.num(l.dias)}</td><td class="text-right">${this.num(l.dias ? l.leituras / l.dias : 0)}</td>
				<td>${frappe.datetime.str_to_user(l.ultima)}</td></tr>`),
			__("Sem leituras neste mês.")
		);

		const html_alertas = d.alertas.map((a) => `
			<button class="pc-alerta ${a.total ? "" : "pc-zero"}" data-alerta="${esc(a.tipo)}">
				<b>${this.num(a.total)}</b><span>${__(a.tipo)}</span></button>`).join("");

		const html_proc = tabela(
			[[__("Processamento")], [__("Data")], [__("Unidade")], [__("Estado")]],
			F.processamentos.map((p) => `<tr><td>${link("Processamento de Facturas", p.name)}</td><td>${frappe.datetime.str_to_user(p.data)}</td>
				<td>${esc(p.unidade_de_leitura || __("Todas"))}</td>
				<td><span class="indicator-pill ${p.docstatus ? "green" : "orange"}">${p.docstatus ? __("Submetido") : __("Rascunho")}</span></td></tr>`),
			__("Nenhum processamento de facturas neste mês.")
		);

		this.$corpo.html(`
			${this.css()}
			<div class="pc-cabecalho">
				<h3>${esc(titulo_mes)}${unidade ? ` · ${esc(unidade)}` : ""}</h3>
				<span class="text-muted">${__("Dívidas calculadas à data de hoje")}</span>
			</div>

			<div class="pc-cartao pc-tarefas-cartao">
				<div class="pc-titulo">${__("Para fazer")}</div>
				<div class="pc-tarefas">${html_tarefas}</div>
			</div>

			<div class="pc-kpis">${kpis}</div>

			<div class="pc-grelha pc-2">
				<div class="pc-cartao"><div class="pc-titulo">${__("Facturado vs cobrado (12 meses)")}</div><div class="pc-graf-fin"></div></div>
				<div class="pc-cartao"><div class="pc-titulo">${__("Consumo lido (m³, 12 meses)")}</div><div class="pc-graf-consumo"></div></div>
			</div>

			<div class="pc-grelha pc-2">
				<div class="pc-cartao"><div class="pc-titulo">${__("Leituras por unidade")}</div>${html_unidades}</div>
				<div class="pc-cartao">
					<div class="pc-titulo">${__("Dívida vencida por antiguidade")}</div>${html_aging}
					<div class="pc-titulo" style="margin-top:18px">${__("Dívida por unidade")}</div>${html_div_unidade}
				</div>
			</div>

			<div class="pc-cartao">
				<div class="pc-titulo">${__("Alertas de consumo do mês")} <a class="pc-ver" data-accao="alertas">${__("Ver relatório")} →</a></div>
				<div class="pc-alertas">${html_alertas}</div>
			</div>

			<div class="pc-cartao">
				<div class="pc-titulo">${__("Maiores devedores")} <a class="pc-ver" data-accao="vencidas">${__("Ver facturas vencidas")} →</a></div>
				${html_devedores}
			</div>

			<div class="pc-grelha pc-2">
				<div class="pc-cartao"><div class="pc-titulo">${__("Leitores do mês")}</div>${html_leitores}</div>
				<div class="pc-cartao"><div class="pc-titulo">${__("Facturação do mês")}
					<a class="pc-ver" data-accao="processar">${__("Novo processamento")} →</a></div>${html_proc}</div>
			</div>
		`);

		this.desenhar_graficos();
		this.ligar_eventos();
	}

	desenhar_graficos() {
		const t = this.d.tendencia;
		const labels = t.meses.map((m) => this.nome_mes(m));
		new frappe.Chart(this.$corpo.find(".pc-graf-fin")[0], {
			type: "bar",
			height: 240,
			colors: ["#2490ef", "#29cd42"],
			data: {
				labels,
				datasets: [
					{ name: __("Facturado"), values: t.facturado },
					{ name: __("Cobrado"), values: t.cobrado },
				],
			},
			barOptions: { spaceRatio: 0.35 },
			axisOptions: { xIsSeries: true, shortenYAxisNumbers: true },
			tooltipOptions: { formatTooltipY: (v) => this.moeda(v) },
		});
		new frappe.Chart(this.$corpo.find(".pc-graf-consumo")[0], {
			type: "line",
			height: 240,
			colors: ["#5e64ff"],
			data: { labels, datasets: [{ name: __("Consumo"), values: t.consumo }] },
			lineOptions: { regionFill: 1, dotSize: 4 },
			axisOptions: { xIsSeries: true, shortenYAxisNumbers: true },
			tooltipOptions: { formatTooltipY: (v) => this.num(v) + " m³" },
		});
	}

	ligar_eventos() {
		const EM_DIVIDA = ["Draft", "Unpaid", "Overdue", "Partly Paid", "Unpaid and Discounted", "Overdue and Discounted", "Partly Paid and Discounted"];
		const per = () => this.filtros_periodo();
		const accoes = {
			por_ler: () => frappe.new_doc("Leitura Em Massa"),
			leituras: () => frappe.set_route("List", "Leitura De Contador", { docstatus: 1, data_da_leitura: per() }),
			leituras_rascunho: () => frappe.set_route("List", "Leitura De Contador", { docstatus: 0, data_da_leitura: per() }),
			alertas: () => this.abrir_alertas(),
			facturas_rascunho: () => frappe.set_route("List", "Sales Invoice", { docstatus: 0, posting_date: per() }),
			facturas_mes: () => frappe.set_route("List", "Sales Invoice", { docstatus: ["!=", 2], is_return: 0, posting_date: per() }),
			pagamentos_mes: () => frappe.set_route("List", "Payment Entry", { docstatus: 1, payment_type: "Receive", posting_date: per() }),
			// drafts are owed in full, like the totals on the cards
			divida: () => frappe.set_route("List", "Sales Invoice", { status: ["in", EM_DIVIDA], is_return: 0 }),
			vencidas: () => frappe.set_route("List", "Sales Invoice", {
				status: ["in", EM_DIVIDA], is_return: 0, due_date: ["<", frappe.datetime.get_today()],
			}),
			processar: () => frappe.new_doc("Processamento de Facturas"),
		};
		this.$corpo.find("[data-accao]").on("click", (e) => {
			const f = accoes[$(e.currentTarget).attr("data-accao")];
			if (f) f();
		});
		this.$corpo.find("[data-alerta]").on("click", (e) => this.abrir_alertas($(e.currentTarget).attr("data-alerta")));
	}

	css() {
		return `<style>
			.painel-ces { padding: 4px 0 40px; transition: opacity .15s; }
			.painel-ces.pc-a-carregar { opacity: .5; pointer-events: none; }
			.pc-carregar, .pc-vazio { color: var(--text-muted); padding: 24px 0; text-align: center; }
			.pc-vazio { padding: 12px 0; font-size: var(--text-sm); }
			.pc-cabecalho { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin: 4px 2px 14px; }
			.pc-cabecalho h3 { margin: 0; font-weight: 700; }
			.pc-cartao { background: var(--card-bg); border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); padding: 16px 18px; margin-bottom: 16px; }
			.pc-titulo { font-weight: 600; margin-bottom: 12px; display: flex; justify-content: space-between; align-items: baseline; }
			.pc-ver { font-weight: 500; font-size: var(--text-sm); cursor: pointer; }
			.pc-tarefas { display: flex; flex-wrap: wrap; gap: 10px; }
			.pc-tarefa { display: flex; align-items: center; gap: 10px; border: 0; border-radius: var(--border-radius-md); padding: 8px 14px; cursor: pointer; text-align: left; }
			.pc-tarefa b { font-size: var(--text-lg); }
			.pc-tarefa:hover { filter: brightness(.97); }
			.pc-orange { background: var(--orange-50, #fff5ea); color: var(--orange-700, #a35200); }
			.pc-red { background: var(--red-50, #fff0f0); color: var(--red-700, #b52a2a); }
			.pc-blue { background: var(--blue-50, #edf6fd); color: var(--blue-700, #1a6bb5); }
			.pc-tudo-ok { color: var(--green-600); font-weight: 600; }
			.pc-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 14px; margin-bottom: 16px; }
			.pc-kpi { background: var(--card-bg); border: 1px solid var(--border-color); border-radius: var(--border-radius-lg); padding: 14px 16px; }
			.pc-clicavel { cursor: pointer; transition: box-shadow .15s, transform .15s; }
			.pc-clicavel:hover { box-shadow: var(--shadow-md); transform: translateY(-1px); }
			.pc-kpi-rot { font-size: var(--text-xs); color: var(--text-muted); text-transform: uppercase; letter-spacing: .4px; font-weight: 600; }
			.pc-kpi-val { font-size: 24px; font-weight: 700; margin: 4px 0 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
			.pc-kpi-sub { font-size: var(--text-xs); color: var(--text-muted); }
			.pc-barra { height: 6px; background: var(--gray-100); border-radius: 3px; overflow: hidden; margin: 6px 0; }
			.pc-barra div { height: 100%; border-radius: 3px; }
			.pc-barra-linha { display: inline-block; width: calc(100% - 44px); vertical-align: middle; margin: 0 6px 0 0; }
			.pc-grelha { display: grid; gap: 16px; }
			.pc-2 { grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); }
			.pc-grelha > .pc-cartao { margin-bottom: 16px; min-width: 0; }
			.pc-faixa { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; font-size: var(--text-sm); }
			.pc-faixa-rot { width: 80px; color: var(--text-muted); }
			.pc-faixa-barra { flex: 1; height: 10px; background: var(--gray-100); border-radius: 5px; overflow: hidden; }
			.pc-faixa-barra div { height: 100%; border-radius: 5px; }
			.pc-faixa-val { width: 120px; text-align: right; font-weight: 600; }
			.pc-tabela { font-size: var(--text-sm); margin: 0; }
			.pc-tabela th { color: var(--text-muted); font-weight: 500; border-top: 0 !important; }
			.pc-tabela td, .pc-tabela th { padding: 6px 8px !important; vertical-align: middle; }
			.pc-vermelho { color: var(--red-600); }
			.pc-alertas { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 10px; }
			.pc-alerta { display: flex; flex-direction: column; align-items: flex-start; border: 1px solid var(--border-color); background: var(--red-50, #fff0f0);
				color: var(--red-700, #b52a2a); border-radius: var(--border-radius-md); padding: 10px 14px; cursor: pointer; text-align: left; }
			.pc-alerta b { font-size: 22px; }
			.pc-alerta.pc-zero { background: var(--card-bg); color: var(--text-muted); }
			@media (max-width: 600px) { .pc-2 { grid-template-columns: 1fr; } }
		</style>`;
	}
}
