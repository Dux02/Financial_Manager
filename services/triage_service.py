from __future__ import annotations

from dataclasses import dataclass

from db.connection import Database
from db.repositories.transactions import TransactionRepository
from domain.models import Transaction


@dataclass(frozen=True)
class UndoSnapshot:
    """Captures prior categorization state for one or more Transactions so Undo can revert."""

    entries: list[tuple[int, int | None, int | None, bool]]  # (tx_id, cat_id, sub_id, is_transfer)
    label: str


@dataclass(frozen=True)
class TriageActionResult:
    transaction_id: int
    counterparty_id: int | None
    counterparty_name: str
    other_uncategorized_count: int
    category_id: int | None
    subcategory_id: int | None
    is_transfer: bool


class TriageService:
    """Stateful session helper for card-by-card Triage (skip, undo, bulk counterparty apply)."""

    def __init__(self, db: Database) -> None:
        self.transactions = TransactionRepository(db)
        self.skipped_ids: set[int] = set()
        self.undo_stack: list[UndoSnapshot] = []

    def next_transaction(self) -> Transaction | None:
        items = self.transactions.list_uncategorized(exclude_ids=self.skipped_ids, limit=1)
        if items:
            return items[0]
        # If everything remaining was skipped during this session, cycle back through skipped items.
        if self.skipped_ids:
            self.skipped_ids.clear()
            items = self.transactions.list_uncategorized(limit=1)
            return items[0] if items else None
        return None

    def remaining_count(self) -> int:
        return self.transactions.count_uncategorized()

    def skip(self, transaction_id: int) -> None:
        self.skipped_ids.add(transaction_id)

    def assign(
        self,
        tx: Transaction,
        category_id: int | None,
        subcategory_id: int | None = None,
        is_transfer: bool = False,
        label: str = "Categorized transaction",
    ) -> TriageActionResult:
        assert tx.id is not None
        self.undo_stack.append(
            UndoSnapshot(
                entries=[(tx.id, tx.category_id, tx.subcategory_id, tx.is_transfer)],
                label=label,
            )
        )
        self.transactions.assign_category(
            transaction_id=tx.id,
            category_id=category_id,
            subcategory_id=subcategory_id,
            is_transfer=is_transfer,
        )
        self.skipped_ids.discard(tx.id)

        other_count = 0
        if tx.counterparty_id is not None:
            other_count = self.transactions.count_other_uncategorized_for_counterparty(
                counterparty_id=tx.counterparty_id,
                exclude_transaction_id=tx.id,
            )

        return TriageActionResult(
            transaction_id=tx.id,
            counterparty_id=tx.counterparty_id,
            counterparty_name=tx.counterparty_name,
            other_uncategorized_count=other_count,
            category_id=category_id,
            subcategory_id=subcategory_id,
            is_transfer=is_transfer,
        )

    def apply_to_other_counterparty_transactions(
        self,
        counterparty_id: int,
        category_id: int | None,
        subcategory_id: int | None = None,
        is_transfer: bool = False,
        label: str = "Bulk categorized counterparty",
    ) -> int:
        updated_ids = self.transactions.bulk_assign_uncategorized_by_counterparty(
            counterparty_id=counterparty_id,
            category_id=category_id,
            subcategory_id=subcategory_id,
            is_transfer=is_transfer,
        )
        if updated_ids:
            self.undo_stack.append(
                UndoSnapshot(
                    entries=[(tid, None, None, False) for tid in updated_ids],
                    label=label,
                )
            )
            for tid in updated_ids:
                self.skipped_ids.discard(tid)
        return len(updated_ids)

    def can_undo(self) -> bool:
        return bool(self.undo_stack)

    def undo(self) -> str | None:
        if not self.undo_stack:
            return None
        snapshot = self.undo_stack.pop()
        for tx_id, cat_id, sub_id, is_transfer in snapshot.entries:
            self.transactions.assign_category(
                transaction_id=tx_id,
                category_id=cat_id,
                subcategory_id=sub_id,
                is_transfer=is_transfer,
            )
            self.skipped_ids.discard(tx_id)
        return snapshot.label
