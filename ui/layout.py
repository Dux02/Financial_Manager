from __future__ import annotations

from nicegui import app, ui

from db.connection import Database
from db.repositories.transactions import TransactionRepository


NAV_ITEMS: list[tuple[str, str, str]] = [
    ("Dashboard", "/", "analytics"),
    ("Triage", "/triage", "swipe"),
    ("Transactions", "/transactions", "receipt_long"),
    ("Import", "/import", "upload_file"),
    ("Categories", "/categories", "category"),
]


def render_layout(db: Database, active_path: str, page_title: str) -> ui.column:
    """Render shared header + left navigation drawer and return the main content container."""
    ui.page_title(f"{page_title} — Financial Manager")
    ui.colors(
        primary="#2563eb",
        secondary="#0f172a",
        accent="#10b981",
        positive="#16a34a",
        negative="#dc2626",
        warning="#d97706",
    )

    uncategorized_count = TransactionRepository(db).count_uncategorized()

    with ui.header().classes("bg-slate-900 text-white items-center justify-between px-4 py-2"):
        with ui.row().classes("items-center gap-3"):
            drawer_btn = ui.button(icon="menu").props("flat round color=white")
            ui.icon("account_balance_wallet", size="28px").classes("text-emerald-400")
            ui.label("Financial Manager").classes("text-lg font-semibold tracking-tight")
        with ui.row().classes("items-center gap-3"):
            ui.label(page_title).classes("text-sm text-slate-300")
            ui.button(
                "Quit",
                icon="power_settings_new",
                on_click=lambda: (ui.notify("Shutting down Financial Manager...", type="info"), app.shutdown()),
            ).props("flat dense color=white size=sm")

    with ui.left_drawer(value=True, top_corner=False, bottom_corner=False).classes(
        "bg-slate-50 border-r border-slate-200 p-3"
    ) as drawer:
        drawer_btn.on_click(drawer.toggle)
        ui.label("Navigation").classes("text-xs uppercase font-semibold text-slate-400 px-3 mb-2")

        for label, path, icon in NAV_ITEMS:
            is_active = path == active_path
            btn_classes = (
                "w-full justify-start rounded-lg px-3 py-2 mb-1 "
                + (
                    "bg-blue-600 text-white font-semibold shadow-sm"
                    if is_active
                    else "text-slate-700 hover:bg-slate-200"
                )
            )
            with ui.link(target=path).classes("w-full no-underline"):
                with ui.row().classes(f"items-center justify-between {btn_classes}"):
                    with ui.row().classes("items-center gap-3"):
                        ui.icon(icon, size="20px")
                        ui.label(label).classes("text-sm")
                    if path == "/triage" and uncategorized_count > 0:
                        badge_bg = "bg-white text-blue-700" if is_active else "bg-amber-500 text-white"
                        ui.label(str(uncategorized_count)).classes(
                            f"text-xs font-bold px-2 py-0.5 rounded-full {badge_bg}"
                        )

    return ui.column().classes("w-full max-w-6xl mx-auto p-6 gap-6")
