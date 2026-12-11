from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from importers.rabobank import RabobankCsvImporter, parse_dutch_amount_to_cents

FIXTURE = Path(__file__).parent / "fixtures" / "rabobank_sample.csv"


def test_parse_dutch_amounts() -> None:
    assert parse_dutch_amount_to_cents("-45,60") == -4560
    assert parse_dutch_amount_to_cents("+2800,00") == 280000
    assert parse_dutch_amount_to_cents("-1.234,56") == -123456
    assert parse_dutch_amount_to_cents("0,05") == 5
    with pytest.raises(ValueError):
        parse_dutch_amount_to_cents("")


def test_parse_rabobank_sample_csv() -> None:
    importer = RabobankCsvImporter()
    rows = importer.parse(FIXTURE.read_bytes())

    assert len(rows) == 9

    first = rows[0]
    assert first.external_id == "NL91RABO0123456789:000001"
    assert first.own_iban == "NL91RABO0123456789"
    assert first.booking_date == date(2026, 1, 3)
    assert first.amount_cents == -4560
    assert first.currency == "EUR"
    assert first.counterparty_name == "Albert Heijn 1420"
    assert first.counterparty_iban == "NL12INGB0001112223"
    assert "Betaalautomaat" in first.description

    # Direct debit metadata preserved for future subscription tracking
    spotify = rows[2]
    assert spotify.raw_metadata["Incassant ID"] == "NL99ZZZ123456780000"
    assert spotify.raw_metadata["Machtigingskenmerk"] == "SPOT-2024-01"

    # Foreign currency metadata preserved while amount_cents stays EUR
    london = rows[8]
    assert london.amount_cents == -1550
    assert london.counterparty_iban is None
    assert london.raw_metadata["Oorspr munt"] == "GBP"
    assert london.raw_metadata["Oorspr bedrag"] == "13,20"


def test_missing_required_columns_raises() -> None:
    importer = RabobankCsvImporter()
    with pytest.raises(ValueError, match="missing columns"):
        importer.parse(b"Date,Amount,Description\n2026-01-01,-10.00,Test\n")
