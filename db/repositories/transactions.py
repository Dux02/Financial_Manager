from __future__ import annotations

import json
import sqlite3
from datetime import date

from db.connection import Database
from domain.models import Transaction

_SELECT_JOINED = """
SELECT
    t.id,
    t.external_id,
    t.account_id,
    t.counterparty_id,
    t.import_id,
    t.booking_date,
    t.amount_cents,
    t.currency,
    t.description,
    t.category_id,
    t.subcategory_id,
    t.is_transfer,
    t.raw_metadata,
    a.name AS account_name,
    a.iban AS account_iban,
    COALESCE(cp.name, '') AS counterparty_name,
    COALESCE(cp.iban, '') AS counterparty_iban,
    COALESCE(cat.name, '') AS category_name,
    COALESCE(sub.name, '') AS subcategory_name
FROM transactions t
JOIN accounts a ON a.id = t.account_id
LEFT JOIN counterparties cp ON cp.id = t.counterparty_id
LEFT JOIN categories cat ON cat.id = t.category_id
LEFT JOIN categories sub ON sub.id = t.subcategory_id
"""


def _row_to_transaction(row: sqlite3.Row) -> Transaction:
    return Transaction(
        id=row["id"],
        external_id=row["external_id"],
        account_id=row["account_id"],
        counterparty_id=row["counterparty_id"],
        import_id=row["import_id"],
        booking_date=date.fromisoformat(row["booking_date"]),
        amount_cents=row["amount_cents"],
        currency=row["currency"],
        description=row["description"],
        category_id=row["category_id"],
        subcategory_id=row["subcategory_id"],
        is_transfer=bool(row["is_transfer"]),
        raw_metadata=json.loads(row["raw_metadata"] or "{}"),
        account_name=row["account_name"],
        account_iban=row["account_iban"],
        counterparty_name=row["counterparty_name"],
        counterparty_iban=row["counterparty_iban"],
        category_name=row["category_name"],
        subcategory_name=row["subcategory_name"],
    )


class TransactionRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def insert_ignore(self, tx: Transaction) -> bool:
        """Insert a Transaction if its external_id does not exist. Returns True if inserted."""
        with self.db.connect() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO transactions (
                    external_id,
                    account_id,
                    counterparty_id,
                    import_id,
                    booking_date,
                    amount_cents,
                    currency,
                    description,
                    category_id,
                    subcategory_id,
                    is_transfer,
                    raw_metadata
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tx.external_id,
                    tx.account_id,
                    tx.counterparty_id,
                    tx.import_id,
                    tx.booking_date.isoformat(),
                    tx.amount_cents,
                    tx.currency,
                    tx.description,
                    tx.category_id,
                    tx.subcategory_id,
                    1 if tx.is_transfer else 0,
                    json.dumps(tx.raw_metadata, ensure_ascii=False),
                ),
            )
            return cur.rowcount == 1

    def get_by_id(self, transaction_id: int) -> Transaction | None:
        with self.db.connect() as conn:
            row = conn.execute(
                f"{_SELECT_JOINED} WHERE t.id = ?",
                (transaction_id,),
            ).fetchone()
        return _row_to_transaction(row) if row else None

    def count_uncategorized(self) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM transactions WHERE is_transfer = 0 AND category_id IS NULL"
            ).fetchone()
        return int(row["cnt"]) if row else 0

    def list_uncategorized(
        self,
        exclude_ids: set[int] | None = None,
        limit: int = 50,
    ) -> list[Transaction]:
        clauses = ["t.is_transfer = 0", "t.category_id IS NULL"]
        params: list[object] = []
        if exclude_ids:
            placeholders = ",".join("?" for _ in exclude_ids)
            clauses.append(f"t.id NOT IN ({placeholders})")
            params.extend(sorted(exclude_ids))
        params.append(limit)
        sql = (
            f"{_SELECT_JOINED} "
            f"WHERE {' AND '.join(clauses)} "
            f"ORDER BY t.booking_date DESC, t.id DESC "
            f"LIMIT ?"
        )
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_transaction(r) for r in rows]

    def count_other_uncategorized_for_counterparty(
        self,
        counterparty_id: int,
        exclude_transaction_id: int | None = None,
    ) -> int:
        clauses = [
            "is_transfer = 0",
            "category_id IS NULL",
            "counterparty_id = ?",
        ]
        params: list[object] = [counterparty_id]
        if exclude_transaction_id is not None:
            clauses.append("id != ?")
            params.append(exclude_transaction_id)
        with self.db.connect() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM transactions WHERE {' AND '.join(clauses)}",
                params,
            ).fetchone()
        return int(row["cnt"]) if row else 0

    def assign_category(
        self,
        transaction_id: int,
        category_id: int | None,
        subcategory_id: int | None = None,
        is_transfer: bool = False,
    ) -> None:
        if is_transfer:
            category_id = None
            subcategory_id = None
        if category_id is None:
            subcategory_id = None

        with self.db.connect() as conn:
            if subcategory_id is not None:
                sub = conn.execute(
                    "SELECT parent_id FROM categories WHERE id = ?",
                    (subcategory_id,),
                ).fetchone()
                if sub is None or sub["parent_id"] != category_id:
                    raise ValueError("Subcategory does not belong to the selected Category.")

            conn.execute(
                """
                UPDATE transactions
                SET category_id = ?, subcategory_id = ?, is_transfer = ?
                WHERE id = ?
                """,
                (category_id, subcategory_id, 1 if is_transfer else 0, transaction_id),
            )

    def bulk_assign_uncategorized_by_counterparty(
        self,
        counterparty_id: int,
        category_id: int | None,
        subcategory_id: int | None = None,
        is_transfer: bool = False,
    ) -> list[int]:
        """Assign all currently uncategorized transactions for a Counterparty.

        Returns the list of updated transaction IDs (useful for Undo).
        """
        if is_transfer:
            category_id = None
            subcategory_id = None
        if category_id is None:
            subcategory_id = None

        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT id FROM transactions
                WHERE counterparty_id = ? AND is_transfer = 0 AND category_id IS NULL
                """,
                (counterparty_id,),
            ).fetchall()
            ids = [int(r["id"]) for r in rows]
            if not ids:
                return []

            placeholders = ",".join("?" for _ in ids)
            conn.execute(
                f"""
                UPDATE transactions
                SET category_id = ?, subcategory_id = ?, is_transfer = ?
                WHERE id IN ({placeholders})
                """,
                [category_id, subcategory_id, 1 if is_transfer else 0, *ids],
            )
            return ids

    def mark_transfers_for_own_ibans(self, own_ibans: set[str]) -> int:
        """Mark existing transactions whose counterparty IBAN is one of the user's own Accounts."""
        if not own_ibans:
            return 0
        placeholders = ",".join("?" for _ in own_ibans)
        with self.db.connect() as conn:
            cur = conn.execute(
                f"""
                UPDATE transactions
                SET is_transfer = 1, category_id = NULL, subcategory_id = NULL
                WHERE is_transfer = 0
                  AND counterparty_id IN (
                      SELECT id FROM counterparties WHERE iban IN ({placeholders})
                  )
                """,
                sorted(own_ibans),
            )
            return cur.rowcount

    def search(
        self,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        account_id: int | None = None,
        category_id: int | None = None,
        uncategorized_only: bool = False,
        transfers_only: bool = False,
        query: str = "",
        limit: int = 250,
    ) -> list[Transaction]:
        clauses: list[str] = []
        params: list[object] = []

        if start_date is not None:
            clauses.append("t.booking_date >= ?")
            params.append(start_date.isoformat())
        if end_date is not None:
            clauses.append("t.booking_date <= ?")
            params.append(end_date.isoformat())
        if account_id is not None:
            clauses.append("t.account_id = ?")
            params.append(account_id)
        if transfers_only:
            clauses.append("t.is_transfer = 1")
        elif uncategorized_only:
            clauses.append("t.is_transfer = 0 AND t.category_id IS NULL")
        elif category_id is not None:
            clauses.append("t.category_id = ?")
            params.append(category_id)

        cleaned_q = query.strip()
        if cleaned_q:
            like = f"%{cleaned_q}%"
            clauses.append(
                "(LOWER(t.description) LIKE LOWER(?) OR LOWER(COALESCE(cp.name, '')) LIKE LOWER(?))"
            )
            params.extend([like, like])

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        sql = f"{_SELECT_JOINED} {where} ORDER BY t.booking_date DESC, t.id DESC LIMIT ?"

        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_transaction(r) for r in rows]
