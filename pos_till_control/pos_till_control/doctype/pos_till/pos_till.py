import frappe
from frappe import _
from frappe.model.document import Document


class POSTill(Document):
	"""Hardware/browser till terminal master record."""

	def validate(self):
		self.till_code = (self.till_code or "").strip()
		self.till_number = (self.till_number or "").strip()

		if not self.till_code:
			frappe.throw(_("Till Code is required."))
		if not self.till_number:
			frappe.throw(_("Till Number is required."))

		self._validate_unique_till_number_per_cost_center()
		self._validate_profile_company_and_cost_center()
		self._block_reassignment_while_shift_open()

	def _validate_unique_till_number_per_cost_center(self):
		existing = frappe.db.get_value(
			"POS Till",
			{
				"cost_center": self.cost_center,
				"till_number": self.till_number,
				"name": ["!=", self.name],
			},
			"name",
		)
		if existing:
			frappe.throw(
				_("Till Number {0} is already assigned to {1} in Cost Center {2}.").format(
					self.till_number, existing, self.cost_center
				),
				frappe.DuplicateEntryError,
			)

	def _validate_profile_company_and_cost_center(self):
		profiles = []
		if self.pos_profile:
			profiles.append(self.pos_profile)
		seen = set()
		deduped = []
		for row in self.get("allowed_pos_profiles") or []:
			if not row.pos_profile or row.pos_profile in seen:
				continue
			seen.add(row.pos_profile)
			deduped.append(row)
			profiles.append(row.pos_profile)
		if len(deduped) != len(self.get("allowed_pos_profiles") or []):
			self.set("allowed_pos_profiles", deduped)

		for prof in profiles:
			profile_company = frappe.db.get_value("POS Profile", prof, "company")
			if profile_company and self.company and profile_company != self.company:
				frappe.throw(
					_("POS Profile {0} belongs to Company {1}, not {2}.").format(
						prof, profile_company, self.company
					)
				)
		if self.cost_center:
			cc_company = frappe.db.get_value("Cost Center", self.cost_center, "company")
			if cc_company and self.company and cc_company != self.company:
				frappe.throw(
					_("Cost Center {0} belongs to Company {1}, not {2}.").format(
						self.cost_center, cc_company, self.company
					)
				)

	def _block_reassignment_while_shift_open(self):
		if self.is_new():
			return
		prev = self.get_doc_before_save()
		if not prev:
			return
		changed = prev.cost_center != self.cost_center or prev.pos_profile != self.pos_profile or prev.company != self.company
		if not changed:
			return
		if frappe.db.has_column("POS Opening Shift", "custom_pos_till"):
			open_shift = frappe.db.get_value(
				"POS Opening Shift",
				{"custom_pos_till": self.name, "docstatus": 1, "status": "Open"},
				"name",
			)
			if open_shift:
				frappe.throw(
					_("Cannot change Cost Center, Company, or POS Profile while shift {0} is open on this till.").format(
						open_shift
					)
				)

	def on_trash(self):
		frappe.throw(_("POS Till records cannot be deleted. Tick Disabled instead."), frappe.PermissionError)
