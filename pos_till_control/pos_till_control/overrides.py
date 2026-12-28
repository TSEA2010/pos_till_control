import importlib
import json
import frappe
from frappe import _
from frappe.utils import get_datetime, nowdate, nowtime

from pos_till_control.pos_till_control.till_service import (
	assert_shift_not_stale,
	find_existing_invoice,
	get_allowed_profiles_for_till,
	get_open_shift_for_cashier,
	get_open_shift_for_till,
	is_supervisor,
	lock_till_and_user,
	resolve_shift_profile,
	resolve_till_from_token,
	stamp_till_fields,
)


def _load_attr(dotted_path: str):
	mod_path, attr = dotted_path.rsplit(".", 1)
	return getattr(importlib.import_module(mod_path), attr)


def _call_delegate(primary_path: str, fallback_path: str | None = None, *args, **kwargs):
	"""Call pos_addons handler if installed, otherwise fall back to pos_next core."""
	for path in (primary_path, fallback_path):
		if not path:
			continue
		try:
			fn = _load_attr(path)
			return fn(*args, **kwargs)
		except ImportError:
			continue
	frappe.throw(_("Required POS handler not found ({0}).").format(primary_path))


# ---------------------------------------------------------------------------
# Shift & Profile overrides
# ---------------------------------------------------------------------------

@frappe.whitelist()
def get_opening_dialog_data():
	till = resolve_till_from_token(allow_disabled=False)
	allowed = set(get_allowed_profiles_for_till(till, only_enabled=True))
	data = _call_delegate("pos_next.api.shifts.get_opening_dialog_data")
	if isinstance(data, dict):
		data["pos_profiles_data"] = [p for p in data.get("pos_profiles_data", []) if p.get("name") in allowed]
		companies = {p.get("company") for p in data["pos_profiles_data"]}
		data["companies"] = [c for c in data.get("companies", []) if c.get("name") in companies]
		data["payments_method"] = [m for m in data.get("payments_method", []) if m.get("parent") in allowed]
		data["pos_till"] = till.name
	return data


@frappe.whitelist()
def get_pos_profiles():
	till = resolve_till_from_token(allow_disabled=False)
	allowed = set(get_allowed_profiles_for_till(till, only_enabled=True))
	result = _call_delegate("pos_next.api.pos_profile.get_pos_profiles")
	if isinstance(result, list):
		return [r for r in result if (r.get("name") if isinstance(r, dict) else r) in allowed]
	return result


@frappe.whitelist()
def check_opening_shift(user=None):
	till = resolve_till_from_token(allow_disabled=True)
	open_shift = get_open_shift_for_till(till.name)
	if not open_shift:
		return None
	active_profile = open_shift.pos_profile or till.pos_profile
	return {
		"pos_opening_shift": frappe.get_doc("POS Opening Shift", open_shift.name),
		"pos_profile": frappe.get_doc("POS Profile", active_profile),
		"company": frappe.get_doc("Company", till.company),
		"pos_till": till.as_dict(),
		"server_now": str(get_datetime()),
	}


@frappe.whitelist()
def create_opening_shift(pos_profile=None, company=None, balance_details=None):
	till = resolve_till_from_token(allow_disabled=False)
	cashier = frappe.session.user
	frappe.flags.in_pos_api = True
	try:
		lock_till_and_user(till.name, cashier)

		existing_till = get_open_shift_for_till(till.name)
		if existing_till:
			frappe.throw(
				_("POS Till {0} already has an open shift: {1} (by {2}).").format(
					till.till_code, existing_till.name, existing_till.user
				)
			)

		existing_cashier = get_open_shift_for_cashier(cashier)
		if existing_cashier:
			frappe.throw(
				_("Cashier {0} already has an open shift: {1}.").format(cashier, existing_cashier.name)
			)

		chosen_profile = resolve_shift_profile(till, requested_profile=pos_profile)
		parsed_balance = json.loads(balance_details) if isinstance(balance_details, str) else (balance_details or [])
		doc = frappe.get_doc(
			{
				"doctype": "POS Opening Shift",
				"period_start_date": get_datetime(),
				"posting_date": nowdate(),
				"posting_time": nowtime(),
				"user": cashier,
				"pos_profile": chosen_profile,
				"company": till.company,
				"status": "Open",
			}
		)
		doc.set(
			"balance_details",
			[
				{"mode_of_payment": d.get("mode_of_payment"), "amount": d.get("opening_amount", 0)}
				for d in parsed_balance
			],
		)
		stamp_till_fields(doc, till, cashier=cashier, active_profile=chosen_profile)
		doc.insert(ignore_permissions=True)
		doc.submit()

		return {
			"pos_opening_shift": doc.as_dict(),
			"pos_profile": frappe.get_doc("POS Profile", chosen_profile),
			"company": frappe.get_doc("Company", till.company),
			"pos_till": till.as_dict(),
		}
	finally:
		frappe.flags.in_pos_api = False


