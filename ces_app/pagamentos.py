# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""Central de Pagamentos (page "central-pagamentos"), based on the one in siges.

Everything about invoices and payments in one place:
- list invoices with filters (customer, unit, dates, state, with fine),
- Pagar: one Payment Entry for one or several invoices of the same customer,
  submitting drafts first and optionally removing the fine,
- Submeter: submit drafts,
- Remover multa:
    draft     → the fine line is deleted; "custom_multa_aplicada" stays set so the
                daily job does not fine it again, and it is still submitted
                automatically N days later (ces_app.multa);
    submitted → the fine is written off with a Journal Entry against the invoice
                (no credit note), like siges.
Drafts are owed in full (customers pay after the invoice is submitted).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config

ROLES = ("CeS Gestor", "CeS Faturação", "System Manager")
DISPENSA = "Dispensa de multa"

POR_SUBMETER, A_VENCER, VENCIDA, PARCIAL, PAGA = "Por submeter", "A vencer", "Vencida", "Parcialmente paga", "Paga"
ESTADOS = (POR_SUBMETER, A_VENCER, VENCIDA, PARCIAL, PAGA)

# fine still standing on an invoice: fine lines minus Journal Entry write-offs
MULTA_SQL = """GREATEST(0,
	(SELECT COALESCE(SUM(sii.amount), 0) FROM `tabSales Invoice Item` sii
	 WHERE sii.parent = si.name AND sii.item_code = %(item_multa)s)
  - (SELECT COALESCE(SUM(jea.credit_in_account_currency), 0)
	 FROM `tabJournal Entry Account` jea JOIN `tabJournal Entry` je ON je.name = jea.parent
	 WHERE je.docstatus = 1 AND je.user_remark LIKE %(dispensa)s
	   AND jea.reference_type = 'Sales Invoice' AND jea.reference_name = si.name))"""

EM_DIVIDA = "(CASE WHEN si.docstatus = 0 THEN si.grand_total ELSE si.outstanding_amount END)"


def _verificar():
	if not set(ROLES) & set(frappe.get_roles()):
		frappe.throw(_("Sem permissão para a Central de Pagamentos."), frappe.PermissionError)


# ---------------------------------------------------------------- list


@frappe.whitelist()
def get_opcoes():
	_verificar()
	return {
		"unidades": frappe.get_all("Unidade De Leitura", pluck="name", order_by="name asc"),
		"modos": frappe.get_all("Mode of Payment", filters={"enabled": 1}, pluck="name", order_by="name asc"),
	}


@frappe.whitelist()
def get_facturas(cliente=None, unidade=None, from_date=None, to_date=None, estados=None, com_multa=0, limite=500):
	_verificar()
	config = get_config()
	hoje = nowdate()
	cond = ["si.docstatus < 2", "si.is_return = 0"]
	p = {"item_multa": config.item_multa or "", "dispensa": DISPENSA + "%", "hoje": hoje}

	if cliente:
		cond.append(
			"(si.customer = %(cliente)s OR si.customer_name LIKE %(cliente_like)s"
			" OR c.custom_numero_do_contador = %(cliente)s OR c.custom_conta_contrato = %(cliente)s)"
		)
		p.update(cliente=cliente.strip(), cliente_like=f"%{cliente.strip()}%")
	if unidade:
		cond.append("c.custom_unidade_de_leitura = %(unidade)s")
		p["unidade"] = unidade
	if from_date:
		cond.append("si.posting_date >= %(from_date)s")
		p["from_date"] = from_date
	if to_date:
		cond.append("si.posting_date <= %(to_date)s")
		p["to_date"] = to_date

	estados = [e for e in (frappe.parse_json(estados) if isinstance(estados, str) else estados or []) if e in ESTADOS]
	if estados:
		ramos = []
		if POR_SUBMETER in estados:
			ramos.append("si.docstatus = 0")
		sub = []
		if PAGA in estados:
			sub.append("si.outstanding_amount <= 0")
		if A_VENCER in estados:
			sub.append("(si.outstanding_amount > 0 AND si.due_date >= %(hoje)s)")
		if VENCIDA in estados:
			sub.append("(si.outstanding_amount > 0 AND si.due_date < %(hoje)s)")
		if PARCIAL in estados:
			sub.append("(si.outstanding_amount > 0 AND si.outstanding_amount < si.grand_total)")
		if sub:
			ramos.append("(si.docstatus = 1 AND (" + " OR ".join(sub) + "))")
		cond.append("(" + " OR ".join(ramos) + ")")
	if cint(com_multa):
		cond.append(f"{MULTA_SQL} > 0")

	linhas = frappe.db.sql(
		f"""SELECT si.name AS factura, si.docstatus, si.customer, si.customer_name, si.posting_date, si.due_date,
			si.grand_total, si.outstanding_amount, si.custom_multa_dispensada AS multa_dispensada,
			c.custom_numero_do_contador AS contador, c.custom_unidade_de_leitura AS unidade,
			{EM_DIVIDA} AS em_divida, {MULTA_SQL} AS multa
		FROM `tabSales Invoice` si
		LEFT JOIN `tabCustomer` c ON c.name = si.customer
		WHERE {" AND ".join(cond)}
		ORDER BY si.posting_date DESC, si.name DESC
		LIMIT {min(cint(limite) or 500, 2000)}""",
		p,
		as_dict=True,
	)

	hoje_d = getdate(hoje)
	for r in linhas:
		r.em_divida = flt(r.em_divida)
		r.pago = flt(r.grand_total) - r.em_divida
		r.multa = flt(r.multa)
		r.vencida = bool(r.due_date and getdate(r.due_date) < hoje_d and r.em_divida > 0)
		if r.docstatus == 0:
			r.estado = POR_SUBMETER
		elif r.em_divida <= 0:
			r.estado = PAGA
		elif r.vencida:
			r.estado = VENCIDA
		elif r.pago > 0:
			r.estado = PARCIAL
		else:
			r.estado = A_VENCER

	return {
		"linhas": linhas,
		"resumo": {
			"facturas": len(linhas),
			"facturado": sum(flt(r.grand_total) for r in linhas),
			"pago": sum(r.pago for r in linhas),
			"em_divida": sum(r.em_divida for r in linhas),
			"vencido": sum(r.em_divida for r in linhas if r.vencida),
			"por_submeter": sum(1 for r in linhas if r.docstatus == 0),
			"multas": sum(r.multa for r in linhas if r.em_divida > 0),
		},
	}


