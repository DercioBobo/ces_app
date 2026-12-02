# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

"""API for the meter readers' mobile page (/leituras).

Readers are Website Users (role "CeS Leitor", no desk access). Every method
checks the role first and only exposes what the page needs; records are then
written with ignore_permissions, so readers need no other permissions.

Which reading units a reader may see is set by the gestor in "Leitor de Contador"
(one record per reader). CeS Gestor / System Manager always see every unit.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_first_day, get_fullname, nowdate

from ces_app.alertas import media_consumo
from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import get_config

LEITURA = "Leitura De Contador"
ROLES_PERMITIDOS = {"CeS Leitor", "CeS Gestor", "System Manager"}
ROLES_VEEM_TUDO = {"CeS Gestor", "System Manager"}
LEITOR = "Leitor de Contador"

CAMPOS_CLIENTE = [
	"name",
	"customer_name as nome",
	"custom_numero_do_contador as numero_contador",
	"custom_conta_contrato as conta_contrato",
	"custom_endereco_do_cliente as endereco",
	"custom_unidade_de_leitura as unidade",
	"custom_estado_do_contador as estado",
	"custom_ultima_leitura_do_contador as ultima_leitura",
	"custom_telefone as telefone",
]
CAMPOS_PESQUISA = (
	"name",
	"customer_name",
	"custom_numero_do_contador",
	"custom_conta_contrato",
	"custom_telefone",
	"custom_endereco_do_cliente",
)
ORDEM_ROTA = "custom_bairro asc, custom_rua asc, custom_quarteirao asc, custom_casa_n asc, customer_name asc"


# ------------------------------------------------------------------ access


def tem_acesso(user=None):
	user = user or frappe.session.user
	return user != "Guest" and bool(ROLES_PERMITIDOS & set(frappe.get_roles(user)))


def _verificar_acesso():
	if not tem_acesso():
		frappe.throw(_("Não tem permissão para registar leituras."), frappe.PermissionError)
	leitor = _leitor()
	if leitor and not leitor.ativo:
		frappe.throw(_("A sua conta de leitor está desativada. Fale com o gestor."), frappe.PermissionError)


def _leitor():
	return frappe.db.get_value(
		LEITOR, {"utilizador": frappe.session.user}, ["name", "ativo", "ver_todas"], as_dict=True
	)


def _unidades_permitidas():
	"""None = every unit; otherwise the list of units this reader may see (may be empty)."""
	if ROLES_VEEM_TUDO & set(frappe.get_roles()):
		return None
	leitor = _leitor()
	if not leitor:
		return []
	if leitor.ver_todas:
		return None
	return frappe.get_all(
		"Leitor Unidade",
		filters={"parent": leitor.name, "parenttype": LEITOR, "parentfield": "unidades"},
		pluck="unidade_de_leitura",
		order_by="idx asc",
	)


def _filtro_unidade(filters, unidade=None):
	"""Restrict a Customer filter to the reader's units. Returns False when nothing is allowed."""
	permitidas = _unidades_permitidas()
	if unidade:
		if permitidas is not None and unidade not in permitidas:
			frappe.throw(_("Não tem acesso à unidade de leitura {0}.").format(unidade), frappe.PermissionError)
		filters["custom_unidade_de_leitura"] = unidade
	elif permitidas is not None:
		if not permitidas:
			return False
		filters["custom_unidade_de_leitura"] = ["in", permitidas]
	return True


def _verificar_cliente(unidade_do_cliente):
	permitidas = _unidades_permitidas()
	if permitidas is not None and unidade_do_cliente not in permitidas:
		frappe.throw(_("Este cliente não pertence às suas unidades de leitura."), frappe.PermissionError)


def _inicio_periodo():
	"""Readings count as "done" for the current month."""
	return get_first_day(nowdate())


def _clientes_lidos(clientes):
	if not clientes:
		return set()
	return set(
		frappe.get_all(
			LEITURA,
			filters={
				"customer": ["in", list(clientes)],
				"docstatus": 1,
				"data_da_leitura": [">=", _inicio_periodo()],
			},
			pluck="customer",
		)
	)


