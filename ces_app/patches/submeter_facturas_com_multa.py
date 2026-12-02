"""Clear the backlog of fined draft invoices once (see ces_app.multa).

Fills the missing fine date on old invoices, then queues the submission as a
background job, so the migrate itself stays fast.
"""

from ces_app.multa import agendar_submissao_facturas_com_multa, preencher_datas_de_multa


def execute():
	preencher_datas_de_multa()
	agendar_submissao_facturas_com_multa()
