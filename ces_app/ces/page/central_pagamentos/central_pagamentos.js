// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// Central de Pagamentos (based on the one in siges): find invoices, pay one or
// several of a customer at once, submit drafts, remove fines. Server: ces_app/pagamentos.py

const CP_API = "ces_app.pagamentos.";
const CP_MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"];
const CP_ESTADOS = [
	{ v: "Por submeter", cor: "gray" },
	{ v: "A vencer", cor: "blue" },
	{ v: "Vencida", cor: "red" },
	{ v: "Parcialmente paga", cor: "orange" },
	{ v: "Paga", cor: "green" },
];
const CP_EM_DIVIDA = ["Por submeter", "A vencer", "Vencida", "Parcialmente paga"];

frappe.pages["central-pagamentos"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Central de Pagamentos"), single_column: true });
	wrapper.central = new CentralPagamentos(page);
};

frappe.pages["central-pagamentos"].on_page_show = function (wrapper) {
	$(document.body).addClass("full-width");
	const q = frappe.utils.get_url_arg("cliente");
	if (wrapper.central && q) wrapper.central.procurar_cliente(q);
};

frappe.pages["central-pagamentos"].on_page_hide = function () {
	frappe.ui.toolbar.set_fullwidth_if_enabled();
};

class CentralPagamentos {
	constructor(page) {
		this.page = page;
		this.$b = $(page.body);
		this.linhas = [];
		this.sel = new Set();
		this.estados = new Set(CP_EM_DIVIDA);
		this.com_multa = false;
		this.montar();
		page.set_primary_action(__("Actualizar"), () => this.procurar(), "refresh");
		frappe.xcall(CP_API + "get_opcoes").then((o) => {
			this.opcoes = o;
			o.unidades.forEach((u) => this.$b.find("#cp-unidade").append(`<option>${frappe.utils.escape_html(u)}</option>`));
		});
		const q = frappe.utils.get_url_arg("cliente");
		if (q) this.$b.find("#cp-cliente").val(q);
		this.procurar();
	}

	// ------------------------------------------------------------ layout
	montar() {
		cp_estilos();
		const hoje = new Date();
		const meses = [];
		for (let i = 0; i < 18; i++) {
			const d = new Date(hoje.getFullYear(), hoje.getMonth() - i, 1);
			meses.push(`<option value="${d.getFullYear()}-${d.getMonth() + 1}">${CP_MESES[d.getMonth()]} ${d.getFullYear()}</option>`);
		}
		const pills = `<button class="cp-pill cp-pill-todos" data-e="">${__("Todos")}</button>
			<button class="cp-pill cp-pill-divida" data-e="__divida">${__("Em dívida")}</button>
			<span class="cp-sep"></span>` +
			CP_ESTADOS.map((e) => `<button class="cp-pill cp-${e.cor}" data-e="${e.v}">${__(e.v)}</button>`).join("") +
			`<span class="cp-sep"></span><button class="cp-pill cp-purple" id="cp-multa">${__("Com multa")}</button>`;

		this.$b.html(`
		<div class="cp">
			<div class="cp-filtros">
				<div class="cp-linha">
					<div class="cp-campo cp-cresce"><label>${__("Cliente")}</label>
						<input id="cp-cliente" type="search" placeholder="${__("Nome, código, nº do contador ou conta contrato…")}" autofocus></div>
					<div class="cp-campo"><label>${__("Unidade")}</label><select id="cp-unidade"><option value="">${__("Todas")}</option></select></div>
					<div class="cp-campo"><label>${__("Mês da factura")}</label><select id="cp-mes"><option value="">${__("Todos")}</option>${meses.join("")}</select></div>
					<div class="cp-campo"><label>${__("De")}</label><input id="cp-de" type="date"></div>
					<div class="cp-campo"><label>${__("Até")}</label><input id="cp-ate" type="date"></div>
				</div>
				<div class="cp-pills" id="cp-estados">${pills}</div>
			</div>
			<div id="cp-cliente-card"></div>
			<div class="cp-cards" id="cp-cards"></div>
			<div class="cp-barra" id="cp-barra" style="display:none"></div>
			<div class="cp-tabela-wrap"><table class="cp-tabela">
				<thead><tr>
					<th style="width:28px"><input type="checkbox" id="cp-todas" title="${__("Seleccionar todas")}"></th>
					<th>${__("Factura")}</th><th>${__("Cliente")}</th><th>${__("Emissão")}</th><th>${__("Vencimento")}</th>
					<th class="cp-r">${__("Total")}</th><th class="cp-r">${__("Multa")}</th><th class="cp-r">${__("Pago")}</th>
					<th class="cp-r">${__("Em dívida")}</th><th>${__("Estado")}</th><th></th>
				</tr></thead>
				<tbody id="cp-corpo"></tbody>
			</table></div>
			<div class="cp-vazio" id="cp-vazio" style="display:none"></div>
		</div>`);
		this.sync_pills();
		this.ligar();
	}

