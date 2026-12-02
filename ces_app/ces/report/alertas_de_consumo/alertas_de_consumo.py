# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

from collections import Counter

import frappe
from frappe import _
from frappe.utils import get_first_day, nowdate

from ces_app.alertas import TIPOS, calcular_alertas

CORES = {
	"Consumo alto": "Red",
	"Contador parado": "Orange",
	"Estimativas seguidas": "Orange",
	"Estado do contador": "Blue",
}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	from_date = filters.from_date or get_first_day(nowdate())
	to_date = filters.to_date or nowdate()

	data = calcular_alertas(
		from_date,
		to_date,
		unidade=filters.unidade_de_leitura,
		customer=filters.customer,
		tipo=filters.tipo,
	)
	return get_columns(), data, None, None, get_summary(data)


def get_columns():
	return [
		{"fieldname": "alerta", "label": _("Alerta"), "fieldtype": "Data", "width": 150},
		{"fieldname": "customer", "label": _("Cliente"), "fieldtype": "Link", "options": "Customer", "width": 120},
		{"fieldname": "customer_name", "label": _("Nome"), "fieldtype": "Data", "width": 180},
		{"fieldname": "numero_contador", "label": _("Nº Contador"), "fieldtype": "Data", "width": 110},
		{"fieldname": "unidade_de_leitura", "label": _("Unidade"), "fieldtype": "Data", "width": 100},
		{"fieldname": "leitura", "label": _("Leitura"), "fieldtype": "Link", "options": "Leitura De Contador", "width": 120},
		{"fieldname": "data_da_leitura", "label": _("Data"), "fieldtype": "Date", "width": 95},
		{"fieldname": "leitura_previa", "label": _("Anterior"), "fieldtype": "Int", "width": 85},
		{"fieldname": "nova_leitura", "label": _("Actual"), "fieldtype": "Int", "width": 85},
		{"fieldname": "consumo", "label": _("Consumo (m³)"), "fieldtype": "Int", "width": 105},
		{"fieldname": "media", "label": _("Média (m³)"), "fieldtype": "Int", "width": 95},
		{"fieldname": "estimada", "label": _("Estimada"), "fieldtype": "Check", "width": 80},
		{"fieldname": "detalhe", "label": _("Detalhe"), "fieldtype": "Data", "width": 320},
		{"fieldname": "telefone", "label": _("Telefone"), "fieldtype": "Data", "width": 110},
	]


def get_summary(data):
	contagem = Counter(r.alerta for r in data)
	return [
		{
			"value": contagem.get(tipo, 0),
			"label": _(tipo),
			"datatype": "Int",
			"indicator": CORES[tipo] if contagem.get(tipo) else "Green",
		}
		for tipo in TIPOS
	]
