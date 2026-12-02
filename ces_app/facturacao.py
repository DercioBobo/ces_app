# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""Billing: consumption tiers and the bulk jobs of Processamento de Facturas.

The bulk actions run as background jobs on the server, so closing the browser
does not leave a batch half done, and there is no limit on the number of rows.
Each invoice is committed on its own: if a job stops, running it again skips
what was already created/submitted.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_link_to_form, nowdate

from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config

PROCESSAMENTO = "Processamento de Facturas"
MAX_LINHAS_RESUMO = 50


# ------------------------------------------------------------------ tiers


def calcular_escaloes(consumo, tamanho_escalao_1=None, config=None):
	"""Split a consumption into tier items: Escalão 1 up to `tamanho_escalao_1`
	(default: Consumo Mínimo), Escalão 2 up to its quantity, Escalão 3 the rest.

	Returns a list of {"item_code", "qty"}.
	"""
	config = config or get_config()
	if tamanho_escalao_1 is None:
		tamanho_escalao_1 = config.consumo_minimo

	escaloes = [
		(cint(tamanho_escalao_1), config.item_escalao_1),
		(cint(config.escalao_2_quantidade), config.item_escalao_2),
		(None, config.item_escalao_3),  # sem limite
	]

	itens = []
	restante = cint(consumo)
	for limite, item_code in escaloes:
		if restante <= 0:
			break
		qty = restante if limite is None else min(restante, limite)
		if qty > 0:
			itens.append({"item_code": item_code, "qty": qty})
			restante -= qty

	return itens


@frappe.whitelist()
def get_itens_escaloes(consumo):
	"""Tier items for the Sales Invoice form."""
	return calcular_escaloes(consumo)


# ------------------------------------------------------------------ jobs


def job_id(acao, processamento):
	return f"ces_{acao}::{processamento}"


def enfileirar(acao, processamento, metodo):
	from frappe.utils.background_jobs import is_job_enqueued

	jid = job_id(acao, processamento)
	if is_job_enqueued(jid):
		frappe.throw(_("Esta operação já está em execução para {0}.").format(processamento))

	frappe.enqueue(metodo, queue="long", timeout=3600, job_id=jid, processamento=processamento)


def _progresso(i, total, titulo, processamento):
	if total and (i % 10 == 0 or i == total):
		frappe.publish_progress(
			i * 100 / total,
			title=titulo,
			doctype=PROCESSAMENTO,
			docname=processamento,
			description=_("{0} de {1}").format(i, total),
		)


def _resumo(processamento, titulo, secoes):
	"""Record the result on the document timeline and show it to the user."""
	partes = [f"<b>{titulo}</b>"]
	for nome, linhas in secoes:
		if not linhas:
			continue
		partes.append(f"<br><b>{nome}: {len(linhas)}</b>")
		partes.extend(f"<br>• {linha}" for linha in linhas[:MAX_LINHAS_RESUMO])
		if len(linhas) > MAX_LINHAS_RESUMO:
			partes.append("<br>" + _("... e mais {0}").format(len(linhas) - MAX_LINHAS_RESUMO))
	mensagem = "".join(partes)

	frappe.get_doc(PROCESSAMENTO, processamento).add_comment("Info", mensagem)
	frappe.db.commit()

	frappe.publish_realtime(
		"msgprint",
		{"message": mensagem, "title": titulo, "indicator": "blue"},
		user=frappe.session.user,
		doctype=PROCESSAMENTO,
		docname=processamento,
	)


