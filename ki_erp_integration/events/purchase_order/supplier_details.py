"""Supplier details printed on the KI Purchase Order.

Head Office is ERPNext's own Supplier Address (the supplier's preferred billing
address). The Factory is the supplier's address of type "Factory", picked here
when the supplier is chosen. CR, VAT and the contact's designation are
fetch_from fields, so Frappe fills those itself.
"""

import frappe
from frappe.contacts.doctype.address.address import render_address

FACTORY_ADDRESS_TYPE = "Factory"


@frappe.whitelist()
def get_supplier_factory_address(supplier: str) -> dict:
	"""The supplier's Factory address and its display text, or an empty dict."""
	if not supplier:
		return {}
	frappe.has_permission("Supplier", "read", supplier, throw=True)

	name = _factory_address(supplier)
	if not name:
		return {}
	return {"address": name, "display": render_address(name, check_permissions=False)}


def set_factory_address(doc, method=None):
	"""Purchase Order validate: fill the Factory address if it is empty and keep its display text current."""
	if doc.supplier and not doc.get("custom_supplier_factory_address"):
		doc.custom_supplier_factory_address = _factory_address(doc.supplier)

	doc.custom_supplier_factory_address_display = (
		render_address(doc.custom_supplier_factory_address, check_permissions=False)
		if doc.get("custom_supplier_factory_address")
		else None
	)


def _factory_address(supplier: str) -> str | None:
	addresses = frappe.get_all(
		"Address",
		filters=[
			["Dynamic Link", "link_doctype", "=", "Supplier"],
			["Dynamic Link", "link_name", "=", supplier],
			["address_type", "=", FACTORY_ADDRESS_TYPE],
			["disabled", "=", 0],
		],
		pluck="name",
		order_by="`tabAddress`.is_primary_address desc, `tabAddress`.creation asc",
		limit=1,
	)
	return addresses[0] if addresses else None
