from importers.base import BankImporter, ParsedTransaction
from importers.rabobank import RabobankCsvImporter

IMPORTERS: dict[str, BankImporter] = {
    "rabobank": RabobankCsvImporter(),
}

__all__ = ["BankImporter", "ParsedTransaction", "RabobankCsvImporter", "IMPORTERS"]
