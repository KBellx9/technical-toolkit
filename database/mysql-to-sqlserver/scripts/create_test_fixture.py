"""Create or verify a project-owned fixture in MySQL.

Run with `py -3 -B scripts/create_test_fixture.py`. The TIMESTAMP sample
is written and read in UTC. Use a UTC source session to compare it later.
"""

import argparse
from collections.abc import Mapping, Sequence
from contextlib import closing, contextmanager, suppress
from datetime import date, datetime
from decimal import Decimal
import re
from struct import pack

from mysql.connector import Error as MySQLError, errorcode

from db_connections import connect_mysql
from numeric_fixtures import NUMERIC_FIXTURES, mysql_seed_parameter, parse_exact_text


TABLE = "standard_types"
DATABASE = "migration_test"
ESCAPED_DATABASE_GRANT = re.sub(r"([\\_%])", r"\\\1", DATABASE)
TABLE_COMMENT = "mysql-to-sqlserver standard_types fixture v1"
TEMPORAL_SAMPLE = datetime(2026, 11, 25, 12, 30, 45, 123456)

ATOMIC_CREATE_REJECTION_CODES = {
    errorcode.ER_BAD_NULL_ERROR,
    errorcode.ER_DATA_OUT_OF_RANGE,
    errorcode.ER_DBACCESS_DENIED_ERROR,
    errorcode.ER_DISABLED_STORAGE_ENGINE,
    errorcode.ER_DUP_ENTRY,
    errorcode.ER_LOCK_DEADLOCK,
    errorcode.ER_LOCK_WAIT_TIMEOUT,
    errorcode.ER_PARSE_ERROR,
    errorcode.ER_TABLEACCESS_DENIED_ERROR,
    errorcode.ER_TRUNCATED_WRONG_VALUE,
    errorcode.ER_TRUNCATED_WRONG_VALUE_FOR_FIELD,
    errorcode.ER_UNKNOWN_STORAGE_ENGINE,
    errorcode.ER_WARN_DATA_OUT_OF_RANGE,
}

# test_results.md supplies the types and the noted historic values. It does
# not supply the original DDL, row IDs, strings, DATE, YEAR, or temporal date
# component. Use a single row with ID 1, choose representative values for
# those gaps, and use the documented test date for both temporal samples.
COLUMNS = (
    ("id", "int", 1),
    ("test_tinyint", "tinyint", -128),
    ("test_smallint", "smallint", -32768),
    ("test_mediumint", "mediumint", -8388608),
    ("test_int", "int", -2147483648),
    ("test_bigint", "bigint", -9223372036854775808),
    ("test_float", "float", 12.345),
    ("test_double", "double", 12345.678901234),
    ("test_decimal", "decimal(15,4)", Decimal("123456789.1234")),
    ("test_char", "char(10)", "FixedWidth"),
    ("test_varchar", "varchar(100)", "Variable-width sample"),
    ("test_tinytext", "tinytext", "Tiny text sample"),
    ("test_text", "text", "Text sample"),
    ("test_mediumtext", "mediumtext", "Medium text sample"),
    ("test_longtext", "longtext", "Long text sample"),
    ("test_date", "date", date(2026, 11, 25)),
    ("test_datetime", "datetime(6)", TEMPORAL_SAMPLE),
    ("test_timestamp", "timestamp(6)", TEMPORAL_SAMPLE),
    ("test_year", "year", 2026),
    ("test_binary", "binary(4)", bytes.fromhex("01020304")),
    ("test_varbinary", "varbinary(100)", bytes.fromhex("0102030405")),
    ("test_blob", "blob", bytes.fromhex("48656C6C6F")),
)


class FixtureError(Exception):
    """A fixture safety or verification failure with a safe-to-print message."""


@contextmanager
def _close_preserving_error(resource):
    try:
        yield resource
    except BaseException:
        # A lost connection can fail again during cleanup. Preserve the
        # statement's outcome and still attempt to close the resource.
        with suppress(Exception):
            resource.close()
        raise
    else:
        resource.close()


def table_metadata(cursor, table=TABLE):
    cursor.execute(
        """
        SELECT TABLE_TYPE, ENGINE, TABLE_COMMENT
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
        """,
        (DATABASE, table),
    )
    return cursor.fetchone()


