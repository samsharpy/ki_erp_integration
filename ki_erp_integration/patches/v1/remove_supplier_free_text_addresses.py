import frappe

# The Head Office / Factory text fields were replaced by the supplier's own Address
# records (Supplier Address + an Address of type "Factory") on the Purchase Order.
OBSOLETE = [
	"Supplier-custom_head_office_address",
	"Supplier-custom_factory_address",
	"Purchase Order-custom_head_office_address",
	"Purchase Order-custom_factory_address",
]


def execute():
	for name in OBSOLETE:
		if frappe.db.exists("Custom Field", name):
			frappe.delete_doc("Custom Field", name, ignore_permissions=True)
