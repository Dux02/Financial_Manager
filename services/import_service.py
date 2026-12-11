from __future__ import annotations

from dataclasses import dataclass

from db.connection import Database
from db.repositories.accounts import AccountRepository
from db.repositories.counterparties import CounterpartyRepository
from db.repositories.imports import StatementImportRepository
from db.repositories.transactions import TransactionRepository
from domain.models import Transaction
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
        self.accounts = AccountRepository(db)
        self.counterparties = CounterpartyRepository(db)
        self.imports = StatementImportRepository(db)
        self.transactions = TransactionRepository(db)

    def import_statement(
        self,
        importer: BankImporter,
        raw_bytes: bytes,
        filename: str,
    ) -> ImportResult:
        parsed_rows = importer.parse(raw_bytes)
        statement_import = self.imports.create(
            bank_name=importer.bank_name,
            filename=filename,
            rows_imported=0,
            rows_skipped=0,
        )
        assert statement_import.id is not None

        # First ensure every own IBAN present in this statement is registered as an Account,
        # so transfers between accounts in the same or prior statements are detected immediately.
        own_ibans = self.accounts.get_all_ibans()
        account_cache: dict[str, int] = {}
        for row in parsed_rows:
            if row.own_iban not in account_cache:
                acct = self.accounts.get_or_create(iban=row.own_iban, bic=row.own_bic)
                assert acct.id is not None
                account_cache[row.own_iban] = acct.id
                own_ibans.add(row.own_iban)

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
                cp = self.counterparties.get_or_create(
                    name=row.counterparty_name,
                    iban=row.counterparty_iban,
                )
                counterparty_id = cp.id

            tx = Transaction(
                id=None,
                external_id=row.external_id,
                account_id=account_id,
                counterparty_id=counterparty_id,
                import_id=statement_import.id,
                booking_date=row.booking_date,
                amount_cents=row.amount_cents,
                currency=row.currency,
                description=row.description,
                category_id=None,
                subcategory_id=None,
                is_transfer=is_transfer,
                raw_metadata=row.raw_metadata,
            )

            if self.transactions.insert_ignore(tx):
                imported += 1
                if is_transfer:
                    transfers_detected += 1
            else:
                skipped += 1

        self.imports.update_counts(statement_import.id, imported, skipped)
        return ImportResult(
            import_id=statement_import.id,
            bank_name=importer.bank_name,
            filename=filename,
            rows_imported=imported,
            rows_skipped=skipped,
            transfers_detected=transfers_detected,
        )
