from django.urls import path

from . import views

app_name = "billing"

urlpatterns = [
    path("", views.billing_form, name="billing_form"),
    path("generate-bill/", views.generate_bill, name="generate_bill"),
    path("bill/<int:purchase_id>/", views.bill_detail, name="bill_detail"),
    path("purchases/", views.purchase_list, name="purchase_list"),
]