	ligar() {
		const $b = this.$b;
		const deb = (fn, ms) => { let t; return () => { clearTimeout(t); t = setTimeout(fn, ms); }; };
		$b.find("#cp-cliente").on("input", deb(() => this.procurar(), 350));
		$b.find("#cp-unidade").on("change", () => this.procurar());
		$b.find("#cp-mes").on("change", (e) => {
			const v = $(e.currentTarget).val();
			if (v) {
				const [a, m] = v.split("-").map(Number);
				const p = (n) => String(n).padStart(2, "0");
				$b.find("#cp-de").val(`${a}-${p(m)}-01`);
				$b.find("#cp-ate").val(`${a}-${p(m)}-${p(new Date(a, m, 0).getDate())}`);
			} else {
				$b.find("#cp-de, #cp-ate").val("");
			}
			this.procurar();
		});
		$b.find("#cp-de, #cp-ate").on("change", () => { $b.find("#cp-mes").val(""); this.procurar(); });

		$b.find("#cp-estados").on("click", ".cp-pill[data-e]", (e) => {
			const v = $(e.currentTarget).attr("data-e");
			const multi = e.ctrlKey || e.metaKey || e.shiftKey;
			if (!v) this.estados = new Set();
			else if (v === "__divida") this.estados = new Set(CP_EM_DIVIDA);
			else if (multi) this.estados.has(v) ? this.estados.delete(v) : this.estados.add(v);
			else this.estados = this.estados.size === 1 && this.estados.has(v) ? new Set() : new Set([v]);
			this.sync_pills();
			this.procurar();
		});
		$b.find("#cp-multa").on("click", (e) => {
			this.com_multa = !this.com_multa;
			$(e.currentTarget).toggleClass("activo", this.com_multa);
			this.procurar();
		});

		$b.find("#cp-todas").on("change", (e) => {
			const on = e.currentTarget.checked;
			this.sel = new Set(on ? this.linhas.filter((r) => r.em_divida > 0 || r.docstatus === 0).map((r) => r.factura) : []);
			this.render_tabela();
		});
		$b.find("#cp-corpo")
			.on("change", ".cp-chk", (e) => {
				const n = $(e.currentTarget).closest("tr").attr("data-f");
				e.currentTarget.checked ? this.sel.add(n) : this.sel.delete(n);
				this.render_barra();
			})
			.on("click", "[data-accao]", (e) => {
				e.preventDefault();
				const r = this.linhas.find((x) => x.factura === $(e.currentTarget).closest("tr").attr("data-f"));
				const a = $(e.currentTarget).attr("data-accao");
				if (a === "pagar") this.pagar([r]);
				if (a === "submeter") this.submeter([r]);
				if (a === "multa") this.remover_multa(r);
				if (a === "cliente") this.procurar_cliente(r.customer);
			});
		$b.find("#cp-barra").on("click", "[data-accao]", (e) => {
			const a = $(e.currentTarget).attr("data-accao");
			const sel = this.linhas.filter((r) => this.sel.has(r.factura));
			if (a === "pagar") this.pagar(sel);
			if (a === "submeter") this.submeter(sel.filter((r) => r.docstatus === 0));
			if (a === "limpar") { this.sel.clear(); this.render_tabela(); }
		});
		$b.find("#cp-cliente-card").on("click", "[data-accao]", (e) => {
			const a = $(e.currentTarget).attr("data-accao");
			const devidas = this.linhas.filter((r) => r.em_divida > 0);
			if (a === "pagar-tudo") this.pagar(devidas);
			if (a === "extrato") frappe.set_route("query-report", "Extrato do Cliente", { customer: this.cliente_unico });
			if (a === "ficha") frappe.set_route("Form", "Customer", this.cliente_unico);
		});
	}