@frappe.whitelist()
def get_closing_shift_data(opening_shift):
	till = resolve_till_from_token(allow_disabled=True)
	shift_till = frappe.db.get_value("POS Opening Shift", opening_shift, "custom_pos_till") if frappe.db.has_column("POS Opening Shift", "custom_pos_till") else None
	if shift_till and shift_till != till.name:
		frappe.throw(_("You cannot close a shift belonging to POS Till {0}.").format(shift_till), frappe.PermissionError)
	return _call_delegate(
		"pos_addons.pos_next_patch.api.shifts.get_closing_shift_data",
		"pos_next.api.shifts.get_closing_shift_data",
		opening_shift,
	)


@frappe.whitelist()
def submit_closing_shift(closing_shift):
	till = resolve_till_from_token(allow_disabled=True)
	frappe.flags.in_pos_api = True
	try:
		payload = json.loads(closing_shift) if isinstance(closing_shift, str) else (closing_shift or {})
		if isinstance(payload, dict):
			open_doc = (
				frappe.db.get_value(
					"POS Opening Shift",
					payload.get("pos_opening_shift"),
					["pos_profile", "posting_date"],
					as_dict=True,
				)
				if payload.get("pos_opening_shift")
				else None
			)
			payload["pos_profile"] = (open_doc.get("pos_profile") if open_doc else None) or till.pos_profile
			if open_doc and open_doc.get("posting_date"):
				payload["posting_date"] = str(open_doc.posting_date)
			payload["custom_pos_till"] = till.name
			closing_shift = json.dumps(payload, default=str)
		return _call_delegate(
			"pos_addons.pos_next_patch.api.shifts.submit_closing_shift",
			"pos_next.api.shifts.submit_closing_shift",
			closing_shift,
		)
	finally:
		frappe.flags.in_pos_api = False


# ---------------------------------------------------------------------------
# Invoice, Deposit & Cash Movement overrides
# ---------------------------------------------------------------------------

def _inject_till_into_invoice_payload(raw_data, till, open_shift):
	obj = json.loads(raw_data) if isinstance(raw_data, str) else (raw_data or {})
	if not isinstance(obj, dict):
		return raw_data, None, None, None
	inv = obj.get("invoice") if "invoice" in obj and isinstance(obj["invoice"], dict) else obj
	inv["pos_profile"] = (open_shift.pos_profile if open_shift else None) or till.pos_profile
	inv["company"] = till.company
	inv["custom_pos_till"] = till.name
	inv["custom_till_number"] = till.till_number
	inv["custom_pos_cashier"] = frappe.session.user
	if open_shift:
		inv["posa_pos_opening_shift"] = open_shift.name
	# Never trust client clock for posting_date if online
	if not inv.get("offline_id"):
		inv["posting_date"] = nowdate()
		inv["posting_time"] = nowtime()
	doctype = inv.get("doctype", "Sales Invoice")
	req_id = inv.get("custom_client_request_id") or inv.get("client_request_id")
	off_id = inv.get("custom_offline_id") or inv.get("offline_id")
	if req_id:
		inv["custom_client_request_id"] = req_id
	if off_id:
		inv["custom_offline_id"] = off_id
	return json.dumps(obj, default=str), doctype, req_id, off_id


