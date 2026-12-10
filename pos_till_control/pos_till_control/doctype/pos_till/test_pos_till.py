import unittest
import frappe

from pos_till_control.pos_till_control.till_service import generate_device_token, hash_token


class TestPOSTill(unittest.TestCase):
	def test_token_generation_and_hash(self):
		token, digest = generate_device_token()
		self.assertTrue(len(token) >= 32)
		self.assertEqual(len(digest), 64)
		self.assertEqual(hash_token(token), digest)
		self.assertNotEqual(token, digest)

	def test_delete_blocked(self):
		doc = frappe.new_doc("POS Till")
		doc.till_code = "_TEST-TILL-DEL"
		with self.assertRaises(frappe.PermissionError):
			doc.on_trash()
