from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from domain.iban import IBAN


def format_cents(amount_cents: int, currency: str = "EUR") -> str:
    """Format signed integer cents for display (e.g. -1250 -> '-€12.50')."""
    sign = "-" if amount_cents < 0 else ""
    abs_cents = abs(amount_cents)
    euros, cents = divmod(abs_cents, 100)
    symbol = "€" if currency.upper() == "EUR" else f"{currency.upper()} "
    return f"{sign}{symbol}{euros:,}.{cents:02d}"


@dataclass(frozen=True)
class Account:
    """One of the user's own bank accounts (checking, savings), identified by IBAN."""

    id: int | None
    iban: IBAN
    name: str
    bic: str = ""


@dataclass(frozen=True)
class Counterparty:
    """An external person, merchant, or organization on the other side of a Transaction."""

    id: int | None
    name: str
    iban: IBAN | None = None


@dataclass(frozen=True)
class Category:
    """A user-defined Category (parent_id is None) or Subcategory (parent_id is set)."""

    id: int | None
    name: str
    parent_id: int | None = None
    color: str = "#64748b"

    @property
    def is_subcategory(self) -> bool:
        return self.parent_id is not None


@dataclass(frozen=True)
class StatementImport:
    """Record of a single bank statement file loaded into the system."""

    id: int | None
    bank_name: str
    filename: str
    imported_at: datetime
    rows_imported: int
    rows_skipped: int


@dataclass(frozen=True)
class Transaction:
    """A single money movement on an Account with signed integer cents and booking date."""

    id: int | None
    external_id: str
    account_id: int
    booking_date: date
    amount_cents: int
    currency: str
    description: str
    counterparty_id: int | None = None
    import_id: int | None = None
    category_id: int | None = None
    subcategory_id: int | None = None
    is_transfer: bool = False
    raw_metadata: dict[str, Any] = field(default_factory=dict)

    # Optional denormalized display fields populated by joined queries
    account_name: str = ""
    account_iban: str = ""
    counterparty_name: str = ""
    counterparty_iban: str = ""
    category_name: str = ""
    subcategory_name: str = ""

    @property
    def is_uncategorized(self) -> bool:
        return not self.is_transfer and self.category_id is None

    @property
    def is_expense(self) -> bool:
        return self.amount_cents < 0

    @property
    def is_income(self) -> bool:
        return self.amount_cents > 0
