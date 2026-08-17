import threading
from decimal import Decimal

from django.core import mail
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from .models import Denomination, Product, Purchase
from .utils import compute_denomination_breakdown, floor_to_integer


class DenominationBreakdownTests(TestCase):
    def test_exact_breakdown(self):
        breakdown, remaining = compute_denomination_breakdown(
            Decimal("643.00"), [(500, 1), (50, 2), (20, 2), (10, 0), (5, 0), (2, 1), (1, 1)]
        )
        self.assertEqual(breakdown, {500: 1, 50: 2, 20: 2, 2: 1, 1: 1})
        self.assertEqual(remaining, Decimal("0.00"))

    def test_insufficient_denominations_reports_remainder(self):
        breakdown, remaining = compute_denomination_breakdown(
            Decimal("50.00"), [(20, 1)]
        )
        self.assertEqual(breakdown, {20: 1})
        self.assertEqual(remaining, Decimal("30.00"))

    def test_zero_balance(self):
        breakdown, remaining = compute_denomination_breakdown(Decimal("0.00"), [(500, 5)])
        self.assertEqual(breakdown, {})
        self.assertEqual(remaining, Decimal("0.00"))


class FloorToIntegerTests(TestCase):
    def test_floors_down(self):
        self.assertEqual(floor_to_integer(Decimal("2357.60")), Decimal("2357"))

    def test_whole_number_unchanged(self):
        self.assertEqual(floor_to_integer(Decimal("100.00")), Decimal("100"))


class GenerateBillFlowTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            product_id="P001",
            name="Notebook",
            available_stock=10,
            price_per_unit=Decimal("50.00"),
            tax_percentage=Decimal("5.00"),
        )
        Denomination.objects.create(value=500, count=5)
        Denomination.objects.create(value=50, count=5)
        Denomination.objects.create(value=20, count=5)
        Denomination.objects.create(value=10, count=5)
        Denomination.objects.create(value=5, count=5)
        Denomination.objects.create(value=2, count=5)
        Denomination.objects.create(value=1, count=5)

    def _post(self, extra=None):
        data = {
            "customer_email": "customer@example.com",
            "product_id": ["P001"],
            "quantity": ["2"],
            "cash_paid": "200",
            "denom_500": "5",
            "denom_50": "5",
            "denom_20": "5",
            "denom_10": "5",
            "denom_5": "5",
            "denom_2": "5",
            "denom_1": "5",
        }
        if extra:
            data.update(extra)
        return self.client.post(reverse("billing:generate_bill"), data)

    def test_successful_bill_creates_purchase_and_updates_stock(self):
        response = self._post()
        self.assertEqual(response.status_code, 302)

        purchase = Purchase.objects.get()
        self.assertEqual(purchase.customer_email, "customer@example.com")
        # 2 x 50 = 100, tax 5% = 5.00 -> net 105.00
        self.assertEqual(purchase.total_price_without_tax, Decimal("100.00"))
        self.assertEqual(purchase.total_tax_payable, Decimal("5.00"))
        self.assertEqual(purchase.net_price, Decimal("105.00"))
        self.assertEqual(purchase.rounded_net_price, Decimal("105"))
        self.assertEqual(purchase.cash_paid, Decimal("200.00"))
        self.assertEqual(purchase.balance_amount, Decimal("95.00"))

        self.product.refresh_from_db()
        self.assertEqual(self.product.available_stock, 8)

    def test_insufficient_stock_is_rejected(self):
        response = self._post({"quantity": ["999"]})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Purchase.objects.count(), 0)

    def test_insufficient_cash_is_rejected(self):
        response = self._post({"cash_paid": "1"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Purchase.objects.count(), 0)

    def test_unknown_product_is_rejected(self):
        response = self._post({"product_id": ["DOES-NOT-EXIST"]})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Purchase.objects.count(), 0)

    def test_bill_detail_and_purchase_list_views(self):
        self._post()
        purchase = Purchase.objects.get()

        detail_response = self.client.get(
            reverse("billing:bill_detail", args=[purchase.pk])
        )
        self.assertEqual(detail_response.status_code, 200)

        list_response = self.client.get(
            reverse("billing:purchase_list"), {"customer_email": "customer@example.com"}
        )
        self.assertEqual(list_response.status_code, 200)
        self.assertContains(list_response, "item(s)")


class AsyncInvoiceEmailTests(TransactionTestCase):
    """
    Uses TransactionTestCase (rather than TestCase) so that the real DB commit
    happens and Django's transaction.on_commit hook - which kicks off the
    background email thread - actually fires, matching production behaviour.
    """

    def setUp(self):
        Product.objects.create(
            product_id="P001",
            name="Notebook",
            available_stock=10,
            price_per_unit=Decimal("50.00"),
            tax_percentage=Decimal("5.00"),
        )
        for value in (500, 50, 20, 10, 5, 2, 1):
            Denomination.objects.create(value=value, count=5)

    def test_invoice_email_is_sent_in_background(self):
        response = self.client.post(
            reverse("billing:generate_bill"),
            {
                "customer_email": "customer@example.com",
                "product_id": ["P001"],
                "quantity": ["2"],
                "cash_paid": "200",
                "denom_500": "5",
                "denom_50": "5",
                "denom_20": "5",
                "denom_10": "5",
                "denom_5": "5",
                "denom_2": "5",
                "denom_1": "5",
            },
        )
        self.assertEqual(response.status_code, 302)

        purchase = Purchase.objects.get()

        # Wait for the background email thread to finish before asserting.
        for thread in threading.enumerate():
            if thread.name == f"invoice-email-{purchase.pk}":
                thread.join(timeout=5)

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("customer@example.com", mail.outbox[0].to)

        purchase.refresh_from_db()
        self.assertTrue(purchase.email_sent)
