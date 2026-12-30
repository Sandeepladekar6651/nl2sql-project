import sqlite3

import pytest

from sql_security import SQLValidationError
from vanna_service import (
    NL2SQLService,
    sqlite_read_only_authorizer,
)


@pytest.fixture
def service_with_database(tmp_path):
    """Create a temporary SQLite database for security tests."""

    db_path = tmp_path / "test_clinic.db"

    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE patients (
            id INTEGER PRIMARY KEY,
            name TEXT,
            city TEXT
        )
        """
    )

    conn.executemany(
        "INSERT INTO patients (name, city) VALUES (?, ?)",
        [
            ("Sandeep", "Pune"),
            ("Rahul", "Mumbai"),
        ],
    )

    conn.commit()
    conn.close()

    # Avoid initializing Gemini because these tests only exercise
    # database query execution.
    service = NL2SQLService.__new__(NL2SQLService)
    service.db_path = str(db_path)

    return service, db_path


def test_read_only_query_execution(service_with_database):
    service, _ = service_with_database

    result = service.run_query(
        "SELECT name, city FROM patients ORDER BY id"
    )

    assert result == [
        {"name": "Sandeep", "city": "Pune"},
        {"name": "Rahul", "city": "Mumbai"},
    ]


def test_delete_query_is_rejected(service_with_database):
    service, db_path = service_with_database

    with pytest.raises(SQLValidationError):
        service.run_query("DELETE FROM patients")

    # Confirm that the original records remain unchanged.
    conn = sqlite3.connect(db_path)
    count = conn.execute(
        "SELECT COUNT(*) FROM patients"
    ).fetchone()[0]
    conn.close()

    assert count == 2


def test_database_is_not_modified_by_select(service_with_database):
    service, db_path = service_with_database

    service.run_query("SELECT name FROM patients")

    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        "SELECT name, city FROM patients ORDER BY id"
    ).fetchall()
    conn.close()

    assert rows == [
        ("Sandeep", "Pune"),
        ("Rahul", "Mumbai"),
    ]


def test_missing_database_raises_error(tmp_path):
    missing_db = tmp_path / "missing.db"

    service = NL2SQLService.__new__(NL2SQLService)
    service.db_path = str(missing_db)

    with pytest.raises(FileNotFoundError):
        service.run_query("SELECT 1")


def test_pragma_statement_rejected_by_validator(service_with_database):
    service, _ = service_with_database

    with pytest.raises(SQLValidationError):
        service.run_query("PRAGMA table_info(patients)")


def test_attach_statement_rejected_by_validator(service_with_database):
    service, _ = service_with_database

    with pytest.raises(SQLValidationError):
        service.run_query(
            "ATTACH DATABASE 'other.db' AS other"
        )


def test_get_schema_returns_table_columns(service_with_database):
    service, _ = service_with_database

    schema = service._get_schema()

    assert "Table: patients" in schema
    assert "id (INTEGER)" in schema
    assert "name (TEXT)" in schema
    assert "city (TEXT)" in schema



@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO patients (name, city) VALUES ('Test', 'Pune')",
        "UPDATE patients SET city = 'Delhi' WHERE id = 1",
        "DELETE FROM patients WHERE id = 1",
        "CREATE TABLE unauthorized_table (id INTEGER)",
        "DROP TABLE patients",
        "PRAGMA user_version = 1",
        "ATTACH DATABASE ':memory:' AS other",
    ],
)
def test_sqlite_authorizer_blocks_write_operations(
    service_with_database, sql
):
    _, db_path = service_with_database

    conn = sqlite3.connect(db_path)

    try:
        # Test the SQLite authorizer directly.
        # SQLGlot is not involved in this test.
        conn.set_authorizer(sqlite_read_only_authorizer)

        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql)

    finally:
        conn.close()


def test_sqlite_authorizer_allows_select(service_with_database):
    _, db_path = service_with_database

    conn = sqlite3.connect(db_path)

    try:
        conn.set_authorizer(sqlite_read_only_authorizer)

        result = conn.execute(
            "SELECT name FROM patients ORDER BY id"
        ).fetchall()

        assert result == [
            ("Sandeep",),
            ("Rahul",),
        ]

    finally:
        conn.close()


@pytest.mark.parametrize(
    "function_name",
    [
        "load_extension",
        "readfile",
        "writefile",
    ],
)
def test_sqlite_authorizer_blocks_dangerous_functions(function_name):
    result = sqlite_read_only_authorizer(
        sqlite3.SQLITE_FUNCTION,
        None,
        function_name,
        "main",
        None,
    )

    assert result == sqlite3.SQLITE_DENY
