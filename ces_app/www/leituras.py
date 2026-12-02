# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

import frappe
from frappe import _

from ces_app.leitor import tem_acesso

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/leituras"
		raise frappe.Redirect

	if not tem_acesso():
		frappe.throw(_("Não tem permissão para aceder a esta página."), frappe.PermissionError)

	context.no_cache = 1
	context.title = "Leituras"
