# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""Consumption alerts: readings worth checking before billing.

Used by the "Alertas de Consumo" report, the Leitura De Contador form and the
readers' page. Thresholds come from CeS Configuracoes.

Alert types:
- Consumo alto       real reading far above the customer's average
- Contador parado    N real readings in a row with consumption 0
- Estimativas seguidas  N estimated readings in a row
- Estado do contador meter not "Ativo" (broken, stolen, ...)
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, getdate

from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config

LEITURA = "Leitura De Contador"
LEITURAS_MEDIA = 3  # real readings used for the average

CONSUMO_ALTO = "Consumo alto"
CONTADOR_PARADO = "Contador parado"
ESTIMATIVAS = "Estimativas seguidas"
ESTADO = "Estado do contador"
TIPOS = (CONSUMO_ALTO, CONTADOR_PARADO, ESTIMATIVAS, ESTADO)


def media_consumo(anteriores):
	"""Average of the last real (not estimated) readings, newest first."""
	reais = [cint(l.diferenca_das_leituras) for l in anteriores if not cint(l.estimar)][:LEITURAS_MEDIA]
	return round(sum(reais) / len(reais)) if reais else 0


def alertas_de(leitura, anteriores, config=None):
	"""Alerts for one reading. `anteriores` = the customer's earlier submitted readings, newest first.

	Returns a list of (tipo, detalhe).
	"""
	config = config or get_config()
	consumo = cint(leitura.diferenca_das_leituras)
	estimada = cint(leitura.estimar)
	media = media_consumo(anteriores)
	alertas = []

	if not estimada and media > 0:
		fator = flt(config.fator_consumo_alto) or 3
		if consumo > media * fator and consumo >= cint(config.consumo_minimo_alerta):
			alertas.append(
				(CONSUMO_ALTO, _("{0} m³, {1}× a média ({2} m³). Possível fuga ou erro de leitura.").format(
					consumo, round(consumo / media, 1), media))
			)

	n_parado = max(cint(config.leituras_contador_parado), 2)
	sequencia = [leitura] + list(anteriores[: n_parado - 1])
	if len(sequencia) == n_parado and all(
		not cint(l.estimar) and cint(l.diferenca_das_leituras) == 0 for l in sequencia
	):
		alertas.append((CONTADOR_PARADO, _("{0} leituras seguidas sem consumo. Verificar o contador.").format(n_parado)))

	n_est = max(cint(config.estimativas_seguidas), 2)
	sequencia = [leitura] + list(anteriores[: n_est - 1])
	if len(sequencia) == n_est and all(cint(l.estimar) for l in sequencia):
		alertas.append((ESTIMATIVAS, _("{0} estimativas seguidas. É preciso ler o contador.").format(n_est)))

	estado = leitura.get("estado_contador") or leitura.get("estado_do_contador")
	if estado and estado != "Ativo":
		alertas.append((ESTADO, _("Contador: {0}.").format(estado)))

	return alertas


CAMPOS_LEITURA = [
	"name",
	"customer",
	"data_da_leitura",
	"leitura_previa",
	"nova_leitura",
	"diferenca_das_leituras",
	"estimar",
	"estado_contador",
	"estado_do_contador",
	"unidade_de_leitura",
	"creation",
]


def calcular_alertas(from_date, to_date, unidade=None, customer=None, tipo=None):
	"""Alert rows for submitted readings between two dates."""
	config = get_config()
	filters = {"docstatus": 1, "data_da_leitura": ["between", [from_date, to_date]]}
	if unidade:
		filters["unidade_de_leitura"] = unidade
	if customer:
		filters["customer"] = customer

	leituras = frappe.get_all(
		LEITURA, filters=filters, fields=CAMPOS_LEITURA, order_by="data_da_leitura desc, creation desc"
	)
	if not leituras:
		return []

	clientes = list({l.customer for l in leituras})

	# History needed for averages / sequences: one year before the period is plenty
	historico = defaultdict(list)
	for l in frappe.get_all(
		LEITURA,
		filters={
			"docstatus": 1,
			"customer": ["in", clientes],
			"data_da_leitura": ["between", [add_months(getdate(from_date), -12), to_date]],
		},
		fields=CAMPOS_LEITURA,
		order_by="data_da_leitura desc, creation desc",
	):
		historico[l.customer].append(l)

	info = {
		c.name: c
		for c in frappe.get_all(
			"Customer",
			filters={"name": ["in", clientes]},
			fields=["name", "customer_name", "custom_numero_do_contador", "custom_telefone"],
		)
	}

	linhas = []
	for leitura in leituras:
		todas = historico[leitura.customer]
		pos = next((i for i, l in enumerate(todas) if l.name == leitura.name), None)
		anteriores = todas[pos + 1 :] if pos is not None else []
		media = media_consumo(anteriores)
		cliente = info.get(leitura.customer) or frappe._dict()
		for tipo_alerta, detalhe in alertas_de(leitura, anteriores, config):
			if tipo and tipo_alerta != tipo:
				continue
			linhas.append(
				frappe._dict(
					leitura=leitura.name,
					data_da_leitura=leitura.data_da_leitura,
					customer=leitura.customer,
					customer_name=cliente.customer_name,
					numero_contador=cliente.custom_numero_do_contador,
					telefone=cliente.custom_telefone,
					unidade_de_leitura=leitura.unidade_de_leitura,
					leitura_previa=cint(leitura.leitura_previa),
					nova_leitura=cint(leitura.nova_leitura),
					consumo=cint(leitura.diferenca_das_leituras),
					media=media,
					estimada=cint(leitura.estimar),
					alerta=tipo_alerta,
					detalhe=detalhe,
				)
			)
	return linhas


def alertas_da_leitura_doc(doc):
	"""Alerts for a reading document (draft or submitted), compared with the customer's earlier readings."""
	if not doc.customer:
		return []
	filters = {"customer": doc.customer, "docstatus": 1}
	if doc.name and not doc.is_new():
		filters["name"] = ["!=", doc.name]
	if doc.data_da_leitura:
		filters["data_da_leitura"] = ["<=", doc.data_da_leitura]
	anteriores = frappe.get_all(
		LEITURA, filters=filters, fields=CAMPOS_LEITURA, order_by="data_da_leitura desc, creation desc", limit=12
	)
	return alertas_de(doc, anteriores)


@frappe.whitelist()
def alertas_da_leitura(name):
	doc = frappe.get_doc(LEITURA, name)
	doc.check_permission("read")
	return [{"alerta": t, "detalhe": d} for t, d in alertas_da_leitura_doc(doc)]
