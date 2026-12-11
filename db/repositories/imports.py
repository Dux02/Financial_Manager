from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from db.connection import Database
from domain.models import StatementImport


def _row_to_import(row: sqlite3.Row) -> StatementImport:
    return StatementImport(
        id=row["id"],
        bank_name=row["bank_name"],
        filename=row["filename"],
        imported_at=datetime.fromisoformat(row["imported_at"]),
        rows_imported=row["rows_imported"],
        rows_skipped=row["rows_skipped"],
    )


class StatementImportRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create(
        self,
        bank_name: str,
        filename: str,
        rows_imported: int = 0,
        rows_skipped: int = 0,
    ) -> StatementImport:
        now = datetime.now(timezone.utc)
        with self.db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO statement_imports (bank_name, filename, imported_at, rows_imported, rows_skipped)
                VALUES (?, ?, ?, ?, ?)
                """,
                (bank_name, filename, now.isoformat(), rows_imported, rows_skipped),
            )
            return StatementImport(
                id=cur.lastrowid,
                bank_name=bank_name,
                filename=filename,
                imported_at=now,
                rows_imported=rows_imported,
                rows_skipped=rows_skipped,
            )

    def update_counts(self, import_id: int, rows_imported: int, rows_skipped: int) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE statement_imports SET rows_imported = ?, rows_skipped = ? WHERE id = ?",
                (rows_imported, rows_skipped, import_id),
            )

    def list_recent(self, limit: int = 20) -> list[StatementImport]:
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, bank_name, filename, imported_at, rows_imported, rows_skipped
                FROM statement_imports
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [_row_to_import(r) for r in rows]
