# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config



def estados_validos():
	"""Options of Leitura De Contador's meter state (kept equal to the Customer field)."""
	options = frappe.get_meta("Leitura De Contador").get_field("estado_contador").options or ""
	return {""} | set(options.split("\n"))


class LeituraEmMassa(Document):
	def before_insert(self):
		# was Server Script "Leitura Em Massa" (Before Insert)
		self.criar_leituras()

	def criar_leituras(self):
		if not self.processamento_de_facturas:
			frappe.throw(_("Selecione o Processamento de Facturas."))

		processamento = frappe.get_doc("Processamento de Facturas", self.processamento_de_facturas)
		if not processamento.leituras_table:
			frappe.throw(_("Não existem clientes na tabela de leituras."))

		config = get_config()
		estados = estados_validos()
		data_leitura = self.data_da_leitura or frappe.utils.nowdate()
		contador = 0

		for row in processamento.leituras_table:
			if not row.customer:
				continue

			try:
				customer = frappe.get_doc("Customer", row.customer)
				estado = customer.custom_estado_do_contador
				if estado not in estados:
					estado = ""

				# evita duplicados para a mesma data
				if frappe.db.exists(
					"Leitura De Contador",
					{"customer": row.customer, "docstatus": 0, "data_da_leitura": data_leitura},
				):
					continue

				frappe.get_doc(
					{
						"doctype": "Leitura De Contador",
						"customer": row.customer,
						"numero_do_contador": customer.custom_numero_do_contador or 0,
						"estimar": 1,
						"motivo_de_estimar": config.motivo_estimativa_em_massa,
						"valor_a_estimar": config.estimativa_em_massa,
						"data_da_leitura": data_leitura,
						"utilizador": frappe.session.user,
						"estado_contador": estado,
						"estado_do_contador": estado,
					}
				).insert(ignore_permissions=True)
				contador += 1

			except Exception:
				frappe.log_error(
					title=f"Leitura Em Massa - erro no cliente {row.customer}",
					message=frappe.get_traceback(),
				)

		frappe.msgprint(_("{0} leituras criadas com sucesso.").format(contador))
