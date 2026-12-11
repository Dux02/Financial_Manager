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


def test_large_statement_import_is_fast_on_disk_sqlite(tmp_path: Path) -> None:
    import time

    header = (
        '"IBAN/BBAN","Munt","BIC","Volgnr","Datum","Rentedatum","Bedrag","Saldo na trn",'
        '"Tegenrekening IBAN/BBAN","Naam tegenpartij","Naam uiteindelijke partij",'
        '"Naam initiërende partij","BIC tegenpartij","Code","Batch ID","Transactiereferentie",'
        '"Machtigingskenmerk","Incassant ID","Betalingskenmerk","Omschrijving-1",'
        '"Omschrijving-2","Omschrijving-3","Reden retour","Oorspr bedrag","Oorspr munt","Koers"'
    )
    lines = [header]
    for i in range(1, 5001):
        lines.append(
            f'"NL91RABO0123456789","EUR","RABONL2U","{i:06d}","2026-01-15","2026-01-15",'
            f'"-12,50","1000,00","NL12INGB000111{i % 200:04d}","Merchant {i % 200}","","","","bc",'
            f'"","","","","","Purchase number {i} with extra padding description text","","","","","",""'
        )
    raw = ("\n".join(lines)).encode("utf-8")
    assert len(raw) > 1_000_000  # > 1 MB

    db = Database(tmp_path / "perf.db")
    db.init_schema()
    service = ImportService(db)

    t0 = time.perf_counter()
    res = service.import_statement(RabobankCsvImporter(), raw, "large_1mb.csv")
    elapsed = time.perf_counter() - t0

    assert res.rows_imported == 5000
    assert res.rows_skipped == 0
    assert elapsed < 3.0, f"5,000-row import took too long: {elapsed:.2f}s"


def test_shared_payment_processor_iban_keeps_distinct_merchant_names() -> None:
    db = _setup_db()
    header = (
        '"IBAN/BBAN","Munt","BIC","Volgnr","Datum","Rentedatum","Bedrag","Saldo na trn",'
        '"Tegenrekening IBAN/BBAN","Naam tegenpartij","Naam uiteindelijke partij",'
        '"Naam initiërende partij","BIC tegenpartij","Code","Batch ID","Transactiereferentie",'
        '"Machtigingskenmerk","Incassant ID","Betalingskenmerk","Omschrijving-1",'
        '"Omschrijving-2","Omschrijving-3","Reden retour","Oorspr bedrag","Oorspr munt","Koers"'
    )
    csv_text = "\n".join(
        [
            header,
            '"NL91RABO0123456789","EUR","RABONL2U","000010","2026-03-01","2026-03-01","-25,00","975,00","NL51DEUT0265262461","Stichting Mollie Payments","Webshop Alpha","","","id","","","","","","Order 1","","","","","",""',
            '"NL91RABO0123456789","EUR","RABONL2U","000011","2026-03-02","2026-03-02","-40,00","935,00","NL51DEUT0265262461","Stichting Mollie Payments","De Nationale Theaterkassa B.V.","","","id","","","","","","Tickets","","","","","",""',
            '"NL91RABO0123456789","EUR","RABONL2U","000012","2026-03-03","2026-03-03","-15,00","920,00","NL13ABNA0506417344","ABN AMRO Bank NV","Jan Jansen","","","id","","","","","","Tikkie lunch","","","","","",""',
        ]
    )

    res = ImportService(db).import_statement(RabobankCsvImporter(), csv_text.encode("utf-8"), "mollie.csv")
    assert res.rows_imported == 3

    txs = TransactionRepository(db).search(limit=10)
    names = {t.counterparty_name for t in txs}
    assert names == {"Webshop Alpha", "De Nationale Theaterkassa B.V.", "Jan Jansen"}


def test_reimport_refreshes_counterparty_without_overwriting_category() -> None:
    db = _setup_db()
    service = ImportService(db)
    tx_repo = TransactionRepository(db)
    cat_repo = CategoryRepository(db)

    raw = FIXTURE.read_bytes()
    service.import_statement(RabobankCsvImporter(), raw, "sample.csv")

    # Simulate an old broken counterparty name on an already-categorized transaction
    ah = tx_repo.search(query="Albert Heijn")[0]
    assert ah.id is not None
    boodschappen = next(c for c in cat_repo.list_top_level() if c.name == "Boodschappen")
    tx_repo.assign_category(ah.id, boodschappen.id)

    with db.connect() as conn:
        cur = conn.execute("INSERT INTO counterparties (name, iban) VALUES ('Wrong Name', 'NL04ADYB2017400157')")
        conn.execute("UPDATE transactions SET counterparty_id = ? WHERE id = ?", (cur.lastrowid, ah.id))

    # Re-importing repairs the counterparty name while keeping the assigned category
    res = service.import_statement(RabobankCsvImporter(), raw, "sample_reimport.csv")
    assert res.rows_imported == 0
    assert res.rows_skipped == 9

    reloaded = tx_repo.get_by_id(ah.id)
    assert reloaded is not None
    assert reloaded.counterparty_name == "Albert Heijn 1420"
    assert reloaded.category_id == boodschappen.id
