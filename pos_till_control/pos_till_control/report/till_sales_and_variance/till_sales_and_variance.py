import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = filters or {}
	columns = get_columns()
	data = get_data(filters)
	return columns, data


def get_columns():
	return [
		{"fieldname": "pos_till", "label": _("POS Till"), "fieldtype": "Link", "options": "POS Till", "width": 130},
		{"fieldname": "till_number", "label": _("Till #"), "fieldtype": "Data", "width": 70},
		{"fieldname": "cost_center", "label": _("Cost Center"), "fieldtype": "Link", "options": "Cost Center", "width": 140},
		{"fieldname": "pos_profile", "label": _("POS Profile"), "fieldtype": "Link", "options": "POS Profile", "width": 140},
		{"fieldname": "pos_cashier", "label": _("Cashier"), "fieldtype": "Link", "options": "User", "width": 160},
		{"fieldname": "invoice_count", "label": _("Invoices"), "fieldtype": "Int", "width": 85},
		{"fieldname": "gross_sales", "label": _("Gross Sales"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "returns_amount", "label": _("Returns"), "fieldtype": "Currency", "width": 120},
		{"fieldname": "net_sales", "label": _("Net Sales"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "expected_cash", "label": _("Expected Cash"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "counted_cash", "label": _("Counted Cash"), "fieldtype": "Currency", "width": 130},
		{"fieldname": "cash_variance", "label": _("Cash Variance"), "fieldtype": "Currency", "width": 130},
	]


def get_data(filters):
	has_till_col = frappe.db.has_column("Sales Invoice", "custom_pos_till")
	till_expr = "COALESCE(si.custom_pos_till, '')" if has_till_col else "''"
	cashier_expr = (
		"COALESCE(si.custom_pos_cashier, si.owner)"
		if frappe.db.has_column("Sales Invoice", "custom_pos_cashier")
		else "si.owner"
	)

	conds = ["si.docstatus = 1", "(si.is_pos = 1 OR COALESCE(si.pos_profile, '') != '')"]
	params = {
		"company": filters.get("company"),
		"from_date": filters.get("from_date"),
		"to_date": filters.get("to_date"),
	}
	if params["company"]:
		conds.append("si.company = %(company)s")
	if params["from_date"] and params["to_date"]:
		conds.append("si.posting_date BETWEEN %(from_date)s AND %(to_date)s")
	if filters.get("cost_center"):
		conds.append("si.cost_center = %(cost_center)s")
		params["cost_center"] = filters.get("cost_center")
	if filters.get("pos_till") and has_till_col:
		conds.append("si.custom_pos_till = %(pos_till)s")
		params["pos_till"] = filters.get("pos_till")
	if filters.get("pos_cashier"):
		conds.append(f"{cashier_expr} = %(pos_cashier)s")
		params["pos_cashier"] = filters.get("pos_cashier")

	rows = frappe.db.sql(
		f"""
		SELECT
			{till_expr} AS pos_till,
			MAX(COALESCE(pt.till_number, '')) AS till_number,
			COALESCE(si.cost_center, '') AS cost_center,
			COALESCE(si.pos_profile, '') AS pos_profile,
			{cashier_expr} AS pos_cashier,
			COUNT(si.name) AS invoice_count,
			SUM(CASE WHEN si.is_return = 0 THEN si.grand_total ELSE 0 END) AS gross_sales,
			SUM(CASE WHEN si.is_return = 1 THEN ABS(si.grand_total) ELSE 0 END) AS returns_amount,
			SUM(si.grand_total) AS net_sales
		FROM `tabSales Invoice` si
		LEFT JOIN `tabPOS Till` pt ON pt.name = {till_expr}
		WHERE {' AND '.join(conds)}
		GROUP BY {till_expr}, COALESCE(si.cost_center, ''), COALESCE(si.pos_profile, ''), {cashier_expr}
		ORDER BY pos_till ASC, pos_cashier ASC
		""",
		params,
		as_dict=True,
	)

	# Attach shift cash variance from POS Closing Shift Payment Reconciliation
	shift_conds = ["cs.docstatus = 1", "LOWER(pcd.mode_of_payment) LIKE '%%cash%%'"]
	if params["company"]:
		shift_conds.append("cs.company = %(company)s")
	if params["from_date"] and params["to_date"]:
		shift_conds.append("cs.posting_date BETWEEN %(from_date)s AND %(to_date)s")

	cs_till_expr = (
		"COALESCE(cs.custom_pos_till, '')"
		if frappe.db.has_column("POS Closing Shift", "custom_pos_till")
		else "''"
	)
	cs_cashier_expr = (
		"COALESCE(cs.custom_pos_cashier, cs.user)"
		if frappe.db.has_column("POS Closing Shift", "custom_pos_cashier")
		else "cs.user"
	)

	shift_rows = frappe.db.sql(
		f"""
		SELECT
			{cs_till_expr} AS pos_till,
			COALESCE(cs.pos_profile, '') AS pos_profile,
			{cs_cashier_expr} AS pos_cashier,
			SUM(pcd.expected_amount) AS expected_cash,
			SUM(pcd.closing_amount) AS counted_cash,
			SUM(pcd.difference) AS cash_variance
		FROM `tabPOS Closing Shift` cs
		INNER JOIN `tabPOS Closing Shift Detail` pcd ON pcd.parent = cs.name
		WHERE {' AND '.join(shift_conds)}
		GROUP BY {cs_till_expr}, COALESCE(cs.pos_profile, ''), {cs_cashier_expr}
		""",
		params,
		as_dict=True,
	)

	shift_map = {(r.pos_till, r.pos_profile, r.pos_cashier): r for r in shift_rows}
	for row in rows:
		sr = shift_map.get((row.pos_till, row.pos_profile, row.pos_cashier))
		row["expected_cash"] = flt(sr.expected_cash) if sr else 0.0
		row["counted_cash"] = flt(sr.counted_cash) if sr else 0.0
		row["cash_variance"] = flt(sr.cash_variance) if sr else 0.0

	return rows
