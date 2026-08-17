"""
Core business logic for the billing system:
 - denomination breakdown of a change/balance amount
 - asynchronous invoice email sending
"""

import logging
import threading
from decimal import ROUND_FLOOR, Decimal

from django.core.mail import EmailMessage
from django.db import connection
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


def floor_to_integer(amount: Decimal) -> Decimal:
    """
    Round an amount DOWN to the nearest whole currency unit.
    e.g. 2357.60 -> 2357.00
    (Assumption: the smallest denomination in circulation is 1, so paise/cents
    below that cannot be physically returned to the customer.)
    """
    return amount.quantize(Decimal("1"), rounding=ROUND_FLOOR)


def compute_denomination_breakdown(balance: Decimal, available_denominations):
    """
    Greedily break `balance` down into currency denominations, constrained by how
    many of each denomination are actually available in the shop.

    `available_denominations` is an iterable of (value, count) tuples.

    Returns a tuple: (breakdown: dict[int, int], remaining_undispensed: Decimal)
    `remaining_undispensed` is > 0 if the shop does not have enough denominations
    to make up the exact balance (this can legitimately happen and is surfaced to
    the user rather than silently swallowed).
    """
    breakdown = {}
    remaining = Decimal(balance)

    # Largest denomination first (classic greedy change-making).
    sorted_denoms = sorted(available_denominations, key=lambda d: d[0], reverse=True)

    for value, count in sorted_denoms:
        if remaining <= 0:
            break
        if value <= 0 or count <= 0:
            continue
        value_dec = Decimal(value)
        max_usable = int(remaining // value_dec)
        used = min(max_usable, count)
        if used > 0:
            breakdown[value] = used
            remaining -= value_dec * used

    remaining = remaining.quantize(Decimal("0.01"))
    return breakdown, remaining


def send_invoice_email_async(purchase_id):
    """
    Kick off a background thread that renders and sends the invoice email for the
    given purchase, without blocking the HTTP response.

    NOTE / assumption: a lightweight `threading.Thread` is used here (rather than a
    task queue like Celery + Redis/RabbitMQ) to keep the project dependency-free and
    trivially runnable on any machine, per the task's "simple app" guidance. For a
    production deployment at scale, swapping this for a proper task queue is
    recommended - the call site (see views.py) is already isolated to make that swap
    easy.
    """
    thread = threading.Thread(
        target=_send_invoice_email,
        args=(purchase_id,),
        daemon=True,
        name=f"invoice-email-{purchase_id}",
    )
    thread.start()
    return thread


def _send_invoice_email(purchase_id):
    # Imported here to avoid a circular import (utils <-> models).
    from .models import Purchase

    try:
        purchase = Purchase.objects.select_related(None).prefetch_related("items").get(
            pk=purchase_id
        )
        subject = f"Your invoice #{purchase.pk}"
        body = render_to_string(
            "billing/email/invoice_email.txt",
            {"purchase": purchase, "items": purchase.items.all()},
        )
        email = EmailMessage(subject=subject, body=body, to=[purchase.customer_email])
        email.send(fail_silently=False)

        Purchase.objects.filter(pk=purchase_id).update(email_sent=True, email_error="")
    except Exception as exc:  # noqa: BLE001 - we want to capture and record any failure
        logger.exception("Failed to send invoice email for purchase %s", purchase_id)
        try:
            Purchase.objects.filter(pk=purchase_id).update(
                email_sent=False, email_error=str(exc)
            )
        except Exception:  # noqa: BLE001
            logger.exception("Failed to record email error for purchase %s", purchase_id)
    finally:
        # Threads get their own DB connection; close it so it doesn't leak.
        connection.close()
