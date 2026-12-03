// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// Saúde dos Clientes: possible duplicate customers (merge / not duplicates),
// customers who never paid, customers with no activity. Server: ces_app/clientes.py

const SC_API = "ces_app.clientes.";

frappe.pages["saude-clientes"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Saúde dos Clientes"), single_column: true });
	wrapper.saude = new SaudeClientes(page);
};
frappe.pages["saude-clientes"].on_page_show = () => $(document.body).addClass("full-width");
frappe.pages["saude-clientes"].on_page_hide = () => frappe.ui.toolbar.set_fullwidth_if_enabled();

class SaudeClientes {
	constructor(page) {
		this.page = page;
		this.$b = $(page.body);
		this.aba = "duplicados";
		this.niveis = new Set(["Alta", "Média"]);
		this.filtro = "";
		page.set_primary_action(__("Actualizar"), () => this.carregar(), "refresh");
		sc_estilos();
		this.$b.html(`<div class="sc">
			<div class="sc-cards" id="sc-cards"></div>
			<div class="sc-abas" id="sc-abas"></div>
			<div class="sc-barra">
				<input type="search" id="sc-procurar" placeholder="${__("Procurar nome, código ou contador…")}">
				<div id="sc-niveis"></div>
			</div>
			<div id="sc-conteudo"><div class="sc-vazio">${__("A analisar os clientes…")}</div></div>
		</div>`);
		this.ligar();
		this.carregar();
	}

	ligar() {
		this.$b.on("click", "[data-aba]", (e) => { this.aba = $(e.currentTarget).attr("data-aba"); this.render(); });
		this.$b.on("click", "[data-nivel]", (e) => {
			const n = $(e.currentTarget).attr("data-nivel");
			this.niveis.has(n) ? this.niveis.delete(n) : this.niveis.add(n);
			this.render();
		});
		let t;
		this.$b.on("input", "#sc-procurar", (e) => {
			clearTimeout(t);
			t = setTimeout(() => { this.filtro = e.currentTarget.value.trim().toLowerCase(); this.render_conteudo(); }, 250);
		});
		this.$b.on("click", "[data-accao]", (e) => {
			e.preventDefault();
			const $el = $(e.currentTarget);
			const a = $el.attr("data-accao");
			const x = $el.attr("data-a"), y = $el.attr("data-b");
			({
				juntar: () => this.juntar(x, y),
				nao: () => this.nao_duplicados(x, y),
				desactivar: () => this.simples("desactivar", x, __("Desactivar o cliente {0}? Deixa de ser facturado.", [x])),
				apagar: () => this.simples("apagar", x, __("Apagar o cliente {0}? Só é possível se não tiver documentos.", [x])),
				extrato: () => window.open(`/app/query-report/Extrato do Cliente?customer=${encodeURIComponent(x)}`, "_blank"),
				cobrar: () => window.open(`/app/central-pagamentos?cliente=${encodeURIComponent(x)}`, "_blank"),
				ver_par: () => { this.aba = "duplicados"; this.niveis = new Set(["Alta", "Média", "Baixa"]); this.$b.find("#sc-procurar").val(x); this.filtro = x.toLowerCase(); this.render(); },
			})[a]();
		});
	}

	async carregar() {
		this.$b.find(".sc").addClass("a-carregar");
		try {
			this.d = await frappe.xcall(SC_API + "get_saude");
		} finally {
			this.$b.find(".sc").removeClass("a-carregar");
		}
		this.render();
	}

	// ------------------------------------------------------------ render
	render() {
		if (!this.d) return;
		const r = this.d.resumo;
		const m = (v) => format_currency(v);
		const card = (rot, val, sub, cor) => `<div class="sc-card sc-${cor}"><div class="sc-rot">${rot}</div><div class="sc-val">${val}</div><div class="sc-sub">${sub || "&nbsp;"}</div></div>`;
		this.$b.find("#sc-cards").html(
			card(__("Clientes activos"), format_number(r.clientes, null, 0), r.sem_contador ? __("{0} sem nº de contador", [r.sem_contador]) : "", "blue") +
			card(__("Possíveis duplicados"), r.duplicados, __("{0} de nível alto", [r.duplicados_alta]), r.duplicados_alta ? "red" : "gray") +
			card(__("Nunca pagaram"), r.nunca_pagaram, __("{0} em dívida", [m(r.divida_nunca_pagaram)]), r.nunca_pagaram ? "orange" : "gray") +
			card(__("Sem movimento"), r.sem_movimento, __("sem facturas nem leituras há +60 dias"), "gray")
		);
		const aba = (id, rot, n) => `<button class="sc-aba ${this.aba === id ? "activa" : ""}" data-aba="${id}">${rot} <span>${n}</span></button>`;
		this.$b.find("#sc-abas").html(
			aba("duplicados", __("Possíveis duplicados"), r.duplicados) +
			aba("nunca_pagaram", __("Nunca pagaram"), r.nunca_pagaram) +
			aba("sem_movimento", __("Sem movimento"), r.sem_movimento)
		);
		this.$b.find("#sc-niveis").html(this.aba !== "duplicados" ? "" : ["Alta", "Média", "Baixa"].map((n) => {
			const total = this.d.duplicados.filter((p) => p.nivel === n).length;
			return `<button class="sc-nivel sc-nivel-${n === "Média" ? "media" : n.toLowerCase()} ${this.niveis.has(n) ? "activo" : ""}" data-nivel="${n}">${__(n)} <span>${total}</span></button>`;
		}).join(""));
		this.render_conteudo();
	}

