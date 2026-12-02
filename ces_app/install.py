import frappe

# UI scripts whose logic now lives in this app's code.
# They are disabled (not deleted) on install, so they can be re-enabled if needed.
OLD_CLIENT_SCRIPTS = (
	"Calculo de Leituras",
	"Leitura do Contador",
	"Validacoes Leitura",
	"Leitura de Contadores na factura",
	"Aplicar Multa",
	"Processamento de Facturas",
	"Processamento de Clientes",
	"Criar facturas",
	"Submeter Facturas",
	"Impressao de facturas",
	"Leitura Em Massa",
	"Vencimento de Fatura",
)

OLD_SERVER_SCRIPTS = (
	"Adicionar estado no cliente",
	"Adicionar Leitura no Cliente",
	"Endereco no cliente",
	"Leitura Em Massa",
	"Aplicar multa",
	"aplicar_multa_manual",
)


def before_install():
	"""Take ownership of the "CeS" module.

	On the original site, "CeS" was created from the UI as a custom Module Def.
	install-app re-creates every module listed in modules.txt and would fail on
	the duplicate, so the old Module Def row is removed first. Only that single
	row is deleted: DocTypes, reports, scripts and all data are left untouched,
	and the module is re-created immediately afterwards under ces_app.
	"""
	# The app->modules map is cached in Redis. If it was cached before ces_app was
	# added to the bench, install-app syncs none of this app's DocTypes.
	frappe.cache.delete_value(["app_modules", "installed_app_modules"])
	frappe.setup_module_map()

	if frappe.db.exists("Module Def", "CeS") and frappe.db.get_value("Module Def", "CeS", "app_name") != "ces_app":
		frappe.db.delete("Module Def", {"name": "CeS"})


def after_install():
	from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import set_defaults

	set_defaults()
	disable_old_ui_scripts()


def disable_old_ui_scripts():
	"""Prevent logic from running twice (UI script + app code)."""
	for name in OLD_CLIENT_SCRIPTS:
		if frappe.db.exists("Client Script", name):
			frappe.db.set_value("Client Script", name, "enabled", 0)

	for name in OLD_SERVER_SCRIPTS:
		if frappe.db.exists("Server Script", name):
			frappe.db.set_value("Server Script", name, "disabled", 1)

	# A disabled Server Script's scheduled job keeps firing unless it is stopped
	# explicitly (otherwise the daily fine would be applied twice).
	for job in frappe.get_all(
		"Scheduled Job Type", filters={"server_script": ["in", OLD_SERVER_SCRIPTS]}, pluck="name"
	):
		frappe.db.set_value("Scheduled Job Type", job, "stopped", 1)

	frappe.cache.delete_value("server_script_map")
	frappe.clear_cache()
