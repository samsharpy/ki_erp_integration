import frappe
from frappe import _
from frappe.utils import flt


VAT_PERCENT = 15.0

VAT_ON_NET_AMOUNT = "VAT on Net Amount"  # Type 1
VAT_ON_INVOICE_VALUE = "VAT on Invoice Value"  # Type 2

PERCENT_FIELDS = ("custom_advance_recovery_percentage", "custom_retention_percentage")


def fill_billing_percentages(doc):
    """Copy Advance Recovery % / Retention % from the Sales Order (else the Project)
    onto the invoice when the invoice has none yet. Only a blank invoice is filled,
    so a percentage typed on the invoice always wins."""

    missing = [f for f in PERCENT_FIELDS if doc.meta.has_field(f) and not flt(doc.get(f))]
    if not missing:
        return

    sales_order = next(
        (row.sales_order for row in doc.get("items") or [] if row.get("sales_order")),
        None,
    )
    sources = []
    if sales_order:
        sources.append(("Sales Order", sales_order))
    if doc.get("project"):
        sources.append(("Project", doc.project))

    for doctype, name in sources:
        meta = frappe.get_meta(doctype)
        fields = [f for f in missing if meta.has_field(f)]
        if not fields:
            continue
        values = frappe.db.get_value(doctype, name, fields, as_dict=True) or {}
        for fieldname in fields:
            if flt(values.get(fieldname)):
                doc.set(fieldname, flt(values.get(fieldname)))
        missing = [f for f in missing if not flt(doc.get(f))]
        if not missing:
            break


def compute_totals(invoice_value, advance_percent, retention_percent, calculation_type):
    """The client's two billing methods (see their calculation sheet).

    Type 1 – VAT on Net Amount:
        advance   = invoice × adv%
        net       = invoice − advance
        retention = invoice × ret%
        VAT       = net × 15%
    Type 2 – VAT on Invoice Value:
        advance   = invoice × adv%
        net       = invoice − advance
        retention = net × ret%
        VAT       = invoice × 15%
    Grand total (both) = net − retention + VAT
    """

    advance_amount = invoice_value * advance_percent / 100
    net_amount = invoice_value - advance_amount

    if calculation_type == VAT_ON_NET_AMOUNT:
        retention_amount = invoice_value * retention_percent / 100
        vat_amount = net_amount * VAT_PERCENT / 100
    elif calculation_type == VAT_ON_INVOICE_VALUE:
        retention_amount = net_amount * retention_percent / 100
        vat_amount = invoice_value * VAT_PERCENT / 100
    else:
        frappe.throw(_("Invalid Calculation Type: {0}").format(calculation_type))

    return {
        "custom_advance_recovery_amount": advance_amount,
        "custom_net_amount": net_amount,
        "custom_retention_amount": retention_amount,
        "custom_vat_amount": vat_amount,
        "custom_net_payable_amount": net_amount - retention_amount + vat_amount,
    }


# Billing Row Type on a Sales Taxes and Charges row -> (Sales Invoice amount field, sign)
BILLING_ROWS = {
    "VAT": ("custom_vat_amount", 1),
    "Advance Recovery": ("custom_advance_recovery_amount", -1),
    "Retention": ("custom_retention_amount", -1),
}
TAX_TEMPLATE = "Sales Taxes and Charges Template"


def billing_row_type(row):
    """VAT / Advance Recovery / Retention, from the row's Billing Row Type.
    An untagged 15% "On Net Total" row is the template's VAT row."""
    tag = row.get("custom_ki_row_type")
    if tag in BILLING_ROWS:
        return tag
    if row.get("charge_type") == "On Net Total" and flt(row.get("rate")) == VAT_PERCENT:
        return "VAT"
    return None


