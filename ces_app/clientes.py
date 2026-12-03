# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""Duplicate customers and customer health ("Saúde dos Clientes" page).

Duplicate detection compares cleaned names: accents, case, numbers ("-1", "2")
and particles (de, da, dos…) removed, repeated words counted once. Words match
when they are spelled almost alike (Velimo/Velemo, Nhaposse/Nhamposse). A pair
is a possible duplicate when every word of the shorter name is in the longer
one (Rosinda Adelino Ameta / Rosinda Adelino Protasio Ameta). The same meter
number, address or phone raises the level; different meter numbers lower it.

Merging moves everything (invoices, payments, readings, ledger) from one
customer to the other with Frappe's rename/merge. It is refused while both have
an invoice for the same reading month, so a customer is never billed twice:
those invoices must be resolved first (draft deleted, unpaid one cancelled).
"""

import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

ROLES_GESTAO = ("CeS Gestor", "System Manager")
IGNORADOS = "Clientes Nao Duplicados"

PARTICULAS = {"de", "da", "do", "das", "dos", "e"}
SEMELHANCA_PALAVRA = 0.8

ALTA, MEDIA, BAIXA = "Alta", "Média", "Baixa"
ORDEM = {ALTA: 0, MEDIA: 1, BAIXA: 2}


# ---------------------------------------------------------------- matching


def palavras(nome):
	"""'Silva Armando Magaia 2 Magaia 2' → ['silva', 'armando', 'magaia']"""
	texto = unicodedata.normalize("NFKD", (nome or "").lower())
	texto = "".join(c for c in texto if not unicodedata.combining(c))
	vistas = []
	for p in re.findall(r"[a-z]+", texto):
		if len(p) > 1 and p not in PARTICULAS and p not in vistas:
			vistas.append(p)
	return vistas


def _parecidas(a, b):
	if a == b:
		return True
	if len(a) <= 3 or len(b) <= 3:
		return False
	return SequenceMatcher(None, a, b).ratio() >= SEMELHANCA_PALAVRA


def comparar_nomes(a, b):
	"""(matched words, words of the shorter name, exact) or None when not similar."""
	if not a or not b:
		return None
	curto, longo = (a, b) if len(a) <= len(b) else (b, a)
	livres = list(longo)
	iguais = 0
	for p in curto:
		par = next((q for q in livres if q == p), None) or next((q for q in livres if _parecidas(p, q)), None)
		if par is None:
			return None  # a word of the shorter name is missing from the longer one
		livres.remove(par)
		iguais += 1
	if iguais < 2:
		return None
	return iguais, len(curto), set(a) == set(b)


def _contador(c):
	return (c.get("custom_numero_do_contador") or "").strip().upper()


def _morada(c):
	partes = [(c.get(k) or "").strip().lower() for k in ("custom_bairro", "custom_rua", "custom_quarteirao", "custom_casa_n")]
	return "|".join(partes) if partes[-1] and any(partes[:-1]) else ""


def _telefone(c):
	t = re.sub(r"\D", "", c.get("custom_telefone") or c.get("mobile_no") or "")
	return t[-9:] if len(t) >= 9 else ""


def avaliar(a, b, pa=None, pb=None):
	"""Level and reasons for two customers, or None when they look different."""
	mesmo_contador = _contador(a) and _contador(a) == _contador(b)
	r = comparar_nomes(pa or palavras(a.customer_name), pb or palavras(b.customer_name))
	if not r and not mesmo_contador:
		return None

	motivos = []
	if r:
		iguais, total, exacto = r
		motivos.append(_("Nomes iguais") if exacto else _("Nomes parecidos"))
		# a two-word name inside a longer one (Maria Cossa / Maria Jose Cossa) is weak on its own
		nivel = ALTA if exacto else (MEDIA if total >= 3 else BAIXA)
	else:
		motivos.append(_("Nomes diferentes"))
		nivel = MEDIA

	reforcos = 0
	if mesmo_contador:
		motivos.append(_("mesmo contador"))
		reforcos += 1
	if _morada(a) and _morada(a) == _morada(b):
		motivos.append(_("mesma morada"))
		reforcos += 1
	if _telefone(a) and _telefone(a) == _telefone(b):
		motivos.append(_("mesmo telefone"))
		reforcos += 1
	if reforcos and r:
		nivel = ALTA
	if _contador(a) and _contador(b) and not mesmo_contador:
		motivos.append(_("contadores diferentes"))
		nivel = {ALTA: MEDIA, MEDIA: BAIXA}.get(nivel, BAIXA)
	return {"nivel": nivel, "motivos": motivos}


# ---------------------------------------------------------------- data

CAMPOS = [
	"name", "customer_name", "disabled", "creation", "mobile_no",
	"custom_numero_do_contador", "custom_unidade_de_leitura", "custom_bairro", "custom_rua",
	"custom_quarteirao", "custom_casa_n", "custom_telefone", "custom_ultima_leitura_do_contador",
]


def _clientes(incluir_desactivados=False):
	filtros = {} if incluir_desactivados else {"disabled": 0}
	return frappe.get_all("Customer", filters=filtros, fields=CAMPOS, order_by="name asc", limit_page_length=0)


def _ignorados():
	return {
		tuple(sorted(p)) for p in frappe.get_all(IGNORADOS, fields=["cliente_a", "cliente_b"], as_list=True)
	}


def encontrar_duplicados(clientes):
	"""All possible duplicate pairs. Only customers sharing at least two words
	(by their first 3 letters) or a meter number are compared."""
	ignorados = _ignorados()
	pal = {c.name: palavras(c.customer_name) for c in clientes}
	por_nome = {c.name: c for c in clientes}

	grupos = defaultdict(set)
	for c in clientes:
		for p in pal[c.name]:
			grupos["n:" + p[:3]].add(c.name)
		if _contador(c):
			grupos["c:" + _contador(c)].add(c.name)

	contagem = defaultdict(int)
	for chave, membros in grupos.items():
		membros = sorted(membros)
		if len(membros) > 400 and chave.startswith("n:"):
			continue  # very common word (e.g. "mar" of Maria): the other words still pair them
		peso = 2 if chave.startswith("c:") else 1
		for i, x in enumerate(membros):
			for y in membros[i + 1:]:
				contagem[(x, y)] += peso

	pares = []
	for (x, y), n in contagem.items():
		if n < 2 or (x, y) in ignorados:
			continue
		r = avaliar(por_nome[x], por_nome[y], pal[x], pal[y])
		if r:
			pares.append({"a": x, "b": y, **r})
	pares.sort(key=lambda p: (ORDEM[p["nivel"]], por_nome[p["a"]].customer_name))
	return pares


def _estatisticas(nomes=None):
	"""Per customer: invoices, billed, owed, payments, last payment, readings, last reading."""
	cond, p = "", {}
	if nomes is not None:
		if not nomes:
			return {}
		cond, p = " AND {campo} IN %(nomes)s", {"nomes": tuple(nomes)}
	est = defaultdict(lambda: frappe._dict(facturas=0, facturado=0, em_divida=0, rascunhos=0, primeira_factura=None,
		pagamentos=0, ultimo_pagamento=None, leituras=0, ultima_leitura=None))
	for r in frappe.db.sql(
		f"""SELECT customer, COUNT(*) n, SUM(grand_total) total, MIN(posting_date) primeira, SUM(docstatus = 0) rascunhos,
			SUM(CASE WHEN docstatus = 0 THEN grand_total ELSE outstanding_amount END) divida
		FROM `tabSales Invoice` WHERE docstatus < 2 AND is_return = 0{cond.format(campo='customer')}
		GROUP BY customer""", p, as_dict=True):
		e = est[r.customer]
		e.facturas, e.facturado, e.em_divida = cint(r.n), flt(r.total), flt(r.divida)
		e.rascunhos, e.primeira_factura = cint(r.rascunhos), r.primeira
	for r in frappe.db.sql(
		f"""SELECT party, COUNT(*) n, MAX(posting_date) ultimo FROM `tabPayment Entry`
		WHERE docstatus = 1 AND party_type = 'Customer' AND payment_type = 'Receive'{cond.format(campo='party')}
		GROUP BY party""", p, as_dict=True):
		est[r.party].pagamentos, est[r.party].ultimo_pagamento = cint(r.n), r.ultimo
	for r in frappe.db.sql(
		f"""SELECT customer, COUNT(*) n, MAX(data_da_leitura) ultima FROM `tabLeitura De Contador`
		WHERE docstatus = 1{cond.format(campo='customer')} GROUP BY customer""", p, as_dict=True):
		est[r.customer].leituras, est[r.customer].ultima_leitura = cint(r.n), r.ultima
	return est


def _ficha(c, est):
	e = est[c.name]
	return {
		"name": c.name,
		"customer_name": c.customer_name,
		"contador": c.custom_numero_do_contador,
		"unidade": c.custom_unidade_de_leitura,
		"morada": ", ".join(x for x in (c.custom_bairro, c.custom_rua, c.custom_quarteirao, c.custom_casa_n) if x),
		"telefone": c.custom_telefone or c.mobile_no,
		"criado": c.creation,
		"disabled": c.disabled,
		**e,
	}


def _verificar_gestao():
	if not set(ROLES_GESTAO) & set(frappe.get_roles()):
		frappe.throw(_("Só o gestor pode fazer esta operação."), frappe.PermissionError)


# ---------------------------------------------------------------- Customer form


@frappe.whitelist()
def possiveis_duplicados(nome, excluir=None, contador=None):
	"""Existing customers that look like this one (Customer form, while typing)."""
	frappe.has_permission("Customer", "read", throw=True)
	novo = frappe._dict(name=excluir or "", customer_name=nome, custom_numero_do_contador=contador)
	pn = palavras(nome)
	if len(pn) < 2 and not contador:
		return []
	cond = ["disabled = 0"]
	valores = {"excluir": excluir or ""}
	ou = []
	for i, p in enumerate(pn):
		ou.append(f"customer_name LIKE %(p{i})s")
		valores[f"p{i}"] = f"%{p[:4]}%"
	if contador:
		ou.append("custom_numero_do_contador = %(contador)s")
		valores["contador"] = contador
	cond.append("(" + " OR ".join(ou) + ")")
	candidatos = frappe.db.sql(
		f"""SELECT {", ".join(CAMPOS)} FROM `tabCustomer` WHERE {" AND ".join(cond)} AND name != %(excluir)s LIMIT 500""",
		valores, as_dict=True,
	)
	saida = []
	for c in candidatos:
		r = avaliar(novo, c, pn)
		if r:
			saida.append({"name": c.name, "customer_name": c.customer_name, "contador": c.custom_numero_do_contador,
				"unidade": c.custom_unidade_de_leitura, **r})
	saida.sort(key=lambda x: ORDEM[x["nivel"]])
	return saida[:8]


def validar_duplicado(doc, method=None):
	"""Customer validate: a new customer whose name is the same as an existing one
	(or with the same meter number) is refused until the user confirms in the form
	that it is another person (field custom_verificado_duplicados)."""
	if not doc.is_new() or doc.get("custom_verificado_duplicados"):
		return
	if frappe.flags.in_import or frappe.flags.in_patch or frappe.flags.in_migrate or frappe.flags.in_install:
		return
	altos = [d for d in possiveis_duplicados(doc.customer_name, doc.name, doc.get("custom_numero_do_contador")) if d["nivel"] == ALTA]
	if not altos:
		return
	lista = "".join(
		f"<li><a href='/app/customer/{d['name']}' target='_blank'>{frappe.utils.escape_html(d['customer_name'])}</a> "
		f"({d['name']}{' · ' + _('contador') + ' ' + frappe.utils.escape_html(d['contador']) if d['contador'] else ''}) — {', '.join(d['motivos'])}</li>"
		for d in altos
	)
	frappe.throw(
		_("Este cliente parece já existir:") + f"<ul>{lista}</ul>"
		+ _('Use o cliente existente. Se for mesmo outra pessoa, abra o formulário completo do cliente e carregue em "É outra pessoa".'),
		title=_("Cliente duplicado?"),
	)


# ---------------------------------------------------------------- health page


@frappe.whitelist()
def get_saude():
	_verificar_gestao()
	clientes = _clientes()
	por_nome = {c.name: c for c in clientes}
	est = _estatisticas()
	hoje = getdate(nowdate())

	pares = encontrar_duplicados(clientes)
	duplicados = [
		{**p, "cliente_a": _ficha(por_nome[p["a"]], est), "cliente_b": _ficha(por_nome[p["b"]], est), "sugestao": _sugestao(p, est)}
		for p in pares
	]
	em_pares = defaultdict(list)
	for p in pares:
		em_pares[p["a"]].append(p["b"])
		em_pares[p["b"]].append(p["a"])

	# billed for more than 45 days and never paid anything
	nunca_pagaram = []
	for c in clientes:
		e = est[c.name]
		if e.facturas and not e.pagamentos and e.primeira_factura and (hoje - getdate(e.primeira_factura)).days > 45:
			f = _ficha(c, est)
			f["duplicado_de"] = [{"name": n, "customer_name": por_nome[n].customer_name} for n in em_pares.get(c.name, [])]
			nunca_pagaram.append(f)
	nunca_pagaram.sort(key=lambda f: -f["em_divida"])

	# no invoices and no readings, created more than 60 days ago
	limite = add_days(hoje, -60)
	sem_movimento = [
		_ficha(c, est) for c in clientes
		if not est[c.name].facturas and not est[c.name].leituras and getdate(c.creation) < limite
	]

	sem_contador = sum(1 for c in clientes if not _contador(c))
	return {
		"duplicados": duplicados,
		"nunca_pagaram": nunca_pagaram,
		"sem_movimento": sem_movimento,
		"resumo": {
			"clientes": len(clientes),
			"duplicados": len(duplicados),
			"duplicados_alta": sum(1 for p in pares if p["nivel"] == ALTA),
			"nunca_pagaram": len(nunca_pagaram),
			"divida_nunca_pagaram": sum(f["em_divida"] for f in nunca_pagaram),
			"sem_movimento": len(sem_movimento),
			"sem_contador": sem_contador,
		},
	}


def _sugestao(par, est):
	"""Which customer to keep: the one with payments, then with more readings/invoices, then the older."""
	a, b = est[par["a"]], est[par["b"]]
	chave = lambda e, nome: (e.pagamentos, e.leituras, e.facturas, -int(re.sub(r"\D", "", nome) or 0))
	return par["a"] if chave(a, par["a"]) >= chave(b, par["b"]) else par["b"]


# ---------------------------------------------------------------- merge


def _mes(data):
	return str(data)[:7] if data else ""


@frappe.whitelist()
def verificar_juncao(origem, destino):
	"""What merging 'origem' into 'destino' would do, and what blocks it."""
	_verificar_gestao()
	if origem == destino:
		frappe.throw(_("Escolha dois clientes diferentes."))

	def facturas(c):
		return frappe.db.sql(
			"""SELECT name, docstatus, posting_date, grand_total, outstanding_amount,
				COALESCE(custom_data_da_ultima_leitura, posting_date) AS data_leitura
			FROM `tabSales Invoice` WHERE customer = %s AND docstatus < 2 AND is_return = 0""",
			c, as_dict=True,
		)

	def leituras(c):
		return frappe.db.sql(
			"""SELECT name, data_da_leitura, nova_leitura FROM `tabLeitura De Contador`
			WHERE customer = %s AND docstatus = 1""", c, as_dict=True,
		)

	fo, fd = facturas(origem), facturas(destino)
	meses_d = defaultdict(list)
	for f in fd:
		meses_d[_mes(f.data_leitura)].append(f)
	conflitos = []
	for f in fo:
		for g in meses_d.get(_mes(f.data_leitura), []):
			conflitos.append({"mes": _mes(f.data_leitura), "origem": _desc_factura(f), "destino": _desc_factura(g)})

	lo, ld = leituras(origem), leituras(destino)
	meses_leit = {_mes(l.data_da_leitura) for l in ld}
	leituras_repetidas = sorted({_mes(l.data_da_leitura) for l in lo} & meses_leit)

	return {
		"origem": origem,
		"destino": destino,
		"facturas_a_mover": len(fo),
		"leituras_a_mover": len(lo),
		"pagamentos_a_mover": frappe.db.count("Payment Entry", {"party_type": "Customer", "party": origem, "docstatus": ["<", 2]}),
		"conflitos": conflitos,
		"leituras_repetidas": leituras_repetidas,
		"pode_juntar": not conflitos,
	}


def _desc_factura(f):
	pago = flt(f.grand_total) - (flt(f.grand_total) if f.docstatus == 0 else flt(f.outstanding_amount))
	return {
		"name": f.name,
		"docstatus": f.docstatus,
		"posting_date": f.posting_date,
		"grand_total": flt(f.grand_total),
		"pago": pago,
		"resolver": _como_resolver(f, pago),
	}


def _como_resolver(f, pago):
	if f.docstatus == 0:
		return "apagar"
	if pago <= 0:
		return "cancelar"
	return None  # paid: must be sorted out by hand (credit note)


@frappe.whitelist()
def anular_factura(factura):
	"""Remove a duplicated invoice found while merging: a draft is deleted, a
	submitted invoice with nothing paid is cancelled. Paid invoices are refused."""
	_verificar_gestao()
	inv = frappe.get_doc("Sales Invoice", factura)
	if inv.docstatus == 0:
		frappe.delete_doc("Sales Invoice", inv.name, ignore_permissions=True)
		return "apagada"
	if inv.docstatus == 1:
		if flt(inv.outstanding_amount) < flt(inv.grand_total):
			frappe.throw(_("A factura {0} já tem pagamentos. Faça uma nota de crédito ou desaloque o pagamento.").format(inv.name))
		inv.flags.ignore_permissions = True
		inv.cancel()
		return "cancelada"
	frappe.throw(_("A factura {0} já está cancelada.").format(inv.name))


@frappe.whitelist()
def juntar(origem, destino):
	"""Merge customer 'origem' into 'destino' (everything moves to 'destino';
	'origem' disappears). Refused while both have an invoice for the same month."""
	_verificar_gestao()
	v = verificar_juncao(origem, destino)
	if not v["pode_juntar"]:
		frappe.throw(_("Os dois clientes têm facturas para os mesmos meses ({0}). Resolva essas facturas antes de juntar.")
			.format(", ".join(sorted({c["mes"] for c in v["conflitos"]}))))

	nome_origem = frappe.db.get_value("Customer", origem, "customer_name")
	contador_origem = frappe.db.get_value("Customer", origem, "custom_numero_do_contador")

	frappe.rename_doc("Customer", origem, destino, merge=True, force=True, ignore_permissions=True, show_alert=False)

	# keep the meter data of the most recent reading
	destino_doc = frappe.get_doc("Customer", destino)
	if not destino_doc.custom_numero_do_contador and contador_origem:
		destino_doc.db_set("custom_numero_do_contador", contador_origem)
	ultima = frappe.db.sql(
		"""SELECT nova_leitura FROM `tabLeitura De Contador` WHERE customer = %s AND docstatus = 1
		ORDER BY data_da_leitura DESC, creation DESC LIMIT 1""", destino,
	)
	if ultima and ultima[0][0] is not None:
		destino_doc.db_set("custom_ultima_leitura_do_contador", ultima[0][0])
	destino_doc.add_comment("Comment", _("Cliente {0} ({1}) juntado a este cliente por {2}.").format(
		nome_origem, origem, frappe.session.user))
	frappe.db.delete(IGNORADOS, {"cliente_a": ["in", [origem]]})
	frappe.db.delete(IGNORADOS, {"cliente_b": ["in", [origem]]})
	return destino


# ---------------------------------------------------------------- other actions


@frappe.whitelist()
def marcar_nao_duplicados(a, b, nota=None):
	_verificar_gestao()
	a, b = sorted([a, b])
	if not frappe.db.exists(IGNORADOS, {"cliente_a": a, "cliente_b": b}):
		frappe.get_doc({"doctype": IGNORADOS, "cliente_a": a, "cliente_b": b, "nota": nota}).insert(ignore_permissions=True)


@frappe.whitelist()
def desactivar(cliente):
	"""Stops billing the customer (Processamento skips disabled customers)."""
	_verificar_gestao()
	frappe.db.set_value("Customer", cliente, "disabled", 1)
	frappe.get_doc("Customer", cliente).add_comment("Comment", _("Desactivado na Saúde dos Clientes."))


@frappe.whitelist()
def apagar(cliente):
	"""Delete a customer that has nothing linked (no invoices, payments, readings…)."""
	_verificar_gestao()
	try:
		frappe.delete_doc("Customer", cliente, ignore_permissions=True)
	except frappe.LinkExistsError:
		frappe.throw(_("O cliente {0} tem documentos associados e não pode ser apagado. Desactive-o.").format(cliente))
