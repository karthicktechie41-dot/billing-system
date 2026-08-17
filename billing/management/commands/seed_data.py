from decimal import Decimal

from django.core.management.base import BaseCommand

from billing.models import Denomination, Product

SAMPLE_PRODUCTS = [
    {
        "product_id": "P001",
        "name": "Notebook",
        "available_stock": 100,
        "price_per_unit": Decimal("50.00"),
        "tax_percentage": Decimal("5.00"),
    },
    {
        "product_id": "P002",
        "name": "Ball Pen",
        "available_stock": 200,
        "price_per_unit": Decimal("10.00"),
        "tax_percentage": Decimal("5.00"),
    },
    {
        "product_id": "P003",
        "name": "Wireless Mouse",
        "available_stock": 40,
        "price_per_unit": Decimal("650.00"),
        "tax_percentage": Decimal("18.00"),
    },
    {
        "product_id": "P004",
        "name": "USB-C Cable",
        "available_stock": 75,
        "price_per_unit": Decimal("199.00"),
        "tax_percentage": Decimal("18.00"),
    },
    {
        "product_id": "P005",
        "name": "Desk Lamp",
        "available_stock": 25,
        "price_per_unit": Decimal("899.00"),
        "tax_percentage": Decimal("12.00"),
    },
]

# Matches the denomination values shown in the task's Page 1 mockup.
DEFAULT_DENOMINATIONS = [500, 50, 20, 10, 5, 2, 1]


class Command(BaseCommand):
    help = "Seeds sample products and default cash denominations for the billing system."

    def handle(self, *args, **options):
        created_products = 0
        for data in SAMPLE_PRODUCTS:
            _, created = Product.objects.get_or_create(
                product_id=data["product_id"], defaults=data
            )
            if created:
                created_products += 1

        created_denoms = 0
        for value in DEFAULT_DENOMINATIONS:
            _, created = Denomination.objects.get_or_create(
                value=value, defaults={"count": 20}
            )
            if created:
                created_denoms += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seed complete: {created_products} product(s) and "
                f"{created_denoms} denomination(s) created (existing records left untouched)."
            )
        )
