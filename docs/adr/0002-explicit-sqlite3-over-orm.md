# Explicit `sqlite3` SQL Instead of an ORM

We chose Python's standard-library `sqlite3` with explicit, parameterized SQL inside small repository modules rather than an ORM like SQLAlchemy or SQLModel. One of the core goals of this project is learning how relational databases work in Python (schemas, foreign keys, indexes, and aggregation queries), and writing SQL directly keeps the database layer transparent with zero extra dependencies.

## Considered Options

- **SQLAlchemy / SQLModel**: Provides automatic object mapping and migration tooling (Alembic), but hides the underlying SQL and adds framework complexity that works against the learning goal.
