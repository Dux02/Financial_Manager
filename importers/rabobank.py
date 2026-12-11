from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from domain.iban import IBAN
from importers.base import ParsedTransaction

_REQUIRED_COLUMNS = {"IBAN/BBAN", "Volgnr", "Datum", "Bedrag"}

_METADATA_COLUMNS = (
    "Rentedatum",
    "Saldo na trn",
    "Naam tegenpartij",
    "Naam uiteindelijke partij",
    "Naam initiërende partij",
    "BIC tegenpartij",
    "Code",
    "Batch ID",
    "Transactiereferentie",
    "Machtigingskenmerk",
    "Incassant ID",
    "Betalingskenmerk",
    "Omschrijving-1",
    "Omschrijving-2",
    "Omschrijving-3",
    "Reden retour",
    "Oorspr bedrag",
    "Oorspr munt",
    "Koers",
)


def decode_csv_bytes(raw_bytes: bytes) -> str:
    """Decode Rabobank CSV bytes (UTF-8 with optional BOM, falling back to Windows-1252)."""
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def parse_dutch_amount_to_cents(raw: str) -> int:
    """Parse European/Rabobank amount strings like '-12,50', '+2500,00', or '-1.234,56' to cents."""
    cleaned = raw.strip().replace(" ", "")
    if not cleaned:
        raise ValueError("Empty amount value.")
    # Handle European thousands '.' + decimal ',' vs plain '.' decimal
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid amount format: {raw!r}") from exc
    return int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _detect_delimiter(sample: str) -> str:
    first_line = sample.splitlines()[0] if sample else ""
    return ";" if first_line.count(";") > first_line.count(",") else ","


class RabobankCsvImporter:
    """Parses standard Rabobank CSV exports into bank-agnostic ParsedTransactions."""

    bank_name: str = "Rabobank"

    def parse(self, raw_bytes: bytes) -> list[ParsedTransaction]:
        text = decode_csv_bytes(raw_bytes)
        if not text.strip():
            return []

        delimiter = _detect_delimiter(text)
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        if not reader.fieldnames:
            raise ValueError("CSV file has no header row.")

        headers = {h.strip() for h in reader.fieldnames if h}
        missing = _REQUIRED_COLUMNS - headers
        if missing:
            raise ValueError(
                f"Not a valid Rabobank CSV — missing columns: {', '.join(sorted(missing))}"
            )

        parsed: list[ParsedTransaction] = []
        for row_num, raw_row in enumerate(reader, start=2):
            row = {(k.strip() if k else ""): (v.strip() if v else "") for k, v in raw_row.items()}
            own_iban_raw = row.get("IBAN/BBAN", "")
            volgnr = row.get("Volgnr", "")
            if not own_iban_raw or not volgnr:
                continue

            own_iban = str(IBAN(own_iban_raw))
            booking_date = date.fromisoformat(row["Datum"])
            amount_cents = parse_dutch_amount_to_cents(row["Bedrag"])
            currency = (row.get("Munt") or "EUR").upper()

            desc_parts = [
                row.get("Omschrijving-1", ""),
                row.get("Omschrijving-2", ""),
                row.get("Omschrijving-3", ""),
            ]
            description = " ".join(p for p in desc_parts if p).strip()

            # Prefer 'Naam uiteindelijke partij' because payment processors (Mollie, Tikkie,
            # Rabobank Betaalverzoek) put the intermediary in 'Naam tegenpartij' and the real
            # merchant or person in 'Naam uiteindelijke partij'.
            counterparty_name = (
                row.get("Naam uiteindelijke partij")
                or row.get("Naam tegenpartij")
                or row.get("Naam initiërende partij")
                or description
                or "Unknown Counterparty"
            )
            counterparty_iban_raw = row.get("Tegenrekening IBAN/BBAN", "")
            counterparty_iban = str(IBAN(counterparty_iban_raw)) if counterparty_iban_raw else None

            raw_metadata = {
                col: row[col]
                for col in _METADATA_COLUMNS
                if row.get(col)
            }
            raw_metadata["volgnr"] = volgnr
            raw_metadata["csv_row"] = row_num

            parsed.append(
                ParsedTransaction(
                    external_id=f"{own_iban}:{volgnr}",
                    own_iban=own_iban,
                    own_bic=row.get("BIC", ""),
                    booking_date=booking_date,
                    amount_cents=amount_cents,
                    currency=currency,
                    description=description,
                    counterparty_name=counterparty_name,
                    counterparty_iban=counterparty_iban,
                    raw_metadata=raw_metadata,
                )
            )
        return parsed