def ensure_table(cursor):
    if table_metadata(cursor) is None:
        definitions = ",\n".join(
            f"  `{name}` {data_type} NOT NULL" for name, data_type, _ in COLUMNS
        )
        # IF NOT EXISTS also handles a table appearing between lookup and DDL.
        cursor.execute(
            f"CREATE TABLE IF NOT EXISTS `{TABLE}` (\n{definitions},\n"
            f"  PRIMARY KEY (`id`)\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 "
            f"COMMENT='{TABLE_COMMENT}'"
        )
    if table_metadata(cursor) != ("BASE TABLE", "InnoDB", TABLE_COMMENT):
        raise FixtureError(f"Refusing to modify an unrecognized object named {TABLE}.")


def column_metadata(cursor, table):
    cursor.execute(
        """
        SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY, COLUMN_DEFAULT, EXTRA
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
        ORDER BY ORDINAL_POSITION
        """,
        (DATABASE, table),
    )
    return cursor.fetchall()


def verify_schema(cursor):
    expected = [
        (name, data_type, "NO", "PRI" if name == "id" else "", None, "")
        for name, data_type, _ in COLUMNS
    ]
    if column_metadata(cursor, TABLE) != expected:
        raise FixtureError(f"Unexpected schema for {TABLE}. Its rows were left alone.")


def fixture_rows(cursor):
    names = ", ".join(f"`{name}`" for name, _, _ in COLUMNS)
    cursor.execute(f"SELECT {names} FROM `{TABLE}` ORDER BY `id` LIMIT 2 FOR UPDATE")
    return cursor.fetchall()


def verify_rows(rows):
    if len(rows) != 1:
        raise FixtureError(f"Expected exactly one fixture row in {TABLE}.")
    for (name, data_type, expected), actual in zip(COLUMNS, rows[0], strict=True):
        # Compare FLOAT in its stored binary32 representation. DOUBLE already
        # uses binary64, the same representation as a Python float.
        if type(expected) in (int, Decimal):
            matches = type(actual) is type(expected) and actual == expected
        elif data_type == "float" and isinstance(actual, float):
            matches = pack("!f", actual) == pack("!f", expected)
        else:
            matches = actual == expected
        if not matches:
            raise FixtureError(f"Fixture value differs in {name}. No rows were overwritten.")


def create_fixture(conn):
    with closing(conn.cursor()) as cursor:
        cursor.execute("SELECT DATABASE(), CURRENT_USER()")
        database, account = cursor.fetchone()
        if database != DATABASE or account.split("@", 1)[0] != "migration_agent":
            raise FixtureError("The connection is outside the authorized MySQL scope.")
        cursor.execute("SET SESSION time_zone = '+00:00'")
        ensure_table(cursor)
        # CREATE TABLE commits implicitly. Verify schema and row contents before
        # committing the separate InnoDB insert. An empty fixture can be resumed.
        verify_schema(cursor)
        rows = fixture_rows(cursor)
        inserted = not rows
        if inserted:
            names = ", ".join(f"`{name}`" for name, _, _ in COLUMNS)
            markers = ", ".join(["%s"] * len(COLUMNS))
            values = tuple(value for _, _, value in COLUMNS)
            cursor.execute(f"INSERT INTO `{TABLE}` ({names}) VALUES ({markers})", values)
            rows = fixture_rows(cursor)
        verify_rows(rows)
    conn.commit()
    return inserted


