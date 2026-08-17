from collections import OrderedDict
from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .forms import BillForm, PreviousPurchasesForm, parse_bill_items, parse_denomination_counts
from .models import Denomination, Product, Purchase, PurchaseItem
from .utils import compute_denomination_breakdown, floor_to_integer, send_invoice_email_async


def billing_form(request):
    """Page 1: the billing entry form."""
    denominations = Denomination.objects.all().order_by("-value")
    context = {
        "denominations": denominations,
        "form": BillForm(),
    }
    return render(request, "billing/billing_form.html", context)


@transaction.atomic
def generate_bill(request):
    """
    Handles submission of Page 1. Validates everything, computes the bill,
    persists it, updates stock/till, kicks off the async invoice email, and
    redirects to the Page 2 bill-detail view.

    On validation failure, re-renders Page 1 with the entered data preserved and
    error messages shown, so the cashier doesn't have to re-type everything.
    """
    if request.method != "POST":
        return redirect("billing:billing_form")

    denominations = list(Denomination.objects.all().order_by("-value"))
    denomination_values = [d.value for d in denominations]

    form = BillForm(request.POST)
    items_raw, item_errors = parse_bill_items(request.POST)
    denom_counts_entered, denom_errors = parse_denomination_counts(
        request.POST, denomination_values
    )

    errors = list(item_errors) + list(denom_errors)

    if not form.is_valid():
        for field, field_errors in form.errors.items():
            for err in field_errors:
                errors.append(f"{field}: {err}")

    # ---- Resolve products & aggregate duplicate rows ----
    aggregated_quantities = OrderedDict()
    if not errors:
        for row in items_raw:
            aggregated_quantities[row["product_id"]] = (
                aggregated_quantities.get(row["product_id"], 0) + row["quantity"]
            )

    resolved_items = []
    if not errors:
        for product_id, quantity in aggregated_quantities.items():
            try:
                product = Product.objects.select_for_update().get(pk=product_id)
            except Product.DoesNotExist:
                errors.append(f"Product '{product_id}' was not found.")
                continue

            if quantity > product.available_stock:
                errors.append(
                    f"Insufficient stock for '{product.name}' ({product.product_id}): "
                    f"requested {quantity}, only {product.available_stock} available."
                )
                continue

            resolved_items.append({"product": product, "quantity": quantity})

    if errors:
        for err in errors:
            messages.error(request, err)
        context = {
            "denominations": denominations,
            "form": form,
        }
        return render(request, "billing/billing_form.html", context, status=400)

    # ---- Compute totals ----
    total_without_tax = Decimal("0.00")
    total_tax = Decimal("0.00")
    line_items = []

    for entry in resolved_items:
        product = entry["product"]
        quantity = entry["quantity"]

        purchase_price = (product.price_per_unit * quantity).quantize(Decimal("0.01"))
        tax_payable = (purchase_price * product.tax_percentage / Decimal("100")).quantize(
            Decimal("0.01")
        )
        item_total = purchase_price + tax_payable

        total_without_tax += purchase_price
        total_tax += tax_payable

        line_items.append(
            {
                "product": product,
                "quantity": quantity,
                "unit_price": product.price_per_unit,
                "purchase_price": purchase_price,
                "tax_percentage": product.tax_percentage,
                "tax_payable": tax_payable,
                "total_price": item_total,
            }
        )

    net_price = total_without_tax + total_tax
    rounded_net_price = floor_to_integer(net_price)
    cash_paid = form.cleaned_data["cash_paid"]

    if cash_paid < rounded_net_price:
        messages.error(
            request,
            f"Cash paid (₹{cash_paid}) is less than the amount payable (₹{rounded_net_price}).",
        )
        context = {"denominations": denominations, "form": form}
        return render(request, "billing/billing_form.html", context, status=400)

    balance_amount = (cash_paid - rounded_net_price).quantize(Decimal("0.01"))

    available_denoms_for_change = [
        (d.value, denom_counts_entered.get(d.value, 0)) for d in denominations
    ]
    breakdown, undispensed = compute_denomination_breakdown(
        balance_amount, available_denoms_for_change
    )

    # ---- Persist everything ----
    purchase = Purchase.objects.create(
        customer_email=form.cleaned_data["customer_email"],
        total_price_without_tax=total_without_tax,
        total_tax_payable=total_tax,
        net_price=net_price,
        rounded_net_price=rounded_net_price,
        cash_paid=cash_paid,
        balance_amount=balance_amount,
        balance_denomination_breakdown={str(k): v for k, v in breakdown.items()},
        undispensed_balance=undispensed,
    )

    for line in line_items:
        product = line["product"]
        PurchaseItem.objects.create(
            purchase=purchase,
            product=product,
            product_id_snapshot=product.product_id,
            product_name_snapshot=product.name,
            unit_price=line["unit_price"],
            quantity=line["quantity"],
            purchase_price=line["purchase_price"],
            tax_percentage=line["tax_percentage"],
            tax_payable=line["tax_payable"],
            total_price=line["total_price"],
        )
        # Deduct sold stock.
        product.available_stock -= line["quantity"]
        product.save(update_fields=["available_stock"])

    # Update the shop's cash till: the entered counts reflect the current till
    # state, minus whatever was just handed out as change.
    denom_by_value = {d.value: d for d in denominations}
    for value, entered_count in denom_counts_entered.items():
        used = breakdown.get(value, 0)
        denom = denom_by_value[value]
        denom.count = max(entered_count - used, 0)
        denom.save(update_fields=["count"])

    # Send the invoice email in the background so the response isn't blocked.
    transaction.on_commit(lambda: send_invoice_email_async(purchase.pk))

    return redirect(reverse("billing:bill_detail", args=[purchase.pk]))


def bill_detail(request, purchase_id):
    """Page 2: shows the computed bill / invoice for a given purchase."""
    purchase = get_object_or_404(Purchase, pk=purchase_id)
    items = purchase.items.all()
    breakdown = [
        (int(value), count)
        for value, count in sorted(
            purchase.balance_denomination_breakdown.items(), key=lambda kv: -int(kv[0])
        )
    ]
    context = {
        "purchase": purchase,
        "items": items,
        "breakdown": breakdown,
    }
    return render(request, "billing/bill_detail.html", context)


def purchase_list(request):
    """Lists previous purchases for a customer email, entered via a small form."""
    form = PreviousPurchasesForm(request.GET or None)
    purchases = None
    if form.is_valid():
        purchases = Purchase.objects.filter(
            customer_email=form.cleaned_data["customer_email"]
        ).order_by("-created_at")

    context = {"form": form, "purchases": purchases}
    return render(request, "billing/purchase_list.html", context)
