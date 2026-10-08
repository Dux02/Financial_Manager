from dataclasses import dataclass

from type_objects.iban import IBAN


@dataclass(frozen=True)
class Account:
    id: int
    iban: IBAN
    naam: str
    bic: str
    