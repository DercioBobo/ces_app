# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt


def set_endereco_do_cliente(doc, method=None):
	"""was Server Script "Endereco no cliente" (Customer, Before Save)"""
	partes = []

	if doc.custom_area_operacional:
		partes.append(doc.custom_area_operacional)

	if doc.custom_bairro or doc.custom_rua:
		partes.append(", ".join(p for p in (doc.custom_bairro, doc.custom_rua) if p))

	if doc.custom_quarteirao or doc.custom_casa_n:
		partes.append(", ".join(p for p in (doc.custom_quarteirao, doc.custom_casa_n) if p))

	doc.custom_endereco_do_cliente = "\n".join(partes)
