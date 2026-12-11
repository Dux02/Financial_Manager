from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from db.connection import Database


@dataclass(frozen=True)
class DashboardKPIs:
    income_cents: int
    expense_cents: int  # positive magnitude
    net_cents: int
    uncategorized_count: int
    transaction_count: int


@dataclass(frozen=True)
class PeriodCashFlow:
    period: str  # e.g. '2026-01' or '2026'
    income_cents: int
    expense_cents: int  # positive magnitude
    net_cents: int


@dataclass(frozen=True)
class CategoryTotal:
    category_id: int | None  # None = Uncategorized
    category_name: str
    color: str
    net_cents: int  # signed (negative = net spend, positive = net income)
    transaction_count: int

    @property
    def spent_cents(self) -> int:
        """Positive spending magnitude when net_cents < 0, else 0."""
        return -self.net_cents if self.net_cents < 0 else 0


@dataclass(frozen=True)
class SubcategoryTotal:
    subcategory_id: int | None  # None = Top-level only (no subcategory)
    subcategory_name: str
    net_cents: int
    transaction_count: int

    @property
    def spent_cents(self) -> int:
        return -self.net_cents if self.net_cents < 0 else 0


@dataclass(frozen=True)
class CategoryPeriodPoint:
    period: str
    category_name: str
    color: str
    spent_cents: int


def _build_filters(
    start_date: date | None,
    end_date: date | None,
    account_id: int | None,
    alias: str = "t",
) -> tuple[str, list[object]]:
    clauses = [f"{alias}.is_transfer = 0"]
    params: list[object] = []
    if start_date is not None:
        clauses.append(f"{alias}.booking_date >= ?")
        params.append(start_date.isoformat())
    if end_date is not None:
        clauses.append(f"{alias}.booking_date <= ?")
        params.append(end_date.isoformat())
    if account_id is not None:
        clauses.append(f"{alias}.account_id = ?")
        params.append(account_id)
    return " AND ".join(clauses), params


class AnalyticsRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get_date_bounds(self) -> tuple[date | None, date | None]:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT MIN(booking_date) AS min_d, MAX(booking_date) AS max_d FROM transactions"
            ).fetchone()
        if not row or not row["min_d"]:
            return None, None
        return date.fromisoformat(row["min_d"]), date.fromisoformat(row["max_d"])

    def get_kpis(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        account_id: int | None = None,
    ) -> DashboardKPIs:
        where, params = _build_filters(start_date, end_date, account_id)
        sql = f"""
        SELECT
            COALESCE(SUM(CASE WHEN t.amount_cents > 0 THEN t.amount_cents ELSE 0 END), 0) AS income_cents,
            COALESCE(SUM(CASE WHEN t.amount_cents < 0 THEN -t.amount_cents ELSE 0 END), 0) AS expense_cents,
            COALESCE(SUM(t.amount_cents), 0) AS net_cents,
            COALESCE(SUM(CASE WHEN t.category_id IS NULL THEN 1 ELSE 0 END), 0) AS uncategorized_count,
            COUNT(*) AS tx_count
        FROM transactions t
        WHERE {where}
        """
        with self.db.connect() as conn:
            row = conn.execute(sql, params).fetchone()
        return DashboardKPIs(
            income_cents=int(row["income_cents"]),
            expense_cents=int(row["expense_cents"]),
            net_cents=int(row["net_cents"]),
            uncategorized_count=int(row["uncategorized_count"]),
            transaction_count=int(row["tx_count"]),
        )

    def cash_flow_over_time(
        self,
        *,
        granularity: str = "month",
        start_date: date | None = None,
        end_date: date | None = None,
        account_id: int | None = None,
    ) -> list[PeriodCashFlow]:
        period_expr = "SUBSTR(t.booking_date, 1, 7)" if granularity == "month" else "SUBSTR(t.booking_date, 1, 4)"
        where, params = _build_filters(start_date, end_date, account_id)
        sql = f"""
        SELECT
            {period_expr} AS period,
            COALESCE(SUM(CASE WHEN t.amount_cents > 0 THEN t.amount_cents ELSE 0 END), 0) AS income_cents,
            COALESCE(SUM(CASE WHEN t.amount_cents < 0 THEN -t.amount_cents ELSE 0 END), 0) AS expense_cents,
            COALESCE(SUM(t.amount_cents), 0) AS net_cents
        FROM transactions t
        WHERE {where}
        GROUP BY period
        ORDER BY period ASC
        """
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            PeriodCashFlow(
                period=row["period"],
                income_cents=int(row["income_cents"]),
                expense_cents=int(row["expense_cents"]),
                net_cents=int(row["net_cents"]),
            )
            for row in rows
        ]

    def spending_by_category(
        self,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        account_id: int | None = None,
    ) -> list[CategoryTotal]:
        """Net totals per Category (including 'Uncategorized').

        Reimbursements/refunds assigned to an expense Category reduce its net spend.
        Returns only net-spending categories (net_cents < 0), ordered largest spend first.
        """
        where, params = _build_filters(start_date, end_date, account_id)
        sql = f"""
        SELECT
            t.category_id AS category_id,
            COALESCE(c.name, 'Uncategorized') AS category_name,
            COALESCE(c.color, '#94a3b8') AS color,
            COALESCE(
                SUM(
                    CASE
                        WHEN t.category_id IS NULL AND t.amount_cents > 0 THEN 0
                        ELSE t.amount_cents
                    END
                ),
                0
            ) AS net_cents,
            SUM(
                CASE
                    WHEN t.category_id IS NULL AND t.amount_cents > 0 THEN 0
                    ELSE 1
                END
            ) AS tx_count
        FROM transactions t
        LEFT JOIN categories c ON c.id = t.category_id
        WHERE {where}
        GROUP BY t.category_id, category_name, color
        HAVING net_cents < 0
        ORDER BY net_cents ASC
        """
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            CategoryTotal(
                category_id=row["category_id"],
                category_name=row["category_name"],
                color=row["color"],
                net_cents=int(row["net_cents"]),
                transaction_count=int(row["tx_count"]),
            )
            for row in rows
        ]

    def spending_by_subcategory(
        self,
        category_id: int,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        account_id: int | None = None,
    ) -> list[SubcategoryTotal]:
        where, params = _build_filters(start_date, end_date, account_id)
        sql = f"""
        SELECT
            t.subcategory_id AS subcategory_id,
            COALESCE(s.name, 'Top-level (no subcategory)') AS subcategory_name,
            COALESCE(SUM(t.amount_cents), 0) AS net_cents,
            COUNT(*) AS tx_count
        FROM transactions t
        LEFT JOIN categories s ON s.id = t.subcategory_id
        WHERE {where} AND t.category_id = ?
        GROUP BY t.subcategory_id, subcategory_name
        HAVING net_cents < 0
        ORDER BY net_cents ASC
        """
        with self.db.connect() as conn:
            rows = conn.execute(sql, [*params, category_id]).fetchall()
        return [
            SubcategoryTotal(
                subcategory_id=row["subcategory_id"],
                subcategory_name=row["subcategory_name"],
                net_cents=int(row["net_cents"]),
                transaction_count=int(row["tx_count"]),
            )
            for row in rows
        ]

    def category_trends_over_time(
        self,
        *,
        granularity: str = "month",
        start_date: date | None = None,
        end_date: date | None = None,
        account_id: int | None = None,
    ) -> list[CategoryPeriodPoint]:
        period_expr = "SUBSTR(t.booking_date, 1, 7)" if granularity == "month" else "SUBSTR(t.booking_date, 1, 4)"
        where, params = _build_filters(start_date, end_date, account_id)
        sql = f"""
        SELECT
            {period_expr} AS period,
            COALESCE(c.name, 'Uncategorized') AS category_name,
            COALESCE(c.color, '#94a3b8') AS color,
            COALESCE(
                SUM(
                    CASE
                        WHEN t.category_id IS NULL AND t.amount_cents > 0 THEN 0
                        ELSE t.amount_cents
                    END
                ),
                0
            ) AS net_cents
        FROM transactions t
        LEFT JOIN categories c ON c.id = t.category_id
        WHERE {where}
        GROUP BY period, t.category_id, category_name, color
        HAVING net_cents < 0
        ORDER BY period ASC, net_cents ASC
        """
        with self.db.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            CategoryPeriodPoint(
                period=row["period"],
                category_name=row["category_name"],
                color=row["color"],
                spent_cents=-int(row["net_cents"]),
            )
            for row in rows
        ]
