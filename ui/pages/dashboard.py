from __future__ import annotations

from datetime import date

import plotly.graph_objects as go
from nicegui import ui

from db.connection import Database
from db.repositories.accounts import AccountRepository
from db.repositories.analytics import AnalyticsRepository
from domain.models import format_cents
from ui.layout import render_layout


def _euros(cents: int) -> float:
    return round(cents / 100.0, 2)


def register_dashboard_page(db: Database) -> None:
    @ui.page("/")
    def dashboard_page() -> None:
        analytics = AnalyticsRepository(db)
        account_repo = AccountRepository(db)

        content = render_layout(db, active_path="/", page_title="Dashboard")

        min_date, max_date = analytics.get_date_bounds()
        drilldown_state: dict[str, object] = {"category_id": None, "category_name": ""}

        with content:
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-3"):
                with ui.column().classes("gap-0"):
                    ui.label("Financial Dashboard").classes("text-2xl font-bold text-slate-900")
                    ui.label(
                        "Track incoming and outgoing money over time. Internal transfers are excluded; "
                        "uncategorized transactions remain included."
                    ).classes("text-sm text-slate-500")

            # Filters
            accounts = account_repo.list_all()
            account_options = {0: "All accounts"} | {a.id: a.name for a in accounts if a.id is not None}

            with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm"):
                with ui.row().classes("w-full items-end gap-3 flex-wrap"):
                    granularity_select = ui.select(
                        options={"month": "Monthly", "year": "Yearly"},
                        value="month",
                        label="Group by",
                    ).classes("w-36")

                    account_select = ui.select(
                        options=account_options,
                        value=0,
                        label="Account",
                    ).classes("w-48")

                    start_input = ui.input(
                        label="From (YYYY-MM-DD)",
                        value=min_date.isoformat() if min_date else "",
                    ).classes("w-40")

                    end_input = ui.input(
                        label="To (YYYY-MM-DD)",
                        value=max_date.isoformat() if max_date else "",
                    ).classes("w-40")

                    def apply_filters() -> None:
                        drilldown_state["category_id"] = None
                        drilldown_state["category_name"] = ""
                        render_dashboard.refresh()

                    ui.button("Apply", icon="refresh", on_click=apply_filters).props("color=primary")

            @ui.refreshable
            def render_dashboard() -> None:
                def parse_date(raw: str) -> date | None:
                    text = (raw or "").strip()
                    if not text:
                        return None
                    try:
                        return date.fromisoformat(text)
                    except ValueError:
                        return None

                s_date = parse_date(start_input.value or "")
                e_date = parse_date(end_input.value or "")
                acct_id = int(account_select.value or 0) or None
                granularity = str(granularity_select.value or "month")

                kpis = analytics.get_kpis(start_date=s_date, end_date=e_date, account_id=acct_id)

                if kpis.transaction_count == 0:
                    with ui.card().classes("w-full p-10 items-center text-center bg-white border border-slate-200"):
                        ui.icon("insights", size="56px").classes("text-slate-300")
                        ui.label("No transactions in this period").classes("text-lg font-bold text-slate-800 mt-2")
                        ui.label("Import a Rabobank CSV statement to populate your dashboard.").classes(
                            "text-sm text-slate-500"
                        )
                        ui.button(
                            "Import Statement",
                            icon="upload_file",
                            on_click=lambda: ui.navigate.to("/import"),
                        ).props("color=primary").classes("mt-4")
                    return

                # 1. KPI Summary Bar
                with ui.grid(columns=4).classes("w-full gap-4"):
                    with ui.card().classes("p-4 bg-white border border-slate-200 shadow-sm"):
                        ui.label("Total Income").classes("text-xs uppercase font-semibold text-slate-400")
                        ui.label(format_cents(kpis.income_cents)).classes("text-2xl font-bold text-emerald-600")

                    with ui.card().classes("p-4 bg-white border border-slate-200 shadow-sm"):
                        ui.label("Total Expenses").classes("text-xs uppercase font-semibold text-slate-400")
                        ui.label(format_cents(kpis.expense_cents)).classes("text-2xl font-bold text-rose-600")

                    net_color = "text-emerald-600" if kpis.net_cents >= 0 else "text-rose-600"
                    with ui.card().classes("p-4 bg-white border border-slate-200 shadow-sm"):
                        ui.label("Net Cash Flow").classes("text-xs uppercase font-semibold text-slate-400")
                        ui.label(format_cents(kpis.net_cents)).classes(f"text-2xl font-bold {net_color}")

                    with ui.card().classes("p-4 bg-white border border-slate-200 shadow-sm"):
                        ui.label("Uncategorized").classes("text-xs uppercase font-semibold text-slate-400")
                        with ui.row().classes("items-center justify-between w-full"):
                            ui.label(str(kpis.uncategorized_count)).classes(
                                "text-2xl font-bold text-amber-600" if kpis.uncategorized_count else "text-2xl font-bold text-slate-700"
                            )
                            if kpis.uncategorized_count > 0:
                                ui.button(
                                    "Triage",
                                    on_click=lambda: ui.navigate.to("/triage"),
                                ).props("flat dense color=primary")

                # 2. Income vs. Expenses Over Time
                cash_flow = analytics.cash_flow_over_time(
                    granularity=granularity,
                    start_date=s_date,
                    end_date=e_date,
                    account_id=acct_id,
                )
                with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm"):
                    ui.label("Income vs. Expenses Over Time").classes("text-base font-bold text-slate-900 mb-2")
                    cf_fig = go.Figure()
                    periods = [p.period for p in cash_flow]
                    cf_fig.add_trace(
                        go.Bar(
                            name="Income",
                            x=periods,
                            y=[_euros(p.income_cents) for p in cash_flow],
                            marker_color="#10b981",
                        )
                    )
                    cf_fig.add_trace(
                        go.Bar(
                            name="Expenses",
                            x=periods,
                            y=[_euros(p.expense_cents) for p in cash_flow],
                            marker_color="#ef4444",
                        )
                    )
                    cf_fig.add_trace(
                        go.Scatter(
                            name="Net Cash Flow",
                            x=periods,
                            y=[_euros(p.net_cents) for p in cash_flow],
                            mode="lines+markers",
                            line={"color": "#2563eb", "width": 3},
                        )
                    )
                    cf_fig.update_layout(
                        barmode="group",
                        height=340,
                        margin={"l": 40, "r": 20, "t": 20, "b": 40},
                        yaxis_title="EUR",
                        legend={"orientation": "h", "y": 1.12},
                        plot_bgcolor="white",
                    )
                    ui.plotly(cf_fig).classes("w-full")

                # 3. Spending by Category + Subcategory Drill-down
                cat_totals = analytics.spending_by_category(
                    start_date=s_date,
                    end_date=e_date,
                    account_id=acct_id,
                )
                with ui.grid(columns=2).classes("w-full gap-4"):
                    with ui.card().classes("p-4 bg-white border border-slate-200 shadow-sm"):
                        ui.label("Spending by Category").classes("text-base font-bold text-slate-900 mb-2")
                        if cat_totals:
                            pie_fig = go.Figure(
                                data=[
                                    go.Pie(
                                        labels=[c.category_name for c in cat_totals],
                                        values=[_euros(c.spent_cents) for c in cat_totals],
                                        hole=0.45,
                                        marker={"colors": [c.color for c in cat_totals]},
                                        textinfo="label+percent",
                                    )
                                ]
                            )
                            pie_fig.update_layout(
                                height=320,
                                margin={"l": 10, "r": 10, "t": 10, "b": 10},
                                showlegend=False,
                            )
                            ui.plotly(pie_fig).classes("w-full")
                        else:
                            ui.label("No net spending in this period.").classes("text-sm text-slate-400")

                    # Category breakdown list with click-to-drill-down into Subcategories
                    with ui.card().classes("p-4 bg-white border border-slate-200 shadow-sm gap-2"):
                        selected_cat_id = drilldown_state["category_id"]
                        if isinstance(selected_cat_id, int):
                            with ui.row().classes("w-full items-center justify-between"):
                                ui.label(f"Subcategories — {drilldown_state['category_name']}").classes(
                                    "text-base font-bold text-slate-900"
                                )
                                ui.button(
                                    "All Categories",
                                    icon="arrow_back",
                                    on_click=lambda: (
                                        drilldown_state.__setitem__("category_id", None),
                                        render_dashboard.refresh(),
                                    ),
                                ).props("flat dense")

                            subs = analytics.spending_by_subcategory(
                                selected_cat_id,
                                start_date=s_date,
                                end_date=e_date,
                                account_id=acct_id,
                            )
                            for s in subs:
                                with ui.row().classes(
                                    "w-full items-center justify-between py-2 px-3 rounded bg-slate-50"
                                ):
                                    with ui.column().classes("gap-0"):
                                        ui.label(s.subcategory_name).classes("text-sm font-semibold text-slate-800")
                                        ui.label(f"{s.transaction_count} transaction(s)").classes(
                                            "text-xs text-slate-400"
                                        )
                                    ui.label(format_cents(s.spent_cents)).classes(
                                        "text-sm font-bold text-slate-900"
                                    )
                        else:
                            ui.label("Category Breakdown (click to drill down)").classes(
                                "text-base font-bold text-slate-900"
                            )
                            for c in cat_totals:
                                row_classes = (
                                    "w-full items-center justify-between py-2 px-3 rounded bg-slate-50 "
                                    + ("hover:bg-blue-50 cursor-pointer" if c.category_id is not None else "")
                                )
                                row = ui.row().classes(row_classes)
                                if c.category_id is not None:
                                    row.on(
                                        "click",
                                        lambda _, cid=c.category_id, cname=c.category_name: (
                                            drilldown_state.__setitem__("category_id", cid),
                                            drilldown_state.__setitem__("category_name", cname),
                                            render_dashboard.refresh(),
                                        ),
                                    )
                                with row:
                                    with ui.row().classes("items-center gap-2"):
                                        ui.element("div").style(
                                            f"width: 12px; height: 12px; border-radius: 9999px; background: {c.color};"
                                        )
                                        ui.label(c.category_name).classes("text-sm font-semibold text-slate-800")
                                        ui.label(f"({c.transaction_count})").classes("text-xs text-slate-400")
                                    ui.label(format_cents(c.spent_cents)).classes(
                                        "text-sm font-bold text-slate-900"
                                    )

                # 4. Category Spending Trends Over Time
                trends = analytics.category_trends_over_time(
                    granularity=granularity,
                    start_date=s_date,
                    end_date=e_date,
                    account_id=acct_id,
                )
                if trends:
                    with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm"):
                        ui.label("Category Spending Over Time").classes("text-base font-bold text-slate-900 mb-2")
                        all_periods = sorted({pt.period for pt in trends})
                        by_cat: dict[str, tuple[str, dict[str, int]]] = {}
                        for pt in trends:
                            color, period_map = by_cat.setdefault(pt.category_name, (pt.color, {}))
                            period_map[pt.period] = pt.spent_cents

                        trend_fig = go.Figure()
                        for cat_name, (color, period_map) in by_cat.items():
                            trend_fig.add_trace(
                                go.Bar(
                                    name=cat_name,
                                    x=all_periods,
                                    y=[_euros(period_map.get(p, 0)) for p in all_periods],
                                    marker_color=color,
                                )
                            )
                        trend_fig.update_layout(
                            barmode="stack",
                            height=340,
                            margin={"l": 40, "r": 20, "t": 20, "b": 40},
                            yaxis_title="EUR",
                            legend={"orientation": "h", "y": 1.15},
                            plot_bgcolor="white",
                        )
                        ui.plotly(trend_fig).classes("w-full")

            render_dashboard()
