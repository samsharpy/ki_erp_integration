// Live recalculation of the advance recovery / retention / VAT figures, and
// of ERPNext's own Taxes table + Grand Total. Mirrors
// events/sales_invoice/calculate_custom_invoice_totals.py, which stays the
// source of truth on save. The VAT / Advance Recovery / Retention rows (and
// their accounts) come from the Sales Taxes and Charges Template, matched by
// each row's Billing Row Type.

const KI_VAT_PERCENT = 15;

// Billing Row Type -> [Sales Invoice amount field, sign]
const KI_BILLING_ROWS = {
	VAT: ["custom_vat_amount", 1],
	"Advance Recovery": ["custom_advance_recovery_amount", -1],
	Retention: ["custom_retention_amount", -1],
};

function ki_row_type(row) {
	if (KI_BILLING_ROWS[row.custom_ki_row_type]) return row.custom_ki_row_type;
	if (row.charge_type === "On Net Total" && flt(row.rate) === KI_VAT_PERCENT) return "VAT";
	return null;
}

async function ki_template_rows(frm) {
	const name = frm.doc.taxes_and_charges;
	if (!name) return [];
	if (frm.__ki_template !== name) {
		const { message } = await frappe.call({
			method: "erpnext.controllers.accounts_controller.get_taxes_and_charges",
			args: { master_doctype: "Sales Taxes and Charges Template", master_name: name },
		});
		frm.__ki_template = name;
		frm.__ki_template_rows = message || [];
	}
	return frm.__ki_template_rows;
}

// {row type: row} — duplicates dropped, missing rows copied from the template.
async function ki_billing_rows(frm) {
	const rows = {};
	frm.doc.taxes = (frm.doc.taxes || []).filter((row) => {
		const t = ki_row_type(row);
		if (t && rows[t]) return false;
		if (t) rows[t] = row;
		return true;
	});

	for (const tax of await ki_template_rows(frm)) {
		const t = ki_row_type(tax);
		if (!t) continue;
		if (!rows[t]) {
			const row = frappe.model.add_child(frm.doc, "Sales Taxes and Charges", "taxes");
			Object.assign(row, tax, { idx: row.idx, name: row.name, doctype: row.doctype });
			rows[t] = row;
		} else {
			// Row copied from the Sales Order: the template decides the account.
			for (const field of ["account_head", "description", "cost_center"]) {
				if (tax[field]) rows[t][field] = tax[field];
			}
		}
	}
	frm.doc.taxes.forEach((r, i) => (r.idx = i + 1));
	return rows;
}

function ki_set_row_amounts(rows, values) {
	for (const [t, [amount_field, sign]] of Object.entries(KI_BILLING_ROWS)) {
		const row = rows[t];
		if (!row) continue;
		Object.assign(row, {
			custom_ki_row_type: t,
			charge_type: "Actual",
			row_id: null,
			rate: 0,
			included_in_print_rate: 0,
			tax_amount: sign * flt(values[amount_field]),
		});
	}
}

async function ki_calculate_invoice_totals(frm) {
	const doc = frm.doc;
	if (doc.docstatus !== 0 || doc.is_return || frm.__ki_busy) return;
	frm.__ki_busy = true;
	try {
		const rows = await ki_billing_rows(frm);

		// Zero the billing rows first so net_total is the plain item value.
		ki_set_row_amounts(rows, {});
		frm.cscript.calculate_taxes_and_totals();

		const invoice_value = flt(doc.net_total);
		const advance_percent = flt(doc.custom_advance_recovery_percentage);
		const retention_percent = flt(doc.custom_retention_percentage);
		const type = doc.custom_calculation_type || "VAT on Net Amount";

		const advance = (invoice_value * advance_percent) / 100;
		const net = invoice_value - advance;
		let retention, vat;
		if (type === "VAT on Invoice Value") {
			retention = (net * retention_percent) / 100;
			vat = (invoice_value * KI_VAT_PERCENT) / 100;
		} else {
			retention = (invoice_value * retention_percent) / 100;
			vat = (net * KI_VAT_PERCENT) / 100;
		}

		const values = {
			custom_advance_recovery_amount: advance,
			custom_net_amount: net,
			custom_retention_amount: retention,
			custom_vat_amount: vat,
			custom_net_payable_amount: net - retention + vat,
		};
		for (const [fieldname, value] of Object.entries(values)) {
			if (frm.fields_dict[fieldname]) {
				values[fieldname] = flt(value, precision(fieldname));
				doc[fieldname] = values[fieldname];
			}
		}

		ki_set_row_amounts(rows, values);
		frm.cscript.calculate_taxes_and_totals();
		frm.dirty();
		frm.refresh_fields();
	} finally {
		frm.__ki_busy = false;
	}
}

function ki_recalc_later(frm) {
	setTimeout(() => ki_calculate_invoice_totals(frm), 400);
}

// Does the Taxes table already hold the template's three billing rows?
function ki_rows_need_fill(frm) {
	if (!frm.doc.taxes_and_charges) return false;
	const types = (frm.doc.taxes || []).map((r) => r.custom_ki_row_type).filter(Boolean);
	return Object.keys(KI_BILLING_ROWS).some((t) => !types.includes(t));
}

frappe.ui.form.on("Sales Invoice", {
	// A new invoice (e.g. made from a Sales Order) opens with the order's tax
	// rows: fill the VAT / Advance / Retention rows from the template at once.
	refresh: (frm) => {
		if (frm.doc.docstatus === 0 && (frm.is_new() || ki_rows_need_fill(frm))) ki_recalc_later(frm);
	},
	custom_calculation_type: ki_calculate_invoice_totals,
	custom_advance_recovery_percentage: ki_calculate_invoice_totals,
	custom_retention_percentage: ki_calculate_invoice_totals,
	// ERPNext refills the taxes from the template on change; recalc after it.
	taxes_and_charges: (frm) => {
		frm.__ki_template = null;
		setTimeout(() => ki_calculate_invoice_totals(frm), 1200);
	},
	additional_discount_percentage: ki_recalc_later,
	discount_amount: ki_recalc_later,
});

// Item rows change net_total through ERPNext's own calculate_taxes_and_totals;
// re-run after it settles.
frappe.ui.form.on("Sales Invoice Item", {
	qty: ki_recalc_later,
	rate: ki_recalc_later,
	discount_percentage: ki_recalc_later,
	items_remove: ki_recalc_later,
});
