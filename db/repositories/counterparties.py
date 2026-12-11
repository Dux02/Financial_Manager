from __future__ import annotations

import sqlite3

from db.connection import Database
from domain.iban import IBAN
from domain.models import Counterparty


def _row_to_counterparty(row: sqlite3.Row) -> Counterparty:
    return Counterparty(
        id=row["id"],
        name=row["name"],
        iban=IBAN(row["iban"]) if row["iban"] else None,
    )


class CounterpartyRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get_by_id(self, counterparty_id: int) -> Counterparty | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT id, name, iban FROM counterparties WHERE id = ?",
                (counterparty_id,),
            ).fetchone()
        return _row_to_counterparty(row) if row else None

    def get_or_create(self, name: str, iban: str | None = None) -> Counterparty:
        cleaned_name = name.strip() or "Unknown Counterparty"
        iban_obj = IBAN(iban) if iban and iban.strip() else None

        with self.db.connect() as conn:
            if iban_obj is not None:
                row = conn.execute(
                    "SELECT id, name, iban FROM counterparties WHERE iban = ?",
                    (iban_obj.value,),
                ).fetchone()
                if row is not None:
                    return _row_to_counterparty(row)
            else:
                row = conn.execute(
                    "SELECT id, name, iban FROM counterparties WHERE iban IS NULL AND LOWER(name) = LOWER(?)",
                    (cleaned_name,),
                ).fetchone()
                if row is not None:
                    return _row_to_counterparty(row)

            cur = conn.execute(
                "INSERT INTO counterparties (name, iban) VALUES (?, ?)",
                (cleaned_name, iban_obj.value if iban_obj else None),
            )
            return Counterparty(id=cur.lastrowid, name=cleaned_name, iban=iban_obj)
