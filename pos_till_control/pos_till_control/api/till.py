import json
import frappe
from frappe import _
from frappe.utils import now_datetime

from pos_till_control.pos_till_control.till_service import (
	generate_device_token,
	get_allowed_profiles_for_till,
	get_open_shift_for_cashier,
	get_open_shift_for_till,
	get_token_from_request,
	hash_token,
	is_supervisor,
	require_supervisor,
	resolve_till_from_token,
)


@frappe.whitelist()
def get_till_context():
	"""Return registration & open-shift status for the calling terminal."""
	token = get_token_from_request()
	if not token:
		return {
			"registered": False,
			"reason": "missing_token",
			"can_register": is_supervisor(),
		}

	token_hash = hash_token(token)
	till_name = frappe.db.get_value("POS Till", {"device_token_hash": token_hash}, "name")
	if not till_name:
		return {
			"registered": False,
			"reason": "revoked_or_invalid",
			"can_register": is_supervisor(),
		}

	till = frappe.get_doc("POS Till", till_name)
	open_shift = get_open_shift_for_till(till.name)
	cashier_shift = get_open_shift_for_cashier(frappe.session.user)

	return {
		"registered": True,
		"till_code": till.till_code,
		"till_number": till.till_number,
		"cost_center": till.cost_center,
		"company": till.company,
		"pos_profile": open_shift.pos_profile if open_shift else till.pos_profile,
		"allowed_pos_profiles": get_allowed_profiles_for_till(till, only_enabled=True),
		"disabled": bool(till.disabled),
		"token_version": till.token_version,
		"can_register": is_supervisor(),
		"is_supervisor": is_supervisor(),
		"open_shift": open_shift,
		"cashier_open_shift": cashier_shift,
	}


@frappe.whitelist()
def list_registerable_tills():
	"""Supervisor-only list of active POS Tills for terminal registration."""
	require_supervisor()
	return frappe.get_all(
		"POS Till",
		filters={"disabled": 0},
		fields=[
			"name",
			"till_code",
			"till_number",
			"cost_center",
			"company",
			"pos_profile",
			"registered_at",
			"registered_by",
		],
		order_by="cost_center asc, till_number asc",
	)


@frappe.whitelist(methods=["POST"])
def register_till_device(till_code, force=0):
	"""Bind this browser to a POS Till. Issues a random token once and stores only its SHA-256 hash."""
	require_supervisor()

	if not till_code or not frappe.db.exists("POS Till", till_code):
		frappe.throw(_("POS Till {0} does not exist.").format(till_code))

	frappe.db.sql("SELECT name FROM `tabPOS Till` WHERE name = %s FOR UPDATE", (till_code,))
	till = frappe.get_doc("POS Till", till_code)
	if till.disabled:
		frappe.throw(_("POS Till {0} is disabled and cannot be registered.").format(till_code))

	open_shift = get_open_shift_for_till(till.name)
	if open_shift and not frappe.utils.cint(force):
		frappe.throw(
			_("POS Till {0} currently has an open shift ({1} by {2}). Close the shift first or pass force=1 to re-register.").format(
				till.till_code, open_shift.name, open_shift.user
			)
		)

	plaintext_token, token_hash = generate_device_token()
	new_version = (till.token_version or 0) + 1

	frappe.db.set_value(
		"POS Till",
		till.name,
		{
			"device_token_hash": token_hash,
			"token_version": new_version,
			"registered_by": frappe.session.user,
			"registered_at": now_datetime(),
		},
	)

	till.add_comment(
		"Info",
		_("Terminal registered by {0} (token version {1}, force={2}).").format(
			frappe.session.user, new_version, frappe.utils.cint(force)
		),
	)

	return {
		"ok": True,
		"token": plaintext_token,
		"till_code": till.till_code,
		"till_number": till.till_number,
		"cost_center": till.cost_center,
		"company": till.company,
		"pos_profile": till.pos_profile,
		"token_version": new_version,
	}


@frappe.whitelist()
def get_open_till_shift(till_code=None):
	"""Return the active open shift on this registered till (even if opened by another cashier)."""
	till = resolve_till_from_token(allow_disabled=True)
	if till_code and till_code != till.name:
		frappe.throw(_("Requested till does not match this registered terminal."), frappe.PermissionError)
	return get_open_shift_for_till(till.name)


@frappe.whitelist(methods=["POST"])
def sync_quarantined_offline_invoice(data):
	"""Supervisor-approved sync for offline sales queued before a till was disabled or re-registered."""
	require_supervisor()
	payload = json.loads(data) if isinstance(data, str) else (data or {})
	inv_data = payload.get("invoice") if isinstance(payload, dict) and "invoice" in payload else payload
	if not isinstance(inv_data, dict):
		frappe.throw(_("Invalid invoice payload."))

	till_code = inv_data.get("custom_pos_till") or inv_data.get("till_code")
	if not till_code or not frappe.db.exists("POS Till", till_code):
		frappe.throw(_("Valid custom_pos_till is required for quarantined offline sync."))

	frappe.flags.in_pos_api = True
	frappe.flags.till_sync_override = True
	try:
		inv_data["custom_synced_after_revoked"] = 1
		from pos_till_control.pos_till_control.overrides import submit_invoice

		return submit_invoice(invoice=json.dumps(inv_data, default=str), data=json.dumps({}))
	finally:
		frappe.flags.in_pos_api = False
		frappe.flags.till_sync_override = False