def _estados():
	options = frappe.get_meta(LEITURA).get_field("estado_contador").options or ""
	return [o for o in options.split("\n") if o]


# ------------------------------------------------------------------ read


@frappe.whitelist()
def get_contexto():
	_verificar_acesso()
	config = get_config()
	permitidas = _unidades_permitidas()
	todas = frappe.get_all("Unidade De Leitura", pluck="name", order_by="name asc")
	return {
		"utilizador": get_fullname(frappe.session.user),
		"unidades": todas if permitidas is None else [u for u in todas if u in permitidas],
		"ver_todas": permitidas is None,
		"motivos": frappe.get_all("Motivo De Estimativa", pluck="name", order_by="name asc"),
		"estados": _estados(),
		"estimativa_padrao": config.estimativa_em_massa,
		"motivo_padrao": config.motivo_estimativa_em_massa,
		"dias_verificacao": config.dias_verificacao_leitura,
		"fator_consumo_alto": config.fator_consumo_alto or 3,
		"consumo_minimo_alerta": config.consumo_minimo_alerta,
		"lidas_hoje": _contar_minhas_hoje(),
	}


@frappe.whitelist()
def procurar_clientes(texto=None, unidade=None):
	"""Search by name, code, meter number, contract, phone or address."""
	_verificar_acesso()
	texto = (texto or "").strip()
	if len(texto) < 2:
		return []

	filters = {"disabled": 0}
	if not _filtro_unidade(filters, unidade):
		return []

	clientes = frappe.get_all(
		"Customer",
		filters=filters,
		or_filters=[[campo, "like", f"%{texto}%"] for campo in CAMPOS_PESQUISA],
		fields=CAMPOS_CLIENTE,
		order_by="customer_name asc",
		limit=25,
	)
	lidos = _clientes_lidos(c.name for c in clientes)
	for c in clientes:
		c.lido = c.name in lidos
	return clientes


@frappe.whitelist()
def clientes_pendentes(unidade):
	"""Customers of a reading unit without a submitted reading this month, in route order."""
	_verificar_acesso()
	if not unidade:
		return {"total": 0, "lidos": 0, "clientes": []}

	filters = {"disabled": 0}
	_filtro_unidade(filters, unidade)
	clientes = frappe.get_all(
		"Customer",
		filters=filters,
		fields=CAMPOS_CLIENTE,
		order_by=ORDEM_ROTA,
	)
	lidos = _clientes_lidos(c.name for c in clientes)
	pendentes = [c for c in clientes if c.name not in lidos]
	return {"total": len(clientes), "lidos": len(lidos), "clientes": pendentes}


@frappe.whitelist()
def get_cliente(customer):
	_verificar_acesso()
	cliente = frappe.get_all("Customer", filters={"name": customer, "disabled": 0}, fields=CAMPOS_CLIENTE)
	if not cliente:
		frappe.throw(_("Cliente não encontrado."))
	cliente = cliente[0]
	_verificar_cliente(cliente.unidade)
	cliente.ultima_leitura = cint(cliente.ultima_leitura)

	historico = frappe.get_all(
		LEITURA,
		filters={"customer": customer, "docstatus": 1},
		fields=["name", "data_da_leitura", "nova_leitura", "diferenca_das_leituras", "estimar"],
		order_by="data_da_leitura desc, creation desc",
		limit=4,
	)
	cliente.media_consumo = media_consumo(historico)
	cliente.historico = historico

	dias = get_config().dias_verificacao_leitura
	cliente.leitura_recente = next(
		(h for h in historico if str(h.data_da_leitura) >= str(add_days(nowdate(), -dias))), None
	)
	cliente.lido = bool(_clientes_lidos([customer]))
	return cliente


def _contar_minhas_hoje():
	return frappe.db.count(
		LEITURA,
		{"utilizador": frappe.session.user, "docstatus": 1, "data_da_leitura": nowdate()},
	)


