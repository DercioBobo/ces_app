import json
import os

import frappe

NUMERIC_FIELDTYPES = ("Int", "Check", "Float", "Currency", "Percent")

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

	fill_empty_numeric_columns()

	if frappe.db.exists("Module Def", "CeS") and frappe.db.get_value("Module Def", "CeS", "app_name") != "ces_app":
		frappe.db.delete("Module Def", {"name": "CeS"})


def fill_empty_numeric_columns():
	"""Set NULL / empty values to 0 in numeric columns of tables that already exist.

	The UI-made DocTypes left some numeric columns nullable with NULLs in them.
	App DocTypes use `NOT NULL DEFAULT 0`, and MariaDB refuses that ALTER
	("Data truncated") while NULLs remain. Only NULL/blank values are touched.
	"""
	doctype_dir = frappe.get_app_path("ces_app", "ces", "doctype")

	for folder in sorted(os.listdir(doctype_dir)):
		path = os.path.join(doctype_dir, folder, f"{folder}.json")
		if not os.path.exists(path):
			continue

		with open(path, encoding="utf-8") as f:
			meta = json.load(f)

		if meta.get("issingle") or not frappe.db.table_exists(meta["name"]):
			continue

		columns = set(frappe.db.get_table_columns(meta["name"]))
		for df in meta.get("fields", []):
			fieldname = df.get("fieldname")
			if df.get("fieldtype") in NUMERIC_FIELDTYPES and fieldname in columns:
				frappe.db.sql(
					f"""UPDATE `tab{meta['name']}` SET `{fieldname}` = 0
					WHERE `{fieldname}` IS NULL OR TRIM(CAST(`{fieldname}` AS CHAR)) = ''"""
				)

	frappe.db.commit()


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
