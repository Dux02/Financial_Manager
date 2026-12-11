from __future__ import annotations

import sqlite3

from db.connection import Database
from domain.models import Category

MAX_CATEGORIES_PER_LEVEL = 9


def _row_to_category(row: sqlite3.Row) -> Category:
    return Category(
        id=row["id"],
        name=row["name"],
        parent_id=row["parent_id"],
        color=row["color"],
    )


class CategoryRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get_by_id(self, category_id: int) -> Category | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT id, name, parent_id, color FROM categories WHERE id = ?",
                (category_id,),
            ).fetchone()
        return _row_to_category(row) if row else None

    def list_top_level(self) -> list[Category]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT id, name, parent_id, color FROM categories WHERE parent_id IS NULL ORDER BY LOWER(name)"
            ).fetchall()
        return [_row_to_category(r) for r in rows]

    def list_subcategories(self, parent_id: int) -> list[Category]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT id, name, parent_id, color FROM categories WHERE parent_id = ? ORDER BY LOWER(name)",
                (parent_id,),
            ).fetchall()
        return [_row_to_category(r) for r in rows]

    def list_tree(self) -> list[tuple[Category, list[Category]]]:
        """Return [(Category, [Subcategories...]), ...] ordered alphabetically."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT id, name, parent_id, color FROM categories ORDER BY parent_id IS NOT NULL, LOWER(name)"
            ).fetchall()
        all_cats = [_row_to_category(r) for r in rows]
        parents = [c for c in all_cats if c.parent_id is None]
        subs_by_parent: dict[int, list[Category]] = {}
        for c in all_cats:
            if c.parent_id is not None:
                subs_by_parent.setdefault(c.parent_id, []).append(c)
        return [(p, subs_by_parent.get(p.id, [])) for p in parents if p.id is not None]

    def create(self, name: str, parent_id: int | None = None, color: str = "#64748b") -> Category:
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("Category name cannot be empty.")

        with self.db.connect() as conn:
            if parent_id is None:
                root_count = int(
                    conn.execute(
                        "SELECT COUNT(*) AS cnt FROM categories WHERE parent_id IS NULL"
                    ).fetchone()["cnt"]
                )
                if root_count >= MAX_CATEGORIES_PER_LEVEL:
                    raise ValueError(
                        f"You can have at most {MAX_CATEGORIES_PER_LEVEL} top-level Categories "
                        "(so numpad keys 1-9 cover all of them)."
                    )
            else:
                parent_row = conn.execute(
                    "SELECT id, parent_id, color FROM categories WHERE id = ?",
                    (parent_id,),
                ).fetchone()
                if parent_row is None:
                    raise ValueError(f"Parent category {parent_id} does not exist.")
                if parent_row["parent_id"] is not None:
                    raise ValueError("Categories are limited to two levels (Category -> Subcategory).")
                sub_count = int(
                    conn.execute(
                        "SELECT COUNT(*) AS cnt FROM categories WHERE parent_id = ?",
                        (parent_id,),
                    ).fetchone()["cnt"]
                )
                if sub_count >= MAX_CATEGORIES_PER_LEVEL:
                    raise ValueError(
                        f"A Category can have at most {MAX_CATEGORIES_PER_LEVEL} Subcategories "
                        "(so numpad keys 1-9 cover all of them)."
                    )
                # Inherit parent color by default if caller passed default slate
                if color == "#64748b":
                    color = parent_row["color"]

            cur = conn.execute(
                "INSERT INTO categories (name, parent_id, color) VALUES (?, ?, ?)",
                (cleaned, parent_id, color),
            )
            return Category(id=cur.lastrowid, name=cleaned, parent_id=parent_id, color=color)

    def rename(self, category_id: int, new_name: str, new_color: str | None = None) -> None:
        cleaned = new_name.strip()
        if not cleaned:
            raise ValueError("Category name cannot be empty.")
        with self.db.connect() as conn:
            if new_color is not None:
                conn.execute(
                    "UPDATE categories SET name = ?, color = ? WHERE id = ?",
                    (cleaned, new_color, category_id),
                )
            else:
                conn.execute(
                    "UPDATE categories SET name = ? WHERE id = ?",
                    (cleaned, category_id),
                )

    def count_transactions(self, category_id: int) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM transactions WHERE category_id = ? OR subcategory_id = ?",
                (category_id, category_id),
            ).fetchone()
        return int(row["cnt"]) if row else 0

    def delete(self, category_id: int, reassign_to_category_id: int | None = None) -> None:
        """Delete a Category or Subcategory while preserving all Transactions.

        - Deleting a Subcategory keeps its Transactions under their parent Category.
        - Deleting a top-level Category reassigns its Transactions (and deletes its
          Subcategories) to `reassign_to_category_id`, or resets them to Uncategorized
          when `reassign_to_category_id` is None.
        """
        if reassign_to_category_id == category_id:
            raise ValueError("Cannot reassign transactions to the category being deleted.")

        with self.db.connect() as conn:
            target = conn.execute(
                "SELECT id, parent_id FROM categories WHERE id = ?",
                (category_id,),
            ).fetchone()
            if target is None:
                return

            if target["parent_id"] is not None:
                # Subcategory: preserve parent Category on all affected Transactions.
                conn.execute(
                    "UPDATE transactions SET subcategory_id = NULL WHERE subcategory_id = ?",
                    (category_id,),
                )
                conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
                return

            # Top-level Category: validate optional reassignment target is also top-level.
            if reassign_to_category_id is not None:
                replacement = conn.execute(
                    "SELECT id, parent_id FROM categories WHERE id = ?",
                    (reassign_to_category_id,),
                ).fetchone()
                if replacement is None or replacement["parent_id"] is not None:
                    raise ValueError("Reassignment target must be an existing top-level Category.")

                conn.execute(
                    "UPDATE transactions SET category_id = ?, subcategory_id = NULL WHERE category_id = ?",
                    (reassign_to_category_id, category_id),
                )
            else:
                conn.execute(
                    "UPDATE transactions SET category_id = NULL, subcategory_id = NULL WHERE category_id = ?",
                    (category_id,),
                )

            # Clear any subcategory references and remove child subcategories first (FK ON DELETE RESTRICT).
            conn.execute(
                """
                UPDATE transactions
                SET subcategory_id = NULL
                WHERE subcategory_id IN (SELECT id FROM categories WHERE parent_id = ?)
                """,
                (category_id,),
            )
            conn.execute("DELETE FROM categories WHERE parent_id = ?", (category_id,))
            conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