def verify_numeric_triggers(cursor, fixture):
    # Refuse ambiguous database grant evidence if another wildcard grant can
    # match the same database. MySQL does not combine competing wildcard grants.
    cursor.execute(
        """
        SELECT
            (
                EXISTS (
                    SELECT 1 FROM information_schema.TABLE_PRIVILEGES
                    WHERE CAST(GRANTEE AS BINARY) = CAST(session_account.grantee AS BINARY)
                      AND CAST(TABLE_SCHEMA AS BINARY) = CAST(%s AS BINARY)
                      AND CAST(TABLE_NAME AS BINARY) = CAST(%s AS BINARY)
                      AND PRIVILEGE_TYPE = 'TRIGGER'
                )
                OR EXISTS (
                    SELECT 1 FROM information_schema.SCHEMA_PRIVILEGES
                    WHERE CAST(GRANTEE AS BINARY) = CAST(session_account.grantee AS BINARY)
                      AND CAST(TABLE_SCHEMA AS BINARY) =
                          CAST(IF(@@GLOBAL.partial_revokes = 0, %s, %s) AS BINARY)
                      AND PRIVILEGE_TYPE = 'TRIGGER'
                      AND (
                          @@GLOBAL.partial_revokes <> 0
                          OR NOT EXISTS (
                              SELECT 1 FROM information_schema.SCHEMA_PRIVILEGES AS other_grant
                              WHERE CAST(other_grant.GRANTEE AS BINARY) = CAST(session_account.grantee AS BINARY)
                                AND CAST(other_grant.TABLE_SCHEMA AS BINARY) <> CAST(%s AS BINARY)
                                AND CAST(LOWER(%s) AS BINARY)
                                    LIKE CAST(LOWER(other_grant.TABLE_SCHEMA) AS BINARY) ESCAPE X'5C'
                          )
                      )
                )
                OR (
                    @@GLOBAL.partial_revokes = 0
                    AND EXISTS (
                        SELECT 1 FROM information_schema.USER_PRIVILEGES
                        WHERE CAST(GRANTEE AS BINARY) = CAST(session_account.grantee AS BINARY)
                          AND PRIVILEGE_TYPE = 'TRIGGER'
                    )
                )
            ),
            EXISTS (
                SELECT 1 FROM information_schema.TRIGGERS
                WHERE EVENT_OBJECT_SCHEMA = %s AND EVENT_OBJECT_TABLE = %s
            )
        FROM (
            SELECT CONCAT(QUOTE(SUBSTRING_INDEX(CURRENT_USER(), '@', 1)), '@',
                          QUOTE(SUBSTRING_INDEX(CURRENT_USER(), '@', -1))) AS grantee
        ) AS session_account
        """,
        (DATABASE, fixture.table, ESCAPED_DATABASE_GRANT, DATABASE,
         ESCAPED_DATABASE_GRANT, DATABASE, DATABASE, fixture.table),
    )
    result = cursor.fetchone()
    if result is None or len(result) != 2 or result[0] != 1:
        raise FixtureError(f"Cannot establish trigger metadata visibility for {fixture.table}.")
    if result[1] != 0:
        raise FixtureError(f"Unexpected or unreadable trigger metadata for {fixture.table}.")


def verify_numeric_definition(cursor, fixture):
    owned = ("BASE TABLE", "InnoDB", fixture.comment)
    if table_metadata(cursor, fixture.table) != owned:
        raise FixtureError(f"Missing or unrecognized fixture table {fixture.table}.")
    # Pin the table definition in the current transaction before checking it.
    cursor.execute(f"SELECT 1 FROM `{fixture.table}` LIMIT 0")
    cursor.fetchall()
    cursor.execute(
        """
        SELECT TABLE_TYPE, ENGINE, TABLE_COMMENT, CREATE_OPTIONS
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
        """,
        (DATABASE, fixture.table),
    )
    if cursor.fetchone() != (*owned, ""):
        raise FixtureError(f"Unexpected table definition or options for {fixture.table}.")
    expected = [
        (column.name, column.declaration, "NO", "PRI" if column.name == fixture.row_id else "", None, "")
        for column in fixture.columns
    ]
    if column_metadata(cursor, fixture.table) != expected:
        raise FixtureError(f"Unexpected schema for {fixture.table}.")
    cursor.execute(
        """
        SELECT CONSTRAINT_NAME, CONSTRAINT_TYPE
        FROM information_schema.TABLE_CONSTRAINTS
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
        """,
        (DATABASE, fixture.table),
    )
    if cursor.fetchall() != [("PRIMARY", "PRIMARY KEY")]:
        raise FixtureError(f"Unexpected or unreadable constraints for {fixture.table}.")
    cursor.execute(
        """
        SELECT INDEX_NAME, NON_UNIQUE, SEQ_IN_INDEX, COLUMN_NAME, SUB_PART, EXPRESSION, IS_VISIBLE
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
        """,
        (DATABASE, fixture.table),
    )
    if cursor.fetchall() != [("PRIMARY", 0, 1, fixture.row_id, None, None, "YES")]:
        raise FixtureError(f"Unexpected or unreadable indexes for {fixture.table}.")


def verify_numeric_schema(cursor, fixture):
    """Verify the insert safety of an existing fixture, including hidden triggers."""
    verify_numeric_definition(cursor, fixture)
    verify_numeric_triggers(cursor, fixture)


def verify_numeric_transaction(cursor):
    cursor.execute("SELECT @@SESSION.autocommit")
    if cursor.fetchone() != (0,):
        raise FixtureError("Numeric fixture verification requires autocommit to be disabled.")


