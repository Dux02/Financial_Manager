from __future__ import annotations

from pathlib import Path

import pytest

from db.connection import Database
from db.repositories.categories import CategoryRepository
from db.repositories.transactions import TransactionRepository
from db.seed import seed_default_categories
from importers.rabobank import RabobankCsvImporter
from services.import_service import ImportService
from services.triage_service import TriageService

FIXTURE = Path(__file__).parent / "fixtures" / "rabobank_sample.csv"


def _setup_with_data() -> Database:
    db = Database(":memory:")
    db.init_schema()
    seed_default_categories(db)
    ImportService(db).import_statement(RabobankCsvImporter(), FIXTURE.read_bytes(), "sample.csv")
    return db


def test_two_level_category_limit_enforced() -> None:
    db = _setup_with_data()
    cats = CategoryRepository(db)
    utilities = next(c for c in cats.list_top_level() if c.name == "Vaste lasten")
    assert utilities.id is not None
    electricity = next(s for s in cats.list_subcategories(utilities.id) if s.name == "Energie")
    assert electricity.id is not None

    with pytest.raises(ValueError, match="two levels"):
        cats.create(name="Solar", parent_id=electricity.id)


def test_max_nine_categories_and_subcategories_enforced() -> None:
    db = _setup_with_data()
    cats = CategoryRepository(db)

    # Starter seed already has 9 top-level categories
    top = cats.list_top_level()
    assert len(top) == 9
    with pytest.raises(ValueError, match="at most 9 top-level Categories"):
        cats.create(name="Tenth Category")

    # Fill a parent category up to 9 subcategories, then verify the 10th is rejected
    parent = top[0]
    assert parent.id is not None
    existing_subs = len(cats.list_subcategories(parent.id))
    for i in range(existing_subs, 9):
        cats.create(name=f"Sub {i + 1}", parent_id=parent.id)
    assert len(cats.list_subcategories(parent.id)) == 9

    with pytest.raises(ValueError, match="at most 9 Subcategories"):
        cats.create(name="Sub 10", parent_id=parent.id)


def test_delete_subcategory_keeps_parent_and_delete_category_preserves_transactions() -> None:
    db = _setup_with_data()
    cats = CategoryRepository(db)
    tx_repo = TransactionRepository(db)

    utilities = next(c for c in cats.list_top_level() if c.name == "Vaste lasten")
    assert utilities.id is not None
    electricity = next(s for s in cats.list_subcategories(utilities.id) if s.name == "Energie")
    assert electricity.id is not None

    vattenfall = tx_repo.search(query="Vattenfall")[0]
    assert vattenfall.id is not None
    tx_repo.assign_category(vattenfall.id, utilities.id, electricity.id)

    # Deleting Subcategory preserves parent Category
    cats.delete(electricity.id)
    after_sub_delete = tx_repo.get_by_id(vattenfall.id)
    assert after_sub_delete is not None
    assert after_sub_delete.category_id == utilities.id
    assert after_sub_delete.subcategory_id is None

    # Deleting top-level Category without reassignment resets to Uncategorized (never deletes tx)
    cats.delete(utilities.id)
    after_cat_delete = tx_repo.get_by_id(vattenfall.id)
    assert after_cat_delete is not None
    assert after_cat_delete.category_id is None
    assert after_cat_delete.is_uncategorized is True


def test_triage_bulk_apply_and_undo() -> None:
    db = _setup_with_data()
    cats = CategoryRepository(db)
    tx_repo = TransactionRepository(db)
    triage = TriageService(db)

    groceries = next(c for c in cats.list_top_level() if c.name == "Boodschappen")
    assert groceries.id is not None

    ah_txs = tx_repo.search(query="Albert Heijn")
    assert len(ah_txs) == 2

    res = triage.assign(ah_txs[0], category_id=groceries.id, label="Groceries")
    assert res.other_uncategorized_count == 1
    assert res.counterparty_id is not None

    updated = triage.apply_to_other_counterparty_transactions(
        counterparty_id=res.counterparty_id,
        category_id=groceries.id,
        label="Groceries (Albert Heijn)",
    )
    assert updated == 1

    # Both Albert Heijn transactions are now categorized
    for tx in tx_repo.search(query="Albert Heijn"):
        assert tx.category_id == groceries.id

    # Undo reverts the bulk apply
    undone_label = triage.undo()
    assert undone_label is not None
    reloaded = tx_repo.search(query="Albert Heijn")
    assert sum(1 for t in reloaded if t.category_id == groceries.id) == 1
