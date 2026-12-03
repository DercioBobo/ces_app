app_name = "ces_app"
app_title = "Ces App"
app_publisher = "Dércio Bobo"
app_description = "Correntes e Serviços App"
app_email = "38473260+DercioBobo@users.noreply.github.com"
app_license = "mit"

required_apps = ["erpnext"]

# Installation
# ------------

before_install = "ces_app.install.before_install"
after_install = "ces_app.install.after_install"

# Extend ERPNext forms
# --------------------

doctype_js = {
	"Sales Invoice": "public/js/sales_invoice.js",
	"Customer": "public/js/customer.js",
}

# Document Events
# ---------------

doc_events = {
	"Customer": {
		"validate": [
			"ces_app.events.customer.set_endereco_do_cliente",
			"ces_app.clientes.validar_duplicado",
		],
	},
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	"daily": [
		"ces_app.multa.aplicar_multas_vencidas",
		"ces_app.multa.agendar_submissao_facturas_com_multa",
	],
}

# Fixtures
# --------
# Configuration that lives on ERPNext's own DocTypes (fields, form tweaks,
# print formats, reports, permissions). Logic lives in code, not here.
#
# Synced on `install-app` and every `migrate`; records with the same name are
# replaced by the version in ces_app/fixtures. When you change any of these in
# the UI, keep "Module (for export)" = CeS and run:
#     bench --site <site> export-fixtures --app ces_app

_ces = [["module", "=", "CeS"]]

fixtures = [
	{"dt": "Custom Field", "filters": _ces},
	{"dt": "Property Setter", "filters": _ces},
	{"dt": "Print Format", "filters": _ces},
	# Reports built in the UI only; standard reports live in ces/report/
	{"dt": "Report", "filters": [["module", "=", "CeS"], ["is_standard", "=", "No"]]},
	# Roles: CeS Leitor (readings), CeS Faturação (billing), CeS Gestor (everything + settings).
	# Role Profiles are NOT fixtures: saving one locks it and queues a job, so
	# re-importing them on every migrate fails. See ces_app.install.create_role_profiles.
	{"dt": "Role", "filters": [["name", "in", ["CeS Leitor", "CeS Faturação", "CeS Gestor"]]]},
	# Role Permission Manager changes (Custom DocPerm has no module field)
	{
		"dt": "Custom DocPerm",
		"filters": [
			[
				"parent",
				"in",
				[
					"Account",
					"Customer",
					"Impressao de Facturas",
					"Item",
					"Leitura De Contador",
					"Mode of Payment",
					"Motivo De Estimativa",
					"Payment Entry",
					"Processamento de Facturas",
					"Purchase Invoice",
					"Role Permission for Page and Report",
					"Sales Invoice",
					"Supplier",
					"Unidade De Leitura",
					"Workspace",
				],
			]
		],
	},
]
