// Hide some of ERPNext's "Create" menu entries on Purchase Order.
// ERPNext adds them from the class controller's refresh (which runs after
// ours), so instead of removing them afterwards we skip them as they are added.

const KI_HIDDEN_PO_CREATE_BUTTONS = ["Payment Request"];

frappe.ui.form.on("Purchase Order", {
	setup(frm) {
		if (frm.__ki_create_filter) return;
		frm.__ki_create_filter = true;

		const hidden = KI_HIDDEN_PO_CREATE_BUTTONS.map((label) => __(label));
		const original = frm.add_custom_button.bind(frm);

		frm.add_custom_button = function (label, fn, group) {
			if (group === __("Create") && hidden.includes(label)) return;
			return original(label, fn, group);
		};
	},
});

// Supplier details for the KI Purchase Order print: Head Office is ERPNext's own
// Supplier Address; the Factory is the supplier's address of type "Factory".
// CR / VAT / contact designation are fetch_from fields and fill themselves.
frappe.ui.form.on("Purchase Order", {
	setup(frm) {
		frm.set_query("custom_supplier_factory_address", () => ({
			query: "frappe.contacts.doctype.address.address.address_query",
			filters: { link_doctype: "Supplier", link_name: frm.doc.supplier || "" },
		}));
	},

	supplier(frm) {
		if (!frm.doc.supplier) {
			frm.set_value("custom_supplier_factory_address", "");
			return;
		}
		frappe
			.call(
				"ki_erp_integration.events.purchase_order.supplier_details.get_supplier_factory_address",
				{ supplier: frm.doc.supplier }
			)
			.then(({ message }) => {
				frm.set_value("custom_supplier_factory_address", (message && message.address) || "");
			});
	},

	custom_supplier_factory_address(frm) {
		if (!frm.doc.custom_supplier_factory_address) {
			frm.set_value("custom_supplier_factory_address_display", "");
			return;
		}
		frappe
			.call("frappe.contacts.doctype.address.address.get_address_display", {
				address_dict: frm.doc.custom_supplier_factory_address,
			})
			.then(({ message }) => frm.set_value("custom_supplier_factory_address_display", message || ""));
	},
});