	corresponde(...fichas) {
		if (!this.filtro) return true;
		return fichas.some((f) => [f.name, f.customer_name, f.contador].some((v) => (v || "").toLowerCase().includes(this.filtro)));
	}

	render_conteudo() {
		const $c = this.$b.find("#sc-conteudo");
		if (this.aba === "duplicados") {
			const pares = this.d.duplicados.filter((p) => this.niveis.has(p.nivel) && this.corresponde(p.cliente_a, p.cliente_b));
			$c.html(pares.length ? pares.slice(0, 200).map((p) => this.html_par(p)).join("") +
				(pares.length > 200 ? `<div class="sc-vazio">${__("A mostrar 200 de {0}. Use a pesquisa.", [pares.length])}</div>` : "")
				: `<div class="sc-vazio">${__("Nenhum possível duplicado.")}</div>`);
		} else {
			const lista = this.d[this.aba].filter((f) => this.corresponde(f));
			$c.html(lista.length ? this.html_tabela(lista) : `<div class="sc-vazio">${__("Nada a mostrar.")}</div>`);
		}
	}

	html_par(p) {
		const esc = frappe.utils.escape_html;
		const lado = (f, outro) => {
			const manter = p.sugestao === f.name;
			return `<div class="sc-lado ${manter ? "sc-manter" : ""}">
				${manter ? `<div class="sc-etiqueta">${__("Sugestão: manter este")}</div>` : ""}
				<div class="sc-nome"><a href="/app/customer/${encodeURIComponent(f.name)}" target="_blank">${esc(f.customer_name)}</a></div>
				<div class="sc-muted">${esc(f.name)} · ${__("criado")} ${frappe.datetime.str_to_user(String(f.criado).slice(0, 10))}</div>
				<table class="sc-dados">
					<tr><td>${__("Contador")}</td><td>${esc(f.contador || "—")}</td></tr>
					<tr><td>${__("Unidade")}</td><td>${esc(f.unidade || "—")}</td></tr>
					<tr><td>${__("Morada")}</td><td>${esc(f.morada || "—")}</td></tr>
					<tr><td>${__("Telefone")}</td><td>${esc(f.telefone || "—")}</td></tr>
					<tr><td>${__("Leituras")}</td><td>${f.leituras}${f.ultima_leitura ? ` · ${__("última")} ${frappe.datetime.str_to_user(f.ultima_leitura)}` : ""}</td></tr>
					<tr><td>${__("Facturas")}</td><td>${f.facturas}${f.rascunhos ? ` (${f.rascunhos} ${__("em rascunho")})` : ""} · ${format_currency(f.facturado)}</td></tr>
					<tr><td>${__("Pagamentos")}</td><td>${f.pagamentos}${f.ultimo_pagamento ? ` · ${__("último")} ${frappe.datetime.str_to_user(f.ultimo_pagamento)}` : ""}</td></tr>
					<tr><td>${__("Em dívida")}</td><td><b class="${f.em_divida > 0 ? "sc-vermelho" : ""}">${format_currency(f.em_divida)}</b></td></tr>
				</table>
				<button class="btn btn-xs ${manter ? "btn-primary" : "btn-default"}" data-accao="juntar" data-a="${esc(outro.name)}" data-b="${esc(f.name)}">
					${__("Manter este e juntar o outro")}</button>
			</div>`;
		};
		return `<div class="sc-par">
			<div class="sc-par-topo">
				<span class="sc-b sc-b-${p.nivel === "Média" ? "media" : p.nivel.toLowerCase()}">${__(p.nivel)}</span>
				<span class="sc-muted">${esc(p.motivos.join(" · "))}</span>
				<button class="btn btn-xs btn-default" style="margin-left:auto" data-accao="nao" data-a="${esc(p.a)}" data-b="${esc(p.b)}">${__("Não são duplicados")}</button>
			</div>
			<div class="sc-lados">${lado(p.cliente_a, p.cliente_b)}${lado(p.cliente_b, p.cliente_a)}</div>
		</div>`;
	}

