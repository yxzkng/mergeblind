"""Build a receipt preview without sending any email."""
import os

from .billing import receipt, total


def preview(order_id, cents):
    host = os.environ["MAIL_HOST"]
    subject = receipt(order_id)
    amount = total(cents)
    return host, subject, amount
