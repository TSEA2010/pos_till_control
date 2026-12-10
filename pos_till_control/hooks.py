app_name = "pos_till_control"
app_title = "POS Till Control"
app_publisher = "TSEA"
app_description = "Per-computer POS Till registration, 1-open-shift-per-till/cashier locking, server-side till stamping, idempotency, and till variance reporting."
app_email = "josphat.musomba@tsea.co.ke"
app_license = "mit"

required_apps = ["erpnext"]

after_install = "pos_till_control.install.after_install"
after_migrate = "pos_till_control.install.after_migrate"

doc_events = {
	"POS Opening Shift": {
		"validate": "pos_till_control.pos_till_control.doc_events.validate_pos_opening_shift",
	},
	"POS Closing Shift": {
		"validate": "pos_till_control.pos_till_control.doc_events.validate_pos_closing_shift",
	},
	"Sales Invoice": {
		"before_validate": "pos_till_control.pos_till_control.doc_events.before_validate_pos_doc",
		"validate": "pos_till_control.pos_till_control.doc_events.validate_pos_doc",
	},
	"POS Invoice": {
		"before_validate": "pos_till_control.pos_till_control.doc_events.before_validate_pos_doc",
		"validate": "pos_till_control.pos_till_control.doc_events.validate_pos_doc",
	},
	"Sales Order": {
		"validate": "pos_till_control.pos_till_control.doc_events.validate_pos_supporting_doc",
	},
	"Payment Entry": {
		"validate": "pos_till_control.pos_till_control.doc_events.validate_pos_supporting_doc",
	},
	"POS Cash Transaction": {
		"validate": "pos_till_control.pos_till_control.doc_events.validate_pos_supporting_doc",
	},
	"POS Hold Draft": {
		"validate": "pos_till_control.pos_till_control.doc_events.validate_pos_supporting_doc",
	},
}

override_whitelisted_methods = {
	"pos_next.api.shifts.get_opening_dialog_data": "pos_till_control.pos_till_control.overrides.get_opening_dialog_data",
	"pos_next.api.shifts.check_opening_shift": "pos_till_control.pos_till_control.overrides.check_opening_shift",
	"pos_next.api.shifts.create_opening_shift": "pos_till_control.pos_till_control.overrides.create_opening_shift",
	"pos_next.api.shifts.get_closing_shift_data": "pos_till_control.pos_till_control.overrides.get_closing_shift_data",
	"pos_next.api.shifts.submit_closing_shift": "pos_till_control.pos_till_control.overrides.submit_closing_shift",
	"pos_next.api.pos_profile.get_pos_profiles": "pos_till_control.pos_till_control.overrides.get_pos_profiles",
	"pos_next.api.invoices.update_invoice": "pos_till_control.pos_till_control.overrides.update_invoice",
	"pos_next.api.invoices.submit_invoice": "pos_till_control.pos_till_control.overrides.submit_invoice",
	"pos_next.api.deposit.create_deposit_order": "pos_till_control.pos_till_control.overrides.create_deposit_order",
	"pos_next.api.deposit.pay_deposit_balance": "pos_till_control.pos_till_control.overrides.pay_deposit_balance",
	"pos_next.api.till_shift.record_cash_movement": "pos_till_control.pos_till_control.overrides.record_cash_movement",
	"pos_addons.pos_next_patch.api.deposit.create_deposit_order": "pos_till_control.pos_till_control.overrides.create_deposit_order",
	"pos_addons.pos_next_patch.api.deposit.pay_deposit_balance": "pos_till_control.pos_till_control.overrides.pay_deposit_balance",
}
