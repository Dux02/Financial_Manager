from dataclasses import dataclass

from models.accounts import Account
from models.categories import Categories
from type_objects.date import Date


@dataclass(frozen=True)
class Transaction:
    id: str
    BIC: str
    volgnr: int
    beschrijving: str
    bedrag: int #in cents
    eigen_rekening: Account
    tegen_rekening: Account
    saldo_na_transactie: int #in cents
    munt: str
    naam_uiteindelijke_partij: str
    code: str
    batch_id: str # TODO: Eigen class maken
    transactie_refentie: str
    machtigings_kenmerk: str
    incassant_id: str
    betalingskenmerk: str
    omschrijving_1: str
    omschrijving_2: str
    omschrijving_3: str
    reden_retour: str
    oorspronkelijke_bedrag: int #in cents
    oorspronkelijke_munt: str
    koers: float
    datum: Date
    rente_datum: Date
    categorie: Categories # todo: add enum for this
    sub_categorie: Categories # todo: add enum for this
    