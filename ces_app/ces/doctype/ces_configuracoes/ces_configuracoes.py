# Copyright (c) 2026, Dércio Bobo and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model import no_value_fields
from frappe.model.document import Document
from frappe.utils import cast, flt

DOCTYPE = "CeS Configuracoes"


class CeSConfiguracoes(Document):
	def validate(self):
		for fieldname in ("percentagem_multa", "taxa_iva"):
			if not 0 <= flt(self.get(fieldname)) <= 100:
				frappe.throw(_("{0} deve estar entre 0 e 100.").format(self.meta.get_label(fieldname)))

		for df in self.meta.fields:
			if df.fieldtype in ("Int", "Currency") and flt(self.get(df.fieldname)) < 0:
				frappe.throw(_("{0} não pode ser negativo.").format(df.label))


def get_config() -> frappe._dict:
	"""All CeS settings, falling back to the field defaults defined in the DocType
	when a value has never been saved."""
	# raw stored values: a loaded Single doc turns unsaved Int/Check fields into 0,
	# which would hide the fallback to the defaults
	stored = frappe.db.get_singles_dict(DOCTYPE)
	config = frappe._dict()

	for df in frappe.get_meta(DOCTYPE).fields:
		if df.fieldtype in no_value_fields:
			continue
		value = stored.get(df.fieldname)
		if value in (None, "") and df.default is not None:
			value = df.default
		config[df.fieldname] = cast(df.fieldtype, value)

	return config


@frappe.whitelist()
def get_configuracoes():
	"""Settings for the form scripts (Sales Invoice, Processamento, Leituras)."""
	return get_config()


def set_defaults():
	"""Store the default values so they show on the settings page (used on install)."""
	stored = frappe.db.get_singles_dict(DOCTYPE)
	doc = frappe.get_single(DOCTYPE)
	for df in doc.meta.fields:
		if df.fieldtype not in no_value_fields and df.default is not None and stored.get(df.fieldname) in (None, ""):
			doc.set(df.fieldname, cast(df.fieldtype, df.default))

	# Items / accounts may not exist yet on a brand-new site
	doc.flags.ignore_links = True
	doc.flags.ignore_mandatory = True
	doc.save(ignore_permissions=True)
