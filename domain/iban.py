from dataclasses import dataclass


@dataclass(frozen=True)
class IBAN:
    """Normalized International Bank Account Number (uppercase, no spaces)."""

    value: str

    def __post_init__(self) -> None:
        normalized = "".join(self.value.split()).upper()
        if not normalized:
            raise ValueError("IBAN cannot be empty.")
        object.__setattr__(self, "value", normalized)

    def __str__(self) -> str:
        return self.value

    def formatted(self) -> str:
        """Return IBAN grouped in 4-character chunks for display."""
        return " ".join(self.value[i : i + 4] for i in range(0, len(self.value), 4))
