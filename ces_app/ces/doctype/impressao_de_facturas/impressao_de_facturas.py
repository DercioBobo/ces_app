# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from ces_app.impressao import preencher


class ImpressaodeFacturas(Document):
	def validate(self):
		self.numero_de_facturas = len(self.invoice_list_table or [])

	@frappe.whitelist()
	def listar_facturas(self):
		"""Fill the table on the server: no row limit, drafts and submitted, route order."""
		total = preencher(self)
		if not total:
			frappe.throw(_("Nenhuma factura encontrada para os filtros selecionados."))
		frappe.msgprint(_("{0} facturas listadas.").format(total), alert=True, indicator="green")