	sync_pills() {
		const divida = this.estados.size === CP_EM_DIVIDA.length && CP_EM_DIVIDA.every((e) => this.estados.has(e));
		this.$b.find("#cp-estados .cp-pill[data-e]").each((_i, el) => {
			const v = el.getAttribute("data-e");
			el.classList.toggle("activo", v === "" ? !this.estados.size : v === "__divida" ? divida : !divida && this.estados.has(v));
		});
	}

	procurar_cliente(c) {
		this.$b.find("#cp-cliente").val(c);
		this.procurar();
	}

	// ------------------------------------------------------------ data
	async procurar() {
		const seq = (this._seq = (this._seq || 0) + 1);
		this.$b.find(".cp").addClass("a-carregar");
		let r;
		try {
			r = await frappe.xcall(CP_API + "get_facturas", {
				cliente: this.$b.find("#cp-cliente").val() || null,
				unidade: this.$b.find("#cp-unidade").val() || null,
				from_date: this.$b.find("#cp-de").val() || null,
				to_date: this.$b.find("#cp-ate").val() || null,
				estados: Array.from(this.estados),
				com_multa: this.com_multa ? 1 : 0,
			});
		} catch (e) {
			r = null;
		}
		if (seq !== this._seq) return;
		this.$b.find(".cp").removeClass("a-carregar");
		if (!r) {
			this.linhas = [];
			this.$b.find("#cp-vazio").text(__("Erro ao carregar as facturas.")).show();
			return;
		}
		this.linhas = r.linhas;
		const existentes = new Set(this.linhas.map((l) => l.factura));
		this.sel = new Set([...this.sel].filter((f) => existentes.has(f)));
		this.render(r.resumo);
	}

	// ------------------------------------------------------------ render
	render(s) {
		const m = (v) => format_currency(v);
		const card = (rot, val, sub, cor) =>
			`<div class="cp-card cp-card-${cor}"><div class="cp-card-rot">${rot}</div><div class="cp-card-val">${val}</div><div class="cp-card-sub">${sub || "&nbsp;"}</div></div>`;
		this.$b.find("#cp-cards").html(
			card(__("Facturado"), m(s.facturado), __("{0} factura(s)", [s.facturas]) + (s.facturas >= 500 ? " · " + __("mostra as 500 mais recentes") : ""), "blue") +
			card(__("Pago"), m(s.pago), "", "green") +
			card(__("Em dívida"), m(s.em_divida), s.por_submeter ? __("{0} por submeter", [s.por_submeter]) : "", "orange") +
			card(__("Vencido"), m(s.vencido), "", "red") +
			card(__("Multas por pagar"), m(s.multas), "", "purple")
		);
		this.render_cliente();
		this.render_tabela();
	}

	render_cliente() {
		const clientes = [...new Set(this.linhas.map((r) => r.customer))];
		const q = (this.$b.find("#cp-cliente").val() || "").trim();
		this.cliente_unico = q && clientes.length === 1 ? clientes[0] : null;
		const $c = this.$b.find("#cp-cliente-card");
		if (!this.cliente_unico) return $c.empty();
		const r0 = this.linhas[0];
		const devidas = this.linhas.filter((r) => r.em_divida > 0);
		const total = devidas.reduce((a, r) => a + r.em_divida, 0);
		const esc = frappe.utils.escape_html;
		$c.html(`<div class="cp-cliente">
			<div>
				<div class="cp-cliente-nome">${esc(r0.customer_name)} <span class="cp-muted">${esc(r0.customer)}</span></div>
				<div class="cp-muted">${[r0.contador ? __("Contador {0}", [esc(r0.contador)]) : "", esc(r0.unidade || "")].filter(Boolean).join(" · ")}</div>
			</div>
			<div class="cp-cliente-total"><span>${__("Em dívida")}</span><b>${format_currency(total)}</b><span>${__("{0} factura(s)", [devidas.length])}</span></div>
			<div class="cp-cliente-botoes">
				${devidas.length ? `<button class="btn btn-primary btn-sm" data-accao="pagar-tudo">${__("Pagar tudo")}</button>` : ""}
				<button class="btn btn-default btn-sm" data-accao="extrato">${__("Extrato")}</button>
				<button class="btn btn-default btn-sm" data-accao="ficha">${__("Ficha")}</button>
			</div>
		</div>`);
	}

