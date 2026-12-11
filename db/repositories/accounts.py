from __future__ import annotations

import sqlite3

from db.connection import Database
from domain.iban import IBAN
from domain.models import Account


def _row_to_account(row: sqlite3.Row) -> Account:
    return Account(
        id=row["id"],
        iban=IBAN(row["iban"]),
        name=row["name"],
        bic=row["bic"],
    )


class AccountRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def list_all(self) -> list[Account]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT id, iban, name, bic FROM accounts ORDER BY name, iban"
            ).fetchall()
        return [_row_to_account(r) for r in rows]

    def get_by_id(self, account_id: int) -> Account | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT id, iban, name, bic FROM accounts WHERE id = ?",
                (account_id,),
            ).fetchone()
        return _row_to_account(row) if row else None

    def get_by_iban(self, iban: IBAN | str) -> Account | None:
        normalized = str(iban if isinstance(iban, IBAN) else IBAN(iban))
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT id, iban, name, bic FROM accounts WHERE iban = ?",
                (normalized,),
            ).fetchone()
        return _row_to_account(row) if row else None

    def get_all_ibans(self) -> set[str]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT iban FROM accounts").fetchall()
        return {row["iban"] for row in rows}

    def get_or_create(self, iban: IBAN | str, name: str | None = None, bic: str = "") -> Account:
        iban_obj = iban if isinstance(iban, IBAN) else IBAN(iban)
        existing = self.get_by_iban(iban_obj)
        if existing is not None:
            return existing

        display_name = (name or "").strip() or f"Account {iban_obj.value[-4:]}"
        with self.db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO accounts (iban, name, bic) VALUES (?, ?, ?)",
                (iban_obj.value, display_name, bic.strip()),
            )
            account_id = cur.lastrowid
        return Account(id=account_id, iban=iban_obj, name=display_name, bic=bic.strip())

    def rename(self, account_id: int, new_name: str) -> None:
        cleaned = new_name.strip()
        if not cleaned:
            raise ValueError("Account name cannot be empty.")
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE accounts SET name = ? WHERE id = ?",
                (cleaned, account_id),
            )
