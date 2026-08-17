# Billing System (Django)

A small, production-style Django app implementing a two/three-page billing
workflow: enter a bill → view the computed invoice (with change-denomination
breakdown) → look up a customer's previous purchases.

## Features

- **Product catalog** with `product_id`, `name`, `available_stock`,
  `price_per_unit`, `tax_percentage` — manageable via the Django admin (CRUD).
- **Page 1 — Billing form**: customer email, dynamically-added
  Product ID / Quantity rows ("Add New" button, pure JS, no frameworks),
  a denominations section reflecting the shop's current cash till, and a
  "cash paid by customer" field.
- **Page 2 — Generated bill**: per-item price/tax breakdown, totals, the
  floor-rounded payable amount, and the exact denomination breakdown of the
  change to hand back to the customer (limited by what's actually available
  in the till).
- **Page 3 — Previous purchases**: look up a customer by email, see their
  past purchases, and drill into any one of them to see exactly what was
  bought (reuses the Page 2 template).
- **Asynchronous invoice email**: sent in a background thread so submitting
  the bill isn't blocked on SMTP; success/failure is recorded on the
  `Purchase` record. Uses the console email backend by default so the app
  runs immediately with zero external setup.
- Stock is decremented on each sale; the shop's denomination counts are
  decremented by whatever was handed back as change.
- 11 automated tests covering the denomination algorithm, rounding, and the
  full bill-generation flow (success + every validation failure path).

## Requirements

- Python 3.10+
- See `requirements.txt` (just Django).

## Setup

```bash
# 1. Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Apply database migrations
python manage.py migrate

# 4. Seed sample products + default denominations (idempotent, safe to re-run)
python manage.py seed_data

# 5. (Optional) create an admin superuser to manage products/denominations
python manage.py createsuperuser

# 6. Run the dev server
python manage.py runserver
```

Then open:

- `http://127.0.0.1:8000/` — Page 1, the billing form
- `http://127.0.0.1:8000/purchases/` — Page 3, previous purchases lookup
- `http://127.0.0.1:8000/admin/` — CRUD for products and denominations

`seed_data` creates 5 sample products (`P001`–`P005`) and the default
denomination values from the task's mockup (500, 50, 20, 10, 5, 2, 1), each
with a starting till count of 20, so you can try the flow immediately.

## Running the tests

```bash
python manage.py test billing -v 2
```

All 11 tests should pass. They cover:
- The denomination-breakdown (greedy change-making) algorithm, including the
  case where the till doesn't have enough denominations to make exact change.
- Floor-rounding of the net payable amount.
- A full successful bill (stock deduction, totals, balance, redirect).
- Rejection of insufficient stock, insufficient cash, and unknown product IDs.
- The bill-detail and previous-purchases pages.
- That the invoice email is actually sent (asynchronously) and the `Purchase`
  record is updated to reflect that.

## Sending real emails

By default `DJANGO_EMAIL_BACKEND` is the console backend — emails are printed
to the terminal running `runserver`, not actually sent, so the project runs
anywhere with no mail server configuration. To send real emails, set these
environment variables before starting the server:

```bash
export DJANGO_EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
export DJANGO_EMAIL_HOST=smtp.yourprovider.com
export DJANGO_EMAIL_PORT=587
export DJANGO_EMAIL_HOST_USER=you@example.com
export DJANGO_EMAIL_HOST_PASSWORD=your-password
export DJANGO_EMAIL_USE_TLS=True
export DJANGO_DEFAULT_FROM_EMAIL=billing@yourshop.com
```

## Assumptions

Since the task explicitly invites implementing based on reasonable
assumptions where the spec is ambiguous, here's what was assumed and why:

1. **"Rounded down value"** means flooring to the nearest whole currency unit
   (e.g. 2357.60 → 2357), matching the worked example in the task's Page 2
   mockup. The smallest denomination in the system is 1, so nothing smaller
   can physically be returned as change.
2. **The Denominations section on Page 1 represents the shop's current cash
   till**, entered/confirmed by the cashier at billing time (pre-filled from
   the database, editable). After a bill is generated, whatever was handed
   out as change is deducted from that till and persisted, so the next bill
   starts from an accurate count. The cash denominations the *customer* pays
   with are out of scope (only the total `cash_paid` amount is collected, per
   the mockup).
3. **If the till can't make exact change**, the bill is still generated (the
   sale already happened) — the best possible change is given, and the
   shortfall is shown on the bill page rather than silently ignored or
   blocking the sale entirely. This felt more realistic than refusing to
   complete a sale over an unrelated cash-drawer shortage.
4. **Money fields use `Decimal`, not native `float`**, even though the spec
   says "float" — this avoids classic binary floating-point rounding bugs in
   monetary calculations (e.g. `0.1 + 0.2 != 0.3`). Decimal is the standard,
   recommended practice for currency in Django and is exposed identically in
   forms/templates.
5. **Async email uses a plain `threading.Thread`**, not Celery/RabbitMQ/Redis.
   This keeps the project dependency-free and trivially runnable on any
   evaluator's machine (`pip install -r requirements.txt` is genuinely all
   that's needed), while still satisfying "send the invoice ... in the
   background (asynchronously)". The call site (`views.generate_bill`) is
   isolated behind `utils.send_invoice_email_async`, so swapping in a real
   task queue for a production deployment is a small, contained change.
   `Purchase.email_sent` / `Purchase.email_error` record the outcome so
   failures are inspectable in the admin.
6. **Duplicate Product ID rows** submitted in one bill (e.g. the same product
   ID added twice via "Add New") are aggregated into a single line rather
   than rejected or treated as two separate lines.
7. **Product prices/tax are snapshotted onto `PurchaseItem`** at sale time,
   so historical invoices remain accurate even if a product's price or tax
   rate changes later.
8. Product IDs are used directly as the primary key (they're already meant
   to be unique identifiers), avoiding a redundant surrogate key.

## Project structure

```
billing_system/
├── billing/                     # the app
│   ├── models.py                # Product, Denomination, Purchase, PurchaseItem
│   ├── forms.py                 # form + raw POST parsing for dynamic rows
│   ├── views.py                 # billing_form, generate_bill, bill_detail, purchase_list
│   ├── utils.py                 # denomination breakdown algorithm, async email
│   ├── admin.py                 # CRUD for products/denominations
│   ├── urls.py
│   ├── tests.py                 # 11 automated tests
│   ├── management/commands/seed_data.py
│   └── templates/billing/       # billing_form.html, bill_detail.html, purchase_list.html, email/
├── billing_system/               # project settings/urls
├── manage.py
├── requirements.txt
└── README.md
```
