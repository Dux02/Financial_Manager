class IBAN:
    def __init__(self, iban: str):
        self.iban = iban

    def __str__(self):
        return self.iban