	html_tabela(lista) {
		const esc = frappe.utils.escape_html;
		const nunca = this.aba === "nunca_pagaram";
		const linhas = lista.slice(0, 500).map((f) => `<tr>
			<td><a href="/app/customer/${encodeURIComponent(f.name)}" target="_blank"><b>${esc(f.customer_name)}</b></a>
				<div class="sc-muted">${esc(f.name)}${f.contador ? " · " + esc(f.contador) : ""}</div>
				${(f.duplicado_de || []).map((d) => `<a href="#" class="sc-aviso" data-accao="ver_par" data-a="${esc(f.name)}">⚠ ${__("possível duplicado de {0}", [esc(d.customer_name)])}</a>`).join("")}</td>
			<td>${esc(f.unidade || "—")}</td>
			<td class="sc-nw">${frappe.datetime.str_to_user(String(f.criado).slice(0, 10))}</td>
			${nunca ? `<td class="sc-nw">${f.primeira_factura ? frappe.datetime.str_to_user(f.primeira_factura) : ""}</td>
				<td class="sc-r">${f.facturas}</td><td class="sc-r"><b class="sc-vermelho">${format_number(f.em_divida, null, 2)}</b></td>
				<td class="sc-nw">${f.ultima_leitura ? frappe.datetime.str_to_user(f.ultima_leitura) : "—"}</td>` : ""}
			<td class="sc-nw sc-accoes">
				${nunca ? `<button class="btn btn-xs btn-primary" data-accao="cobrar" data-a="${esc(f.name)}">${__("Cobrar")}</button>
					<button class="btn btn-xs btn-default" data-accao="extrato" data-a="${esc(f.name)}">${__("Extrato")}</button>` : ""}
				<button class="btn btn-xs btn-default" data-accao="desactivar" data-a="${esc(f.name)}">${__("Desactivar")}</button>
				${!nunca ? `<button class="btn btn-xs btn-default sc-perigo" data-accao="apagar" data-a="${esc(f.name)}">${__("Apagar")}</button>` : ""}
			</td></tr>`).join("");
		const dica = nunca
			? __("Facturados há mais de 45 dias sem nenhum pagamento. Muitas vezes são duplicados (o cliente paga na outra ficha), casas vazias ou contadores parados. Verifique antes de desactivar: desactivar não anula as facturas.")
			: __("Sem facturas nem leituras, criados há mais de 60 dias. Se não forem precisos, apague-os (só é possível sem documentos) ou desactive-os.");
		return `<div class="sc-dica">${dica}</div><div class="sc-tabela-wrap"><table class="sc-tabela">
			<thead><tr><th>${__("Cliente")}</th><th>${__("Unidade")}</th><th>${__("Criado")}</th>
			${nunca ? `<th>${__("1ª factura")}</th><th class="sc-r">${__("Facturas")}</th><th class="sc-r">${__("Em dívida")}</th><th>${__("Última leitura")}</th>` : ""}
			<th></th></tr></thead><tbody>${linhas}</tbody></table></div>`;
	}

