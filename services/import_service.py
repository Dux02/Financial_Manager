from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone

from db.connection import Database
from domain.iban import IBAN
from importers.base import BankImporter


@dataclass(frozen=True)
class ImportResult:
    import_id: int
    bank_name: str
    filename: str
    rows_imported: int
    rows_skipped: int
    transfers_detected: int


class ImportService:
    """Coordinates parsing a statement, deduplicating rows, and detecting internal Transfers."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def import_statement(
        self,
        importer: BankImporter,
        raw_bytes: bytes,
        filename: str,
    ) -> ImportResult:
        parsed_rows = importer.parse(raw_bytes)
        now_iso = datetime.now(timezone.utc).isoformat()

        # Run the entire import inside a single SQLite transaction so multi-megabyte
        # statements (thousands of rows) commit once in milliseconds instead of fsyncing per row.
        with self.db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO statement_imports (bank_name, filename, imported_at, rows_imported, rows_skipped)
                VALUES (?, ?, ?, 0, 0)
                """,
                (importer.bank_name, filename, now_iso),
            )
            import_id = int(cur.lastrowid)

            # Load existing own Accounts into memory
            account_cache: dict[str, int] = {
                row["iban"]: int(row["id"])
                for row in conn.execute("SELECT id, iban FROM accounts").fetchall()
            }
            for row in parsed_rows:
                if row.own_iban not in account_cache:
                    display_name = f"Account {row.own_iban[-4:]}"
                    acct_cur = conn.execute(
                        "INSERT INTO accounts (iban, name, bic) VALUES (?, ?, ?)",
                        (row.own_iban, display_name, row.own_bic.strip()),
                    )
                    account_cache[row.own_iban] = int(acct_cur.lastrowid)
            own_ibans = set(account_cache.keys())

            # Load existing Counterparties keyed by (lower_name, iban_or_empty) so shared
            # payment-processor IBANs (Mollie, Tikkie, Adyen) never overwrite merchant names.
            cp_cache: dict[tuple[str, str], int] = {
                (cp_row["name"].lower(), cp_row["iban"] or ""): int(cp_row["id"])
                for cp_row in conn.execute("SELECT id, name, iban FROM counterparties").fetchall()
            }

            imported = 0
            skipped = 0
            transfers_detected = 0

            for row in parsed_rows:
                account_id = account_cache[row.own_iban]
                is_transfer = (
                    row.counterparty_iban is not None
                    and row.counterparty_iban in own_ibans
                    and row.counterparty_iban != row.own_iban
                )

                counterparty_id: int | None = None
                if row.counterparty_name or row.counterparty_iban:
                    cleaned_name = row.counterparty_name.strip() or "Unknown Counterparty"
                    iban_str = str(IBAN(row.counterparty_iban)) if row.counterparty_iban else None
                    cache_key = (cleaned_name.lower(), iban_str or "")
                    counterparty_id = cp_cache.get(cache_key)
                    if counterparty_id is None:
                        cp_cur = conn.execute(
                            "INSERT INTO counterparties (name, iban) VALUES (?, ?)",
                            (cleaned_name, iban_str),
                        )
                        counterparty_id = int(cp_cur.lastrowid)
                        cp_cache[cache_key] = counterparty_id

                tx_cur = conn.execute(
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
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?)
                    """,
                    (
                        row.external_id,
                        account_id,
                        counterparty_id,
                        import_id,
                        row.booking_date.isoformat(),
                        row.amount_cents,
                        row.currency,
                        row.description,
                        1 if is_transfer else 0,
                        json.dumps(row.raw_metadata, ensure_ascii=False),
                    ),
                )
                if tx_cur.rowcount == 1:
                    imported += 1
                    if is_transfer:
                        transfers_detected += 1
                else:
                    # Preserve existing categorizations/transfer flags, while refreshing
                    # counterparty_id and raw_metadata if parser logic improved.
                    conn.execute(
                        """
                        UPDATE transactions
                        SET counterparty_id = ?, raw_metadata = ?
                        WHERE external_id = ?
                        """,
                        (
                            counterparty_id,
                            json.dumps(row.raw_metadata, ensure_ascii=False),
                            row.external_id,
                        ),
                    )
                    skipped += 1

            conn.execute(
                "UPDATE statement_imports SET rows_imported = ?, rows_skipped = ? WHERE id = ?",
                (imported, skipped, import_id),
            )

        return ImportResult(
            import_id=import_id,
            bank_name=importer.bank_name,
            filename=filename,
            rows_imported=imported,
            rows_skipped=skipped,
            transfers_detected=transfers_detected,
        )
