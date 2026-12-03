# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

# Pairs of customers with similar names confirmed as different people, so the
# "Saúde dos Clientes" page stops showing them as possible duplicates.

from frappe.model.document import Document


class ClientesNaoDuplicados(Document):
	def validate(self):
		if self.cliente_a and self.cliente_b and self.cliente_a > self.cliente_b:
			self.cliente_a, self.cliente_b = self.cliente_b, self.cliente_a
