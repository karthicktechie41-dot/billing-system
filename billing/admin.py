from django.contrib import admin

from .models import Denomination, Product, Purchase, PurchaseItem


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("product_id", "name", "available_stock", "price_per_unit", "tax_percentage")
    search_fields = ("product_id", "name")
    list_editable = ("available_stock", "price_per_unit", "tax_percentage")


@admin.register(Denomination)
class DenominationAdmin(admin.ModelAdmin):
    list_display = ("value", "count")
    list_editable = ("count",)
    ordering = ("-value",)


class PurchaseItemInline(admin.TabularInline):
    model = PurchaseItem
    extra = 0
    readonly_fields = [f.name for f in PurchaseItem._meta.fields if f.name != "id"]
    can_delete = False


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer_email",
        "created_at",
        "rounded_net_price",
        "cash_paid",
        "balance_amount",
        "email_sent",
    )
    list_filter = ("email_sent", "created_at")
    search_fields = ("customer_email",)
    readonly_fields = [f.name for f in Purchase._meta.fields if f.name != "id"]
    inlines = [PurchaseItemInline]

    def has_add_permission(self, request):
        # Purchases should only be created through the billing flow, not manually.
        return False
