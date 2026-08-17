from decimal import Decimal, InvalidOperation

from django import forms


class BillForm(forms.Form):
    """
    Handles the top-level fields of the billing form.
    The dynamic product rows and denomination counts are parsed separately in the
    view from the raw POST data, since their number of fields varies at runtime.
    """

    customer_email = forms.EmailField(required=True)
    cash_paid = forms.DecimalField(
        required=True, max_digits=12, decimal_places=2, min_value=Decimal("0.00")
    )


class PreviousPurchasesForm(forms.Form):
    customer_email = forms.EmailField(required=True)


def parse_bill_items(post_data):
    """
    Parses the dynamically added `product_id` / `quantity` field pairs from the raw
    POST data.

    Returns a tuple: (items: list[dict], errors: list[str])
    Each item dict has keys: product_id, quantity (int)
    Blank rows (no product id entered) are ignored.
    """
    product_ids = post_data.getlist("product_id")
    quantities = post_data.getlist("quantity")

    errors = []
    items = []

    if len(product_ids) != len(quantities):
        errors.append("Malformed bill data: product and quantity fields do not match.")
        return items, errors

    for index, (raw_product_id, raw_quantity) in enumerate(zip(product_ids, quantities), start=1):
        product_id = raw_product_id.strip()
        if not product_id:
            continue  # skip empty rows

        try:
            quantity = int(raw_quantity)
        except (TypeError, ValueError):
            errors.append(f"Row {index}: quantity must be a whole number.")
            continue

        if quantity <= 0:
            errors.append(f"Row {index}: quantity must be greater than zero.")
            continue

        items.append({"product_id": product_id, "quantity": quantity})

    if not items and not errors:
        errors.append("Please add at least one product to the bill.")

    return items, errors


def parse_denomination_counts(post_data, denomination_values):
    """
    Parses `denom_<value>` fields from the raw POST data into {value: count}.
    Missing/blank fields default to 0.
    """
    counts = {}
    errors = []
    for value in denomination_values:
        raw = post_data.get(f"denom_{value}", "").strip()
        if raw == "":
            counts[value] = 0
            continue
        try:
            count = int(raw)
            if count < 0:
                raise ValueError
            counts[value] = count
        except ValueError:
            errors.append(f"Denomination count for {value} must be a non-negative whole number.")
            counts[value] = 0
    return counts, errors
