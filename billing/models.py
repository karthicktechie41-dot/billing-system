from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


class Product(models.Model):
    """A sellable product available in the shop."""

    product_id = models.CharField(
        max_length=50,
        primary_key=True,
        help_text="Unique identifier for the product (SKU).",
    )
    name = models.CharField(max_length=255)
    available_stock = models.PositiveIntegerField(
        default=0, help_text="Number of units currently in stock."
    )
    price_per_unit = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Price of a single unit, before tax.",
    )
    tax_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Tax percentage applied to this product, e.g. 18.00 for 18%.",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.product_id} - {self.name}"


class Denomination(models.Model):
    """Represents the shop's cash till: how many notes/coins of each value are on hand."""

    value = models.PositiveIntegerField(
        unique=True, help_text="Face value of the note/coin, e.g. 500, 100, 50 ..."
    )
    count = models.PositiveIntegerField(
        default=0, help_text="How many of this denomination are currently available in the shop."
    )

    class Meta:
        ordering = ["-value"]

    def __str__(self):
        return f"{self.value} x {self.count}"


class Purchase(models.Model):
    """A single billing transaction (an invoice/bill)."""

    customer_email = models.EmailField()
    created_at = models.DateTimeField(auto_now_add=True)

    total_price_without_tax = models.DecimalField(max_digits=12, decimal_places=2)
    total_tax_payable = models.DecimalField(max_digits=12, decimal_places=2)
    net_price = models.DecimalField(max_digits=12, decimal_places=2)
    rounded_net_price = models.DecimalField(max_digits=12, decimal_places=2)

    cash_paid = models.DecimalField(max_digits=12, decimal_places=2)
    balance_amount = models.DecimalField(max_digits=12, decimal_places=2)

    # Breakdown of the balance returned to the customer, e.g. {"500": 1, "50": 2}
    balance_denomination_breakdown = models.JSONField(default=dict, blank=True)
    # Any part of the balance that could NOT be made up from available denominations.
    undispensed_balance = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )

    email_sent = models.BooleanField(default=False)
    email_error = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Purchase #{self.pk} ({self.customer_email})"


class PurchaseItem(models.Model):
    """
    A single line item in a purchase. Product details are snapshotted at the time
    of purchase so historical bills remain accurate even if product data changes later.
    """

    purchase = models.ForeignKey(Purchase, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(
        Product, related_name="purchase_items", on_delete=models.SET_NULL, null=True
    )

    product_id_snapshot = models.CharField(max_length=50)
    product_name_snapshot = models.CharField(max_length=255)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()
    purchase_price = models.DecimalField(max_digits=12, decimal_places=2)
    tax_percentage = models.DecimalField(max_digits=5, decimal_places=2)
    tax_payable = models.DecimalField(max_digits=12, decimal_places=2)
    total_price = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.product_id_snapshot} x {self.quantity}"
