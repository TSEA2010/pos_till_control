import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


TILL_STAMP_DOCTYPES = (
	"POS Opening Shift",
	"POS Closing Shift",
	"Sales Invoice",
	"POS Invoice",
	"Sales Order",
	"Payment Entry",
	"POS Cash Transaction",
	"POS Hold Draft",
)


def _common_till_fields():
	return [
		{
			"fieldname": "custom_pos_till",
			"label": "POS Till",
			"fieldtype": "Link",
			"options": "POS Till",
			"read_only": 1,
			"in_standard_filter": 1,
			"no_copy": 1,
			"allow_on_submit": 0,
		},
		{
			"fieldname": "custom_till_number",
			"label": "Till Number",
			"fieldtype": "Data",
			"fetch_from": "custom_pos_till.till_number",
			"read_only": 1,
			"no_copy": 1,
			"allow_on_submit": 0,
		},
		{
			"fieldname": "custom_pos_cashier",
			"label": "POS Cashier",
			"fieldtype": "Link",
			"options": "User",
			"read_only": 1,
			"in_standard_filter": 1,
			"no_copy": 1,
			"allow_on_submit": 0,
		},
	]


def _invoice_idempotency_fields():
	return [
		{
			"fieldname": "custom_client_request_id",
			"label": "POS Client Request ID",
			"fieldtype": "Data",
			"hidden": 1,
			"read_only": 1,
			"unique": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_offline_id",
			"label": "POS Offline ID",
			"fieldtype": "Data",
			"hidden": 1,
			"read_only": 1,
			"unique": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_device_timestamp",
			"label": "Device Timestamp",
			"fieldtype": "Data",
			"hidden": 1,
			"read_only": 1,
			"no_copy": 1,
		},
		{
			"fieldname": "custom_synced_after_revoked",
			"label": "Synced After Till Revoked",
			"fieldtype": "Check",
			"default": "0",
			"hidden": 1,
			"read_only": 1,
			"no_copy": 1,
		},
	]


def ensure_custom_fields():
	"""Create till-control custom fields on existing DocTypes present on this site."""
	fields_map = {}
	for dt in TILL_STAMP_DOCTYPES:
		if not frappe.db.exists("DocType", dt):
			continue
		dt_fields = list(_common_till_fields())
		if dt in ("Sales Invoice", "POS Invoice"):
			dt_fields.extend(_invoice_idempotency_fields())
		if dt == "POS Closing Shift":
			dt_fields.append(
				{
					"fieldname": "custom_closed_by_supervisor",
					"label": "Closed By Supervisor",
					"fieldtype": "Link",
					"options": "User",
					"read_only": 1,
					"no_copy": 1,
				}
			)
		fields_map[dt] = dt_fields

	if fields_map:
		create_custom_fields(fields_map, update=True)


def after_install():
	ensure_custom_fields()


def after_migrate():
	ensure_custom_fields()
