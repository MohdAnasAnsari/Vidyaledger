"""Automatic tenant scoping (brief §4).

Every ORM SELECT/UPDATE/DELETE that touches a ``TenantScoped`` table is filtered by the
school stored on the session. The school is set from the *authenticated user* by the auth
dependency, never from request input. A query on a tenant table from a session with no
scope raises ``TenantScopeError``, so a forgotten filter fails loudly in tests.

Code that legitimately works across schools (login lookup, refresh, cron jobs, platform
scripts) opts out explicitly with ``with system_scope(session): ...``.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any, Final

from sqlalchemy import event
from sqlalchemy.orm import ORMExecuteState, Session, UOWTransaction, with_loader_criteria
from sqlalchemy.sql.elements import ClauseElement
from sqlalchemy.sql.util import find_tables

from app.core.db import Base
from app.core.models import TenantScoped

TENANT_KEY: Final = "tenant_school_id"
SYSTEM: Final = "__system__"


class TenantScopeError(RuntimeError):
    """A tenant table was queried or written without a tenant scope (a bug, never user error)."""


def set_tenant(session: Session, school_id: uuid.UUID) -> None:
    session.info[TENANT_KEY] = school_id


def current_tenant(session: Session) -> uuid.UUID:
    tenant = session.info.get(TENANT_KEY)
    if not isinstance(tenant, uuid.UUID):
        raise TenantScopeError("No school scope on this session")
    return tenant


@contextmanager
def system_scope(session: Session) -> Iterator[Session]:
    missing = object()
    previous: Any = session.info.get(TENANT_KEY, missing)
    session.info[TENANT_KEY] = SYSTEM
    try:
        yield session
    finally:
        if previous is missing:
            session.info.pop(TENANT_KEY, None)
        else:
            session.info[TENANT_KEY] = previous


@lru_cache
def _tenant_table_names() -> frozenset[str]:
    return frozenset(
        str(getattr(mapper.local_table, "name", ""))
        for mapper in Base.registry.mappers
        if issubclass(mapper.class_, TenantScoped)
    )


def _touches_tenant_table(state: ORMExecuteState) -> bool:
    """True if any tenant table appears anywhere in the statement: result entities,
    FROM/JOIN clauses, subqueries (e.g. pagination counts) or UPDATE/DELETE targets."""
    if any(issubclass(mapper.class_, TenantScoped) for mapper in state.all_mappers):
        return True
    names = _tenant_table_names()
    statement = state.statement
    if not isinstance(statement, ClauseElement):
        return False
    tables = find_tables(
        statement,
        include_aliases=True,
        include_joins=True,
        include_selects=True,
        include_crud=True,
    )
    return any(getattr(table, "name", None) in names for table in tables)


@event.listens_for(Session, "do_orm_execute")
def _apply_tenant_scope(state: ORMExecuteState) -> None:
    if state.is_column_load or state.is_relationship_load:
        return  # criteria from the parent statement propagate to these loads
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if not _touches_tenant_table(state):
        return
    tenant = state.session.info.get(TENANT_KEY)
    if tenant == SYSTEM:
        return
    if not isinstance(tenant, uuid.UUID):
        raise TenantScopeError("Tenant table queried without a school scope")
    state.statement = state.statement.options(
        with_loader_criteria(
            TenantScoped,
            lambda cls: cls.school_id == tenant,
            include_aliases=True,
        )
    )


@event.listens_for(Session, "before_flush")
def _guard_tenant_writes(session: Session, _ctx: UOWTransaction, _instances: object) -> None:
    tenant = session.info.get(TENANT_KEY)
    for obj in list(session.new) + list(session.dirty):
        if not isinstance(obj, TenantScoped):
            continue
        if tenant == SYSTEM:
            continue
        if not isinstance(tenant, uuid.UUID):
            raise TenantScopeError(f"Writing {type(obj).__name__} without a school scope")
        if obj.school_id is None:
            obj.school_id = tenant
        elif obj.school_id != tenant:
            raise TenantScopeError(f"Cross-school write blocked on {type(obj).__name__}")
