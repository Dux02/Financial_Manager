from __future__ import annotations

from nicegui import events, ui

from db.connection import Database
from db.repositories.categories import CategoryRepository
from domain.models import Category, Transaction, format_cents
from services.triage_service import TriageActionResult, TriageService
from ui.layout import render_layout


def register_triage_page(db: Database) -> None:
    @ui.page("/triage")
    def triage_page() -> None:
        cat_repo = CategoryRepository(db)
        triage = TriageService(db)

        # Page-local UI state
        state: dict[str, object] = {
            "current_tx": triage.next_transaction(),
            "selected_category": None,  # Category when in Stage 2 (picking Subcategory)
            "last_action": None,  # TriageActionResult for bulk-apply banner
            "last_label": "",
        }

        content = render_layout(db, active_path="/triage", page_title="Triage")

        def advance_card() -> None:
            state["selected_category"] = None
            state["current_tx"] = triage.next_transaction()
            render_triage.refresh()

        def commit_assignment(
            tx: Transaction,
            category: Category | None,
            subcategory: Category | None = None,
            is_transfer: bool = False,
        ) -> None:
            if is_transfer:
                label = "Transfer"
            elif category is not None and subcategory is not None:
                label = f"{category.name} -> {subcategory.name}"
            elif category is not None:
                label = category.name
            else:
                label = "Uncategorized"

            action = triage.assign(
                tx=tx,
                category_id=category.id if category else None,
                subcategory_id=subcategory.id if subcategory else None,
                is_transfer=is_transfer,
                label=label,
            )
            state["last_action"] = action
            state["last_label"] = label
            ui.notify(f"Assigned: {label}", type="positive", timeout=1500)
            advance_card()

        def choose_category(cat: Category) -> None:
            tx = state["current_tx"]
            if not isinstance(tx, Transaction) or cat.id is None:
                return
            subs = cat_repo.list_subcategories(cat.id)
            if subs:
                state["selected_category"] = cat
                render_triage.refresh()
            else:
                commit_assignment(tx, category=cat, subcategory=None)

        def choose_subcategory(sub: Category | None) -> None:
            tx = state["current_tx"]
            parent = state["selected_category"]
            if not isinstance(tx, Transaction) or not isinstance(parent, Category):
                return
            commit_assignment(tx, category=parent, subcategory=sub)

        def do_transfer() -> None:
            tx = state["current_tx"]
            if isinstance(tx, Transaction):
                commit_assignment(tx, category=None, is_transfer=True)

        def do_skip() -> None:
            tx = state["current_tx"]
            if isinstance(tx, Transaction) and tx.id is not None:
                triage.skip(tx.id)
                ui.notify("Skipped for later.", timeout=1200)
                advance_card()

        def do_undo() -> None:
            undone = triage.undo()
            if undone:
                state["last_action"] = None
                ui.notify(f"Undid: {undone}", type="info", timeout=1500)
                advance_card()

        def do_bulk_apply() -> None:
            action = state["last_action"]
            if not isinstance(action, TriageActionResult) or action.counterparty_id is None:
                return
            label = str(state["last_label"])
            count = triage.apply_to_other_counterparty_transactions(
                counterparty_id=action.counterparty_id,
                category_id=action.category_id,
                subcategory_id=action.subcategory_id,
                is_transfer=action.is_transfer,
                label=f"{label} ({action.counterparty_name})",
            )
            state["last_action"] = None
            ui.notify(f"Applied '{label}' to {count} more transaction(s).", type="positive")
            advance_card()

        def handle_key(e: events.KeyEventArguments) -> None:
            if not e.action.keydown or e.modifiers.ctrl or e.modifiers.alt or e.modifiers.meta:
                return
            key = str(e.key)
            tx = state["current_tx"]
            if not isinstance(tx, Transaction):
                return

            selected_cat = state["selected_category"]
            if isinstance(selected_cat, Category) and selected_cat.id is not None:
                subs = cat_repo.list_subcategories(selected_cat.id)
                digit_key = key.removeprefix("Numpad") if key.startswith("Numpad") else key
                if key == "Escape":
                    state["selected_category"] = None
                    render_triage.refresh()
                elif key in ("Enter", "0") or digit_key == "0":
                    choose_subcategory(None)
                elif digit_key.isdigit() and 1 <= int(digit_key) <= len(subs):
                    choose_subcategory(subs[int(digit_key) - 1])
                return

            # Stage 1 hotkeys
            top_cats = cat_repo.list_top_level()
            digit_key = key.removeprefix("Numpad") if key.startswith("Numpad") else key
            if digit_key.isdigit() and 1 <= int(digit_key) <= len(top_cats):
                choose_category(top_cats[int(digit_key) - 1])
            elif key.lower() == "t":
                do_transfer()
            elif key.lower() == "s":
                do_skip()
            elif key.lower() == "z" and triage.can_undo():
                do_undo()

        ui.keyboard(on_key=handle_key)

        with content:
            @ui.refreshable
            def render_triage() -> None:
                remaining = triage.remaining_count()
                tx = state["current_tx"]
                selected_cat = state["selected_category"]
                last_action = state["last_action"]

                # Header + remaining counter
                with ui.row().classes("w-full items-center justify-between"):
                    with ui.column().classes("gap-0"):
                        ui.label("Triage Transactions").classes("text-2xl font-bold text-slate-900")
                        ui.label(
                            "Drag the transaction card onto a Category tile, click a tile, or press keys 1-9."
                        ).classes("text-sm text-slate-500")
                    ui.badge(f"{remaining} remaining", color="amber" if remaining else "positive").classes(
                        "text-sm px-3 py-1"
                    )

                # Optional bulk-apply banner after previous categorization
                if (
                    isinstance(last_action, TriageActionResult)
                    and last_action.counterparty_id is not None
                    and last_action.other_uncategorized_count > 0
                ):
                    with ui.row().classes(
                        "w-full items-center justify-between p-3 rounded-lg bg-blue-50 "
                        "border border-blue-200 text-blue-950"
                    ):
                        ui.label(
                            f"Found {last_action.other_uncategorized_count} more uncategorized transaction(s) "
                            f"from '{last_action.counterparty_name}'."
                        ).classes("text-sm font-medium")
                        with ui.row().classes("gap-2"):
                            ui.button(
                                f"Apply '{state['last_label']}' to all {last_action.other_uncategorized_count}",
                                icon="done_all",
                                on_click=do_bulk_apply,
                            ).props("dense color=primary")
                            ui.button(
                                icon="close",
                                on_click=lambda: (state.__setitem__("last_action", None), render_triage.refresh()),
                            ).props("flat dense round size=sm")

                if not isinstance(tx, Transaction):
                    with ui.card().classes("w-full p-10 items-center text-center bg-white border border-slate-200"):
                        ui.icon("check_circle", size="56px").classes("text-emerald-500")
                        ui.label("All caught up!").classes("text-xl font-bold text-slate-900 mt-2")
                        ui.label("There are no uncategorized transactions left to triage.").classes(
                            "text-sm text-slate-500"
                        )
                        with ui.row().classes("gap-3 mt-4"):
                            ui.button(
                                "View Dashboard",
                                icon="analytics",
                                on_click=lambda: ui.navigate.to("/"),
                            ).props("color=primary")
                            ui.button(
                                "Import Statements",
                                icon="upload_file",
                                on_click=lambda: ui.navigate.to("/import"),
                            ).props("outline color=primary")
                            if triage.can_undo():
                                ui.button("Undo Last", icon="undo", on_click=do_undo).props("flat")
                    return

                # Active draggable Transaction Card
                amount_color = "text-emerald-600" if tx.amount_cents >= 0 else "text-rose-600"
                with (
                    ui.card()
                    .props('draggable="true"')
                    .classes(
                        "w-full max-w-2xl mx-auto p-6 bg-white border-2 border-slate-200 "
                        "shadow-md rounded-2xl cursor-grab active:cursor-grabbing "
                        "hover:border-blue-400 transition-all select-none"
                    )
                ):
                    with ui.row().classes("w-full items-start justify-between gap-4"):
                        with ui.column().classes("gap-1"):
                            ui.label(tx.counterparty_name or "Unknown Counterparty").classes(
                                "text-xl font-bold text-slate-900"
                            )
                            ui.label(f"{tx.booking_date.isoformat()}  •  {tx.account_name}").classes(
                                "text-xs font-medium text-slate-400 uppercase tracking-wide"
                            )
                        ui.label(format_cents(tx.amount_cents, tx.currency)).classes(
                            f"text-3xl font-extrabold {amount_color}"
                        )

                    if tx.description:
                        ui.label(tx.description).classes(
                            "text-sm text-slate-600 bg-slate-50 rounded-lg p-3 w-full mt-2"
                        )

                    with ui.row().classes("w-full items-center justify-between mt-3 pt-3 border-t border-slate-100"):
                        ui.label("Drag card onto a tile below, or click / press 1-9").classes(
                            "text-xs text-slate-400"
                        )
                        with ui.row().classes("gap-2"):
                            ui.button("Transfer (T)", icon="swap_horiz", on_click=do_transfer).props(
                                "flat dense color=secondary"
                            )
                            ui.button("Skip (S)", icon="skip_next", on_click=do_skip).props("flat dense")
                            undo_btn = ui.button("Undo (Z)", icon="undo", on_click=do_undo).props("flat dense")
                            if not triage.can_undo():
                                undo_btn.disable()

                # Stage 2: Subcategory picker
                if isinstance(selected_cat, Category) and selected_cat.id is not None:
                    subs = cat_repo.list_subcategories(selected_cat.id)
                    with ui.row().classes("w-full items-center justify-between"):
                        with ui.row().classes("items-center gap-2"):
                            ui.button(
                                "Back (Esc)",
                                icon="arrow_back",
                                on_click=lambda: (
                                    state.__setitem__("selected_category", None),
                                    render_triage.refresh(),
                                ),
                            ).props("flat dense")
                            ui.label(f"Refine '{selected_cat.name}' with a Subcategory:").classes(
                                "text-base font-semibold text-slate-800"
                            )
                        ui.button(
                            f"Keep top-level '{selected_cat.name}' (Enter)",
                            icon="check",
                            on_click=lambda: choose_subcategory(None),
                        ).props("color=primary")

                    with ui.grid(columns=3).classes("w-full gap-3"):
                        for idx, sub in enumerate(subs, start=1):
                            tile = (
                                ui.card()
                                .classes(
                                    "p-4 bg-white border-2 border-slate-200 hover:border-blue-500 "
                                    "hover:bg-blue-50 cursor-pointer transition-all items-center text-center"
                                )
                                .on("click", lambda _, s=sub: choose_subcategory(s))
                                .on("dragover.prevent", lambda: None)
                                .on("drop.prevent", lambda _, s=sub: choose_subcategory(s))
                            )
                            with tile:
                                with ui.row().classes("items-center justify-center gap-2"):
                                    if idx <= 9:
                                        ui.badge(str(idx), color="grey-4").props("text-color=grey-9")
                                    ui.label(sub.name).classes("text-base font-semibold text-slate-800")
                    return

                # Stage 1: Top-level Category drop tiles (3x3 grid for numpad 1-9)
                top_cats = cat_repo.list_top_level()
                ui.label("Drop or click a Category (or press numpad 1-9):").classes(
                    "text-sm font-semibold text-slate-600"
                )
                with ui.grid(columns=3).classes("w-full gap-3"):
                    for idx, cat in enumerate(top_cats, start=1):
                        tile = (
                            ui.card()
                            .classes(
                                "p-4 bg-white border-2 border-slate-200 hover:border-blue-500 "
                                "hover:bg-blue-50 cursor-pointer transition-all"
                            )
                            .style(f"border-top: 4px solid {cat.color};")
                            .on("click", lambda _, c=cat: choose_category(c))
                            .on("dragover.prevent", lambda: None)
                            .on("drop.prevent", lambda _, c=cat: choose_category(c))
                        )
                        with tile:
                            with ui.row().classes("w-full items-center justify-between"):
                                ui.label(cat.name).classes("text-base font-bold text-slate-900")
                                if idx <= 9:
                                    ui.badge(str(idx), color="grey-3").props("text-color=grey-8")
                            assert cat.id is not None
                            sub_count = len(cat_repo.list_subcategories(cat.id))
                            if sub_count:
                                ui.label(f"{sub_count} subcategories").classes("text-xs text-slate-400")

            render_triage()
