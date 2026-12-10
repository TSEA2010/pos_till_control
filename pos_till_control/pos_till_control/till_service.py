import hashlib
import secrets
import frappe
from frappe import _
from frappe.utils import now_datetime

SUPERVISOR_ROLES = ("System Manager", "POS Supervisor", "Branch Manager")
TILL_TOKEN_HEADER = "X-POS-Till-Token"


def hash_token(token: str) -> str:
	"""Return SHA-256 hex digest of a plaintext device token."""
	return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def generate_device_token() -> tuple[str, str]:
	"""Generate a 256-bit URL-safe token and its SHA-256 hash."""
	token = secrets.token_urlsafe(32)
	return token, hash_token(token)


def get_token_from_request() -> str | None:
	"""Extract the till device token from request header or cookie."""
	token = frappe.get_request_header(TILL_TOKEN_HEADER)
	if token:
		return token.strip()
	req = getattr(frappe.local, "request", None)
	if req and getattr(req, "cookies", None):
		cookie_tok = req.cookies.get("pos_till_token")
		if cookie_tok:
			return cookie_tok.strip()
	return None


def resolve_till_from_token(token: str | None = None, allow_disabled: bool = False):
	"""Verify the device token and return the matching POS Till document.

	Raises frappe.PermissionError if missing, invalid/revoked, or disabled.
	"""
	token = token or get_token_from_request()
	if not token:
		frappe.throw(
			_("This terminal is not registered to a POS Till. Ask a supervisor to register it."),
			frappe.PermissionError,
		)

	token_hash = hash_token(token)
	till_name = frappe.db.get_value("POS Till", {"device_token_hash": token_hash}, "name")
	if not till_name:
		frappe.throw(
			_("Till device token is invalid or has been revoked. Ask a supervisor to re-register this terminal."),
			frappe.PermissionError,
		)

	till = frappe.get_doc("POS Till", till_name)
	if till.disabled and not allow_disabled:
		frappe.throw(
			_("POS Till {0} ({1}) is disabled.").format(till.till_code, till.till_number),
			frappe.PermissionError,
		)

	if frappe.db.get_value("POS Profile", till.pos_profile, "disabled") and not allow_disabled:
		frappe.throw(
			_("POS Profile {0} for Till {1} is disabled.").format(till.pos_profile, till.till_code),
			frappe.PermissionError,
		)

	_touch_last_seen(till)
	return till


def _touch_last_seen(till):
	"""Update last_seen_at / last_seen_ip without triggering document hooks."""
	try:
		ip = getattr(frappe.local, "request_ip", None) or ""
		frappe.db.set_value(
			"POS Till",
			till.name,
			{"last_seen_at": now_datetime(), "last_seen_ip": ip[:140]},
			update_modified=False,
		)
	except Exception:
		pass


def is_supervisor(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	roles = set(frappe.get_roles(user))
	return bool(roles.intersection(SUPERVISOR_ROLES))


def require_supervisor(user: str | None = None):
	if not is_supervisor(user):
		frappe.throw(
			_("Only a POS Supervisor, Branch Manager, or System Manager can perform this action."),
			frappe.PermissionError,
		)


def get_open_shift_for_till(till_code: str):
	"""Return the currently open POS Opening Shift on a till, or None."""
	if not till_code or not frappe.db.has_column("POS Opening Shift", "custom_pos_till"):
		return None
	return frappe.db.get_value(
		"POS Opening Shift",
		{
			"custom_pos_till": till_code,
			"docstatus": 1,
			"status": "Open",
			"pos_closing_shift": ["is", "not set"],
		},
		["name", "user", "pos_profile", "period_start_date", "posting_date", "company"],
		as_dict=True,
	)


def get_open_shift_for_cashier(user: str):
	"""Return any currently open POS Opening Shift for a cashier across all tills."""
	if not user:
		return None
	fields = ["name", "pos_profile", "period_start_date", "posting_date", "company"]
	if frappe.db.has_column("POS Opening Shift", "custom_pos_till"):
		fields.append("custom_pos_till")
	return frappe.db.get_value(
		"POS Opening Shift",
		{
			"user": user,
			"docstatus": 1,
			"status": "Open",
			"pos_closing_shift": ["is", "not set"],
		},
		fields,
		as_dict=True,
	)


def lock_till_and_user(till_code: str, user: str):
	"""Acquire InnoDB row locks on POS Till and User to serialize concurrent shift opens."""
	if till_code:
		frappe.db.sql("SELECT name FROM `tabPOS Till` WHERE name = %s FOR UPDATE", (till_code,))
	if user:
		frappe.db.sql("SELECT name FROM `tabUser` WHERE name = %s FOR UPDATE", (user,))


def is_pos_context(doc) -> bool:
	"""Return True if this document belongs to a POS workflow rather than back-office invoicing."""
	if getattr(frappe.flags, "in_pos_api", False):
		return True
	if doc.doctype in ("POS Invoice", "POS Opening Shift", "POS Closing Shift", "POS Cash Transaction", "POS Hold Draft"):
		return True
	if doc.doctype == "Sales Invoice":
		if doc.get("is_pos"):
			return True
		if doc.get("pos_profile") or doc.get("custom_pos_till") or doc.get("posa_pos_opening_shift") or doc.get("pos_opening_shift"):
			return True
		if any(p.get("amount") for p in (doc.get("payments") or [])):
			return True
	if doc.doctype in ("Sales Order", "Payment Entry"):
		if doc.get("custom_pos_till") or doc.get("pos_profile"):
			return True
	return False


def stamp_till_fields(doc, till, cashier: str | None = None):
	"""Server-stamp till, profile, cost center, and cashier onto a POS document."""
	cashier = cashier or frappe.session.user
	if doc.meta.has_field("custom_pos_till"):
		doc.custom_pos_till = till.name
	if doc.meta.has_field("custom_till_number"):
		doc.custom_till_number = till.till_number
	if doc.meta.has_field("custom_pos_cashier") and not doc.get("custom_pos_cashier"):
		doc.custom_pos_cashier = cashier
	if doc.meta.has_field("pos_profile"):
		doc.pos_profile = till.pos_profile
	if doc.meta.has_field("custom_pos_profile"):
		doc.custom_pos_profile = till.pos_profile
	if doc.meta.has_field("cost_center") and not doc.get("cost_center"):
		doc.cost_center = till.cost_center


def find_existing_invoice(doctype: str, client_request_id: str | None = None, offline_id: str | None = None):
	"""Look up an already-created invoice by idempotency keys."""
	if client_request_id and frappe.db.has_column(doctype, "custom_client_request_id"):
		existing = frappe.db.get_value(doctype, {"custom_client_request_id": client_request_id, "docstatus": ["<", 2]}, "name")
		if existing:
			return existing
	if offline_id and frappe.db.has_column(doctype, "custom_offline_id"):
		existing = frappe.db.get_value(doctype, {"custom_offline_id": offline_id, "docstatus": ["<", 2]}, "name")
		if existing:
			return existing
	return None
