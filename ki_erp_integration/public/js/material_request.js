// Hide some of ERPNext's "Create" menu entries on Material Request.
// ERPNext adds them in its own refresh handler, so instead of removing them
// afterwards we skip them as they are added.

const KI_HIDDEN_MR_CREATE_BUTTONS = ["Request for Quotation", "Supplier Quotation"];

frappe.ui.form.on("Material Request", {
	setup(frm) {
		if (frm.__ki_create_filter) return;
		frm.__ki_create_filter = true;

		const hidden = KI_HIDDEN_MR_CREATE_BUTTONS.map((label) => __(label));
		const original = frm.add_custom_button.bind(frm);

		frm.add_custom_button = function (label, fn, group) {
			if (group === __("Create") && hidden.includes(label)) return;
			return original(label, fn, group);
		};
	},
});
