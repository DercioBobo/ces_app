# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class LeituraDeContador(Document):
	def validate(self):
		self.calcular_leituras()

	def on_update(self):
		# was Server Script "Adicionar estado no cliente" (After Save)
		if not self.customer:
			return
		customer = frappe.get_doc("Customer", self.customer)
		customer.custom_estado_do_contador = self.estado_contador
		customer.save(ignore_permissions=True)  # system update, not a user edit

	def on_submit(self):
		# was Server Script "Adicionar Leitura no Cliente" (After Submit)
		if not self.customer:
			return
		customer = frappe.get_doc("Customer", self.customer)
		customer.custom_ultima_leitura_do_contador = self.nova_leitura
		customer.save(ignore_permissions=True)  # system update, not a user edit

	def on_cancel(self):
		"""Undo on_submit: give the customer back the reading it had before this one,
		unless a newer submitted reading exists (that one stays the current value)."""
		if not self.customer or self._existe_leitura_posterior():
			return

		customer = frappe.get_doc("Customer", self.customer)
		customer.custom_ultima_leitura_do_contador = cint(self.leitura_previa)
		customer.save(ignore_permissions=True)  # system update, not a user edit

	def _existe_leitura_posterior(self):
		base = {"customer": self.customer, "docstatus": 1, "name": ["!=", self.name]}
		return frappe.db.exists(
			"Leitura De Contador", {**base, "data_da_leitura": [">", self.data_da_leitura]}
		) or frappe.db.exists(
			"Leitura De Contador",
			{**base, "data_da_leitura": self.data_da_leitura, "creation": [">", self.creation]},
		)

	def calcular_leituras(self):
		"""Server-side version of the form logic, so readings created by
		code (e.g. Leitura Em Massa) or imports are calculated too."""
		if self.estimar and not self.valor_a_estimar:
			from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config

			self.valor_a_estimar = cint(get_config().consumo_minimo)
		if self.estimar and self.valor_a_estimar and not self.nova_leitura:
			self.nova_leitura = cint(self.leitura_previa) + cint(self.valor_a_estimar)

		if self.nova_leitura and self.leitura_previa:
			if cint(self.nova_leitura) < cint(self.leitura_previa):
				frappe.throw(_('A "Nova Leitura" deve ser maior ou igual a "Leitura Prévia".'))
			self.diferenca_das_leituras = cint(self.nova_leitura) - cint(self.leitura_previa)