# ---------------------------------------------------------------- actions


def _lista(facturas):
	facturas = frappe.parse_json(facturas) if isinstance(facturas, str) else facturas
	facturas = [f for f in dict.fromkeys(facturas or []) if f]
	if not facturas:
		frappe.throw(_("Seleccione pelo menos uma factura."))
	return facturas


def _remover_multa_rascunho(inv, item_multa):
	linhas = [r for r in inv.items if r.item_code == item_multa]
	if not linhas:
		return 0
	valor = sum(flt(r.amount) for r in linhas)
	if len(linhas) == len(inv.items):
		frappe.throw(_("A factura {0} só tem a multa.").format(inv.name))
	for r in linhas:
		inv.remove(r)
	# custom_multa_aplicada stays 1: the daily job must not fine it again
	inv.custom_multa_dispensada = 1
	inv.set_posting_time = 1
	inv.calculate_taxes_and_totals()
	inv.save()
	inv.add_comment("Comment", _("Multa de {0} removida na Central de Pagamentos.").format(
		frappe.format_value(valor, {"fieldtype": "Currency"})))
	return valor


def _ja_dispensado(inv):
	return flt(frappe.db.sql(
		"""SELECT COALESCE(SUM(jea.credit_in_account_currency), 0)
		FROM `tabJournal Entry Account` jea JOIN `tabJournal Entry` je ON je.name = jea.parent
		WHERE je.docstatus = 1 AND je.user_remark LIKE %s
			AND jea.reference_type = 'Sales Invoice' AND jea.reference_name = %s""",
		(DISPENSA + "%", inv.name),
	)[0][0])


def _dispensar_multa_submetida(inv, item_multa):
	"""Write off the fine still owed on a submitted invoice with a Journal Entry
	(debit the fine's income account and its share of tax, credit the customer
	against the invoice). Never more than the fine left, nor the amount owed."""
	linhas = [r for r in inv.items if r.item_code == item_multa]
	multa = sum(flt(r.net_amount or r.amount) for r in linhas)
	em_divida = flt(inv.outstanding_amount)
	if not linhas or multa <= 0 or em_divida <= 0:
		return 0

	proporcao = multa / flt(inv.net_total) if flt(inv.net_total) else 0
	impostos = []
	for t in inv.get("taxes") or []:
		parte = round(flt(t.base_tax_amount_after_discount_amount or t.tax_amount) * proporcao, 2)
		if parte:
			impostos.append((t.account_head, parte, t.cost_center))

	bruto = round(multa + sum(v for _a, v, _c in impostos), 2)
	falta = round(bruto - _ja_dispensado(inv), 2)
	if falta <= 0:
		return 0
	valor = min(falta, em_divida)
	if 0 < em_divida - valor < 1:  # cents left by rounding
		valor = em_divida

	debitos = list(impostos) if valor >= bruto else []
	debitos.append((linhas[0].income_account, round(valor - sum(v for _a, v, _c in debitos), 2), linhas[0].cost_center))

	je = frappe.new_doc("Journal Entry")
	je.voucher_type = "Write Off Entry"
	je.company = inv.company
	je.posting_date = nowdate()
	je.user_remark = f"{DISPENSA} — {inv.name}"
	for conta, v, cc in debitos:
		if v:
			je.append("accounts", {"account": conta, "debit_in_account_currency": v, "cost_center": cc or inv.cost_center})
	je.append("accounts", {
		"account": inv.debit_to,
		"party_type": "Customer",
		"party": inv.customer,
		"credit_in_account_currency": valor,
		"reference_type": "Sales Invoice",
		"reference_name": inv.name,
		"cost_center": inv.cost_center,
	})
	# the page is restricted to billing roles (_verificar); they may not have accounting rights
	je.flags.ignore_permissions = True
	je.insert()
	je.submit()
	frappe.db.set_value("Sales Invoice", inv.name, "custom_multa_dispensada", 1, update_modified=False)
	return valor


