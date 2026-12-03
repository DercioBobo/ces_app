# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""Extrato do Cliente: a statement of account. Two views:

- "Por factura" (default, like Extrato de Cliente Simplificado in
  entre_facturacao): one line per invoice, newest first, with the amount, what
  was paid, what is still owed and its state (Paga / A vencer / Vencida /
  Por submeter), a total row and a filter by state.
- "Movimentos": like a bank statement. Opening balance, then every movement in
  date order (invoices, credit notes, payments, journal entries) with a running
  balance, then the closing balance.

- Submitted documents come from the ledger (GL Entry), so cancellations, credit
  notes, refunds and journal entries are all right.
- Draft invoices are added too: they are owed in full (customers pay only after
  the invoice is submitted), marked "por submeter".
"""

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, get_first_day, get_last_day, getdate, nowdate

from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config
from ces_app.impressao import periodo_de

TIPOS = {
	"Sales Invoice": _("Factura"),
	"Payment Entry": _("Pagamento"),
	"Journal Entry": _("Lançamento"),
}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.customer:
		return colunas(), [], None, None, None

	frappe.has_permission("Customer", "read", filters.customer, throw=True)
	inicio = getdate(filters.from_date or get_first_day(add_months(nowdate(), -11)))
	fim = getdate(filters.to_date or nowdate())
	if inicio > fim:
		frappe.throw(_('"De" tem de ser antes de "Até".'))

	cliente = dados_cliente(filters.customer)
	if (filters.vista or VISTA_FACTURA) == VISTA_FACTURA:
		return por_factura(filters, inicio, fim, cliente)

	saldo_inicial = saldo_antes(filters.customer, inicio)
	movimentos = movimentos_de(filters.customer, inicio, fim)

	linhas = [
		{
			"posting_date": inicio,
			"descricao": _("Saldo anterior"),
			"saldo": saldo_inicial,
			"negrito": 1,
			"cliente": cliente,
		}
	]
	saldo = saldo_inicial
	for m in movimentos:
		saldo += flt(m.debito) - flt(m.credito)
		m.saldo = saldo
		linhas.append(m)

	debitos = sum(flt(m.debito) for m in movimentos)
	creditos = sum(flt(m.credito) for m in movimentos)
	linhas.append(
		{"posting_date": fim, "descricao": _("Saldo final"), "debito": debitos, "credito": creditos, "saldo": saldo, "negrito": 1}
	)

	moeda = frappe.defaults.get_global_default("currency")
	resumo = [
		{"label": _("Saldo anterior"), "value": saldo_inicial, "datatype": "Currency", "currency": moeda},
		{"label": _("Facturado"), "value": debitos, "datatype": "Currency", "currency": moeda},
		{"label": _("Pago / créditos"), "value": creditos, "datatype": "Currency", "currency": moeda, "indicator": "Green"},
		{
			"label": _("Saldo em dívida") if saldo > 0 else _("Saldo"),
			"value": saldo,
			"datatype": "Currency",
			"currency": moeda,
			"indicator": "Red" if saldo > 0 else "Green",
		},
	]
	return colunas(), linhas, None, None, resumo


VISTA_FACTURA = "Por factura"
PAGA, A_VENCER, VENCIDA, POR_SUBMETER = "Paga", "A vencer", "Vencida", "Por submeter"


def por_factura(filters, inicio, fim, cliente):
	"""One line per invoice (newest first), with paid / owed / state."""
	hoje = getdate(nowdate())
	# by reading month / billing period (the period is the month before the readings):
	# then the invoice dates do not matter
	mes = mes_da_leitura(filters)
	if mes:
		cond, valores = (
			"COALESCE(custom_data_da_ultima_leitura, posting_date) BETWEEN %s AND %s",
			(get_first_day(mes), get_last_day(mes)),
		)
	else:
		cond, valores = "posting_date BETWEEN %s AND %s", (inicio, fim)
	facturas = frappe.db.sql(
		f"""SELECT name, posting_date, due_date, docstatus, grand_total, outstanding_amount, creation
		FROM `tabSales Invoice`
		WHERE customer = %s AND docstatus < 2 AND is_return = 0 AND {cond}
		ORDER BY posting_date DESC, creation DESC""",
		(filters.customer, *valores),
		as_dict=True,
	)

	linhas = []
	for f in facturas:
		rascunho = f.docstatus == 0
		# drafts are owed in full (customers pay after submission); "pago" also covers
		# credit notes and journal entries allocated to the invoice
		saldo = flt(f.grand_total) if rascunho else flt(f.outstanding_amount)
		vencida = f.due_date and getdate(f.due_date) < hoje
		if saldo <= 0:
			estado = PAGA
		elif vencida:
			estado = VENCIDA
		elif rascunho:
			estado = POR_SUBMETER
		else:
			estado = A_VENCER
		linhas.append(
			frappe._dict(
				posting_date=f.posting_date,
				voucher_type="Sales Invoice",
				documento=f.name,
				tipo=_("Factura"),
				rascunho=cint(rascunho),
				due_date=f.due_date,
				valor=flt(f.grand_total),
				pago=flt(f.grand_total) - saldo,
				saldo=saldo,
				estado=estado,
				creation=f.creation,
			)
		)
	descrever(linhas, com_vencimento=False)

	estados = filters.estado
	if estados:
		if isinstance(estados, str):
			estados = frappe.parse_json(estados) if estados.startswith("[") else [estados]
		linhas = [l for l in linhas if l.estado in estados]

	total = {k: sum(flt(l[k]) for l in linhas) for k in ("valor", "pago", "saldo")}
	vencido = sum(flt(l.saldo) for l in linhas if l.estado == VENCIDA)
	if linhas:
		linhas[0].cliente = cliente
		linhas.append({"descricao": _("Total"), **total, "negrito": 1, "total": 1, "vencido": vencido})
	else:
		linhas = [{"descricao": _("Sem facturas neste período."), "cliente": cliente}]

	# payments not yet allocated to an invoice: credit the customer still has
	credito = flt(
		frappe.db.sql(
			"""SELECT COALESCE(SUM(unallocated_amount), 0) FROM `tabPayment Entry`
			WHERE docstatus = 1 AND party_type = 'Customer' AND party = %s AND payment_type = 'Receive'""",
			(filters.customer,),
		)[0][0]
	)
	if credito > 0:
		linhas.append({"descricao": _("Pagamentos ainda não associados a facturas (crédito do cliente)"), "pago": credito, "negrito": 1, "credito_livre": 1})

	moeda = frappe.defaults.get_global_default("currency")
	resumo = [
		{"label": _("Facturado"), "value": total["valor"], "datatype": "Currency", "currency": moeda},
		{"label": _("Pago"), "value": total["pago"], "datatype": "Currency", "currency": moeda, "indicator": "Green"},
		{"label": _("Em dívida"), "value": total["saldo"], "datatype": "Currency", "currency": moeda,
			"indicator": "Red" if total["saldo"] > 0 else "Green"},
		{"label": _("Vencido"), "value": vencido, "datatype": "Currency", "currency": moeda,
			"indicator": "Red" if vencido > 0 else "Green"},
	]
	if credito > 0:
		resumo.append({"label": _("Crédito por associar"), "value": credito, "datatype": "Currency", "currency": moeda, "indicator": "Blue"})
	return colunas_factura(), linhas, None, None, resumo


def mes_da_leitura(filters):
	"""First day of the reading month chosen, directly or through the billing period."""
	if filters.mes_leitura:
		return getdate(f"{filters.mes_leitura}-01")
	if filters.periodo:
		return add_months(getdate(f"{filters.periodo}-01"), 1)
	return None


def colunas_factura():
	return [
		{"fieldname": "posting_date", "label": _("Data"), "fieldtype": "Date", "width": 100},
		{"fieldname": "documento", "label": _("Factura"), "fieldtype": "Link", "options": "Sales Invoice", "width": 170},
		{"fieldname": "descricao", "label": _("Descrição"), "fieldtype": "Data", "width": 300},
		{"fieldname": "due_date", "label": _("Vencimento"), "fieldtype": "Date", "width": 100},
		{"fieldname": "valor", "label": _("Valor"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "pago", "label": _("Pago"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "saldo", "label": _("Em dívida"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "estado", "label": _("Estado"), "fieldtype": "Data", "width": 110},
	]


def colunas():
	return [
		{"fieldname": "posting_date", "label": _("Data"), "fieldtype": "Date", "width": 100},
		{"fieldname": "tipo", "label": _("Tipo"), "fieldtype": "Data", "width": 100},
		{"fieldname": "documento", "label": _("Documento"), "fieldtype": "Dynamic Link", "options": "voucher_type", "width": 170},
		{"fieldname": "descricao", "label": _("Descrição"), "fieldtype": "Data", "width": 330},
		{"fieldname": "debito", "label": _("Débito"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "credito", "label": _("Crédito"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "saldo", "label": _("Saldo"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "voucher_type", "label": _("Tipo de documento"), "fieldtype": "Data", "hidden": 1},
	]


# ---------------------------------------------------------------- data


def dados_cliente(customer):
	c = frappe.db.get_value(
		"Customer",
		customer,
		[
			"name",
			"customer_name",
			"custom_numero_do_contador",
			"custom_conta_contrato",
			"custom_unidade_de_leitura",
			"custom_bairro",
			"custom_rua",
			"custom_quarteirao",
			"custom_casa_n",
			"custom_telefone",
		],
		as_dict=True,
	)
	partes = [
		c.custom_bairro,
		(_("Rua") + " " + c.custom_rua) if c.custom_rua else "",
		(_("Q.") + " " + c.custom_quarteirao) if c.custom_quarteirao else "",
		(_("Casa") + " " + c.custom_casa_n) if c.custom_casa_n else "",
	]
	return {
		"codigo": c.name,
		"nome": c.customer_name,
		"contador": c.custom_numero_do_contador,
		"conta_contrato": c.custom_conta_contrato,
		"unidade": c.custom_unidade_de_leitura,
		"endereco": ", ".join(p for p in partes if p),
		"telefone": c.custom_telefone,
	}


def saldo_antes(customer, inicio):
	gl = frappe.db.sql(
		"""SELECT COALESCE(SUM(debit - credit), 0) FROM `tabGL Entry`
		WHERE party_type = 'Customer' AND party = %s AND is_cancelled = 0 AND posting_date < %s""",
		(customer, inicio),
	)[0][0]
	rascunhos = frappe.db.sql(
		"""SELECT COALESCE(SUM(grand_total), 0) FROM `tabSales Invoice`
		WHERE customer = %s AND docstatus = 0 AND posting_date < %s""",
		(customer, inicio),
	)[0][0]
	return flt(gl) + flt(rascunhos)


def movimentos_de(customer, inicio, fim):
	submetidos = frappe.db.sql(
		"""SELECT posting_date, voucher_type, voucher_no,
			SUM(debit) AS debito, SUM(credit) AS credito, MIN(creation) AS creation
		FROM `tabGL Entry`
		WHERE party_type = 'Customer' AND party = %s AND is_cancelled = 0
			AND posting_date BETWEEN %s AND %s
		GROUP BY posting_date, voucher_type, voucher_no""",
		(customer, inicio, fim),
		as_dict=True,
	)
	rascunhos = frappe.db.sql(
		"""SELECT posting_date, 'Sales Invoice' AS voucher_type, name AS voucher_no,
			grand_total AS debito, 0 AS credito, creation, 1 AS rascunho
		FROM `tabSales Invoice`
		WHERE customer = %s AND docstatus = 0 AND posting_date BETWEEN %s AND %s""",
		(customer, inicio, fim),
		as_dict=True,
	)

	movimentos = []
	for m in submetidos + rascunhos:
		# a document that nets to zero on the customer's account (e.g. fully offset) is noise
		if not flt(m.debito) and not flt(m.credito):
			continue
		# show the net amount on one side
		liquido = flt(m.debito) - flt(m.credito)
		movimentos.append(
			frappe._dict(
				posting_date=m.posting_date,
				voucher_type=m.voucher_type,
				documento=m.voucher_no,
				tipo=TIPOS.get(m.voucher_type, m.voucher_type),
				debito=liquido if liquido > 0 else 0,
				credito=-liquido if liquido < 0 else 0,
				rascunho=cint(m.get("rascunho")),
				creation=m.creation,
			)
		)
	# invoices before payments on the same day, then in the order they were made
	movimentos.sort(key=lambda m: (m.posting_date, 0 if m.debito else 1, str(m.creation)))
	descrever(movimentos)
	return movimentos


def descrever(movimentos, com_vencimento=True):
	"""Plain-language description of each line."""
	config = get_config()
	itens_consumo = [i for i in (config.item_escalao_1, config.item_escalao_2, config.item_escalao_3) if i]

	facturas = [m.documento for m in movimentos if m.voucher_type == "Sales Invoice"]
	pagamentos = [m.documento for m in movimentos if m.voucher_type == "Payment Entry"]
	lancamentos = [m.documento for m in movimentos if m.voucher_type == "Journal Entry"]

	info_si = {}
	if facturas:
		for f in frappe.get_all(
			"Sales Invoice",
			filters={"name": ["in", facturas]},
			fields=["name", "is_return", "return_against", "custom_data_da_ultima_leitura",
				"custom_processamento_de_facturas", "custom_multa_aplicada", "due_date"],
		):
			info_si[f.name] = f
		periodos = dict(
			frappe.get_all(
				"Processamento de Facturas",
				filters={"name": ["in", list({f.custom_processamento_de_facturas for f in info_si.values() if f.custom_processamento_de_facturas})]},
				fields=["name", "periodo_de_facturacao"],
				as_list=True,
			)
		) if info_si else {}
		m3 = dict(
			frappe.db.sql(
				"""SELECT parent, SUM(qty) FROM `tabSales Invoice Item`
				WHERE parent IN %s AND item_code IN %s GROUP BY parent""",
				(facturas, itens_consumo or [""]),
			)
		)
		multas = dict(
			frappe.db.sql(
				"""SELECT parent, SUM(amount) FROM `tabSales Invoice Item`
				WHERE parent IN %s AND item_code = %s GROUP BY parent""",
				(facturas, config.item_multa or ""),
			)
		)

	info_pe = {}
	if pagamentos:
		for p in frappe.get_all(
			"Payment Entry",
			filters={"name": ["in", pagamentos]},
			fields=["name", "mode_of_payment", "reference_no", "payment_type"],
		):
			info_pe[p.name] = p

	info_je = {}
	if lancamentos:
		info_je = dict(
			frappe.get_all("Journal Entry", filters={"name": ["in", lancamentos]}, fields=["name", "user_remark"], as_list=True)
		)

	for m in movimentos:
		partes = []
		if m.voucher_type == "Sales Invoice":
			f = info_si.get(m.documento) or frappe._dict()
			if f.is_return:
				m.tipo = _("Nota de crédito")
				partes.append(_("Devolução da factura {0}").format(f.return_against) if f.return_against else _("Devolução"))
			else:
				periodo = periodos.get(f.custom_processamento_de_facturas) or periodo_de(f.custom_data_da_ultima_leitura)
				if periodo:
					partes.append(_("Água · {0}").format(periodo))
				else:
					partes.append(_("Água"))
				if flt(m3.get(m.documento)):
					partes.append(_("{0} m³").format(cint(m3[m.documento])))
				if flt(multas.get(m.documento)):
					partes.append(_("inclui multa {0}").format(frappe.format_value(multas[m.documento], {"fieldtype": "Currency"})))
				if f.due_date and com_vencimento:
					partes.append(_("vence {0}").format(frappe.format_value(f.due_date, {"fieldtype": "Date"})))
			if m.rascunho and com_vencimento:
				partes.append(_("por submeter"))
		elif m.voucher_type == "Payment Entry":
			p = info_pe.get(m.documento) or frappe._dict()
			if p.payment_type == "Pay":
				m.tipo = _("Reembolso")
			if p.mode_of_payment:
				partes.append(p.mode_of_payment)
			if p.reference_no:
				partes.append(_("ref. {0}").format(p.reference_no))
		elif m.voucher_type == "Journal Entry":
			if info_je.get(m.documento):
				partes.append(info_je[m.documento])
		m.descricao = " · ".join(partes) or m.tipo
		m.pop("creation", None)