def get_billing_rows(doc):
    """Return {row type: tax row} for the invoice's VAT / Advance Recovery /
    Retention rows. Rows missing from the invoice are copied from its Sales
    Taxes and Charges Template, and rows already there (e.g. copied from the
    Sales Order) take the template's account, so the accounts always come
    from the template.
    A second row of the same type is dropped (it would double the amount)."""

    rows, kept = {}, []
    for row in doc.get("taxes") or []:
        row_type = billing_row_type(row)
        if row_type and row_type in rows:
            continue
        if row_type:
            rows[row_type] = row
        kept.append(row)
    doc.set("taxes", kept)

    if doc.get("taxes_and_charges"):
        from erpnext.controllers.accounts_controller import get_taxes_and_charges

        for tax in get_taxes_and_charges(TAX_TEMPLATE, doc.taxes_and_charges) or []:
            row_type = billing_row_type(tax)
            if not row_type:
                continue
            row = rows.get(row_type)
            if not row:
                rows[row_type] = doc.append("taxes", tax)
            else:
                # The row may have come from the Sales Order with an old
                # account: the template decides where it posts.
                for field in ("account_head", "description", "cost_center"):
                    if tax.get(field):
                        row.set(field, tax.get(field))

    for idx, row in enumerate(doc.taxes, start=1):
        row.idx = idx
    return rows


def set_billing_row_amounts(doc, rows, values):
    """Turn the three rows into fixed (Actual) amounts: +VAT, −advance, −retention.
    ERPNext then builds grand_total and the GL entries from them."""

    for row_type, (amount_field, sign) in BILLING_ROWS.items():
        amount = flt(values.get(amount_field))
        row = rows.get(row_type)
        if not row:
            if amount:
                frappe.throw(
                    _("Add a row with Billing Row Type {0} to the Sales Taxes and Charges Template {1}, with the account it should post to.").format(
                        frappe.bold(_(row_type)), frappe.bold(doc.get("taxes_and_charges") or _("(none selected)"))
                    )
                )
            continue
        row.custom_ki_row_type = row_type
        row.charge_type = "Actual"
        row.row_id = None
        row.rate = 0
        row.included_in_print_rate = 0
        row.tax_amount = sign * amount


def calculate_custom_invoice_totals(doc, method=None):
    """Sales Invoice validate: fill the advance recovery, net amount, retention,
    VAT and net payable fields from the invoice value, and drive ERPNext's
    Taxes table / grand total / payment schedule from them."""

    if doc.doctype != "Sales Invoice":
        return

    if doc.docstatus == 2 or doc.get("is_return"):
        return

    fill_billing_percentages(doc)

    # Zero the billing rows first, so the invoice value is the plain item total
    # (an "included in print rate" VAT row would otherwise shrink it).
    rows = get_billing_rows(doc)
    set_billing_row_amounts(doc, rows, {})
    doc.calculate_taxes_and_totals()

    # Invoice value = item total after discount, before tax.
    invoice_value = flt(doc.net_total)
    advance_percent = flt(doc.get("custom_advance_recovery_percentage"))
    retention_percent = flt(doc.get("custom_retention_percentage"))

    calculation_type = doc.get("custom_calculation_type") or VAT_ON_NET_AMOUNT
    if doc.meta.has_field("custom_calculation_type") and not doc.get("custom_calculation_type"):
        doc.custom_calculation_type = calculation_type

    if invoice_value < 0:
        frappe.throw(_("Invoice value cannot be negative."))

    if not 0 <= advance_percent <= 100:
        frappe.throw(_("Advance Recovery % must be between 0 and 100."))

    if not 0 <= retention_percent <= 100:
        frappe.throw(_("Retention % must be between 0 and 100."))

    values = compute_totals(invoice_value, advance_percent, retention_percent, calculation_type)

    # Update custom fields only when they exist on this site.
    for fieldname, value in values.items():
        if doc.meta.has_field(fieldname):
            values[fieldname] = flt(value, doc.precision(fieldname))
            doc.set(fieldname, values[fieldname])

    # Push the figures into ERPNext's own fields: tax rows -> grand_total,
    # outstanding_amount, GL entries; then rescale the payment schedule.
    set_billing_row_amounts(doc, rows, values)
    doc.calculate_taxes_and_totals()
    doc.set_payment_schedule()