def criar_facturas(processamento):
	"""Create one draft Sales Invoice per reading row (background job)."""
	doc = frappe.get_doc(PROCESSAMENTO, processamento)
	config = get_config()
	minimo = cint(doc.minima_leitura) or config.consumo_minimo

	linhas = [r for r in doc.leituras_table if r.customer]
	existentes = set()
	if linhas:
		for customer, data in frappe.get_all(
			"Sales Invoice",
			filters={
				"customer": ["in", list({r.customer for r in linhas})],
				"custom_data_da_ultima_leitura": ["in", list({r.data_da_leitura for r in linhas})],
				"docstatus": ["!=", 2],
			},
			fields=["customer", "custom_data_da_ultima_leitura"],
			as_list=True,
		):
			existentes.add((customer, str(data)))

	criadas, ja_existentes, erros = [], [], []
	total = len(linhas)

	for i, row in enumerate(linhas, 1):
		chave = (row.customer, str(row.data_da_leitura))
		if chave in existentes:
			ja_existentes.append(f"{row.customer} (Data: {row.data_da_leitura})")
		else:
			try:
				consumo = max(cint(row.diferenca_das_leituras), minimo)
				itens = calcular_escaloes(consumo, minimo, config)
				itens.append({"item_code": config.item_taxa_fixa, "qty": 1})

				# posting date = the day the invoice is created; due N days later
				hoje = nowdate()
				factura = frappe.get_doc(
					{
						"doctype": "Sales Invoice",
						"customer": row.customer,
						"posting_date": hoje,
						"due_date": add_days(hoje, config.dias_vencimento),
						"custom_processamento_de_facturas": processamento,
						"custom_ultima_leitura": consumo,
						"custom_data_da_ultima_leitura": row.data_da_leitura,
						"taxes_and_charges": config.modelo_impostos,
						"taxes": [
							{
								"charge_type": "On Net Total",
								"account_head": config.conta_iva,
								"rate": flt(config.taxa_iva),
								"description": config.descricao_iva,
							}
						],
						"items": itens,
					}
				).insert()
				frappe.db.commit()

				existentes.add(chave)
				criadas.append(get_link_to_form("Sales Invoice", factura.name))
			except Exception as e:
				frappe.db.rollback()
				erros.append(f"{row.customer}: {e}")
				frappe.log_error(title=f"Criar Facturas - {row.customer}", message=frappe.get_traceback())

		_progresso(i, total, _("A criar facturas..."), processamento)

	# Ready to print: Impressao de Facturas with this run's invoices
	impressao = []
	try:
		from ces_app.impressao import criar_ou_actualizar

		nome = criar_ou_actualizar(processamento)
		frappe.db.commit()
		if nome:
			impressao.append(get_link_to_form("Impressao de Facturas", nome))
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Impressão de Facturas - {processamento}", message=frappe.get_traceback())

	_resumo(
		processamento,
		_("Criação de Facturas concluída"),
		[
			(_("Facturas criadas"), criadas),
			(_("Já existentes"), ja_existentes),
			(_("Com erro"), erros),
			(_("Pronto para imprimir"), impressao),
		],
	)


def submeter_facturas(processamento):
	"""Submit draft invoices in the period up to the configured limit (background job)."""
	doc = frappe.get_doc(PROCESSAMENTO, processamento)
	config = get_config()

	nomes = frappe.get_all(
		"Sales Invoice",
		filters=[
			["docstatus", "=", 0],
			["posting_date", ">=", doc.data_inicio],
			["posting_date", "<=", doc.data_fim],
			["grand_total", "<=", flt(config.limite_submissao)],
		],
		pluck="name",
		order_by="posting_date asc",
	)

	submetidas, erros = [], []
	total = len(nomes)

	for i, nome in enumerate(nomes, 1):
		try:
			frappe.get_doc("Sales Invoice", nome).submit()
			frappe.db.commit()
			submetidas.append(get_link_to_form("Sales Invoice", nome))
		except Exception as e:
			frappe.db.rollback()
			erros.append(f"{nome}: {e}")
			frappe.log_error(title=f"Submeter Facturas - {nome}", message=frappe.get_traceback())

		_progresso(i, total, _("A submeter facturas..."), processamento)

	_resumo(
		processamento,
		_("Submissão de Facturas concluída"),
		[(_("Facturas submetidas"), submetidas), (_("Com erro"), erros)],
	)
