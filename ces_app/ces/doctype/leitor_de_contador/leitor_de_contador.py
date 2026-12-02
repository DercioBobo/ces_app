# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class LeitordeContador(Document):
	def validate(self):
		if self.ver_todas:
			self.unidades = []
		elif not self.unidades:
			frappe.msgprint(
				_("Sem unidades atribuídas: este leitor não verá nenhum cliente."),
				indicator="orange",
				alert=True,
			)

		if "CeS Leitor" not in frappe.get_roles(self.utilizador):
			frappe.msgprint(
				_("O utilizador {0} ainda não tem o papel CeS Leitor, por isso não consegue abrir a página de leituras.").format(
					frappe.bold(self.utilizador)
				),
				indicator="orange",
			)
