# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config


class ProcessamentodeFacturas(Document):
	def validate(self):
		if not self.minima_leitura:
			self.minima_leitura = str(get_config().consumo_minimo)
