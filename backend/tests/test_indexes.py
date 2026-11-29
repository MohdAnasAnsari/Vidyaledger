"""Brief §9: an index on every foreign key and on (school_id, …) access paths."""

from sqlalchemy import Table

import app.models_registry  # noqa: F401  (registers every table)
from app.core.db import Base


def _leading_columns(table: Table) -> set[str]:
    """Columns that some index or unique constraint starts with (usable for lookups)."""
    leading: set[str] = set()
    for index in table.indexes:
        cols = list(index.columns)
        if cols:
            leading.add(cols[0].name)
    for constraint in table.constraints:
        cols = list(getattr(constraint, "columns", []))
        if cols and constraint.__class__.__name__ in {"UniqueConstraint", "PrimaryKeyConstraint"}:
            leading.add(cols[0].name)
    return leading


def test_every_foreign_key_is_indexed() -> None:
    missing = []
    for table in Base.metadata.sorted_tables:
        leading = _leading_columns(table)
        for fk in table.foreign_key_constraints:
            first = next(iter(fk.columns)).name
            if first not in leading:
                missing.append(f"{table.name}.{first}")
    assert not missing, f"Foreign keys without a leading index: {sorted(missing)}"


def test_every_tenant_table_is_indexed_by_school() -> None:
    missing = [
        table.name
        for table in Base.metadata.sorted_tables
        if "school_id" in table.columns and "school_id" not in _leading_columns(table)
    ]
    assert not missing, f"Tables without an index starting with school_id: {missing}"
