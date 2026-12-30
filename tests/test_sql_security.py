
import pytest

from sql_security import SQLValidationError, validate_read_only_sql


def test_simple_select_allowed():
    sql = "SELECT * FROM patients"

    result = validate_read_only_sql(sql)

    assert result == sql


def test_select_with_where_allowed():
    sql = "SELECT * FROM patients WHERE city = 'Pune'"

    assert validate_read_only_sql(sql) == sql


def test_cte_select_allowed():
    sql = """
    WITH patient_count AS (
        SELECT COUNT(*) AS total
        FROM patients
    )
    SELECT * FROM patient_count
    """
    
    result = validate_read_only_sql(sql)
    
    assert result.strip() == sql.strip()


def test_keyword_inside_string_allowed():
    sql = "SELECT 'delete' AS message"

    assert validate_read_only_sql(sql) == sql


def test_updated_at_column_allowed():
    sql = "SELECT updated_at FROM patients"

    assert validate_read_only_sql(sql) == sql


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM patients",
        "UPDATE patients SET city = 'Pune'",
        "INSERT INTO patients VALUES (1)",
        "DROP TABLE patients",
        "CREATE TABLE test_table (id INTEGER)",
        "ALTER TABLE patients ADD COLUMN age INTEGER",
    ]
)
def test_write_operations_blocked(sql):
    with pytest.raises(SQLValidationError):
        validate_read_only_sql(sql)


def test_multiple_statements_blocked():
    sql = "SELECT * FROM patients; DROP TABLE patients;"

    with pytest.raises(SQLValidationError):
        validate_read_only_sql(sql)


def test_sqlite_internal_tables_blocked():
    sql = "SELECT * FROM sqlite_master"

    with pytest.raises(SQLValidationError):
        validate_read_only_sql(sql)


def test_pragma_blocked():
    sql = "PRAGMA table_info(patients)"

    with pytest.raises(SQLValidationError):
        validate_read_only_sql(sql)


def test_empty_sql_blocked():
    with pytest.raises(SQLValidationError):
        validate_read_only_sql("")


def test_invalid_sql_blocked():
    sql = "SELECT FROM WHERE"

    with pytest.raises(SQLValidationError):
        validate_read_only_sql(sql)


def test_dangerous_function_blocked():
    sql = "SELECT load_extension('example')"

    with pytest.raises(SQLValidationError):
        validate_read_only_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT load_extension('test')",
        "SELECT readfile('test.txt')",
        "SELECT writefile('test.txt', 'data')",
    ],
)

def test_dangerous_functions_are_rejected(sql):
    with pytest.raises(SQLValidationError):
        validate_read_only_sql(sql)
