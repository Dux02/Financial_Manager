# Financial Manager

Personal finance tracking for importing bank statements, categorizing spending and income, and visualizing cash flow over time.

## Language

**Account**:
One of the user's own bank accounts (such as checking or savings), identified by IBAN.
_Avoid_: Eigen rekening, wallet, bank

**Counterparty**:
An external person, merchant, or organization on the other side of a **Transaction**.
_Avoid_: Tegenrekening, account, merchant, payee

**Transaction**:
A single money movement recorded on an **Account** with a signed amount, booking date, and either a **Counterparty** or another **Account**.
_Avoid_: Entry, bank row, line item, record

**Transfer**:
A **Transaction** that moves money between two of the user's own **Accounts**, excluded from income and spending totals.
_Avoid_: Internal transaction, self-payment

**Category**:
A user-defined top-level classification assigned to a **Transaction** (such as Groceries, Utilities, or Salary).
_Avoid_: Bucket, tag, label, group

**Subcategory**:
An optional user-defined refinement belonging to a single **Category** (such as Electricity under Utilities).
_Avoid_: Child category, sub-tag, nested category

**Statement Import**:
A single bank statement file loaded into the system to ingest new **Transactions** while skipping duplicates already imported.
_Avoid_: Upload, CSV dump, sync

**Triage**:
The card-by-card workflow of reviewing uncategorized **Transactions** to assign a **Category**, optional **Subcategory**, or mark them as a **Transfer**.
_Avoid_: Swiping queue, inbox, review screen
