# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""Invoice printing (Impressao de Facturas).

- The billing period is the month BEFORE the readings: readings taken in
  November bill "Outubro 2026".
- When Criar Facturas finishes, an Impressao de Facturas is created (or
  refreshed) for that Processamento, with its invoices already listed.
- Invoices are listed on the server: no 1000 limit, drafts and submitted
  (fined invoices are submitted automatically later), in delivery route order.
"""

import frappe
from frappe import _
from frappe.utils import add_months, getdate

IMPRESSAO = "Impressao de Facturas"
PROCESSAMENTO = "Processamento de Facturas"

MESES = (
	"Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
	"Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
)


def periodo_de(data_das_leituras):
	"""Billing period label for readings taken on this date: the previous month."""
	if not data_das_leituras:
		return ""
	mes = add_months(getdate(data_das_leituras), -1)
	return f"{MESES[mes.month - 1]} {mes.year}"


@frappe.whitelist()
def get_periodo(data):
	return periodo_de(data)


def facturas_para_impressao(
	processamento=None, from_date=None, to_date=None, modified_from=None, modified_to=None, unidade=None
):
	"""Invoices to print, in delivery route order (bairro, rua, quarteirão, casa)."""
	condicoes = ["si.docstatus < 2", "si.is_return = 0"]
	valores = {}

	if processamento:
		condicoes.append("si.custom_processamento_de_facturas = %(processamento)s")
		valores["processamento"] = processamento
	else:
		if not ((from_date and to_date) or (modified_from and modified_to)):
			frappe.throw(
				_('Selecione o Processamento de Facturas, ou a "Data Inicial" e "Data Final", '
				  'ou a "Data de Modificação Inicial" e "Final".')
			)
		if from_date and to_date:
			condicoes.append("si.posting_date BETWEEN %(from_date)s AND %(to_date)s")
			valores.update(from_date=from_date, to_date=to_date)
		if modified_from and modified_to:
			condicoes.append("si.modified BETWEEN %(modified_from)s AND %(modified_to)s")
			valores.update(modified_from=f"{modified_from} 00:00:00", modified_to=f"{modified_to} 23:59:59")

	if unidade:
		condicoes.append("si.custom_unidade_de_leitura = %(unidade)s")
		valores["unidade"] = unidade

	return frappe.db.sql(
		f"""SELECT si.name AS invoice, si.customer, si.posting_date, si.grand_total
		FROM `tabSales Invoice` si
		LEFT JOIN `tabCustomer` c ON c.name = si.customer
		WHERE {" AND ".join(condicoes)}
		ORDER BY c.custom_bairro, c.custom_rua, c.custom_quarteirao,
			CAST(c.custom_casa_n AS UNSIGNED), c.custom_casa_n, si.customer_name, si.name""",
		valores,
		as_dict=True,
	)


def preencher(impressao):
	"""Fill an Impressao de Facturas document's invoice table from its own filters."""
	if impressao.processamento_de_facturas and not impressao.periodo_de_facturacao:
		impressao.periodo_de_facturacao = frappe.db.get_value(
			PROCESSAMENTO, impressao.processamento_de_facturas, "periodo_de_facturacao"
		)

	facturas = facturas_para_impressao(
		processamento=impressao.processamento_de_facturas,
		from_date=impressao.from_date,
		to_date=impressao.to_date,
		modified_from=impressao.modified_from,
		modified_to=impressao.modified_to,
		unidade=impressao.unidade_de_leitura,
	)
	impressao.set("invoice_list_table", [])
	for f in facturas:
		impressao.append("invoice_list_table", f)
	impressao.numero_de_facturas = len(facturas)
	return len(facturas)


def criar_ou_actualizar(processamento):
	"""Impressao de Facturas for a billing run, created or refreshed. Returns its name (or None)."""
	proc = frappe.get_doc(PROCESSAMENTO, processamento)
	if not frappe.db.exists("Sales Invoice", {"custom_processamento_de_facturas": processamento, "docstatus": ["<", 2]}):
		return None

	nome = frappe.db.get_value(IMPRESSAO, {"processamento_de_facturas": processamento}, "name")
	doc = frappe.get_doc(IMPRESSAO, nome) if nome else frappe.new_doc(IMPRESSAO)
	doc.processamento_de_facturas = processamento
	doc.from_date = proc.data_inicio
	doc.to_date = proc.data_fim
	doc.unidade_de_leitura = proc.unidade_de_leitura
	doc.periodo_de_facturacao = proc.periodo_de_facturacao or periodo_de(proc.data_inicio)
	preencher(doc)
	doc.flags.ignore_permissions = True
	doc.save()
	return doc.name


@frappe.whitelist()
def abrir_impressao(processamento):
	"""Button on Processamento de Facturas: open (creating if needed) its Impressao."""
	frappe.has_permission(PROCESSAMENTO, "read", processamento, throw=True)
	frappe.has_permission(IMPRESSAO, "create", throw=True)
	nome = criar_ou_actualizar(processamento)
	if not nome:
		frappe.throw(_("Este processamento ainda não tem facturas criadas."))
	frappe.db.commit()
	return nome
