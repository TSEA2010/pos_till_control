import frappe
from frappe import _

from pos_till_control.pos_till_control.till_service import (
	assert_shift_not_stale,
	find_existing_invoice,
	get_allowed_profiles_for_till,
	get_open_shift_for_cashier,
	get_open_shift_for_till,
	is_pos_context,
	is_supervisor,
	lock_till_and_user,
	resolve_shift_profile,
	resolve_till_from_token,
	stamp_till_fields,
)


def validate_pos_opening_shift(doc, method=None):
	"""Enforce active POS Till registration and 1-open-shift-per-till & per-cashier."""
	if getattr(frappe.flags, "till_sync_override", False):
		return

	till = resolve_till_from_token(allow_disabled=False)
	lock_till_and_user(till.name, doc.user or frappe.session.user)

	# 1. One open shift per till
	existing_till_shift = get_open_shift_for_till(till.name)
	if existing_till_shift and existing_till_shift.name != doc.name:
		frappe.throw(
			_("POS Till {0} already has an open shift ({1} by {2}). Close it before opening a new one.").format(
				till.till_code, existing_till_shift.name, existing_till_shift.user
			)
		)

	# 2. One open shift per cashier (across all tills)
	cashier = doc.user or frappe.session.user
	existing_cashier_shift = get_open_shift_for_cashier(cashier)
	if existing_cashier_shift and existing_cashier_shift.name != doc.name:
		frappe.throw(
			_("Cashier {0} already has an open shift ({1} on {2}). Close it first.").format(
				cashier,
				existing_cashier_shift.name,
				existing_cashier_shift.get("custom_pos_till") or existing_cashier_shift.pos_profile,
			)
		)

	chosen_profile = resolve_shift_profile(till, requested_profile=doc.get("pos_profile"))
	stamp_till_fields(doc, till, cashier=cashier, active_profile=chosen_profile)
	doc.company = till.company


def validate_pos_closing_shift(doc, method=None):
	"""Allow closing even if till was disabled; enforce supervisor role when closing another cashier's shift."""
	if getattr(frappe.flags, "till_sync_override", False):
		return

	till = resolve_till_from_token(allow_disabled=True)
	if doc.pos_opening_shift:
		opening = frappe.db.get_value(
			"POS Opening Shift",
			doc.pos_opening_shift,
			["user", "pos_profile", "posting_date", "custom_pos_till"]
			if frappe.db.has_column("POS Opening Shift", "custom_pos_till")
			else ["user", "pos_profile", "posting_date"],
			as_dict=True,
		)
		if opening:
			if opening.get("custom_pos_till") and opening.get("custom_pos_till") != till.name:
				frappe.throw(
					_("Shift {0} belongs to POS Till {1}, not {2}.").format(
						doc.pos_opening_shift, opening.get("custom_pos_till"), till.name
					),
					frappe.PermissionError,
				)
			if opening.user and opening.user != frappe.session.user:
				if not is_supervisor():
					frappe.throw(
						_("Only a supervisor can close {0}'s shift.").format(opening.user),
						frappe.PermissionError,
					)
				if doc.meta.has_field("custom_closed_by_supervisor"):
					doc.custom_closed_by_supervisor = frappe.session.user
			if opening.get("posting_date"):
				# Shift Business Date = opening date (period_end_date stays real closing timestamp)
				doc.posting_date = opening.posting_date

	stamp_till_fields(doc, till, cashier=doc.user or frappe.session.user)


def before_validate_pos_doc(doc, method=None):
	"""Server-stamp till fields onto POS-origin Sales Invoice / POS Invoice before ERPNext validates."""
	if not is_pos_context(doc):
		return

	if getattr(frappe.flags, "till_sync_override", False):
		if doc.get("custom_pos_till") and frappe.db.exists("POS Till", doc.custom_pos_till):
			till = frappe.get_cached_doc("POS Till", doc.custom_pos_till)
			stamp_till_fields(doc, till, cashier=doc.get("custom_pos_cashier") or doc.owner)
		return

	till = resolve_till_from_token(allow_disabled=False)
	open_shift = get_open_shift_for_till(till.name)
	stamp_till_fields(doc, till, active_profile=open_shift.pos_profile if open_shift else till.pos_profile)


def validate_pos_doc(doc, method=None):
	"""Enforce active registered till, open shift, and idempotency on POS Sales Invoice / POS Invoice."""
	if not is_pos_context(doc):
		return

	if getattr(frappe.flags, "till_sync_override", False):
		return

	till = resolve_till_from_token(allow_disabled=False)
	open_shift = get_open_shift_for_till(till.name)
	if not open_shift:
		frappe.throw(
			_("POS Till {0} has no open shift. Open a shift before selling or processing returns.").format(
				till.till_code
			),
			frappe.PermissionError,
		)
	assert_shift_not_stale(open_shift)

	# Force shift & till consistency (never trust client-supplied shift/till on returns or resumed drafts)
	if doc.meta.has_field("posa_pos_opening_shift"):
		doc.posa_pos_opening_shift = open_shift.name
	if doc.meta.has_field("pos_opening_shift"):
		doc.pos_opening_shift = open_shift.name

	stamp_till_fields(doc, till, active_profile=open_shift.pos_profile)

	if doc.is_new():
		dup = find_existing_invoice(
			doc.doctype,
			client_request_id=doc.get("custom_client_request_id"),
			offline_id=doc.get("custom_offline_id"),
		)
		if dup:
			frappe.throw(_("DUPLICATE_OFFLINE_INVOICE: Sales Invoice: {0}").format(dup))


def validate_pos_supporting_doc(doc, method=None):
	"""Enforce active registered till on POS-origin Sales Order, Payment Entry, Cash Txn, and Hold Draft."""
	if not is_pos_context(doc):
		return
	if getattr(frappe.flags, "till_sync_override", False):
		return
	till = resolve_till_from_token(allow_disabled=False)
	open_shift = get_open_shift_for_till(till.name)
	stamp_till_fields(doc, till, active_profile=open_shift.pos_profile if open_shift else till.pos_profile)
