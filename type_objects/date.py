from dataclasses import dataclass

@dataclass(frozen=True)
class Date:
    day: int
    month: int
    year: int
    timezone: str
    epoch_ms: int