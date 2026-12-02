# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class AtribuicaodeContador(Document):
	"""Meter replacement. The "antigo contador" fields are fetched from the customer
	and keep a snapshot of the old meter; submitting applies the new meter."""

	def validate(self):
		if cint(self.leitura_inicial) < 0:
			frappe.throw(_("A Leitura Inicial não pode ser negativa."))

		if self.numero and self.numero == self.numero_do_contador:
			frappe.throw(_("O novo contador ({0}) é igual ao contador actual do cliente.").format(self.numero))

	def on_submit(self):
		customer = frappe.get_doc("Customer", self.cliente)
		customer.custom_numero_do_contador = self.numero
		customer.custom_ultima_leitura_do_contador = cint(self.leitura_inicial)
		customer.custom_estado_do_contador = "Ativo"
		customer.save(ignore_permissions=True)  # system update, not a user edit

	def on_cancel(self):
		"""Restore the old meter, unless the customer has since received another one."""
		customer = frappe.get_doc("Customer", self.cliente)
		if customer.custom_numero_do_contador != self.numero:
			frappe.msgprint(
				_("O cliente {0} já tem outro contador ({1}); os dados do cliente não foram alterados.").format(
					self.cliente, customer.custom_numero_do_contador
				)
			)
			return

		customer.custom_numero_do_contador = self.numero_do_contador
		customer.custom_ultima_leitura_do_contador = cint(self.ultima_leitura)
		customer.custom_estado_do_contador = self.estado_do_contador or ""
		customer.save(ignore_permissions=True)  # system update, not a user edit
