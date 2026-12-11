from __future__ import annotations

from nicegui import ui

from db.connection import Database
from db.seed import seed_default_categories
from ui.pages import (
    register_categories_page,
    register_dashboard_page,
    register_import_page,
    register_transactions_page,
    register_triage_page,
)


def create_app(db: Database | None = None) -> Database:
    """Initialize SQLite schema, seed default categories, and register all NiceGUI pages."""
    database = db or Database()
    database.init_schema()
    seed_default_categories(database)

    register_dashboard_page(database)
    register_triage_page(database)
    register_transactions_page(database)
    register_import_page(database)
    register_categories_page(database)
    return database


def main() -> None:
    create_app()
    ui.run(
        title="Financial Manager",
        port=8080,
        reload=False,
        timeout_graceful_shutdown=1,
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