	render_tabela() {
		const esc = frappe.utils.escape_html;
		const n = (v) => format_number(flt(v), null, 2);
		const d = (v) => (v ? frappe.datetime.str_to_user(v) : "");
		const cor = Object.fromEntries(CP_ESTADOS.map((e) => [e.v, e.cor]));
		const vazio = this.$b.find("#cp-vazio");
		if (!this.linhas.length) {
			this.$b.find("#cp-corpo").empty();
			vazio.text(__("Nenhuma factura encontrada.")).show();
			this.render_barra();
			return;
		}
		vazio.hide();
		this.$b.find("#cp-corpo").html(this.linhas.map((r) => {
			const devida = r.em_divida > 0;
			const accoes = [];
			if (devida) accoes.push(`<button class="btn btn-xs btn-primary" data-accao="pagar">${r.docstatus === 0 ? __("Submeter e pagar") : __("Pagar")}</button>`);
			if (r.docstatus === 0) accoes.push(`<button class="btn btn-xs btn-default" data-accao="submeter">${__("Submeter")}</button>`);
			if (r.multa > 0 && devida) accoes.push(`<button class="btn btn-xs btn-default cp-btn-multa" data-accao="multa" title="${__("Remover multa")}">${__("Tirar multa")}</button>`);
			return `<tr data-f="${esc(r.factura)}" class="${this.sel.has(r.factura) ? "sel" : ""}">
				<td>${devida || r.docstatus === 0 ? `<input type="checkbox" class="cp-chk" ${this.sel.has(r.factura) ? "checked" : ""}>` : ""}</td>
				<td><a href="/app/sales-invoice/${encodeURIComponent(r.factura)}" target="_blank" class="cp-link">${esc(r.factura)}</a></td>
				<td><a href="#" data-accao="cliente" class="cp-cli" title="${__("Ver só este cliente")}">${esc(r.customer_name)}</a>
					<div class="cp-muted">${esc(r.customer)}${r.contador ? " · " + esc(r.contador) : ""}</div></td>
				<td class="cp-nw">${d(r.posting_date)}</td>
				<td class="cp-nw ${r.vencida ? "cp-vencida" : ""}">${d(r.due_date)}</td>
				<td class="cp-r cp-nw">${n(r.grand_total)}</td>
				<td class="cp-r cp-nw">${r.multa > 0 ? `<span class="cp-b cp-b-purple">${n(r.multa)}</span>` : r.multa_dispensada ? `<span class="cp-muted">${__("dispensada")}</span>` : ""}</td>
				<td class="cp-r cp-nw">${r.pago > 0 ? n(r.pago) : ""}</td>
				<td class="cp-r cp-nw"><b>${devida ? n(r.em_divida) : ""}</b></td>
				<td><span class="cp-b cp-b-${cor[r.estado] || "gray"}">${__(r.estado)}</span></td>
				<td class="cp-nw cp-accoes">${accoes.join(" ")}</td>
			</tr>`;
		}).join(""));
		this.render_barra();
	}

	render_barra() {
		const sel = this.linhas.filter((r) => this.sel.has(r.factura));
		const $barra = this.$b.find("#cp-barra");
		this.$b.find("#cp-corpo tr").each((_i, tr) => tr.classList.toggle("sel", this.sel.has(tr.getAttribute("data-f"))));
		if (!sel.length) return $barra.hide();
		const total = sel.reduce((a, r) => a + r.em_divida, 0);
		const rascunhos = sel.filter((r) => r.docstatus === 0).length;
		const clientes = new Set(sel.map((r) => r.customer)).size;
		$barra.html(`<div><b>${__("{0} seleccionada(s)", [sel.length])}</b> · ${__("em dívida")} <b>${format_currency(total)}</b>
				${clientes > 1 ? `<span class="cp-muted"> · ${__("{0} clientes", [clientes])}</span>` : ""}</div>
			<div>
				${clientes === 1 && total > 0 ? `<button class="btn btn-primary btn-sm" data-accao="pagar">${__("Pagar seleccionadas")}</button>` : ""}
				${rascunhos ? `<button class="btn btn-default btn-sm" data-accao="submeter">${__("Submeter {0}", [rascunhos])}</button>` : ""}
				<button class="btn btn-link btn-sm" data-accao="limpar">${__("Limpar")}</button>
			</div>`).show();
	}

