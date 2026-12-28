"""Build a receipt preview without sending any email."""
import os

from .billing import total


def preview(order_id, cents):
    host = os.environ["SMTP_HOST"]
    subject = f"Receipt #{order_id}"
    amount = total(cents, currency="USD")
    return host, subject, amount
