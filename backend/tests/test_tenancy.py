"""Tenant isolation guard (brief §4): unscoped queries fail; scoped ones never cross schools."""

import pytest
from sqlalchemy import Index, func, select
from sqlalchemy.orm import Session

from app.core.db import Base, get_sessionmaker
from app.core.models import TenantScoped
from app.core.tenancy import TenantScopeError, set_tenant
from app.modules.users.models import Role, User
from tests.factories import make_school, make_user


def test_query_on_tenant_table_without_scope_raises(db: Session) -> None:
    make_school(db)
    unscoped = get_sessionmaker()()
    try:
        with pytest.raises(TenantScopeError):
            unscoped.scalars(select(User)).all()
    finally:
        unscoped.close()


def test_scoped_session_only_sees_its_school(db: Session) -> None:
    a, b = make_school(db, "AAA"), make_school(db, "BBB")
    user_a = make_user(db, a, Role.TEACHER)
    user_b = make_user(db, b, Role.TEACHER)

    session = get_sessionmaker()()
    try:
        set_tenant(session, a.id)
        ids = set(session.scalars(select(User.id)))
        assert user_a.id in ids
        assert user_b.id not in ids
        # Even an explicit lookup by id cannot reach the other school.
        assert session.scalar(select(User).where(User.id == user_b.id)) is None
    finally:
        session.close()


def test_counts_and_subqueries_are_scoped_too(db: Session) -> None:
    """Regression: a pagination count over a subquery once counted every school's rows."""
    a, b = make_school(db, "AAA"), make_school(db, "BBB")
    make_user(db, a, Role.TEACHER)
    for _ in range(3):
        make_user(db, b, Role.TEACHER)

    session = get_sessionmaker()()
    try:
        set_tenant(session, a.id)
        assert session.scalar(select(func.count()).select_from(User)) == 1
        subquery = select(User).where(User.role == Role.TEACHER).subquery()
        assert session.scalar(select(func.count()).select_from(subquery)) == 1

        unscoped = get_sessionmaker()()
        with pytest.raises(TenantScopeError):
            unscoped.scalar(select(func.count()).select_from(subquery))
        unscoped.close()
    finally:
        session.close()


def test_cross_school_write_is_blocked(db: Session) -> None:
    a, b = make_school(db, "AAA"), make_school(db, "BBB")
    session = get_sessionmaker()()
    try:
        set_tenant(session, a.id)
        session.add(User(school_id=b.id, role=Role.TEACHER, full_name="X Y", phone="9123456780"))
        with pytest.raises(TenantScopeError):
            session.flush()
    finally:
        session.rollback()
        session.close()


def test_tenant_rows_default_to_the_session_school(db: Session) -> None:
    a = make_school(db, "AAA")
    session = get_sessionmaker()()
    try:
        set_tenant(session, a.id)
        user = User(role=Role.TEACHER, full_name="X Y", phone="9123456781")  # no school_id
        session.add(user)
        session.flush()
        assert user.school_id == a.id
    finally:
        session.rollback()
        session.close()


def test_every_tenant_table_indexes_school_id() -> None:
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        if not issubclass(cls, TenantScoped):
            continue
        table = mapper.local_table
        leading = {
            idx.columns[0].name for idx in table.indexes if isinstance(idx, Index) and idx.columns
        }
        assert "school_id" in leading, f"{table.name} needs an index starting with school_id"