@frappe.whitelist()
def minhas_leituras_hoje():
	_verificar_acesso()
	leituras = frappe.get_all(
		LEITURA,
		filters={"utilizador": frappe.session.user, "docstatus": 1, "data_da_leitura": nowdate()},
		fields=["name", "customer", "nova_leitura", "diferenca_das_leituras", "estimar", "creation"],
		order_by="creation desc",
	)
	nomes = dict(
		frappe.get_all(
			"Customer",
			filters={"name": ["in", [l.customer for l in leituras] or [""]]},
			fields=["name", "customer_name"],
			as_list=True,
		)
	)
	for l in leituras:
		l.nome = nomes.get(l.customer, l.customer)
	return leituras


# ------------------------------------------------------------------ write


@frappe.whitelist(methods=["POST"])
def registar_leitura(
	customer,
	nova_leitura=None,
	estado=None,
	estimar=0,
	motivo=None,
	valor_a_estimar=None,
	confirmar=0,
):
	"""Create (or complete the draft of) today's reading and submit it.

	Returns {"requer_confirmacao": 1, "mensagem": ...} instead of saving when the
	customer already has a submitted reading in the last N days and `confirmar`
	is not set.
	"""
	_verificar_acesso()
	estimar = cint(estimar)

	cliente = frappe.db.get_value(
		"Customer",
		{"name": customer, "disabled": 0},
		["name", "custom_ultima_leitura_do_contador", "custom_unidade_de_leitura"],
		as_dict=True,
	)
	if not cliente:
		frappe.throw(_("Cliente não encontrado."))
	_verificar_cliente(cliente.custom_unidade_de_leitura)

	if estado and estado not in _estados():
		frappe.throw(_("Estado do contador inválido."))

	if not estimar and (nova_leitura is None or str(nova_leitura).strip() == ""):
		frappe.throw(_("Indique a leitura do contador."))

	config = get_config()
	hoje = nowdate()

	recente = frappe.get_all(
		LEITURA,
		filters={
			"customer": customer,
			"docstatus": 1,
			"data_da_leitura": ["between", [add_days(hoje, -config.dias_verificacao_leitura), hoje]],
		},
		fields=["name", "data_da_leitura"],
		limit=1,
	)
	if recente and not cint(confirmar):
		return {
			"requer_confirmacao": 1,
			"mensagem": _("Este cliente já tem uma leitura em {0} ({1}). Registar outra?").format(
				frappe.utils.formatdate(recente[0].data_da_leitura), recente[0].name
			),
		}

	leitura_previa = cint(cliente.custom_ultima_leitura_do_contador)
	if estimar:
		valor = cint(valor_a_estimar) if valor_a_estimar not in (None, "") else cint(config.estimativa_em_massa)
		nova = leitura_previa + valor
	else:
		valor = 0
		nova = cint(nova_leitura)
		if nova < leitura_previa:
			frappe.throw(
				_("A leitura ({0}) é menor que a última leitura ({1}). Verifique o número.").format(
					nova, leitura_previa
				)
			)

	# Complete a draft (e.g. from Leitura Em Massa) instead of creating a duplicate
	rascunho = frappe.get_all(
		LEITURA,
		filters={"customer": customer, "docstatus": 0, "data_da_leitura": [">=", _inicio_periodo()]},
		pluck="name",
		order_by="creation desc",
		limit=1,
	)
	doc = frappe.get_doc(LEITURA, rascunho[0]) if rascunho else frappe.new_doc(LEITURA)
	doc.update(
		{
			"customer": customer,
			"data_da_leitura": hoje,
			"utilizador": frappe.session.user,
			"leitura_previa": leitura_previa,
			"unidade_de_leitura": cliente.custom_unidade_de_leitura,
			"estado_contador": estado or doc.estado_contador or "",
			"estado_do_contador": estado or doc.estado_do_contador or "",
			"estimar": estimar,
			"motivo_de_estimar": (motivo or config.motivo_estimativa_em_massa) if estimar else None,
			"valor_a_estimar": valor,
			"nova_leitura": nova,
			"diferenca_das_leituras": nova - leitura_previa,
		}
	)
	doc.flags.ignore_permissions = True
	doc.save()
	doc.submit()

	return {
		"name": doc.name,
		"cliente": customer,
		"leitura_previa": leitura_previa,
		"nova_leitura": nova,
		"consumo": nova - leitura_previa,
		"estimada": estimar,
		"lidas_hoje": _contar_minhas_hoje(),
	}