def numeric_fixture_rows(cursor, fixture):
    floating = [column.declaration in {"float", "double"} for column in fixture.columns]
    fields = []
    for column, native in zip(fixture.columns, floating, strict=True):
        field = f"`{column.name}`"
        if not native:
            field = f"CAST({field} AS CHAR CHARACTER SET ascii)"
        fields.append(field)
    cursor.execute(
        f"SELECT {', '.join(fields)} FROM `{fixture.table}` ORDER BY `{fixture.row_id}` "
        f"LIMIT {len(fixture.rows) + 1}"
    )
    try:
        rows = [
            tuple(
                value if native else
                parse_exact_text(value, decimal=column.declaration.startswith("decimal("))
                for column, native, value in zip(fixture.columns, floating, row, strict=True)
            )
            for row in cursor.fetchall()
        ]
        return fixture.row_dicts(rows)
    except ValueError:
        raise FixtureError(f"Invalid exact numeric readback for {fixture.table}.") from None


def verify_numeric_rows(fixture, rows):
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
        raise FixtureError(f"Invalid source rows for {fixture.table}.")
    if len(rows) != len(fixture.rows):
        raise FixtureError(f"Unexpected row count for {fixture.table}.")
    expected_by_id = {row[fixture.row_id]: row for row in fixture.row_dicts(fixture.rows)}
    fields = {column.name for column in fixture.columns}
    seen = set()
    for position, stored in enumerate(rows, 1):
        if not isinstance(stored, Mapping) or stored.keys() != fields:
            raise FixtureError(f"{fixture.table} row {position}: unexpected source row fields.")
        row_id = stored[fixture.row_id]
        if type(row_id) is not int or row_id not in expected_by_id or row_id in seen:
            raise FixtureError(f"{fixture.table} row {position}: unexpected or duplicate source row ID.")
        seen.add(row_id)
        for column, wanted in expected_by_id[row_id].items():
            actual = stored[column]
            if type(actual) is not type(wanted) or actual != wanted:
                raise FixtureError(f"{fixture.table} row {position} {column}: stored value mismatch.")
    return rows


def read_numeric_fixture(cursor, fixture):
    """Read schema and stored values without certifying existing-table write safety."""
    verify_numeric_definition(cursor, fixture)
    return verify_numeric_rows(fixture, numeric_fixture_rows(cursor, fixture))


def build_atomic_numeric_create(fixture):
    if NUMERIC_FIXTURES.get(fixture.table) is not fixture:
        raise FixtureError("Atomic creation requires a registered numeric fixture.")
    definitions = [f"`{column.name}` {column.declaration} NOT NULL" for column in fixture.columns]
    definitions.append(f"PRIMARY KEY (`{fixture.row_id}`)")
    branches = []
    parameters = []
    for row in fixture.rows:
        fields = []
        for column, value in zip(fixture.columns, row, strict=True):
            cast, parameter = mysql_seed_parameter(column.declaration, value)
            fields.append(f"CAST(%s AS {cast}) AS `{column.name}`")
            parameters.append(parameter)
        branches.append(f"SELECT {', '.join(fields)}")
    statement = (
        f"CREATE TABLE `{DATABASE}`.`{fixture.table}` (\n  "
        + ",\n  ".join(definitions)
        + f"\n) ENGINE=InnoDB COMMENT='{fixture.comment}'\nAS "
        + "\nUNION ALL\n".join(branches)
    )
    return statement, tuple(parameters)


def verify_atomic_create_session(conn, cursor):
    # Connector/Python can turn statement warnings into exceptions after the
    # server has already committed. Read the statement's own count instead.
    if conn.get_warnings or conn.raise_on_warnings:
        raise FixtureError("Atomic creation requires direct capture of Connector/Python statement diagnostics.")
    cursor.execute("SELECT VERSION(), @@SESSION.sql_mode, @@SESSION.sql_notes")
    settings = cursor.fetchone()
    if settings is None or len(settings) != 3 or not all(isinstance(value, str) for value in settings[:2]):
        raise FixtureError("Atomic creation session settings are unavailable.")
    version, sql_mode, sql_notes = settings
    release = re.fullmatch(r"8\.0\.([0-9]+)(?:-log)?", version)
    if release is None or int(release[1]) < 21:
        raise FixtureError("Atomic numeric creation requires MySQL 8.0.21 or later in the 8.0 series.")
    modes = set(sql_mode.split(","))
    if not (modes & {"STRICT_TRANS_TABLES", "STRICT_ALL_TABLES"} and "NO_ENGINE_SUBSTITUTION" in modes):
        raise FixtureError("Atomic numeric creation requires strict SQL mode and NO_ENGINE_SUBSTITUTION.")
    if sql_notes != 1:
        raise FixtureError("Atomic numeric creation requires SQL notes to be enabled.")


