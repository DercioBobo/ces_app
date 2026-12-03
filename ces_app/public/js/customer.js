// Copyright (c) 2026, Dércio Bobo and contributors
// For license information, please see license.txt

// "Histórico CeS" panel on the Customer form: what the customer owes, consumption,
// last readings, invoices, payments and fines in one place (ces_app/historico.py).

frappe.ui.form.on("Customer", {
	refresh(frm) {
		if (frm.is_new()) return;
		ces_historico.mostrar(frm);
		frm.add_custom_button(__("Pagar"), () => frappe.set_route("central-pagamentos", { cliente: frm.doc.name }));
		frm.add_custom_button(__("Extrato"), () =>
			frappe.set_route("query-report", "Extrato do Cliente", { customer: frm.doc.name })
		);
	},
});

const ces_historico = {
	async mostrar(frm) {
		const cliente = frm.doc.name;
		const $sec = frm.dashboard.add_section('<div class="text-muted small">' + __("A carregar histórico…") + "</div>", __("Histórico CeS"));
		frm.dashboard.show();

		let h;
		try {
			h = await frappe.xcall("ces_app.historico.get_historico_cliente", { customer: frm.doc.name });
		} catch (e) {
			$sec.html('<div class="text-muted small">' + __("Não foi possível carregar o histórico.") + "</div>");
			return;
		}
		// the user may have moved to another customer while it was loading
		if (frm.doc.name !== cliente) return;

		const r = h.resumo;
		const moeda = (v) => format_currency(v, h.moeda);
		const esc = frappe.utils.escape_html;

		if (r.saldo > 0) {
			frm.dashboard.add_indicator(__("Em dívida: {0}", [moeda(r.saldo)]), r.facturas_vencidas ? "red" : "orange");
		} else {
			frm.dashboard.add_indicator(__("Sem dívidas"), "green");
		}

		const tile = (rotulo, valor, sub, cor) => `
			<div class="ces-tile">
				<div class="ces-tile-rot">${rotulo}</div>
				<div class="ces-tile-val" ${cor ? `style="color: var(--${cor}-600)"` : ""}>${valor}</div>
				<div class="ces-tile-sub">${sub || "&nbsp;"}</div>
			</div>`;

		const ultima = r.ultima_leitura;
		const tiles = [
			tile(__("Em dívida"), moeda(r.saldo),
				__("{0} factura(s)", [r.facturas_em_divida]) + (r.em_rascunho ? " · " + __("{0} por submeter", [moeda(r.em_rascunho)]) : ""),
				r.saldo > 0 ? "red" : "green"),
			tile(__("Vencido"), moeda(r.valor_vencido), __("{0} factura(s) vencida(s)", [r.facturas_vencidas]), r.facturas_vencidas ? "red" : null),
			tile(__("Consumo médio"), (r.media_consumo || 0) + " m³", __("últimas leituras reais")),
			tile(
				__("Última leitura"),
				ultima ? String(ultima.nova_leitura) : "–",
				ultima ? frappe.datetime.str_to_user(ultima.data_da_leitura) + (ultima.estimar ? " · " + __("estimada") : "") : __("sem leituras")
			),
			tile(__("Facturado (12 meses)"), moeda(r.facturado_ano), __("pago: {0}", [moeda(r.pago_ano)])),
			tile(__("Multas (12 meses)"), String(r.multas.quantidade), moeda(r.multas.valor), r.multas.quantidade ? "orange" : null),
		].join("");

		const alertas = (h.alertas || [])
			.map((a) => `<div class="ces-alerta"><b>${esc(__(a.alerta))}:</b> ${esc(a.detalhe)}</div>`)
			.join("");

		const link = (dt, name) => `<a href="/app/${frappe.router.slug(dt)}/${encodeURIComponent(name)}">${esc(name)}</a>`;
		const data = (d) => (d ? frappe.datetime.str_to_user(d) : "");
		const tabela = (titulo, cab, linhas, vazio) => `
			<div class="ces-col">
				<div class="ces-titulo">${titulo}</div>
				${linhas.length
					? `<table class="table table-sm ces-tabela"><thead><tr>${cab.map((c) => `<th>${c}</th>`).join("")}</tr></thead>
						<tbody>${linhas.join("")}</tbody></table>`
					: `<div class="text-muted small">${vazio}</div>`}
			</div>`;

		const estado_factura = (f) => {
			if (f.docstatus === 0) return `<span class="indicator-pill gray">${__("Rascunho")}</span>`;
			const cor = { Paid: "green", Overdue: "red", Unpaid: "orange", "Partly Paid": "orange", Return: "gray", "Credit Note Issued": "gray" }[f.status] || "gray";
			return `<span class="indicator-pill ${cor}">${__(f.status)}</span>`;
		};

		const t_leituras = tabela(
			__("Leituras"),
			[__("Data"), __("Leitura"), __("Consumo")],
			h.leituras.map((l) => `<tr>
				<td>${link("Leitura De Contador", l.name)}<div class="text-muted">${data(l.data_da_leitura)}</div></td>
				<td>${l.nova_leitura}</td>
				<td><b>${l.diferenca_das_leituras}</b> m³${l.estimar ? ` <span class="indicator-pill orange">${__("est.")}</span>` : ""}</td>
			</tr>`),
			__("Sem leituras.")
		);
		const t_facturas = tabela(
			__("Facturas"),
			[__("Factura"), __("Total"), __("Em dívida")],
			h.facturas.map((f) => `<tr>
				<td>${link("Sales Invoice", f.name)}<div class="text-muted">${data(f.posting_date)}${f.custom_multa_aplicada ? " · " + __("multa") : ""}</div></td>
				<td>${moeda(f.grand_total)}</td>
				<td>${f.docstatus === 0 ? moeda(f.grand_total) : f.outstanding_amount > 0 ? moeda(f.outstanding_amount) : ""} ${estado_factura(f)}</td>
			</tr>`),
			__("Sem facturas.")
		);
		const t_pagamentos = tabela(
			__("Pagamentos"),
			[__("Pagamento"), __("Valor")],
			h.pagamentos.map((p) => `<tr>
				<td>${link("Payment Entry", p.name)}<div class="text-muted">${data(p.posting_date)}${p.mode_of_payment ? " · " + esc(p.mode_of_payment) : ""}</div></td>
				<td>${moeda(p.paid_amount)}</td>
			</tr>`),
			__("Sem pagamentos.")
		);

		$sec.html(`
			<style>
				.ces-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; margin-bottom: 14px; }
				.ces-tile { border: 1px solid var(--border-color); border-radius: var(--border-radius-md); padding: 10px 12px; }
				.ces-tile-rot { font-size: var(--text-xs); color: var(--text-muted); text-transform: uppercase; letter-spacing: .3px; }
				.ces-tile-val { font-size: var(--text-xl); font-weight: 600; margin-top: 2px; }
				.ces-tile-sub { font-size: var(--text-xs); color: var(--text-muted); }
				.ces-alerta { background: var(--orange-50, #fff5ea); color: var(--orange-800, #8a4b00); border-radius: var(--border-radius-md); padding: 8px 12px; margin-bottom: 8px; }
				.ces-grafico { margin-bottom: 8px; }
				.ces-cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 18px; }
				.ces-titulo { font-weight: 600; margin-bottom: 6px; }
				.ces-tabela { font-size: var(--text-sm); margin: 0; }
				.ces-tabela td, .ces-tabela th { padding: 5px 6px !important; vertical-align: top; }
				.ces-tabela th { color: var(--text-muted); font-weight: 500; }
				.ces-tabela .text-muted { font-size: var(--text-xs); }
			</style>
			${alertas}
			<div class="ces-tiles">${tiles}</div>
			<div class="ces-titulo">${__("Consumo mensal (m³)")}</div>
			<div class="ces-grafico"></div>
			<div class="ces-cols">${t_leituras}${t_facturas}${t_pagamentos}</div>
		`);

		const serie = h.leituras.slice().reverse();
		if (serie.length) {
			new frappe.Chart($sec.find(".ces-grafico")[0], {
				type: "bar",
				height: 180,
				colors: ["#2490ef"],
				data: {
					labels: serie.map((l) => data(l.data_da_leitura)),
					datasets: [{ name: __("Consumo"), values: serie.map((l) => l.diferenca_das_leituras || 0) }],
				},
				barOptions: { spaceRatio: 0.4 },
				axisOptions: { xIsSeries: true },
				tooltipOptions: { formatTooltipY: (v) => v + " m³" },
			});
		} else {
			$sec.find(".ces-grafico").html(`<div class="text-muted small">${__("Sem leituras.")}</div>`);
		}
	},
};
