from __future__ import annotations

from pathlib import Path

from db.connection import Database
from db.repositories.accounts import AccountRepository
from db.repositories.categories import CategoryRepository
from db.repositories.transactions import TransactionRepository
from db.seed import seed_default_categories
from importers.rabobank import RabobankCsvImporter
from services.import_service import ImportService

FIXTURE = Path(__file__).parent / "fixtures" / "rabobank_sample.csv"


def _setup_db() -> Database:
    db = Database(":memory:")
    db.init_schema()
    seed_default_categories(db)
    return db


def test_overlapping_import_skips_duplicates_and_preserves_categories() -> None:
    db = _setup_db()
    importer = RabobankCsvImporter()
    service = ImportService(db)
    tx_repo = TransactionRepository(db)
    cat_repo = CategoryRepository(db)

    raw = FIXTURE.read_bytes()
    first = service.import_statement(importer, raw, "jan_feb.csv")
    assert first.rows_imported == 9
    assert first.rows_skipped == 0

    # Categorize one transaction before re-importing the exact same CSV
    groceries = next(c for c in cat_repo.list_top_level() if c.name == "Boodschappen")
    uncat = tx_repo.list_uncategorized(limit=1)
    assert len(uncat) == 1
    tx_id = uncat[0].id
    assert tx_id is not None
    tx_repo.assign_category(tx_id, groceries.id)

    # Re-import overlapping statement
    second = service.import_statement(importer, raw, "jan_feb_again.csv")
    assert second.rows_imported == 0
    assert second.rows_skipped == 9

    # Existing categorization must remain untouched
    reloaded = tx_repo.get_by_id(tx_id)
    assert reloaded is not None
    assert reloaded.category_id == groceries.id


def test_auto_detects_internal_transfers_for_registered_own_accounts() -> None:
    db = _setup_db()
    AccountRepository(db).get_or_create(iban="NL91RABO0987654321", name="Savings")

    service = ImportService(db)
    result = service.import_statement(RabobankCsvImporter(), FIXTURE.read_bytes(), "jan_feb.csv")

    assert result.rows_imported == 9
    assert result.transfers_detected == 1

    transfers = TransactionRepository(db).search(transfers_only=True)
    assert len(transfers) == 1
    assert transfers[0].amount_cents == -50000
    assert transfers[0].is_transfer is True