@frappe.whitelist()
def update_invoice(data):
	till = resolve_till_from_token(allow_disabled=False)
	open_shift = get_open_shift_for_till(till.name)
	if not open_shift:
		frappe.throw(_("POS Till {0} has no open shift.").format(till.till_code), frappe.PermissionError)
	assert_shift_not_stale(open_shift)
	frappe.flags.in_pos_api = True
	try:
		patched_data, _, _, _ = _inject_till_into_invoice_payload(data, till, open_shift)
		return _call_delegate(
			"pos_addons.pos_next_patch.api.invoices.update_invoice",
			"pos_next.api.invoices.update_invoice",
			patched_data,
		)
	finally:
		frappe.flags.in_pos_api = False


@frappe.whitelist()
def submit_invoice(invoice=None, data=None):
	till = None
	if not getattr(frappe.flags, "till_sync_override", False):
		till = resolve_till_from_token(allow_disabled=False)
	else:
		inv_obj = json.loads(invoice) if isinstance(invoice, str) else (invoice or {})
		till_code = inv_obj.get("custom_pos_till") or inv_obj.get("till_code")
		till = frappe.get_doc("POS Till", till_code)

	open_shift = get_open_shift_for_till(till.name)
	if not open_shift and not getattr(frappe.flags, "till_sync_override", False):
		frappe.throw(_("POS Till {0} has no open shift.").format(till.till_code), frappe.PermissionError)
	if not getattr(frappe.flags, "till_sync_override", False):
		assert_shift_not_stale(open_shift)

	frappe.flags.in_pos_api = True
	try:
		patched_inv, doctype, req_id, off_id = _inject_till_into_invoice_payload(invoice, till, open_shift)
		if doctype:
			existing = find_existing_invoice(doctype, client_request_id=req_id, offline_id=off_id)
			if existing:
				return frappe.get_doc(doctype, existing).as_dict()
		return _call_delegate(
			"pos_addons.pos_next_patch.api.invoices.submit_invoice",
			"pos_next.api.invoices.submit_invoice",
			invoice=patched_inv,
			data=data,
		)
	finally:
		frappe.flags.in_pos_api = False


@frappe.whitelist()
def create_deposit_order(*args, **kwargs):
	till = resolve_till_from_token(allow_disabled=False)
	open_shift = get_open_shift_for_till(till.name)
	assert_shift_not_stale(open_shift)
	frappe.flags.in_pos_api = True
	try:
		kwargs["pos_profile"] = (open_shift.pos_profile if open_shift else None) or till.pos_profile
		return _call_delegate("pos_addons.pos_next_patch.api.deposit.create_deposit_order", None, *args, **kwargs)
	finally:
		frappe.flags.in_pos_api = False


@frappe.whitelist()
def pay_deposit_balance(*args, **kwargs):
	till = resolve_till_from_token(allow_disabled=False)
	open_shift = get_open_shift_for_till(till.name)
	assert_shift_not_stale(open_shift)
	frappe.flags.in_pos_api = True
	try:
		kwargs["pos_profile"] = (open_shift.pos_profile if open_shift else None) or till.pos_profile
		if open_shift:
			kwargs["pos_opening_shift"] = open_shift.name
		return _call_delegate("pos_addons.pos_next_patch.api.deposit.pay_deposit_balance", None, *args, **kwargs)
	finally:
		frappe.flags.in_pos_api = False


@frappe.whitelist()
def record_cash_movement(movement_type, amount, reason=""):
	till = resolve_till_from_token(allow_disabled=False)
	open_shift = get_open_shift_for_till(till.name)
	if not open_shift:
		frappe.throw(_("POS Till {0} has no open shift.").format(till.till_code), frappe.PermissionError)
	assert_shift_not_stale(open_shift)
	frappe.flags.in_pos_api = True
	try:
		return _call_delegate(
			"pos_addons.pos_next_patch.api.till_shift.record_cash_movement",
			"pos_next.api.till_shift.record_cash_movement",
			movement_type=movement_type,
			amount=amount,
			reason=reason,
		)
	finally:
		frappe.flags.in_pos_api = False