	// ------------------------------------------------------------ actions
	pagar(facturas) {
		facturas = facturas.filter((r) => r.em_divida > 0);
		if (!facturas.length) return;
		if (new Set(facturas.map((r) => r.customer)).size > 1) {
			frappe.msgprint(__("Seleccione facturas de um só cliente."));
			return;
		}
		const total = facturas.reduce((a, r) => a + r.em_divida, 0);
		const multas = facturas.reduce((a, r) => a + Math.min(r.multa, r.em_divida), 0);
		const rascunhos = facturas.filter((r) => r.docstatus === 0).length;
		const esc = frappe.utils.escape_html;
		const lista = facturas.map((r) =>
			`<tr><td>${esc(r.factura)}</td><td class="cp-muted">${frappe.datetime.str_to_user(r.posting_date)}</td>
			<td class="cp-r">${r.multa > 0 ? `<span class="cp-muted">${__("multa")} ${format_number(r.multa, null, 2)}</span>` : ""}</td>
			<td class="cp-r"><b>${format_number(r.em_divida, null, 2)}</b></td></tr>`).join("");
		const fields = [
			{ fieldtype: "HTML", fieldname: "resumo", options: `<div class="cp-dlg">
				<div class="cp-dlg-cli">${esc(facturas[0].customer_name)} <span class="cp-muted">${esc(facturas[0].customer)}</span></div>
				<table class="cp-dlg-tab">${lista}</table>
				${rascunhos ? `<div class="cp-muted" style="margin-top:6px">${__("{0} factura(s) em rascunho serão submetidas antes do pagamento.", [rascunhos])}</div>` : ""}
			</div>` },
			{ fieldtype: "Select", fieldname: "modo", label: __("Modo de pagamento"), reqd: 1,
				options: (this.opcoes && this.opcoes.modos) || [], default: localStorage.ces_cp_modo || "" },
		];
		if (multas > 0) {
			fields.push({ fieldtype: "Check", fieldname: "remover_multas", label: __("Remover multas ({0})", [format_currency(multas)]),
				description: __("Em rascunho a linha de multa é apagada; em factura submetida é abatida com um lançamento."),
				onchange: () => d.set_value("valor", d.get_value("remover_multas") ? total - multas : total) });
		}
		fields.push(
			{ fieldtype: "Currency", fieldname: "valor", label: __("Valor recebido"), default: total,
				description: facturas.length > 1 ? __("Pago primeiro nas facturas mais antigas.") : "" },
			{ fieldtype: "Column Break" },
			{ fieldtype: "Data", fieldname: "referencia", label: __("Referência (M-Pesa, talão…)") },
			{ fieldtype: "Date", fieldname: "data_referencia", label: __("Data"), default: frappe.datetime.get_today() },
		);
		const d = new frappe.ui.Dialog({
			title: facturas.length > 1 ? __("Pagar {0} facturas — {1}", [facturas.length, format_currency(total)]) : __("Pagar {0}", [facturas[0].factura]),
			size: "large",
			fields,
			primary_action_label: rascunhos ? __("Submeter e pagar") : __("Registar pagamento"),
			primary_action: async (v) => {
				localStorage.ces_cp_modo = v.modo;
				const r = await frappe.xcall(CP_API + "registar_pagamento", {
					facturas: facturas.map((f) => f.factura),
					modo_de_pagamento: v.modo,
					valor: v.valor,
					referencia: v.referencia,
					data_referencia: v.data_referencia,
					remover_multas: v.remover_multas ? 1 : 0,
				}).catch(() => null);
				if (!r) return;
				d.hide();
				if (r.print_url) {
					// most of the time no receipt is printed: only on request
					const p = new frappe.ui.Dialog({
						title: __("Pagamento registado"),
						fields: [{ fieldtype: "HTML", fieldname: "msg", options:
							`<p>${__("Pagamento {0} de {1} registado.", [`<b>${frappe.utils.escape_html(r.payment_entry)}</b>`, format_currency(v.valor)])}</p>
							<p class="text-muted">${__("Quer imprimir o recibo?")}</p>` }],
						primary_action_label: __("Imprimir recibo"),
						primary_action: () => { p.hide(); window.open(r.print_url, "_blank"); },
						secondary_action_label: __("Não"),
						secondary_action: () => p.hide(),
					});
					p.show();
				} else {
					frappe.show_alert({ message: __("Multa removida. Nada mais a pagar."), indicator: "green" });
				}
				this.sel.clear();
				this.procurar();
			},
		});
		d.show();
	}

