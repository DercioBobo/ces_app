# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""Late-payment fine (multa) on overdue draft Sales Invoices.

Replaces Server Scripts "Aplicar multa" (daily scheduler) and
"aplicar_multa_manual" (API).
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config


def _aplicar(doc):
	"""Add the fine line to a draft invoice and recalculate. Returns the fine amount."""
	config = get_config()
	percentagem = flt(config.percentagem_multa)
	valor_base = flt(doc.grand_total)
	valor_multa = flt(valor_base * percentagem / 100, doc.precision("grand_total"))

	row = doc.append(
		"items",
		{
			"item_code": config.item_multa,
			"qty": 1,
			"description": (
				f"Multa por atraso no pagamento - {percentagem:g}% sobre o valor da factura "
				f"(venceu em {doc.due_date})"
			),
		},
	)
	doc.set_missing_values()

	row.rate = valor_multa
	row.amount = valor_multa
	row.discount_percentage = 0

	doc.custom_multa_aplicada = 1
	doc.custom_valor_base_multa = valor_base
	doc.custom_data_aplicacao_multa = nowdate()
	doc.set_posting_time = 1

	doc.calculate_taxes_and_totals()
	return valor_multa


def aplicar_multas_vencidas():
	"""Daily scheduler: fine every overdue draft invoice (saved, not submitted)."""
	if not get_config().multa_automatica:
		return

	facturas = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 0, "due_date": ["<", nowdate()], "custom_multa_aplicada": 0},
		pluck="name",
	)

	for nome in facturas:
		try:
			doc = frappe.get_doc("Sales Invoice", nome)
			if doc.custom_multa_aplicada or flt(doc.grand_total) <= 0:
				continue

			_aplicar(doc)
			doc.save(ignore_permissions=True)
			frappe.db.commit()

		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"Erro ao aplicar multa - {nome}", message=frappe.get_traceback())


@frappe.whitelist()
def aplicar_multa_manual(sales_invoice):
	"""Button "Aplicar Multa (20%)" on Sales Invoice: fine, save and submit."""
	if not sales_invoice:
		frappe.throw(_("Factura não especificada."))

	doc = frappe.get_doc("Sales Invoice", sales_invoice)
	doc.check_permission("write")

	if doc.docstatus != 0:
		frappe.throw(_("Só é possível aplicar multa em facturas em Draft."))

	if not doc.due_date or getdate(doc.due_date) >= getdate(nowdate()):
		frappe.throw(_("Esta factura ainda não venceu."))

	if doc.custom_multa_aplicada:
		frappe.throw(_("A multa já foi aplicada a esta factura."))

	valor_multa = _aplicar(doc)
	doc.save()
	doc.submit()

	return {"sucesso": True, "valor_multa": valor_multa}
