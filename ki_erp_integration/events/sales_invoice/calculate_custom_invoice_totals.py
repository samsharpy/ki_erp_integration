import frappe
from frappe import _
from frappe.utils import flt


VAT_PERCENT = 15.0

# Configure these with existing accounts from your Company.
# Do not use a new account or an unrelated expense account.
VAT_ACCOUNT = ""
ADVANCE_RECOVERY_ACCOUNT = ""
RETENTION_ACCOUNT = ""


def calculate_custom_invoice_totals(doc, method=None):
    """Calculate the custom advance recovery, retention and VAT values."""

    if doc.doctype != "Sales Invoice":
        return

    if doc.docstatus == 2 or doc.is_return:
        return

    # Read the invoice values.
    invoice_value = flt(doc.net_total)
    advance_percent = flt(doc.get("custom_advance_recovery_percent"))
    retention_percent = flt(doc.get("custom_retention_percent"))

    calculation_type = (
        doc.get("custom_calculation_type") or "VAT on Net Amount"
    )

    if invoice_value < 0:
        frappe.throw(_("Invoice value cannot be negative."))

    if not 0 <= advance_percent <= 100:
        frappe.throw(_("Advance Recovery % must be between 0 and 100."))

    if not 0 <= retention_percent <= 100:
        frappe.throw(_("Retention % must be between 0 and 100."))

    # Advance recovery and net amount.
    advance_amount = invoice_value * advance_percent / 100
    net_amount = invoice_value - advance_amount

    if calculation_type == "VAT on Net Amount":
        retention_amount = invoice_value * retention_percent / 100
        vat_amount = net_amount * VAT_PERCENT / 100

    elif calculation_type == "VAT on Invoice Value":
        retention_amount = net_amount * retention_percent / 100
        vat_amount = invoice_value * VAT_PERCENT / 100

    else:
        frappe.throw(
            _("Invalid Calculation Type: {0}").format(calculation_type)
        )

    final_payable = net_amount - retention_amount + vat_amount

    # Update custom fields only when they exist in this site.
    values = {
        "custom_advance_recovery_amount": advance_amount,
        "custom_retention_amount": retention_amount,
        "custom_vat_amount": vat_amount,
        "custom_net_payable_amount": final_payable,
    }

    for fieldname, value in values.items():
        if doc.meta.has_field(fieldname):
            doc.set(fieldname, flt(value, doc.precision(fieldname)))

    # Do not assign doc.grand_total here.
    # ERPNext recalculates it from the Taxes and Charges table.
