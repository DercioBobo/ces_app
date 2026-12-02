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


TEXT_COLUMN_TYPES = ("char", "varchar", "tinytext", "text", "mediumtext", "longtext")
NUMBER_PATTERN = "^-?[0-9]+([.][0-9]+)?$"


def fill_empty_numeric_columns():
	"""Make existing data fit the app's numeric columns before the schema sync.

	- NULL / blank values become 0 (UI-made DocTypes left nullable numeric
	  columns; `NOT NULL DEFAULT 0` fails with "Data truncated" while NULLs remain).
	- Fields that change from text to a number: values that are not a number are
	  saved in a comment on the document (and the Error Log) and become 0;
	  decimals are rounded for Int fields.
	Real numbers are never changed.
	"""
	doctype_dir = frappe.get_app_path("ces_app", "ces", "doctype")
	changed = []

	for folder in sorted(os.listdir(doctype_dir)):
		path = os.path.join(doctype_dir, folder, f"{folder}.json")
		if not os.path.exists(path):
			continue

		with open(path, encoding="utf-8") as f:
			meta = json.load(f)

		doctype = meta["name"]
		if meta.get("issingle") or not frappe.db.table_exists(doctype, cached=False):
			continue

		table = f"tab{doctype}"
		columns = set(frappe.db.get_table_columns(doctype))

		for df in meta.get("fields", []):
			fieldname, fieldtype = df.get("fieldname"), df.get("fieldtype")
			if fieldtype not in NUMERIC_FIELDTYPES or fieldname not in columns:
				continue

			col = f"`{fieldname}`"
			data_type = frappe.db.sql(
				"""SELECT DATA_TYPE FROM information_schema.COLUMNS
				WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s""",
				(table, fieldname),
			)[0][0].lower()

			if data_type in TEXT_COLUMN_TYPES:
				frappe.db.sql(f"UPDATE `{table}` SET {col} = TRIM({col}) WHERE {col} IS NOT NULL")
				invalid = frappe.db.sql(
					f"""SELECT name, {col} FROM `{table}`
					WHERE {col} IS NOT NULL AND {col} != '' AND {col} NOT REGEXP %s""",
					NUMBER_PATTERN,
				)
				for name, value in invalid:
					changed.append(f"{doctype} {name}: {fieldname} = {value!r} -> 0")
					if not meta.get("istable"):
						frappe.get_doc(
							{
								"doctype": "Comment",
								"comment_type": "Info",
								"reference_doctype": doctype,
								"reference_name": name,
								"content": f"Valor antigo de {df.get('label') or fieldname}: {value} "
								"(não numérico, substituído por 0 na conversão do campo)",
							}
						).insert(ignore_permissions=True)
					frappe.db.sql(f"UPDATE `{table}` SET {col} = '0' WHERE name = %s", name)

				if fieldtype in ("Int", "Check"):
					frappe.db.sql(f"UPDATE `{table}` SET {col} = ROUND({col}) WHERE {col} LIKE '%%.%%'")

			frappe.db.sql(
				f"UPDATE `{table}` SET {col} = 0 WHERE {col} IS NULL OR TRIM(CAST({col} AS CHAR)) = ''"
			)

	if changed:
		frappe.log_error(
			title="ces_app: valores não numéricos substituídos por 0",
			message="\n".join(changed),
		)

	frappe.db.commit()


def after_install():
	from ces_app.ces.doctype.ces_configuracoes.ces_configuracoes import set_defaults

	set_defaults()
	create_role_profiles()
	disable_old_ui_scripts()


# Role Profiles bundle the CeS roles with the ERPNext roles each job needs.
ROLE_PROFILES = {
	"CeS Leitor": ["CeS Leitor"],
	"CeS Faturação": ["CeS Faturação", "Accounts User"],
	"CeS Gestor": ["CeS Gestor", "CeS Faturação", "CeS Leitor", "Accounts User"],
}


def create_role_profiles():
	"""Create the CeS Role Profiles once, only if missing; existing ones are never touched.

	Written directly (db_insert) on purpose: saving a Role Profile normally locks it
	and queues a background job, which made fixture re-imports fail on migrate.
	Nobody has these profiles yet when they are created, so that job has nothing to do.
	"""
	for name, roles in ROLE_PROFILES.items():
		if frappe.db.exists("Role Profile", name):
			continue
		profile = frappe.new_doc("Role Profile")
		profile.role_profile = name
		profile.name = name
		for role in roles:
			if frappe.db.exists("Role", role):
				profile.append("roles", {"role": role})
		profile.db_insert()
		for row in profile.roles:
			row.db_insert()

	frappe.db.commit()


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
