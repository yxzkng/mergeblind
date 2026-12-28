"""Tiny checkout API for the pull request walkthrough."""


def receipt(order_id):
    return f"Receipt #{order_id}"


def total(cents):
    return f"USD {cents // 100}.{cents % 100:02d}"