def _remover_multa(inv):
	item_multa = get_config().item_multa
	if not item_multa:
		frappe.throw(_('Configure o "Item da Multa" em CeS Configuracoes.'))
	if inv.docstatus == 0:
		return _remover_multa_rascunho(inv, item_multa)
	return _dispensar_multa_submetida(inv, item_multa)


@frappe.whitelist()
def remover_multa(factura):
	_verificar()
	inv = frappe.get_doc("Sales Invoice", factura)
	inv.check_permission("write" if inv.docstatus == 0 else "read")
	if inv.docstatus == 2:
		frappe.throw(_("A factura {0} está cancelada.").format(inv.name))
	valor = _remover_multa(inv)
	if not valor:
		frappe.throw(_("A factura {0} não tem multa por remover.").format(inv.name))
	return valor


@frappe.whitelist()
def submeter(facturas):
	"""Submit draft invoices; one failure does not stop the others."""
	_verificar()
	feitas, erros = [], []
	for nome in _lista(facturas):
		try:
			inv = frappe.get_doc("Sales Invoice", nome)
			if inv.docstatus != 0:
				continue
			inv.check_permission("submit")
			inv.set_posting_time = 1
			inv.submit()
			frappe.db.commit()
			feitas.append(nome)
		except Exception as e:
			frappe.db.rollback()
			erros.append(f"{nome}: {frappe.utils.strip_html(str(e))}")
			frappe.clear_messages()
	return {"submetidas": feitas, "erros": erros}


@frappe.whitelist()
def registar_pagamento(facturas, modo_de_pagamento, valor, referencia=None, data_referencia=None, remover_multas=0):
	"""Pay one or several invoices of the same customer with one Payment Entry.

	For each invoice: remove the fine if asked, submit it if it is a draft. Then the
	payment is allocated oldest invoice first. Everything in one transaction: if
	anything fails, nothing is saved. Returns the Payment Entry and a receipt URL."""
	_verificar()
	facturas = _lista(facturas)
	invs = [frappe.get_doc("Sales Invoice", n) for n in facturas]
	clientes = {i.customer for i in invs}
	if len(clientes) > 1:
		frappe.throw(_("Seleccione facturas de um só cliente."))
	for inv in invs:
		if inv.docstatus == 2:
			frappe.throw(_("A factura {0} está cancelada.").format(inv.name))
		if inv.is_return:
			frappe.throw(_("{0} é uma nota de crédito.").format(inv.name))

	removidas = 0
	for inv in invs:
		if cint(remover_multas):
			removidas += _remover_multa(inv) or 0
			inv.reload()
		if inv.docstatus == 0:
			inv.check_permission("submit")
			inv.set_posting_time = 1
			inv.submit()
			inv.reload()

	invs = sorted((i for i in invs if flt(i.outstanding_amount) > 0), key=lambda i: (getdate(i.due_date or i.posting_date), i.name))
	total = sum(flt(i.outstanding_amount) for i in invs)
	valor = flt(valor)
	if not invs or total <= 0:
		if removidas:
			return {"payment_entry": None, "multa_removida": removidas, "print_url": None}
		frappe.throw(_("Estas facturas já estão pagas."))
	if valor <= 0:
		frappe.throw(_("O valor do pagamento deve ser maior que zero."))
	if valor - total > 0.005:
		frappe.throw(_("O valor ({0}) é maior do que o total em dívida ({1}).").format(
			frappe.format_value(valor, {"fieldtype": "Currency"}), frappe.format_value(total, {"fieldtype": "Currency"})))

	conta = frappe.db.get_value(
		"Mode of Payment Account", {"parent": modo_de_pagamento, "company": invs[0].company}, "default_account"
	)
	if not conta:
		frappe.throw(_("O modo de pagamento {0} não tem conta para a empresa {1}. Configure-a em Modo de Pagamento > Contas.")
			.format(modo_de_pagamento, invs[0].company))

	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	pe = get_payment_entry("Sales Invoice", invs[0].name)
	pe.mode_of_payment = modo_de_pagamento
	pe.paid_to = conta
	pe.reference_no = referencia or ""
	pe.reference_date = data_referencia or nowdate()
	pe.paid_amount = pe.received_amount = valor
	pe.set("references", [])
	resto = valor
	for inv in invs:
		if resto <= 0:
			break
		alocado = min(resto, flt(inv.outstanding_amount))
		pe.append("references", {
			"reference_doctype": "Sales Invoice",
			"reference_name": inv.name,
			"due_date": inv.due_date,
			"total_amount": inv.grand_total,
			"outstanding_amount": inv.outstanding_amount,
			"allocated_amount": alocado,
		})
		resto = round(resto - alocado, 2)
	pe.flags.ignore_permissions = True
	pe.insert()
	pe.submit()

	return {
		"payment_entry": pe.name,
		"multa_removida": removidas,
		"print_url": f"/printview?doctype=Payment%20Entry&name={pe.name}&trigger_print=1",
	}
