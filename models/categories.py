from dataclasses import dataclass


@dataclass(frozen=True)
class Categories:
    id: int
    name: str
    parent_category: None | int
