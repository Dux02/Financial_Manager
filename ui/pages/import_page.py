from __future__ import annotations

import sqlite3

from nicegui import events, run, ui

from db.connection import Database
from db.repositories.accounts import AccountRepository
from db.repositories.imports import StatementImportRepository
from db.repositories.transactions import TransactionRepository
from importers import IMPORTERS
from services.import_service import ImportService
from ui.layout import render_layout


def register_import_page(db: Database) -> None:
    @ui.page("/import")
    def import_page() -> None:
        account_repo = AccountRepository(db)
        import_repo = StatementImportRepository(db)
        tx_repo = TransactionRepository(db)
        import_service = ImportService(db)

        content = render_layout(db, active_path="/import", page_title="Statement Import")

        with content:
            with ui.column().classes("gap-0"):
                ui.label("Import Bank Statements").classes("text-2xl font-bold text-slate-900")
                ui.label(
                    "Upload a bank CSV statement. Duplicates are automatically skipped without overwriting "
                    "existing categorizations."
                ).classes("text-sm text-slate-500")

            # Upload Card
            with ui.card().classes("w-full p-5 bg-white border border-slate-200 shadow-sm gap-4"):
                bank_options = {key: imp.bank_name for key, imp in IMPORTERS.items()}
                bank_select = ui.select(
                    options=bank_options,
                    value="rabobank",
                    label="Bank format",
                ).classes("w-64")

                result_banner = ui.column().classes("w-full")

                async def handle_upload(e: events.UploadEventArguments) -> None:
                    raw_bytes = await e.file.read()
                    importer = IMPORTERS[bank_select.value]
                    result_banner.clear()
                    with result_banner:
                        with ui.row().classes("items-center gap-2 text-sm text-slate-500 p-2"):
                            ui.spinner(size="sm")
                            ui.label(f"Importing '{e.file.name}'...")

                    try:
                        res = await run.io_bound(
                            import_service.import_statement,
                            importer,
                            raw_bytes,
                            e.file.name,
                        )
                    except Exception as exc:
                        result_banner.clear()
                        ui.notify(f"Import failed: {exc}", type="negative")
                        return

                    result_banner.clear()
                    with result_banner:
                        with ui.row().classes(
                            "w-full items-center justify-between p-3 rounded-lg bg-emerald-50 "
                            "border border-emerald-200 text-emerald-900"
                        ):
                            ui.label(
                                f"Imported {res.rows_imported} new transaction(s), "
                                f"skipped {res.rows_skipped} duplicate(s), "
                                f"auto-detected {res.transfers_detected} internal transfer(s)."
                            ).classes("text-sm font-medium")
                            if res.rows_imported > 0:
                                ui.button(
                                    "Start Triage",
                                    icon="swipe",
                                    on_click=lambda: ui.navigate.to("/triage"),
                                ).props("dense color=primary")

                    ui.notify(
                        f"{res.rows_imported} imported, {res.rows_skipped} duplicates skipped.",
                        type="positive",
                    )
                    render_accounts.refresh()
                    render_history.refresh()

                ui.upload(
                    label="Drop Rabobank CSV here or click to browse",
                    auto_upload=True,
                    on_upload=handle_upload,
                ).props('accept=".csv,text/csv" flat bordered').classes("w-full")

            # Own Accounts Card (for automatic Transfer detection)
            with ui.card().classes("w-full p-5 bg-white border border-slate-200 shadow-sm gap-3"):
                with ui.column().classes("gap-0"):
                    ui.label("Your Own Accounts").classes("text-lg font-bold text-slate-900")
                    ui.label(
                        "Register your own checking/savings IBANs so transfers between them are "
                        "automatically excluded from income and spending totals."
                    ).classes("text-sm text-slate-500")

                with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                    iban_input = ui.input(
                        label="IBAN",
                        placeholder="e.g. NL91RABO0123456789",
                    ).classes("min-w-[240px] flex-1")
                    name_input = ui.input(
                        label="Account name",
                        placeholder="e.g. Savings Account",
                    ).classes("min-w-[200px] flex-1")

                    def add_account() -> None:
                        try:
                            acct = account_repo.get_or_create(
                                iban=iban_input.value or "",
                                name=name_input.value or "",
                            )
                            # Re-check existing transactions so prior transfers to this IBAN get flagged.
                            marked = tx_repo.mark_transfers_for_own_ibans(account_repo.get_all_ibans())
                            iban_input.value = ""
                            name_input.value = ""
                            msg = f"Saved account '{acct.name}'."
                            if marked:
                                msg += f" Flagged {marked} existing transfer(s)."
                            ui.notify(msg, type="positive")
                            render_accounts.refresh()
                        except (ValueError, sqlite3.IntegrityError) as exc:
                            ui.notify(str(exc), type="negative")

                    ui.button("Register Account", icon="add", on_click=add_account).props("color=primary")

                @ui.refreshable
                def render_accounts() -> None:
                    accts = account_repo.list_all()
                    if not accts:
                        ui.label("No accounts registered yet — they will also be added automatically on import.").classes(
                            "text-sm text-slate-400"
                        )
                        return

                    for acct in accts:
                        assert acct.id is not None
                        with ui.row().classes(
                            "w-full items-center justify-between py-2 px-3 rounded-lg bg-slate-50 border border-slate-200"
                        ):
                            with ui.column().classes("gap-0"):
                                ui.label(acct.name).classes("text-sm font-semibold text-slate-900")
                                ui.label(acct.iban.formatted()).classes("text-xs font-mono text-slate-500")

                            def open_rename(a_id: int = acct.id, current: str = acct.name) -> None:
                                with ui.dialog() as dlg, ui.card().classes("min-w-[320px] p-4 gap-3"):
                                    ui.label("Rename Account").classes("text-lg font-semibold")
                                    inp = ui.input(label="Name", value=current).classes("w-full")
                                    with ui.row().classes("w-full justify-end gap-2"):
                                        ui.button("Cancel", on_click=dlg.close).props("flat")

                                        def save() -> None:
                                            try:
                                                account_repo.rename(a_id, inp.value or "")
                                                dlg.close()
                                                render_accounts.refresh()
                                            except ValueError as exc:
                                                ui.notify(str(exc), type="negative")

                                        ui.button("Save", on_click=save).props("color=primary")
                                dlg.open()

                            ui.button(icon="edit", on_click=open_rename).props("flat dense round size=sm color=grey-7")

                render_accounts()

            # Import History Card
            with ui.card().classes("w-full p-5 bg-white border border-slate-200 shadow-sm gap-3"):
                ui.label("Recent Statement Imports").classes("text-lg font-bold text-slate-900")

                @ui.refreshable
                def render_history() -> None:
                    history = import_repo.list_recent(limit=15)
                    if not history:
                        ui.label("No statements imported yet.").classes("text-sm text-slate-400")
                        return
                    columns = [
                        {"name": "imported_at", "label": "Imported", "field": "imported_at", "align": "left"},
                        {"name": "bank_name", "label": "Bank", "field": "bank_name", "align": "left"},
                        {"name": "filename", "label": "File", "field": "filename", "align": "left"},
                        {"name": "rows_imported", "label": "Imported", "field": "rows_imported", "align": "right"},
                        {"name": "rows_skipped", "label": "Duplicates Skipped", "field": "rows_skipped", "align": "right"},
                    ]
                    rows = [
                        {
                            "imported_at": item.imported_at.strftime("%Y-%m-%d %H:%M"),
                            "bank_name": item.bank_name,
                            "filename": item.filename,
                            "rows_imported": item.rows_imported,
                            "rows_skipped": item.rows_skipped,
                        }
                        for item in history
                    ]
                    ui.table(columns=columns, rows=rows).classes("w-full").props("flat bordered dense")

                render_history()
