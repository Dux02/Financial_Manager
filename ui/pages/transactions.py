from __future__ import annotations

from datetime import date

from nicegui import ui

from db.connection import Database
from db.repositories.accounts import AccountRepository
from db.repositories.categories import CategoryRepository
from db.repositories.transactions import TransactionRepository
from domain.models import Transaction, format_cents
from ui.layout import render_layout


def register_transactions_page(db: Database) -> None:
    @ui.page("/transactions")
    def transactions_page() -> None:
        tx_repo = TransactionRepository(db)
        account_repo = AccountRepository(db)
        cat_repo = CategoryRepository(db)

        content = render_layout(db, active_path="/transactions", page_title="Transactions")

        with content:
            with ui.column().classes("gap-0"):
                ui.label("Transactions Ledger").classes("text-2xl font-bold text-slate-900")
                ui.label("Search, filter, and re-categorize any transaction at any time.").classes(
                    "text-sm text-slate-500"
                )

            accounts = account_repo.list_all()
            top_cats = cat_repo.list_top_level()

            # Filter bar
            with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm"):
                with ui.row().classes("w-full items-end gap-3 flex-wrap"):
                    search_input = ui.input(
                        label="Search counterparty or description",
                        placeholder="e.g. Albert Heijn",
                    ).classes("min-w-[220px] flex-1")

                    account_options = {0: "All accounts"} | {
                        a.id: a.name for a in accounts if a.id is not None
                    }
                    account_select = ui.select(options=account_options, value=0, label="Account").classes("w-44")

                    cat_options = {
                        0: "All categories",
                        -1: "Uncategorized only",
                        -2: "Transfers only",
                    } | {c.id: c.name for c in top_cats if c.id is not None}
                    cat_select = ui.select(options=cat_options, value=0, label="Category").classes("w-48")

                    start_input = ui.input(label="From (YYYY-MM-DD)").classes("w-36")
                    end_input = ui.input(label="To (YYYY-MM-DD)").classes("w-36")

                    ui.button("Filter", icon="search", on_click=lambda: render_table.refresh()).props("color=primary")

            def open_edit_dialog(tx: Transaction) -> None:
                assert tx.id is not None
                categories = cat_repo.list_top_level()
                cat_map = {0: "Uncategorized"} | {c.id: c.name for c in categories if c.id is not None}

                with ui.dialog() as dlg, ui.card().classes("min-w-[400px] p-5 gap-3"):
                    ui.label("Edit Transaction").classes("text-lg font-bold text-slate-900")
                    ui.label(
                        f"{tx.booking_date.isoformat()}  •  {tx.counterparty_name}  •  "
                        f"{format_cents(tx.amount_cents, tx.currency)}"
                    ).classes("text-sm text-slate-600")
                    if tx.description:
                        ui.label(tx.description).classes("text-xs text-slate-500 bg-slate-50 p-2 rounded w-full")

                    transfer_cb = ui.checkbox("Mark as internal Transfer", value=tx.is_transfer)
                    cat_sel = ui.select(
                        options=cat_map,
                        value=tx.category_id or 0,
                        label="Category",
                    ).classes("w-full")

                    def get_sub_options(parent_id: int) -> dict[int, str]:
                        if not parent_id:
                            return {0: "None (top-level only)"}
                        subs = cat_repo.list_subcategories(parent_id)
                        return {0: "None (top-level only)"} | {s.id: s.name for s in subs if s.id is not None}

                    sub_sel = ui.select(
                        options=get_sub_options(tx.category_id or 0),
                        value=tx.subcategory_id or 0,
                        label="Subcategory",
                    ).classes("w-full")

                    def on_cat_change() -> None:
                        opts = get_sub_options(int(cat_sel.value or 0))
                        sub_sel.options = opts
                        sub_sel.value = 0
                        sub_sel.update()

                    cat_sel.on_value_change(lambda _: on_cat_change())

                    with ui.row().classes("w-full justify-end gap-2 mt-2"):
                        ui.button("Cancel", on_click=dlg.close).props("flat")

                        def save() -> None:
                            is_tr = bool(transfer_cb.value)
                            c_id = int(cat_sel.value or 0) or None
                            s_id = int(sub_sel.value or 0) or None
                            tx_repo.assign_category(
                                transaction_id=tx.id,
                                category_id=c_id,
                                subcategory_id=s_id,
                                is_transfer=is_tr,
                            )
                            dlg.close()
                            ui.notify("Transaction updated.", type="positive")
                            render_table.refresh()

                        ui.button("Save", on_click=save).props("color=primary")
                dlg.open()

            @ui.refreshable
            def render_table() -> None:
                def parse_optional_date(raw: str) -> date | None:
                    text = (raw or "").strip()
                    if not text:
                        return None
                    try:
                        return date.fromisoformat(text)
                    except ValueError:
                        ui.notify(f"Invalid date '{text}' (use YYYY-MM-DD).", type="warning")
                        return None

                cat_val = int(cat_select.value or 0)
                items = tx_repo.search(
                    start_date=parse_optional_date(start_input.value or ""),
                    end_date=parse_optional_date(end_input.value or ""),
                    account_id=int(account_select.value or 0) or None,
                    category_id=cat_val if cat_val > 0 else None,
                    uncategorized_only=(cat_val == -1),
                    transfers_only=(cat_val == -2),
                    query=search_input.value or "",
                    limit=250,
                )

                if not items:
                    ui.label("No transactions match the current filters.").classes("text-sm text-slate-500")
                    return

                ui.label(f"Showing {len(items)} transaction(s)").classes("text-xs text-slate-500")

                tx_by_id = {t.id: t for t in items if t.id is not None}
                columns = [
                    {"name": "date", "label": "Date", "field": "date", "align": "left", "sortable": True},
                    {"name": "counterparty", "label": "Counterparty", "field": "counterparty", "align": "left", "sortable": True},
                    {"name": "description", "label": "Description", "field": "description", "align": "left"},
                    {"name": "category", "label": "Category", "field": "category", "align": "left", "sortable": True},
                    {"name": "account", "label": "Account", "field": "account", "align": "left"},
                    {"name": "amount", "label": "Amount", "field": "amount", "align": "right", "sortable": True},
                ]
                rows = []
                for t in items:
                    if t.is_transfer:
                        cat_label = "Transfer"
                    elif t.category_name and t.subcategory_name:
                        cat_label = f"{t.category_name} -> {t.subcategory_name}"
                    elif t.category_name:
                        cat_label = t.category_name
                    else:
                        cat_label = "Uncategorized"

                    rows.append(
                        {
                            "id": t.id,
                            "date": t.booking_date.isoformat(),
                            "counterparty": t.counterparty_name or "-",
                            "description": (t.description[:60] + "...") if len(t.description) > 60 else t.description,
                            "category": cat_label,
                            "account": t.account_name,
                            "amount": format_cents(t.amount_cents, t.currency),
                        }
                    )

                table = ui.table(columns=columns, rows=rows, row_key="id").classes("w-full bg-white").props(
                    "flat bordered dense"
                )
                table.on(
                    "rowClick",
                    lambda e: open_edit_dialog(tx_by_id[e.args[1]["id"]])
                    if len(e.args) > 1 and e.args[1].get("id") in tx_by_id
                    else None,
                )
                ui.label("Tip: click any row to edit its Category, Subcategory, or Transfer flag.").classes(
                    "text-xs text-slate-400"
                )

            render_table()
