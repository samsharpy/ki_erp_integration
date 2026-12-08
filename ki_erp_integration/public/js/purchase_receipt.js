// Hide some of ERPNext's "Create" menu entries on Purchase Receipt.
// ERPNext adds them from both frappe.ui.form.on refresh handlers and the
// class controller's refresh (which runs after ours), so instead of removing
// them afterwards we skip them as they are added.

const KI_HIDDEN_PR_CREATE_BUTTONS = [
	"Landed Cost Voucher",
	"Make Stock Entry",
	"Retention Stock Entry",
];

frappe.ui.form.on("Purchase Receipt", {
	setup(frm) {
		if (frm.__ki_create_filter) return;
		frm.__ki_create_filter = true;

		const hidden = KI_HIDDEN_PR_CREATE_BUTTONS.map((label) => __(label));
		const original = frm.add_custom_button.bind(frm);

		frm.add_custom_button = function (label, fn, group) {
			if (group === __("Create") && hidden.includes(label)) return;
			return original(label, fn, group);
		};
	},
});
