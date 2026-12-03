# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""Data for the manager's page (Painel do Gestor, /app/painel-ces).

One call returns the whole month: readings progress, billing, collections,
debts (aging, by unit, top debtors), alerts, readers and what is left to do.
Debts are always "as of today"; everything else is for the chosen month.
Optional filter: reading unit (the customer's unit).

Draft invoices count as billed and owed: invoices stay in draft until the fine
can be added (and are submitted before the customer pays), so an unpaid draft
is owed in full. Submitted invoices count their outstanding amount.
"""

from collections import Counter

import frappe
from frappe import _
from frappe.utils import add_months, flt, get_first_day, get_last_day, getdate, nowdate

from ces_app.alertas import TIPOS, calcular_alertas
from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config

ROLES = {"CeS Gestor", "System Manager"}

# amount still owed on an invoice: drafts are unpaid (customers pay after submission)
EM_DIVIDA = "(CASE WHEN si.docstatus = 0 THEN si.grand_total ELSE si.outstanding_amount END)"
VALIDA = "si.docstatus < 2 AND si.is_return = 0"


def _verificar_acesso():
	if not ROLES & set(frappe.get_roles()):
		frappe.throw(_("Apenas o gestor pode abrir o painel."), frappe.PermissionError)


def _um(sql, params):
	return (frappe.db.sql(sql, params, as_dict=True) or [frappe._dict()])[0]


@frappe.whitelist()
def get_painel(mes=None, unidade=None):
	_verificar_acesso()
	config = get_config()

	inicio = get_first_day(getdate(f"{mes}-01") if mes else nowdate())
	fim = get_last_day(inicio)
	hoje = getdate(nowdate())
	p = frappe._dict(inicio=inicio, fim=fim, hoje=hoje, unidade=unidade or "", inicio_ano=add_months(inicio, -11))

	# filters on the customer's reading unit
	f_cli = " AND c.custom_unidade_de_leitura = %(unidade)s" if unidade else ""
	f_leit = " AND l.unidade_de_leitura = %(unidade)s" if unidade else ""
	j_si = " JOIN `tabCustomer` c ON c.name = si.customer"
	f_party = (
		" AND pe.party IN (SELECT c.name FROM `tabCustomer` c WHERE c.custom_unidade_de_leitura = %(unidade)s)"
		if unidade
		else ""
	)

	# ------------------------------------------------------------ readings
	clientes = _um(f"SELECT COUNT(*) AS total FROM `tabCustomer` c WHERE c.disabled = 0{f_cli}", p)
	leituras = _um(
		f"""SELECT COUNT(*) AS total, COALESCE(SUM(l.estimar), 0) AS estimadas,
			COUNT(DISTINCT l.customer) AS clientes, COALESCE(SUM(l.diferenca_das_leituras), 0) AS m3
		FROM `tabLeitura De Contador` l
		WHERE l.docstatus = 1 AND l.data_da_leitura BETWEEN %(inicio)s AND %(fim)s{f_leit}""",
		p,
	)
	leituras_rascunho = _um(
		f"""SELECT COUNT(*) AS total FROM `tabLeitura De Contador` l
		WHERE l.docstatus = 0 AND l.data_da_leitura BETWEEN %(inicio)s AND %(fim)s{f_leit}""",
		p,
	).total

	# ------------------------------------------------------------ billing
	facturas = _um(
		f"""SELECT COUNT(*) AS total, COALESCE(SUM(si.grand_total), 0) AS valor,
			COALESCE(SUM({EM_DIVIDA}), 0) AS por_pagar,
			COALESCE(SUM(si.docstatus = 0), 0) AS rascunhos,
			COALESCE(SUM(CASE WHEN si.docstatus = 0 THEN si.grand_total END), 0) AS valor_rascunhos
		FROM `tabSales Invoice` si{j_si}
		WHERE {VALIDA} AND si.posting_date BETWEEN %(inicio)s AND %(fim)s{f_cli}""",
		p,
	)

	itens_agua = [i for i in (config.item_escalao_1, config.item_escalao_2, config.item_escalao_3) if i]
	m3_facturados = 0
	if itens_agua:
		m3_facturados = _um(
			f"""SELECT COALESCE(SUM(sii.qty), 0) AS m3
			FROM `tabSales Invoice Item` sii JOIN `tabSales Invoice` si ON si.name = sii.parent{j_si}
			WHERE {VALIDA} AND si.posting_date BETWEEN %(inicio)s AND %(fim)s
				AND sii.item_code IN %(itens)s{f_cli}""",
			{**p, "itens": tuple(itens_agua)},
		).m3

	multas = frappe._dict(quantidade=0, valor=0)
	if config.item_multa:
		multas = _um(
			f"""SELECT COUNT(DISTINCT si.name) AS quantidade, COALESCE(SUM(sii.amount), 0) AS valor
			FROM `tabSales Invoice Item` sii JOIN `tabSales Invoice` si ON si.name = sii.parent{j_si}
			WHERE si.docstatus < 2 AND sii.item_code = %(item)s
				AND si.posting_date BETWEEN %(inicio)s AND %(fim)s{f_cli}""",
			{**p, "item": config.item_multa},
		)

	processamentos = frappe.get_all(
		"Processamento de Facturas",
		filters={"docstatus": ["<", 2], "data": ["between", [inicio, fim]]},
		fields=["name", "data", "docstatus", "unidade_de_leitura", "tipo_de_processamento"],
		order_by="data desc",
		limit=10,
	)

	# ------------------------------------------------------------ collections
	cobrado = _um(
		f"""SELECT COUNT(*) AS total, COALESCE(SUM(pe.paid_amount), 0) AS valor
		FROM `tabPayment Entry` pe
		WHERE pe.docstatus = 1 AND pe.payment_type = 'Receive' AND pe.party_type = 'Customer'
			AND pe.posting_date BETWEEN %(inicio)s AND %(fim)s{f_party}""",
		p,
	)

	# ------------------------------------------------------------ debts (today)
	divida = _um(
		f"""SELECT COALESCE(SUM({EM_DIVIDA}), 0) AS total,
			COALESCE(SUM(CASE WHEN si.docstatus = 0 THEN si.grand_total END), 0) AS em_rascunho,
			COUNT(DISTINCT si.customer) AS clientes,
			COALESCE(SUM(CASE WHEN si.due_date < %(hoje)s THEN {EM_DIVIDA} END), 0) AS vencido,
			COUNT(DISTINCT CASE WHEN si.due_date < %(hoje)s THEN si.customer END) AS clientes_vencido,
			COALESCE(SUM(CASE WHEN si.due_date >= %(hoje)s THEN {EM_DIVIDA} END), 0) AS a_vencer,
			COALESCE(SUM(CASE WHEN DATEDIFF(%(hoje)s, si.due_date) BETWEEN 1 AND 30 THEN {EM_DIVIDA} END), 0) AS d30,
			COALESCE(SUM(CASE WHEN DATEDIFF(%(hoje)s, si.due_date) BETWEEN 31 AND 60 THEN {EM_DIVIDA} END), 0) AS d60,
			COALESCE(SUM(CASE WHEN DATEDIFF(%(hoje)s, si.due_date) BETWEEN 61 AND 90 THEN {EM_DIVIDA} END), 0) AS d90,
			COALESCE(SUM(CASE WHEN DATEDIFF(%(hoje)s, si.due_date) > 90 THEN {EM_DIVIDA} END), 0) AS mais90
		FROM `tabSales Invoice` si{j_si}
		WHERE {VALIDA} AND {EM_DIVIDA} > 0{f_cli}""",
		p,
	)

	divida_por_unidade = frappe.db.sql(
		f"""SELECT COALESCE(NULLIF(c.custom_unidade_de_leitura, ''), %(sem)s) AS unidade,
			SUM({EM_DIVIDA}) AS total,
			SUM(CASE WHEN si.due_date < %(hoje)s THEN {EM_DIVIDA} ELSE 0 END) AS vencido,
			COUNT(DISTINCT si.customer) AS clientes
		FROM `tabSales Invoice` si{j_si}
		WHERE {VALIDA} AND {EM_DIVIDA} > 0{f_cli}
		GROUP BY 1 ORDER BY total DESC""",
		{**p, "sem": _("Sem unidade")},
		as_dict=True,
	)

	maiores_devedores = frappe.db.sql(
		f"""SELECT si.customer, c.customer_name, c.custom_telefone AS telefone,
			c.custom_unidade_de_leitura AS unidade,
			SUM({EM_DIVIDA}) AS total,
			SUM(CASE WHEN si.due_date < %(hoje)s THEN {EM_DIVIDA} ELSE 0 END) AS vencido,
			COUNT(*) AS facturas, MIN(si.due_date) AS mais_antiga
		FROM `tabSales Invoice` si{j_si}
		WHERE {VALIDA} AND {EM_DIVIDA} > 0{f_cli}
		GROUP BY si.customer, c.customer_name, c.custom_telefone, c.custom_unidade_de_leitura
		ORDER BY total DESC LIMIT 10""",
		p,
		as_dict=True,
	)

	# ------------------------------------------------------------ units progress (month)
	unidades = frappe.db.sql(
		f"""SELECT COALESCE(NULLIF(c.custom_unidade_de_leitura, ''), %(sem)s) AS unidade,
			COUNT(*) AS total, COUNT(lid.customer) AS lidos
		FROM `tabCustomer` c
		LEFT JOIN (
			SELECT DISTINCT l.customer FROM `tabLeitura De Contador` l
			WHERE l.docstatus = 1 AND l.data_da_leitura BETWEEN %(inicio)s AND %(fim)s
		) lid ON lid.customer = c.name
		WHERE c.disabled = 0{f_cli}
		GROUP BY 1 ORDER BY 1""",
		{**p, "sem": _("Sem unidade")},
		as_dict=True,
	)

	# ------------------------------------------------------------ readers (month)
	leitores = frappe.db.sql(
		f"""SELECT l.utilizador, COALESCE(u.full_name, l.utilizador) AS nome,
			COUNT(*) AS leituras, COALESCE(SUM(l.estimar), 0) AS estimadas,
			COUNT(DISTINCT l.data_da_leitura) AS dias, MAX(l.data_da_leitura) AS ultima
		FROM `tabLeitura De Contador` l LEFT JOIN `tabUser` u ON u.name = l.utilizador
		WHERE l.docstatus = 1 AND l.data_da_leitura BETWEEN %(inicio)s AND %(fim)s{f_leit}
		GROUP BY l.utilizador, u.full_name ORDER BY leituras DESC""",
		p,
		as_dict=True,
	)

	# ------------------------------------------------------------ 12-month trend
	def por_mes(sql):
		return {r.mes: flt(r.valor) for r in frappe.db.sql(sql, p, as_dict=True)}

	t_facturado = por_mes(
		f"""SELECT DATE_FORMAT(si.posting_date, '%%Y-%%m') AS mes, SUM(si.grand_total) AS valor
		FROM `tabSales Invoice` si{j_si}
		WHERE {VALIDA} AND si.posting_date BETWEEN %(inicio_ano)s AND %(fim)s{f_cli}
		GROUP BY 1"""
	)
	t_cobrado = por_mes(
		f"""SELECT DATE_FORMAT(pe.posting_date, '%%Y-%%m') AS mes, SUM(pe.paid_amount) AS valor
		FROM `tabPayment Entry` pe
		WHERE pe.docstatus = 1 AND pe.payment_type = 'Receive' AND pe.party_type = 'Customer'
			AND pe.posting_date BETWEEN %(inicio_ano)s AND %(fim)s{f_party}
		GROUP BY 1"""
	)
	t_consumo = por_mes(
		f"""SELECT DATE_FORMAT(l.data_da_leitura, '%%Y-%%m') AS mes, SUM(l.diferenca_das_leituras) AS valor
		FROM `tabLeitura De Contador` l
		WHERE l.docstatus = 1 AND l.data_da_leitura BETWEEN %(inicio_ano)s AND %(fim)s{f_leit}
		GROUP BY 1"""
	)
	meses = [add_months(p.inicio_ano, i).strftime("%Y-%m") for i in range(12)]
	tendencia = {
		"meses": meses,
		"facturado": [t_facturado.get(m, 0) for m in meses],
		"cobrado": [t_cobrado.get(m, 0) for m in meses],
		"consumo": [t_consumo.get(m, 0) for m in meses],
	}

	# ------------------------------------------------------------ alerts (month)
	contagem = Counter(r.alerta for r in calcular_alertas(inicio, fim, unidade=unidade))
	alertas = [{"tipo": t, "total": contagem.get(t, 0)} for t in TIPOS]

	return {
		"periodo": {"inicio": inicio, "fim": fim, "mes": inicio.strftime("%Y-%m"), "unidade": unidade},
		"moeda": frappe.defaults.get_global_default("currency"),
		"leituras": {
			"clientes": clientes.total,
			"lidos": leituras.clientes,
			"por_ler": max(clientes.total - leituras.clientes, 0),
			"total": leituras.total,
			"estimadas": leituras.estimadas,
			"rascunho": leituras_rascunho,
			"m3": leituras.m3,
		},
		"facturacao": {
			"facturas": facturas.total,
			"valor": facturas.valor,
			"por_pagar": facturas.por_pagar,
			"rascunhos": facturas.rascunhos,
			"valor_rascunhos": facturas.valor_rascunhos,
			"m3": m3_facturados,
			"multas": multas.quantidade,
			"valor_multas": multas.valor,
			"processamentos": processamentos,
		},
		"cobranca": {
			"pagamentos": cobrado.total,
			"valor": cobrado.valor,
			"taxa": round(flt(cobrado.valor) * 100 / flt(facturas.valor)) if flt(facturas.valor) else None,
		},
		"divida": divida,
		"divida_por_unidade": divida_por_unidade,
		"maiores_devedores": maiores_devedores,
		"unidades": unidades,
		"leitores": leitores,
		"tendencia": tendencia,
		"alertas": alertas,
		"unidades_lista": frappe.get_all("Unidade De Leitura", pluck="name", order_by="name asc"),
	}
