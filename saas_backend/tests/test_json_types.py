import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql.psycopg2 import PGDialect_psycopg2

from app.models.entities import Faculty, JSONType


def test_postgresql_json_defers_serialization_to_native_json_binding():
    dialect = PGDialect_psycopg2()
    postgres_type = JSONType().dialect_impl(dialect)
    availability = [True] * 40

    assert isinstance(postgres_type.impl, postgresql.JSON)
    assert postgres_type.process_bind_param(availability, dialect) == availability


def test_sqlite_json_round_trip_returns_structured_values(db_session):
    faculty = Faculty(
        name="JSON Round Trip Teacher",
        binary_availability_mask=[True] * 40,
        subject_specializations=["English", "Mathematics"],
        tenant_id="json-round-trip-tenant",
    )
    db_session.add(faculty)
    db_session.commit()
    db_session.expunge_all()

    stored = db_session.query(Faculty).filter_by(name="JSON Round Trip Teacher").one()

    assert stored.binary_availability_mask == [True] * 40
    assert stored.subject_specializations == ["English", "Mathematics"]


@pytest.mark.parametrize(
    "column_name",
    [
        "binary_availability_mask",
        "subject_specializations",
    ],
)
def test_faculty_json_columns_use_native_postgresql_json(column_name):
    dialect = PGDialect_psycopg2()
    column = Faculty.__table__.c[column_name]

    assert isinstance(column.type.dialect_impl(dialect).impl, postgresql.JSON)