	// ------------------------------------------------------------ actions
	async juntar(origem, destino) {
		const v = await frappe.xcall(SC_API + "verificar_juncao", { origem, destino });
		const esc = frappe.utils.escape_html;
		const fac = (f) => `<a href="/app/sales-invoice/${encodeURIComponent(f.name)}" target="_blank">${esc(f.name)}</a>
			<span class="sc-muted">${f.docstatus === 0 ? __("rascunho") : __("submetida")} · ${format_currency(f.grand_total)}${f.pago ? " · " + __("pago {0}", [format_currency(f.pago)]) : ""}</span>
			${f.resolver ? `<button class="btn btn-xs btn-default sc-anular" data-f="${esc(f.name)}">${f.resolver === "apagar" ? __("Apagar") : __("Cancelar")}</button>`
				: `<span class="sc-vermelho">${__("paga: resolver à mão")}</span>`}`;
		const conflitos = v.conflitos.length
			? `<div class="sc-conflitos"><b class="sc-vermelho">${__("Os dois têm factura para o mesmo mês. Para não facturar duas vezes, anule uma de cada mês antes de juntar:")}</b>
				<table class="sc-dados" style="margin-top:6px"><tr><th>${__("Mês")}</th><th>${esc(origem)} (${__("vai desaparecer")})</th><th>${esc(destino)} (${__("fica")})</th></tr>
				${v.conflitos.map((c) => `<tr><td>${c.mes}</td><td>${fac(c.origem)}</td><td>${fac(c.destino)}</td></tr>`).join("")}</table></div>`
			: `<div class="sc-ok">✓ ${__("Sem facturas no mesmo mês: não há risco de factura em duplicado.")}</div>`;
		const d = new frappe.ui.Dialog({
			title: __("Juntar {0} em {1}", [origem, destino]),
			size: "large",
			fields: [{ fieldtype: "HTML", fieldname: "info", options: `<div class="sc-dlg">
				<p>${__("Tudo o que é de <b>{0}</b> passa para <b>{1}</b>, e {0} deixa de existir:", [esc(origem), esc(destino)])}</p>
				<ul><li>${__("{0} factura(s)", [v.facturas_a_mover])}</li><li>${__("{0} pagamento(s)", [v.pagamentos_a_mover])}</li><li>${__("{0} leitura(s)", [v.leituras_a_mover])}</li></ul>
				${v.leituras_repetidas.length ? `<p class="sc-muted">⚠ ${__("Os dois têm leituras nos meses {0}; ficam as duas no histórico. A última leitura do contador passa a ser a mais recente.", [v.leituras_repetidas.join(", ")])}</p>` : ""}
				${conflitos}
				<p class="sc-muted" style="margin-top:10px">${__("Esta operação não se pode desfazer.")}</p></div>` }],
			primary_action_label: __("Juntar"),
			primary_action: async () => {
				if (!v.pode_juntar) return frappe.msgprint(__("Resolva primeiro as facturas do mesmo mês."));
				await frappe.xcall(SC_API + "juntar", { origem, destino }, ).then(() => {
					d.hide();
					frappe.show_alert({ message: __("{0} juntado em {1}.", [origem, destino]), indicator: "green" });
					this.carregar();
				});
			},
		});
		if (!v.pode_juntar) d.get_primary_btn().prop("disabled", true);
		d.$wrapper.on("click", ".sc-anular", (e) => {
			const f = $(e.currentTarget).attr("data-f");
			frappe.confirm(__("Anular a factura {0}? (rascunho é apagado; submetida sem pagamentos é cancelada)", [f]), async () => {
				await frappe.xcall(SC_API + "anular_factura", { factura: f });
				d.hide();
				this.juntar(origem, destino);
			});
		});
		d.show();
	}

	nao_duplicados(a, b) {
		frappe.prompt({ fieldtype: "Small Text", fieldname: "nota", label: __("Nota (opcional)"), description: __("Ex.: pai e filho, casas diferentes") },
			async (v) => {
				await frappe.xcall(SC_API + "marcar_nao_duplicados", { a, b, nota: v.nota });
				this.d.duplicados = this.d.duplicados.filter((p) => !(p.a === a && p.b === b) && !(p.a === b && p.b === a));
				this.d.resumo.duplicados = this.d.duplicados.length;
				this.d.resumo.duplicados_alta = this.d.duplicados.filter((p) => p.nivel === "Alta").length;
				this.render();
			}, __("{0} e {1} são pessoas diferentes", [a, b]), __("Confirmar"));
	}

	simples(metodo, cliente, pergunta) {
		frappe.confirm(pergunta, async () => {
			await frappe.xcall(SC_API + metodo, { cliente });
			frappe.show_alert({ message: __("Feito."), indicator: "green" });
			this.carregar();
		});
	}
}

