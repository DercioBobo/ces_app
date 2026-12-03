# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""Customer history shown on the Customer form: readings, consumption,
invoices, payments, fines and what the customer owes, in one place."""

import frappe
from frappe.utils import add_months, cint, flt, getdate, nowdate

from ces_app.alertas import alertas_de, media_consumo
from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config

LEITURA = "Leitura De Contador"


def _soma(doctype, filters, campo):
	res = frappe.get_all(doctype, filters=filters, fields=[f"sum({campo}) as total"])
	return flt(res[0].total) if res else 0


@frappe.whitelist()
def get_historico_cliente(customer):
	frappe.has_permission("Customer", "read", customer, throw=True)
	config = get_config()
	hoje = getdate(nowdate())
	ha_um_ano = add_months(hoje, -12)

	# ---------------------------------------------------------------- readings
	leituras = frappe.get_all(
		LEITURA,
		filters={"customer": customer, "docstatus": 1},
		fields=[
			"name",
			"data_da_leitura",
			"leitura_previa",
			"nova_leitura",
			"diferenca_das_leituras",
			"estimar",
			"estado_contador",
			"estado_do_contador",
			"utilizador",
		],
		order_by="data_da_leitura desc, creation desc",
		limit=13,
	)
	alertas = []
	if leituras:
		alertas = [{"alerta": t, "detalhe": d} for t, d in alertas_de(leituras[0], leituras[1:], config)]
	leituras = leituras[:12]

	# ---------------------------------------------------------------- invoices
	facturas = frappe.get_all(
		"Sales Invoice",
		filters={"customer": customer, "docstatus": ["<", 2]},
		fields=[
			"name",
			"posting_date",
			"due_date",
			"grand_total",
			"outstanding_amount",
			"status",
			"docstatus",
			"is_return",
			"currency",
			"custom_multa_aplicada",
		],
		order_by="posting_date desc, creation desc",
		limit=12,
	)

	# drafts are owed in full (customers pay after the invoice is submitted)
	validas = {"customer": customer, "docstatus": ["<", 2], "is_return": 0}
	em_divida = []
	for f in frappe.get_all(
		"Sales Invoice", filters=validas, fields=["name", "due_date", "docstatus", "grand_total", "outstanding_amount"]
	):
		f.em_divida = flt(f.grand_total) if f.docstatus == 0 else flt(f.outstanding_amount)
		if f.em_divida > 0:
			em_divida.append(f)
	saldo = sum(f.em_divida for f in em_divida)
	vencidas = [f for f in em_divida if f.due_date and getdate(f.due_date) < hoje]

	facturado_ano = _soma("Sales Invoice", {**validas, "posting_date": [">=", ha_um_ano]}, "grand_total")

	# ---------------------------------------------------------------- payments
	pagamentos = frappe.get_all(
		"Payment Entry",
		filters={"party_type": "Customer", "party": customer, "docstatus": 1, "payment_type": "Receive"},
		fields=["name", "posting_date", "paid_amount", "mode_of_payment", "reference_no"],
		order_by="posting_date desc, creation desc",
		limit=10,
	)
	pago_ano = _soma(
		"Payment Entry",
		{
			"party_type": "Customer",
			"party": customer,
			"docstatus": 1,
			"payment_type": "Receive",
			"posting_date": [">=", ha_um_ano],
		},
		"paid_amount",
	)

	# ---------------------------------------------------------------- fines
	multas = {"quantidade": 0, "valor": 0}
	if config.item_multa:
		si = frappe.qb.DocType("Sales Invoice")
		sii = frappe.qb.DocType("Sales Invoice Item")
		res = (
			frappe.qb.from_(sii)
			.join(si)
			.on(si.name == sii.parent)
			.select(frappe.qb.functions.Count(sii.name), frappe.qb.functions.Sum(sii.amount))
			.where(
				(si.customer == customer)
				& (si.docstatus < 2)
				& (sii.item_code == config.item_multa)
				& (si.posting_date >= ha_um_ano)
			)
		).run()
		if res:
			multas = {"quantidade": cint(res[0][0]), "valor": flt(res[0][1])}

	moeda = (facturas[0].currency if facturas else None) or frappe.defaults.get_global_default("currency")

	return {
		"moeda": moeda,
		"resumo": {
			"saldo": saldo,
			"facturas_em_divida": len(em_divida),
			"facturas_vencidas": len(vencidas),
			"valor_vencido": sum(f.em_divida for f in vencidas),
			"em_rascunho": sum(f.em_divida for f in em_divida if f.docstatus == 0),
			"facturado_ano": facturado_ano,
			"pago_ano": pago_ano,
			"media_consumo": media_consumo(leituras),
			"ultima_leitura": leituras[0] if leituras else None,
			"multas": multas,
		},
		"alertas": alertas,
		"leituras": leituras,
		"facturas": facturas,
		"pagamentos": pagamentos,
	}
