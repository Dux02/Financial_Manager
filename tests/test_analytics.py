from __future__ import annotations

from datetime import date
from pathlib import Path

from db.connection import Database
from db.repositories.accounts import AccountRepository
from db.repositories.analytics import AnalyticsRepository
from db.repositories.categories import CategoryRepository
from db.repositories.transactions import TransactionRepository
from db.seed import seed_default_categories
from importers.rabobank import RabobankCsvImporter
from services.import_service import ImportService

FIXTURE = Path(__file__).parent / "fixtures" / "rabobank_sample.csv"


def test_dashboard_analytics_transfers_reimbursements_and_uncategorized() -> None:
    db = Database(":memory:")
    db.init_schema()
    seed_default_categories(db)
    AccountRepository(db).get_or_create(iban="NL91RABO0987654321", name="Savings")
    ImportService(db).import_statement(RabobankCsvImporter(), FIXTURE.read_bytes(), "sample.csv")

    cats = CategoryRepository(db)
    tx_repo = TransactionRepository(db)
    analytics = AnalyticsRepository(db)

    dining = next(c for c in cats.list_top_level() if c.name == "Horeca")
    utilities = next(c for c in cats.list_top_level() if c.name == "Vaste lasten")
    assert dining.id is not None and utilities.id is not None
    electricity = next(s for s in cats.list_subcategories(utilities.id) if s.name == "Energie")
    assert electricity.id is not None

    # Assign dinner (-50.00) AND friend's Tikkie reimbursement (+20.00) to Dining -> net -30.00
    dinner = tx_repo.search(query="Restaurant De Kroon")[0]
    tikkie = tx_repo.search(query="Tikkie")[0]
    vattenfall = tx_repo.search(query="Vattenfall")[0]
    assert dinner.id and tikkie.id and vattenfall.id

    tx_repo.assign_category(dinner.id, dining.id)
    tx_repo.assign_category(tikkie.id, dining.id)
    tx_repo.assign_category(vattenfall.id, utilities.id, electricity.id)

    # KPIs exclude the €500 internal transfer (8 non-transfer txs remain)
    kpis = analytics.get_kpis()
    assert kpis.transaction_count == 8
    assert kpis.income_cents == 280000 + 2000  # Salary + Tikkie
    assert kpis.expense_cents == 4560 + 6840 + 1299 + 5000 + 9500 + 1550  # 28749
    assert kpis.net_cents == kpis.income_cents - kpis.expense_cents
    assert kpis.uncategorized_count == 5  # AH x2, Spotify, Salary, Coffee London

    # Spending by category: Horeca nets to €30.00, Vaste lasten €95.00, Uncategorized included
    by_cat = {c.category_name: c for c in analytics.spending_by_category(end_date=date(2026, 2, 28))}
    assert by_cat["Horeca"].spent_cents == 3000
    assert by_cat["Vaste lasten"].spent_cents == 9500
    assert "Uncategorized" in by_cat

    # Subcategory drill-down for Vaste lasten
    subs = analytics.spending_by_subcategory(utilities.id)
    assert len(subs) == 1
    assert subs[0].subcategory_name == "Energie"
    assert subs[0].spent_cents == 9500

    # Monthly cash flow groups Jan and Feb separately
    monthly = analytics.cash_flow_over_time(granularity="month")
    assert [m.period for m in monthly] == ["2026-01", "2026-02"]