function sc_estilos() {
	if (document.getElementById("sc-css")) return;
	const s = document.createElement("style");
	s.id = "sc-css";
	s.textContent = `
.sc { padding-bottom: 30px; }
.sc.a-carregar #sc-conteudo { opacity: .45; pointer-events: none; }
.sc-cards { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
.sc-card { flex: 1; min-width: 170px; background: var(--card-bg); border: 1px solid var(--border-color); border-left: 4px solid; border-radius: 10px; padding: 12px 14px; }
.sc-blue { border-left-color: #3b82f6; } .sc-red { border-left-color: #ef4444; } .sc-orange { border-left-color: #f59e0b; } .sc-gray { border-left-color: #9ca3af; }
.sc-rot { font-size: 11px; font-weight: 600; color: var(--text-muted); text-transform: uppercase; letter-spacing: .4px; }
.sc-val { font-size: 22px; font-weight: 700; margin: 2px 0; }
.sc-sub { font-size: 12px; color: var(--text-muted); }
.sc-abas { display: flex; gap: 4px; border-bottom: 1px solid var(--border-color); margin-bottom: 12px; }
.sc-aba { border: 0; background: none; padding: 8px 14px; font-weight: 600; color: var(--text-muted); border-bottom: 2px solid transparent; margin-bottom: -1px; }
.sc-aba.activa { color: var(--text-color); border-bottom-color: var(--primary); }
.sc-aba span, .sc-nivel span { background: var(--subtle-fg); border-radius: 10px; padding: 1px 7px; font-size: 11px; margin-left: 4px; }
.sc-barra { display: flex; gap: 10px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
.sc-barra input { height: 32px; min-width: 300px; padding: 0 10px; border: 1px solid var(--border-color); border-radius: 6px; background: var(--control-bg); }
.sc-nivel { border: 1px solid var(--border-color); background: var(--card-bg); border-radius: 14px; padding: 4px 12px; font-size: 12px; font-weight: 600; color: var(--text-muted); margin-right: 4px; }
.sc-nivel.activo.sc-nivel-alta { background: #fee2e2; color: #991b1b; border-color: #ef4444; }
.sc-nivel.activo.sc-nivel-media { background: #fef3c7; color: #92400e; border-color: #f59e0b; }
.sc-nivel.activo.sc-nivel-baixa { background: #e5e7eb; color: #374151; border-color: #9ca3af; }
.sc-par { background: var(--card-bg); border: 1px solid var(--border-color); border-radius: 10px; padding: 10px 12px; margin-bottom: 12px; }
.sc-par-topo { display: flex; gap: 10px; align-items: center; margin-bottom: 8px; }
.sc-lados { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.sc-lado { border: 1px solid var(--border-color); border-radius: 8px; padding: 10px; position: relative; }
.sc-manter { border-color: var(--primary); background: var(--primary-light, #f3f8fe); }
.sc-etiqueta { position: absolute; top: -9px; right: 10px; background: var(--primary); color: #fff; font-size: 10px; font-weight: 600; padding: 1px 8px; border-radius: 8px; }
.sc-nome { font-size: 15px; font-weight: 700; }
.sc-dados { width: 100%; font-size: 12px; margin: 6px 0 8px; }
.sc-dados td, .sc-dados th { padding: 2px 6px 2px 0; vertical-align: top; }
.sc-dados td:first-child { color: var(--text-muted); width: 90px; }
.sc-muted { color: var(--text-muted); font-size: 12px; }
.sc-vermelho { color: var(--red-600, #c0392b); }
.sc-b { font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 12px; }
.sc-b-alta { background: #fee2e2; color: #991b1b; } .sc-b-media { background: #fef3c7; color: #92400e; } .sc-b-baixa { background: #e5e7eb; color: #374151; }
.sc-dica { background: var(--subtle-fg); border-radius: 8px; padding: 8px 12px; font-size: 12px; color: var(--text-muted); margin-bottom: 10px; }
.sc-tabela-wrap { border: 1px solid var(--border-color); border-radius: 10px; overflow-x: auto; background: var(--card-bg); }
.sc-tabela { width: 100%; font-size: 13px; border-collapse: collapse; }
.sc-tabela th { padding: 8px 10px; font-size: 11px; text-transform: uppercase; color: var(--text-muted); background: var(--subtle-fg); border-bottom: 1px solid var(--border-color); text-align: left; }
.sc-tabela td { padding: 8px 10px; border-bottom: 1px solid var(--border-color); vertical-align: top; }
.sc-r { text-align: right !important; } .sc-nw { white-space: nowrap; }
.sc-aviso { display: block; font-size: 11px; color: #b45309; margin-top: 2px; }
.sc-perigo { color: var(--red-600, #c0392b); }
.sc-vazio { text-align: center; padding: 40px; color: var(--text-muted); }
.sc-conflitos { border: 1px solid #fca5a5; background: #fef2f2; border-radius: 8px; padding: 10px; }
.sc-ok { color: #166534; background: #dcfce7; border-radius: 8px; padding: 8px 10px; }
.sc-anular { margin-left: 6px; }
@media (max-width: 900px) { .sc-lados { grid-template-columns: 1fr; } }
`;
	document.head.appendChild(s);
}