	submeter(facturas) {
		facturas = facturas.filter((r) => r.docstatus === 0);
		if (!facturas.length) return;
		frappe.confirm(__("Submeter {0} factura(s)? Depois de submetidas já não levam multa.", [facturas.length]), async () => {
			const r = await frappe.xcall(CP_API + "submeter", { facturas: facturas.map((f) => f.factura) },
				).catch(() => null);
			if (!r) return;
			if (r.erros.length) {
				frappe.msgprint({ title: __("Algumas facturas não foram submetidas"), indicator: "orange",
					message: r.erros.map((e) => frappe.utils.escape_html(e)).join("<br>") });
			}
			if (r.submetidas.length) frappe.show_alert({ message: __("{0} factura(s) submetida(s).", [r.submetidas.length]), indicator: "green" });
			this.procurar();
		});
	}

	remover_multa(r) {
		const como = r.docstatus === 0
			? __("A linha de multa será apagada da factura.")
			: __("A factura já está submetida: a multa será abatida com um lançamento contabilístico.");
		frappe.confirm(__("Remover a multa de {0} da factura {1}?", [format_currency(r.multa), r.factura]) + "<br><br>" + como, async () => {
			const v = await frappe.xcall(CP_API + "remover_multa", { factura: r.factura }).catch(() => null);
			if (v == null) return;
			frappe.show_alert({ message: __("Multa de {0} removida.", [format_currency(v)]), indicator: "green" });
			this.procurar();
		});
	}
}

