# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""Late-payment fine (multa) on overdue draft Sales Invoices.

Replaces Server Scripts "Aplicar multa" (daily scheduler) and
"aplicar_multa_manual" (API).

Invoices stay in draft until the fine can be added, so everything goes on the
same invoice. N days after the fine was applied (CeS Configuracoes,
"dias_submeter_apos_multa") the invoice is submitted automatically.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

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


# ------------------------------------------------------------------ automatic submission

JOB_SUBMISSAO = "ces_submeter_facturas_com_multa"


def _facturas_para_submeter(dias):
	return frappe.get_all(
		"Sales Invoice",
		filters={
			"docstatus": 0,
			"custom_multa_aplicada": 1,
			"custom_data_aplicacao_multa": ["<=", add_days(nowdate(), -dias)],
		},
		pluck="name",
		order_by="custom_data_aplicacao_multa asc, posting_date asc",
	)


def agendar_submissao_facturas_com_multa():
	"""Daily scheduler (and the backlog patch): queue the submission on the long queue,
	so a big backlog is not cut off by the short timeout of scheduled jobs."""
	from frappe.utils.background_jobs import is_job_enqueued

	dias = cint(get_config().dias_submeter_apos_multa)
	if dias <= 0 or is_job_enqueued(JOB_SUBMISSAO):
		return
	if not _facturas_para_submeter(dias):
		return

	frappe.enqueue(
		"ces_app.multa.submeter_facturas_com_multa",
		queue="long",
		timeout=4 * 3600,
		job_id=JOB_SUBMISSAO,
		enqueue_after_commit=True,
	)


def submeter_facturas_com_multa():
	"""Submit fined draft invoices whose fine was applied at least N days ago.

	Each invoice is committed on its own; failures are logged (Error Log) and
	retried the next day. A summary is written to the Error Log only when some fail.
	"""
	dias = cint(get_config().dias_submeter_apos_multa)
	if dias <= 0:
		return

	submetidas, erros = 0, []
	for nome in _facturas_para_submeter(dias):
		try:
			doc = frappe.get_doc("Sales Invoice", nome)
			if doc.docstatus != 0:
				continue
			doc.flags.ignore_permissions = True
			doc.submit()
			frappe.db.commit()
			submetidas += 1
		except Exception as e:
			frappe.db.rollback()
			erros.append(f"{nome}: {e}")
			frappe.log_error(title=f"Submeter factura com multa - {nome}", message=frappe.get_traceback())

	if erros:
		frappe.log_error(
			title=f"Submissão automática: {submetidas} submetidas, {len(erros)} com erro",
			message="\n".join(erros),
		)


def preencher_datas_de_multa():
	"""Old fined invoices without the fine date (e.g. from the old UI scripts):
	use the day after the due date, which is when the daily job applies the fine."""
	nomes = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 0, "custom_multa_aplicada": 1, "custom_data_aplicacao_multa": ["is", "not set"]},
		fields=["name", "due_date", "posting_date"],
	)
	for f in nomes:
		data = add_days(f.due_date, 1) if f.due_date else f.posting_date
		frappe.db.set_value(
			"Sales Invoice", f.name, "custom_data_aplicacao_multa", data, update_modified=False
		)
	frappe.db.commit()