def _execute_atomic_numeric_create(cursor, fixture, statement, parameters):
    target = f"{DATABASE}.{fixture.table}"
    try:
        cursor.execute(statement, parameters)
    except MySQLError as exc:
        if isinstance(exc.sqlstate, str) and re.fullmatch(r"[0-9A-Z]{5}", exc.sqlstate):
            if exc.errno == errorcode.ER_TABLE_EXISTS_ERROR:
                raise FixtureError(f"Name collision for {target}. Existing table was left in place.") from None
            if exc.errno in ATOMIC_CREATE_REJECTION_CODES:
                raise FixtureError(f"MySQL rejected atomic creation of {target} (error {exc.errno}).") from None
        code = f" (MySQL error {exc.errno})" if type(exc.errno) is int else ""
        raise FixtureError(f"Atomic creation outcome unknown for {target}{code}. "
                           "Inspect read-only before retrying.") from None
    except (Exception, KeyboardInterrupt):
        raise FixtureError(f"Atomic creation outcome unknown for {target}. Inspect read-only before retrying.") from None

    try:
        count = cursor.warning_count
    except Exception:
        count = None
    if type(count) is not int or count < 0:
        raise FixtureError(f"MySQL acknowledged creation of {target}. The diagnostic count is unavailable "
                           "and the fixture was left unqualified.")
    if count:
        raise FixtureError(f"MySQL acknowledged creation of {target} with {count} diagnostic condition(s). "
                           "The fixture was left unqualified.")


def create_numeric_fixture(conn, fixture):
    statement, parameters = build_atomic_numeric_create(fixture)
    target = f"{DATABASE}.{fixture.table}"
    with _close_preserving_error(conn.cursor(prepared=True)) as cursor:
        cursor.execute("SELECT DATABASE(), CURRENT_USER()")
        database, account = cursor.fetchone()
        if database != DATABASE or account.split("@", 1)[0] != "migration_agent":
            raise FixtureError("The connection is outside the authorized MySQL scope.")
        verify_numeric_transaction(cursor)
        verify_atomic_create_session(conn, cursor)
        if table_metadata(cursor, fixture.table) is not None:
            raise FixtureError(f"Name collision for {target}. Existing table was left in place.")
        _execute_atomic_numeric_create(cursor, fixture, statement, parameters)

        # Successful CTAS has committed. This transaction can only read it.
        try:
            conn.start_transaction(readonly=True)
            try:
                read_numeric_fixture(cursor, fixture)
            finally:
                conn.rollback()
        except FixtureError as exc:
            raise FixtureError(f"MySQL created {target}. Post-commit verification failed. {exc}") from None
        except Exception as exc:
            raise FixtureError(f"MySQL created {target}. Post-commit verification failed "
                               f"({type(exc).__name__}).") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=NUMERIC_FIXTURES)
    args = parser.parse_args()
    fixture = NUMERIC_FIXTURES.get(args.case)
    try:
        if fixture is None:
            with closing(connect_mysql()) as conn:
                inserted = create_fixture(conn)
        else:
            with _close_preserving_error(connect_mysql()) as conn:
                create_numeric_fixture(conn, fixture)
    except FixtureError as exc:
        print(exc)
        return 1
    except Exception as exc:
        # Connection and connector messages can contain sensitive information.
        errno = getattr(exc, "errno", None)
        code = f", MySQL error {errno}" if isinstance(errno, int) else ""
        print(f"Fixture operation failed ({type(exc).__name__}{code}).")
        return 1
    if fixture is not None:
        print(f"Created and verified {len(fixture.rows)} committed fixture row(s) in {DATABASE}.{fixture.table}.")
        return 0
    status = "Inserted" if inserted else "Reused"
    print(f"{status} row id=1 in {DATABASE}.{TABLE} and verified all {len(COLUMNS)} columns.")
    print(f"DATETIME(6) and TIMESTAMP(6) in UTC: {TEMPORAL_SAMPLE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
