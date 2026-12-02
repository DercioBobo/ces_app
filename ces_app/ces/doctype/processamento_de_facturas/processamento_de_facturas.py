# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate

from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config
from ces_app import facturacao
from ces_app.impressao import periodo_de


class ProcessamentodeFacturas(Document):
	def validate(self):
		if not cint(self.minima_leitura):
			self.minima_leitura = get_config().consumo_minimo

		if self.data_inicio and self.data_fim and getdate(self.data_inicio) > getdate(self.data_fim):
			frappe.throw(_("A Data de Início não pode ser posterior à Data de Fim."))

		# readings of November bill "Outubro": the month before the readings
		if self.data_inicio and not self.periodo_de_facturacao:
			self.periodo_de_facturacao = periodo_de(self.data_inicio)

	def _validar_periodo(self):
		if not self.data_inicio or not self.data_fim:
			frappe.throw(_("Por favor, selecione a Data de Início e a Data de Fim."))

	# ---------------------------------------------------------- Processar Leituras

	@frappe.whitelist()
	def processar_leituras(self):
		"""Fill the table with the submitted readings of the period (no row limit)."""
		self._validar_periodo()

		filters = {
			"docstatus": 1,
			"data_da_leitura": ["between", [self.data_inicio, self.data_fim]],
		}
		if self.unidade_de_leitura:
			filters["unidade_de_leitura"] = self.unidade_de_leitura

		leituras = frappe.get_all(
			"Leitura De Contador",
			filters=filters,
			fields=["customer", "diferenca_das_leituras", "data_da_leitura"],
			order_by="customer asc, data_da_leitura asc",
		)
		if not leituras:
			frappe.throw(_("Nenhuma leitura válida encontrada para o período selecionado."))

		self.set("leituras_table", [])
		for leitura in leituras:
			if leitura.customer:
				self.append("leituras_table", leitura)
		self.save()

		frappe.msgprint(
			_("Tabela de Leituras preenchida com sucesso. Total de registros: {0}").format(
				len(self.leituras_table)
			)
		)

	# ---------------------------------------------------------- Processar Clientes Sem Facturas

	def _clientes_sem_leitura(self):
		self._validar_periodo()

		com_leitura = set(
			frappe.get_all(
				"Leitura De Contador",
				filters={
					"docstatus": ["!=", 2],
					"data_da_leitura": ["between", [self.data_inicio, self.data_fim]],
				},
				pluck="customer",
			)
		)
		na_tabela = {r.customer for r in self.leituras_table}

		return [
			c
			for c in frappe.get_all("Customer", filters={"disabled": 0}, pluck="name", order_by="name asc")
			if c not in com_leitura and c not in na_tabela
		]

	@frappe.whitelist()
	def contar_clientes_sem_leitura(self):
		return {
			"total": len(self._clientes_sem_leitura()),
			"limite_confirmacao": get_config().limite_confirmacao_clientes,
		}

	@frappe.whitelist()
	def adicionar_clientes_sem_leitura(self):
		clientes = self._clientes_sem_leitura()
		if not clientes:
			frappe.msgprint(_("Todos os clientes já têm leituras registadas ou já estão na tabela."))
			return

		for customer in clientes:
			self.append(
				"leituras_table",
				{"customer": customer, "diferenca_das_leituras": 0, "data_da_leitura": self.data_inicio},
			)
		self.save()
		frappe.msgprint(_("✅ {0} clientes adicionados com leitura = 0.").format(len(clientes)))

	# ---------------------------------------------------------- Criar / Submeter (background)

	@frappe.whitelist()
	def criar_facturas(self):
		if self.docstatus != 1:
			frappe.throw(_("Submeta o Processamento antes de criar as facturas."))
		if not self.leituras_table:
			frappe.throw(_("A tabela de leituras está vazia. Por favor, preencha-a antes de criar faturas."))

		facturacao.enfileirar("criar_facturas", self.name, "ces_app.facturacao.criar_facturas")
		return _("A criação de facturas começou em segundo plano. O resumo vai aparecer aqui quando terminar.")

	# ---------------------------------------------------------- status panel

	@frappe.whitelist()
	def get_estado(self):
		"""Where this billing run is: readings → customers without reading → invoices → printing."""
		from frappe.utils.background_jobs import is_job_enqueued

		minimo = cint(self.minima_leitura) or get_config().consumo_minimo
		linhas = [r for r in self.leituras_table if r.customer]
		existentes = facturacao.chaves_existentes(linhas)
		por_criar = sum(1 for r in linhas if (r.customer, str(r.data_da_leitura)) not in existentes)

		facturas = frappe.get_all(
			"Sales Invoice",
			filters={"custom_processamento_de_facturas": self.name, "docstatus": ["<", 2]},
			fields=["docstatus", "grand_total"],
		) if not self.is_new() else []

		estado = {
			"linhas": len(linhas),
			"abaixo_minimo": sum(1 for r in linhas if cint(r.diferenca_das_leituras) < minimo),
			"minimo": minimo,
			"por_criar": por_criar,
			"ja_facturadas": len(linhas) - por_criar,
			"facturas": len(facturas),
			"facturas_submetidas": sum(1 for f in facturas if f.docstatus == 1),
			"valor": sum(flt(f.grand_total) for f in facturas),
			"a_criar": bool(not self.is_new() and is_job_enqueued(facturacao.job_id("criar_facturas", self.name))),
			"impressao": frappe.db.get_value(
				"Impressao de Facturas", {"processamento_de_facturas": self.name}, "name"
			) if not self.is_new() else None,
			"sem_leitura": None,
		}
		if self.docstatus == 0 and self.data_inicio and self.data_fim:
			estado["sem_leitura"] = len(self._clientes_sem_leitura())
		return estado
