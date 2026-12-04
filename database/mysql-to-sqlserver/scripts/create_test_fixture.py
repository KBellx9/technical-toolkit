"""Create or verify the historical standard_types fixture in MySQL.

Run with `py -3 -B scripts/create_test_fixture.py`. The TIMESTAMP sample
is written and read in UTC. Use a UTC source session to compare it later.
"""

from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from struct import pack

from db_connections import connect_mysql


TABLE = "standard_types"
DATABASE = "migration_test"
TABLE_COMMENT = "mysql-to-sqlserver standard_types fixture v1"
TEMPORAL_SAMPLE = datetime(2026, 11, 25, 12, 30, 45, 123456)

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


def table_metadata(cursor):
    cursor.execute(
        """
        SELECT TABLE_TYPE, ENGINE, TABLE_COMMENT
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
        """,
        (DATABASE, TABLE),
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


def verify_schema(cursor):
    cursor.execute(
        """
        SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY, COLUMN_DEFAULT, EXTRA
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
        ORDER BY ORDINAL_POSITION
        """,
        (DATABASE, TABLE),
    )
    expected = [
        (name, data_type, "NO", "PRI" if name == "id" else "", None, "")
        for name, data_type, _ in COLUMNS
    ]
    if cursor.fetchall() != expected:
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
        matches = actual == expected
        if data_type == "float" and isinstance(actual, float):
            matches = pack("!f", actual) == pack("!f", expected)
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


def main():
    try:
        with closing(connect_mysql()) as conn:
            inserted = create_fixture(conn)
    except FixtureError as exc:
        print(exc)
        return 1
    except Exception as exc:
        # Connection and connector messages can contain sensitive information.
        errno = getattr(exc, "errno", None)
        code = f", MySQL error {errno}" if isinstance(errno, int) else ""
        print(f"Fixture operation failed ({type(exc).__name__}{code}).")
        return 1
    status = "Inserted" if inserted else "Reused"
    print(f"{status} row id=1 in {DATABASE}.{TABLE} and verified all {len(COLUMNS)} columns.")
    print(f"DATETIME(6) and TIMESTAMP(6) in UTC: {TEMPORAL_SAMPLE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
