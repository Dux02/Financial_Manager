from __future__ import annotations

from db.connection import Database
from db.repositories.categories import CategoryRepository

# Editable Dutch starter categories (max 9 top-level so numpad keys 1-9 cover all of them).
STARTER_CATEGORIES: list[tuple[str, str, list[str]]] = [
    ("Boodschappen", "#10b981", ["Supermarkt", "Bakker & Markt"]),
    ("Vaste lasten", "#f59e0b", ["Energie", "Water", "Internet & Mobiel"]),
    ("Abonnementen", "#8b5cf6", ["Streaming", "Software", "Sport & Lidmaatschappen"]),
    ("Wonen", "#3b82f6", ["Huur / Hypotheek", "Onderhoud", "Verzekeringen"]),
    ("Horeca", "#ef4444", ["Restaurants", "Koffie & Snacks", "Bezorgen & Afhalen"]),
    ("Vervoer", "#06b6d4", ["Openbaar vervoer", "Brandstof", "Parkeren & Onderhoud"]),
    ("Winkelen", "#ec4899", ["Kleding", "Elektronica", "Huis & Tuin"]),
    ("Inkomen", "#22c55e", ["Salaris", "Rente", "Overig inkomen"]),
    ("Overig", "#64748b", ["Gezondheid & Apotheek", "Cadeaus", "Diversen"]),
]


def seed_default_categories(db: Database) -> int:
    """Seed starter Categories and Subcategories if none exist yet. Returns count created."""
    repo = CategoryRepository(db)
    if repo.list_top_level():
        return 0

    created = 0
    for name, color, subcategories in STARTER_CATEGORIES:
        parent = repo.create(name=name, parent_id=None, color=color)
        created += 1
        assert parent.id is not None
        for sub_name in subcategories:
            repo.create(name=sub_name, parent_id=parent.id, color=color)
            created += 1
    return created
