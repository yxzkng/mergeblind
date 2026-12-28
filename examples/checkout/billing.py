"""Tiny checkout API for the pull request walkthrough."""


def total(cents, *, currency):
    return f"{currency} {cents // 100}.{cents % 100:02d}"