function cp_estilos() {
	if (document.getElementById("cp-css")) return;
	const s = document.createElement("style");
	s.id = "cp-css";
	s.textContent = `
.cp { padding: 4px 0 30px; }
.cp.a-carregar .cp-tabela-wrap, .cp.a-carregar .cp-cards { opacity: .45; pointer-events: none; }
.cp-filtros { background: var(--card-bg); border: 1px solid var(--border-color); border-radius: 10px; padding: 12px 14px; margin-bottom: 14px; }
.cp-linha { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin-bottom: 10px; }
.cp-campo { display: flex; flex-direction: column; gap: 4px; min-width: 120px; }
.cp-cresce { flex: 1; min-width: 240px; }
.cp-campo label { font-size: 11px; font-weight: 600; color: var(--text-muted); text-transform: uppercase; letter-spacing: .4px; margin: 0; }
.cp-campo input, .cp-campo select { height: 34px; padding: 0 10px; border: 1px solid var(--border-color); border-radius: 6px; background: var(--control-bg); color: var(--text-color); font-size: 13px; }
.cp-campo input:focus, .cp-campo select:focus { outline: none; border-color: var(--primary); }
.cp-pills { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.cp-pill { font-size: 12px; font-weight: 600; padding: 5px 12px; border-radius: 14px; border: 1px solid var(--border-color); background: var(--card-bg); color: var(--text-muted); cursor: pointer; }
.cp-pill:hover { border-color: var(--primary); }
.cp-pill.activo { background: var(--primary); color: #fff; border-color: var(--primary); }
.cp-pill.cp-red.activo { background: #fee2e2; color: #991b1b; border-color: #ef4444; }
.cp-pill.cp-green.activo { background: #dcfce7; color: #166534; border-color: #10b981; }
.cp-pill.cp-orange.activo { background: #fef3c7; color: #92400e; border-color: #f59e0b; }
.cp-pill.cp-blue.activo { background: #dbeafe; color: #1e40af; border-color: #3b82f6; }
.cp-pill.cp-gray.activo { background: #e5e7eb; color: #374151; border-color: #9ca3af; }
.cp-pill.cp-purple.activo { background: #ede9fe; color: #5b21b6; border-color: #8b5cf6; }
.cp-sep { width: 1px; height: 20px; background: var(--border-color); margin: 0 4px; }
.cp-cliente { display: flex; align-items: center; gap: 20px; background: var(--card-bg); border: 1px solid var(--primary); border-radius: 10px; padding: 12px 16px; margin-bottom: 14px; flex-wrap: wrap; }
.cp-cliente > div:first-child { flex: 1; }
.cp-cliente-nome { font-size: 16px; font-weight: 700; }
.cp-cliente-total { display: flex; flex-direction: column; align-items: flex-end; }
.cp-cliente-total span { font-size: 11px; color: var(--text-muted); }
.cp-cliente-total b { font-size: 20px; color: var(--red-600); }
.cp-cliente-botoes { display: flex; gap: 6px; }
.cp-cards { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
.cp-card { flex: 1; min-width: 150px; background: var(--card-bg); border: 1px solid var(--border-color); border-left: 4px solid; border-radius: 10px; padding: 12px 14px; }
.cp-card-blue { border-left-color: #3b82f6; } .cp-card-green { border-left-color: #10b981; } .cp-card-orange { border-left-color: #f59e0b; }
.cp-card-red { border-left-color: #ef4444; } .cp-card-purple { border-left-color: #8b5cf6; }
.cp-card-rot { font-size: 11px; font-weight: 600; color: var(--text-muted); text-transform: uppercase; letter-spacing: .4px; }
.cp-card-val { font-size: 20px; font-weight: 700; margin: 3px 0 1px; }
.cp-card-sub { font-size: 12px; color: var(--text-muted); }
.cp-barra { position: sticky; top: 60px; z-index: 5; display: flex; justify-content: space-between; align-items: center; gap: 12px;
	background: var(--primary-light, #eef5fc); border: 1px solid var(--primary); border-radius: 10px; padding: 8px 14px; margin-bottom: 10px; }
.cp-barra .btn { margin-left: 4px; }
.cp-tabela-wrap { border: 1px solid var(--border-color); border-radius: 10px; overflow-x: auto; background: var(--card-bg); }
.cp-tabela { width: 100%; border-collapse: collapse; font-size: 13px; }
.cp-tabela th { padding: 9px 10px; text-align: left; font-size: 11px; font-weight: 700; color: var(--text-muted); text-transform: uppercase; letter-spacing: .4px; border-bottom: 1px solid var(--border-color); background: var(--subtle-fg); white-space: nowrap; }
.cp-tabela td { padding: 8px 10px; border-bottom: 1px solid var(--border-color); vertical-align: middle; }
.cp-tabela tr:last-child td { border-bottom: 0; }
.cp-tabela tbody tr:hover { background: var(--subtle-fg); }
.cp-tabela tr.sel td { background: var(--primary-light, #eef5fc); }
.cp-r { text-align: right !important; font-variant-numeric: tabular-nums; }
.cp-nw { white-space: nowrap; }
.cp-muted { color: var(--text-muted); font-size: 12px; font-weight: 400; }
.cp-link { font-weight: 600; white-space: nowrap; }
.cp-cli { color: var(--text-color); font-weight: 500; }
.cp-cli:hover { color: var(--primary); text-decoration: underline; }
.cp-vencida { color: var(--red-600); font-weight: 600; }
.cp-accoes .btn { margin: 1px 0; }
.cp-btn-multa { color: #5b21b6; }
.cp-b { font-size: 11px; font-weight: 600; padding: 3px 9px; border-radius: 12px; white-space: nowrap; }
.cp-b-gray { background: #e5e7eb; color: #374151; } .cp-b-green { background: #dcfce7; color: #166534; }
.cp-b-orange { background: #fef3c7; color: #92400e; } .cp-b-red { background: #fee2e2; color: #991b1b; }
.cp-b-blue { background: #dbeafe; color: #1e40af; } .cp-b-purple { background: #ede9fe; color: #5b21b6; }
.cp-vazio { text-align: center; padding: 40px; color: var(--text-muted); }
.cp-dlg-cli { font-weight: 700; font-size: 14px; margin-bottom: 6px; }
.cp-dlg-tab { width: 100%; font-size: 13px; }
.cp-dlg-tab td { padding: 3px 4px; border-bottom: 1px solid var(--border-color); }
`;
	document.head.appendChild(s);
}
