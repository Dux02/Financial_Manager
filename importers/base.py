from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol


@dataclass(frozen=True)
class ParsedTransaction:
    """Bank-agnostic DTO produced by any BankImporter."""

    external_id: str
    own_iban: str
    own_bic: str
    booking_date: date
    amount_cents: int
    currency: str
    description: str
    counterparty_name: str
    counterparty_iban: str | None = None
    raw_metadata: dict[str, Any] = field(default_factory=dict)


class BankImporter(Protocol):
    """Interface that every bank statement parser implements."""

    bank_name: str

    def parse(self, raw_bytes: bytes) -> list[ParsedTransaction]:
        """Parse raw bank statement bytes into normalized ParsedTransactions."""
        ...
