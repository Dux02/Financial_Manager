from __future__ import annotations

import sqlite3

from nicegui import ui

from db.connection import Database
from db.repositories.categories import MAX_CATEGORIES_PER_LEVEL, CategoryRepository
from domain.models import Category
from ui.layout import render_layout

PALETTE: list[str] = [
    "#10b981",
    "#3b82f6",
    "#f59e0b",
    "#8b5cf6",
    "#ef4444",
    "#06b6d4",
    "#ec4899",
    "#14b8a6",
    "#22c55e",
    "#64748b",
]


def register_categories_page(db: Database) -> None:
    @ui.page("/categories")
    def categories_page() -> None:
        repo = CategoryRepository(db)
        content = render_layout(db, active_path="/categories", page_title="Categories")

        with content:
            with ui.row().classes("w-full items-center justify-between"):
                with ui.column().classes("gap-0"):
                    ui.label("Categories & Subcategories").classes("text-2xl font-bold text-slate-900")
                    ui.label(
                        f"Create up to {MAX_CATEGORIES_PER_LEVEL} top-level Categories "
                        f"(and up to {MAX_CATEGORIES_PER_LEVEL} Subcategories each) so numpad keys 1-9 cover every option. "
                        "Deleting a category never deletes transactions."
                    ).classes("text-sm text-slate-500")

            # Add new top-level Category card
            @ui.refreshable
            def render_add_card() -> None:
                current_count = len(repo.list_top_level())
                at_limit = current_count >= MAX_CATEGORIES_PER_LEVEL
                with ui.card().classes("w-full p-4 bg-white shadow-sm border border-slate-200"):
                    with ui.row().classes("w-full items-center justify-between mb-2"):
                        ui.label("Add top-level Category").classes("text-sm font-semibold text-slate-700")
                        ui.badge(
                            f"{current_count} / {MAX_CATEGORIES_PER_LEVEL}",
                            color="amber" if at_limit else "primary",
                        )
                    if at_limit:
                        ui.label(
                            f"Maximum of {MAX_CATEGORIES_PER_LEVEL} categories reached (for numpad 1-9). "
                            "Rename or delete one to add another."
                        ).classes("text-sm text-amber-700")
                        return

                    with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                        new_cat_name = ui.input(
                            label="Category name",
                            placeholder="e.g. Travel, Pets, Gifts",
                        ).classes("min-w-[240px] flex-1")
                        new_cat_color = ui.color_input(label="Color", value=PALETTE[0]).classes("w-36")

                        def add_top_level() -> None:
                            try:
                                repo.create(
                                    name=new_cat_name.value or "",
                                    parent_id=None,
                                    color=new_cat_color.value or PALETTE[0],
                                )
                                new_cat_name.value = ""
                                ui.notify("Category created.", type="positive")
                                render_add_card.refresh()
                                render_tree.refresh()
                            except (ValueError, sqlite3.IntegrityError) as exc:
                                ui.notify(str(exc), type="negative")

                        ui.button("Add Category", icon="add", on_click=add_top_level).props("color=primary")

            render_add_card()

            def open_rename_dialog(cat: Category) -> None:
                assert cat.id is not None
                with ui.dialog() as dialog, ui.card().classes("min-w-[340px] p-4 gap-3"):
                    ui.label(f"Rename '{cat.name}'").classes("text-lg font-semibold")
                    name_input = ui.input(label="Name", value=cat.name).classes("w-full")
                    color_input = (
                        ui.color_input(label="Color", value=cat.color).classes("w-full")
                        if not cat.is_subcategory
                        else None
                    )
                    with ui.row().classes("w-full justify-end gap-2 mt-2"):
                        ui.button("Cancel", on_click=dialog.close).props("flat")

                        def save_rename() -> None:
                            try:
                                repo.rename(
                                    cat.id,
                                    name_input.value or "",
                                    color_input.value if color_input else None,
                                )
                                dialog.close()
                                ui.notify("Updated.", type="positive")
                                render_tree.refresh()
                            except (ValueError, sqlite3.IntegrityError) as exc:
                                ui.notify(str(exc), type="negative")

                        ui.button("Save", on_click=save_rename).props("color=primary")
                dialog.open()

            def open_delete_dialog(cat: Category) -> None:
                assert cat.id is not None
                tx_count = repo.count_transactions(cat.id)
                other_top_level = [c for c in repo.list_top_level() if c.id != cat.id]

                with ui.dialog() as dialog, ui.card().classes("min-w-[380px] p-4 gap-3"):
                    kind = "Subcategory" if cat.is_subcategory else "Category"
                    ui.label(f"Delete {kind} '{cat.name}'?").classes("text-lg font-semibold text-slate-900")

                    reassign_select = None
                    if cat.is_subcategory:
                        ui.label(
                            f"{tx_count} transaction(s) use this subcategory. "
                            "They will stay on their parent Category."
                        ).classes("text-sm text-slate-600")
                    else:
                        ui.label(
                            f"{tx_count} transaction(s) belong to this category. "
                            "Choose whether to reset them to Uncategorized or move them to another Category."
                        ).classes("text-sm text-slate-600")
                        if tx_count > 0 and other_top_level:
                            options = {0: "Reset to Uncategorized"} | {
                                c.id: f"Move to {c.name}" for c in other_top_level if c.id is not None
                            }
                            reassign_select = ui.select(
                                options=options,
                                value=0,
                                label="What should happen to existing transactions?",
                            ).classes("w-full")

                    with ui.row().classes("w-full justify-end gap-2 mt-2"):
                        ui.button("Cancel", on_click=dialog.close).props("flat")

                        def confirm_delete() -> None:
                            target_id = None
                            if reassign_select is not None and reassign_select.value:
                                target_id = int(reassign_select.value)
                            repo.delete(cat.id, reassign_to_category_id=target_id)
                            dialog.close()
                            ui.notify(f"Deleted '{cat.name}'.", type="positive")
                            render_add_card.refresh()
                            render_tree.refresh()

                        ui.button("Delete", on_click=confirm_delete).props("color=negative")
                dialog.open()

            @ui.refreshable
            def render_tree() -> None:
                tree = repo.list_tree()
                if not tree:
                    ui.label("No categories yet. Add one above to get started.").classes("text-slate-500")
                    return

                with ui.grid(columns=2).classes("w-full gap-4"):
                    for parent, subs in tree:
                        assert parent.id is not None
                        with ui.card().classes("p-4 bg-white border border-slate-200 shadow-sm gap-3"):
                            with ui.row().classes("w-full items-center justify-between"):
                                with ui.row().classes("items-center gap-2"):
                                    ui.element("div").style(
                                        f"width: 14px; height: 14px; border-radius: 9999px; background: {parent.color};"
                                    )
                                    ui.label(parent.name).classes("text-base font-bold text-slate-900")
                                    ui.label(f"{repo.count_transactions(parent.id)} tx").classes(
                                        "text-xs text-slate-400"
                                    )
                                with ui.row().classes("gap-1"):
                                    ui.button(
                                        icon="edit",
                                        on_click=lambda p=parent: open_rename_dialog(p),
                                    ).props("flat dense round size=sm color=grey-7")
                                    ui.button(
                                        icon="delete",
                                        on_click=lambda p=parent: open_delete_dialog(p),
                                    ).props("flat dense round size=sm color=negative")

                            # Subcategories list
                            if subs:
                                with ui.column().classes("w-full gap-1 pl-4 border-l-2 border-slate-200"):
                                    for sub in subs:
                                        assert sub.id is not None
                                        with ui.row().classes("w-full items-center justify-between py-0.5"):
                                            with ui.row().classes("items-center gap-2"):
                                                ui.label(sub.name).classes("text-sm text-slate-700")
                                                ui.label(f"({repo.count_transactions(sub.id)})").classes(
                                                    "text-xs text-slate-400"
                                                )
                                            with ui.row().classes("gap-1"):
                                                ui.button(
                                                    icon="edit",
                                                    on_click=lambda s=sub: open_rename_dialog(s),
                                                ).props("flat dense round size=xs color=grey-7")
                                                ui.button(
                                                    icon="delete",
                                                    on_click=lambda s=sub: open_delete_dialog(s),
                                                ).props("flat dense round size=xs color=negative")
                            else:
                                ui.label("No subcategories").classes("text-xs text-slate-400 pl-4")

                            # Quick add subcategory row
                            if len(subs) >= MAX_CATEGORIES_PER_LEVEL:
                                ui.label(
                                    f"Max {MAX_CATEGORIES_PER_LEVEL} subcategories reached (numpad 1-9)."
                                ).classes("text-xs text-amber-700 mt-1")
                            else:
                                with ui.row().classes("w-full items-center gap-2 mt-1"):
                                    sub_input = ui.input(placeholder="Add subcategory...").props(
                                        "dense outlined"
                                    ).classes("flex-1")

                                    def add_sub(p_id: int = parent.id, inp: ui.input = sub_input) -> None:
                                        try:
                                            repo.create(name=inp.value or "", parent_id=p_id)
                                            inp.value = ""
                                            ui.notify("Subcategory added.", type="positive")
                                            render_tree.refresh()
                                        except (ValueError, sqlite3.IntegrityError) as exc:
                                            ui.notify(str(exc), type="negative")

                                    ui.button(icon="add", on_click=add_sub).props("dense flat color=primary")

            render_tree()
