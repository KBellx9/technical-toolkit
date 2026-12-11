"""Validate migration cases and compare standard_types with its SQL Server destination.

Run with `py -3 -B scripts/validate_migration.py [--schema dbo] [--table standard_types]`.
SQL Server temporal values are expected to retain the fixture's UTC wall time.
For each migration run, direct SSIS to a new destination table, confirm that
the table is absent before execution, and validate that same table only after
the package succeeds. The validator cannot establish when matching rows arrived.
Exit codes: 0 passed, 1 validation failed, 2 execution error.
"""

import argparse
from collections import Counter
from collections.abc import Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
import math
import re

from create_test_fixture import (
    COLUMNS, DATABASE, TABLE, TABLE_COMMENT, FixtureError, read_numeric_fixture, verify_numeric_rows,
    verify_numeric_transaction, verify_rows, verify_schema,
)
from db_connections import connect_mysql, connect_sqlserver
from numeric_fixtures import (
    ColumnMetadata, EXACT_TEXT_WIDTH, FLOAT_MAX, FLOAT_RELATIVE_TOLERANCES, INTEGER_RANGES,
    MYSQL_INTEGER_BITS, NUMERIC_FIXTURES, NumericFixture, decimal_difference, floating_difference,
    integer_difference, parse_exact_text,
)


# SQL Server numeric precision and scale only apply to numeric columns.
# Fractional seconds use the scale field. Unicode lengths are in UTF-16
# code units. -1 denotes MAX. NOT NULL comes from the recreated source
# fixture. The historical results do not record destination nullability.
# Each tuple gives (type, length, precision, scale, nullable).
EXPECTED: dict[str, ColumnMetadata] = {
    "id": ("int", None, 10, 0, False),
    "test_tinyint": ("smallint", None, 5, 0, False),
    "test_smallint": ("smallint", None, 5, 0, False),
    "test_mediumint": ("int", None, 10, 0, False),
    "test_int": ("int", None, 10, 0, False),
    "test_bigint": ("bigint", None, 19, 0, False),
    "test_float": ("real", None, 24, 0, False),
    "test_double": ("float", None, 53, 0, False),
    "test_decimal": ("decimal", None, 15, 4, False),
    "test_char": ("nchar", 10, None, None, False),
    "test_varchar": ("nvarchar", 100, None, None, False),
    "test_tinytext": ("nvarchar", -1, None, None, False),
    "test_text": ("nvarchar", -1, None, None, False),
    "test_mediumtext": ("nvarchar", -1, None, None, False),
    "test_longtext": ("nvarchar", -1, None, None, False),
    "test_date": ("date", None, None, 0, False),
    "test_datetime": ("datetime2", None, None, 6, False),
    "test_timestamp": ("datetime2", None, None, 6, False),
    "test_year": ("smallint", None, 5, 0, False),
    "test_binary": ("binary", 4, None, None, False),
    "test_varbinary": ("varbinary", 100, None, None, False),
    "test_blob": ("varbinary", -1, None, None, False),
}
ATTRIBUTES = ("type", "length", "precision", "scale", "nullable")
EXACT_TYPES = INTEGER_RANGES.keys() | {"decimal"}
NUMERIC_TYPES = EXACT_TYPES | FLOAT_MAX.keys()
TEMPORAL_COLUMNS = frozenset({"test_datetime", "test_timestamp"})
DATETIME_TYPES = {"datetime", "datetime2", "smalldatetime", "datetimeoffset"}
ISO_DATETIME = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})"
    r"(?:\.([0-9]{1,7}))?([+-][0-9]{2}:[0-5][0-9])?"
)
UNIX_EPOCH = datetime(1970, 1, 1)


@dataclass(frozen=True)
class ValidationCase:
    """Expected destination metadata and source values for one fixture revision."""

    fixture: str
    columns: Mapping[str, ColumnMetadata]
    expected_rows: Sequence[Mapping[str, object]]
    temporal_columns: frozenset[str]
    float_relative_tolerances: Mapping[str, float]
    row_id: str = "id"
    numeric_fixture: NumericFixture | None = None

    def __post_init__(self):
        if self.row_id not in self.columns:
            raise ValueError(f"{self.fixture}: expected schema has no {self.row_id} row ID column.")


STANDARD_TYPES = ValidationCase(
    fixture=TABLE_COMMENT,
    columns=EXPECTED,
    expected_rows=({name: value for name, _, value in COLUMNS},),
    temporal_columns=TEMPORAL_COLUMNS,
    float_relative_tolerances=FLOAT_RELATIVE_TOLERANCES,
)

NUMERIC_CASES = {
    name: ValidationCase(
        fixture=fixture.comment,
        columns=fixture.destination_columns,
        expected_rows=fixture.row_dicts(fixture.rows),
        temporal_columns=frozenset(),
        float_relative_tolerances=FLOAT_RELATIVE_TOLERANCES,
        row_id=fixture.row_id,
        numeric_fixture=fixture,
    )
    for name, fixture in NUMERIC_FIXTURES.items()
}


class ValidationError(Exception):
    """An operational error with a safe-to-print message."""


class Checks:
    def __init__(self):
        self.passed = Counter()
        self.failed = Counter()

    def check(self, group, condition, detail):
        if condition:
            self.passed[group] += 1
        else:
            self.failed[group] += 1
            print(f"FAIL [{group}] {detail}")

    def finish(self):
        for group in sorted(self.passed.keys() | self.failed.keys()):
            print(f"{group.capitalize()}: {self.passed[group]} passed, {self.failed[group]} failed")
        return int(bool(self.failed))


def identifier(value):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,127}", value):
        raise argparse.ArgumentTypeError("use a simple SQL identifier of up to 128 characters")
    return value


def assert_mysql_scope(cursor):
    cursor.execute("SELECT DATABASE(), CURRENT_USER()")
    database, account = cursor.fetchone()
    if database != DATABASE or account.split("@", 1)[0] != "migration_agent":
        raise ValidationError("MySQL connection is outside the authorized test scope.")


def read_source():
    with closing(connect_mysql()) as conn, closing(conn.cursor()) as cursor:
        assert_mysql_scope(cursor)
        verify_schema(cursor)
        # UNIX_TIMESTAMP reads the stored UTC epoch as a decimal with six digits.
        # On MySQL 8.0.43 the UTC CAST returned whole seconds for this fixture.
        names = [name for name, _, _ in COLUMNS]
        timestamp_index = names.index("test_timestamp")
        fields = [
            "UNIX_TIMESTAMP(`test_timestamp`)"
            if name == "test_timestamp" else f"`{name}`"
            for name in names
        ]
        cursor.execute(f"SELECT {', '.join(fields)} FROM `{TABLE}` ORDER BY `id` LIMIT 2")
        rows = [list(row) for row in cursor.fetchall()]
        for row in rows:
            timestamp = row[timestamp_index]
            if timestamp is not None:
                row[timestamp_index] = UNIX_EPOCH + timedelta(microseconds=int(timestamp * 1_000_000))
        verify_rows(rows)
        return [dict(zip(names, row, strict=True)) for row in rows]


def read_numeric_source(fixture):
    with closing(connect_mysql()) as conn, closing(conn.cursor(prepared=True)) as cursor:
        conn.start_transaction(readonly=True)
        assert_mysql_scope(cursor)
        verify_numeric_transaction(cursor)
        return read_numeric_fixture(cursor, fixture)


def read_numeric_destination(cursor, qualified, columns, case):
    names = []
    projection = []
    for name, expected in case.columns.items():
        if name not in columns:
            continue
        actual_kind = columns[name][0]
        if expected[0] in EXACT_TYPES and actual_kind in EXACT_TYPES:
            projection.append(f"CONVERT(varchar({EXACT_TEXT_WIDTH}), [{name}])")
        elif expected[0] in FLOAT_MAX and actual_kind in FLOAT_MAX:
            projection.append(f"[{name}]")
        else:
            continue
        names.append(name)
    if case.row_id not in names:
        cursor.execute(f"SELECT COUNT_BIG(*) FROM {qualified}")
        return columns, cursor.fetchone()[0], []
    cursor.execute(
        f"SELECT TOP ({len(case.numeric_fixture.rows) + 1}) {', '.join(projection)} "
        f"FROM {qualified} ORDER BY [{case.row_id}]"
    )
    try:
        rows = [
            {
                name: parse_exact_text(value, decimal=columns[name][0] == "decimal")
                if columns[name][0] in EXACT_TYPES else value
                for name, value in zip(names, row, strict=True)
            }
            for row in cursor.fetchall()
        ]
    except ValueError:
        raise ValidationError("Invalid exact numeric readback from SQL Server.") from None
    return columns, len(rows), rows


def read_destination(schema, table, *, case=STANDARD_TYPES):
    with closing(connect_sqlserver()) as conn, closing(conn.cursor()) as cursor:
        cursor.execute("SELECT DB_NAME(), ORIGINAL_LOGIN()")
        database, account = cursor.fetchone()
        if database != DATABASE or account != "migration_agent":
            raise ValidationError("SQL Server connection is outside the authorized test scope.")
        cursor.execute(
            """
            SELECT c.name, TYPE_NAME(c.user_type_id), c.max_length,
                   c.precision, c.scale, c.is_nullable
            FROM sys.tables AS t
            JOIN sys.schemas AS s ON s.schema_id = t.schema_id
            JOIN sys.columns AS c ON c.object_id = t.object_id
            WHERE s.name = ? AND t.name = ?
            ORDER BY c.column_id
            """,
            schema, table,
        )
        columns = {}
        for name, kind, size, precision, scale, nullable in cursor.fetchall():
            if kind == "numeric":
                kind = "decimal"  # SQL Server treats these type names as synonyms.
            if kind in {"nchar", "nvarchar"} and size != -1:
                size //= 2  # sys.columns reports the size in bytes.
            length = size if kind in {
                "char", "varchar", "nchar", "nvarchar", "binary", "varbinary"
            } else None
            numeric = kind in NUMERIC_TYPES
            temporal = kind in DATETIME_TYPES or kind in {"date", "time"}
            columns[name] = (kind, length, precision if numeric else None,
                             scale if numeric or temporal else None, bool(nullable))
        if not columns:
            return None

        qualified = f"[{schema}].[{table}]"
        if case.numeric_fixture is not None:
            return read_numeric_destination(cursor, qualified, columns, case)
        if "id" not in columns:
            cursor.execute(f"SELECT COUNT_BIG(*) FROM {qualified}")
            return columns, cursor.fetchone()[0], []

        common = EXPECTED.keys() & columns.keys()
        names = [name for name in EXPECTED if name in common]
        projection = []
        for name in names:
            expression = f"[{name}]"
            if name in TEMPORAL_COLUMNS and columns[name][0] in DATETIME_TYPES:
                # Fetch ISO text so pyodbc/Python cannot lose a seventh digit.
                expression = f"CONVERT(varchar(40), {expression}, 126)"
            projection.append(expression)
        cursor.execute(f"SELECT {', '.join(projection)} FROM {qualified} ORDER BY [id]")
        rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        return columns, len(rows), rows


def valid_column_metadata(column):
    if not isinstance(column, (tuple, list)) or len(column) != len(ATTRIBUTES):
        return False
    kind, length, precision, scale, nullable = column
    if not isinstance(kind, str) or not kind or type(nullable) is not bool:
        return False
    for value, minimum in ((length, -1), (precision, 1), (scale, 0)):
        if value is not None and (type(value) is not int or value < minimum):
            return False
    return kind != "decimal" or (precision is not None and scale is not None and scale <= precision)


def compare_schema(checks, columns, *, case=STANDARD_TYPES):
    missing = sorted(case.columns.keys() - columns.keys())
    extra_count = len(columns.keys() - case.columns.keys())
    checks.check("schema", not (missing or extra_count),
                 f"Missing columns: {missing}. Extra column count: {extra_count}.")
    for name, expected in case.columns.items():
        if name not in columns:
            continue
        if not valid_column_metadata(columns[name]):
            checks.check("schema", False, f"{name}: invalid column metadata.")
            continue
        for attribute, wanted, actual in zip(ATTRIBUTES, expected, columns[name], strict=True):
            detail = f"{name} {attribute}: expected {wanted!r}."
            if attribute != "type":
                detail = f"{name} {attribute}: expected {wanted!r}, found {actual!r}."
            checks.check("schema", actual == wanted, detail)


def index_rows(checks, rows, label, columns, *, row_id="id"):
    indexed = {}
    for position, row in enumerate(rows, 1):
        if not isinstance(row, Mapping):
            checks.check("rows", False, f"{label} row {position}: expected a mapping.")
            continue
        undeclared_count = len(row.keys() - columns.keys())
        if undeclared_count:
            checks.check("rows", False, f"{label} row {position}: {undeclared_count} undeclared field(s).")
        row_key = row.get(row_id)
        if type(row_key) is int:
            indexed[row_key] = (position, row)
    checks.check("rows", len(indexed) == len(rows),
                 f"{label} has duplicate, NULL, or non-integer row IDs.")
    return indexed


def temporal_text(value):
    if isinstance(value, datetime):
        value = value.isoformat(timespec="microseconds")
    if not isinstance(value, str):
        return None
    match = ISO_DATETIME.fullmatch(value)
    if match is None:
        return None
    whole, fraction, offset = match.groups()
    offset = offset or ""
    try:
        datetime.fromisoformat(whole + offset)
    except ValueError:
        return None
    # SQL Server can omit an all-zero fraction. Preserve every supplied digit.
    return f"{whole}.{(fraction or '').ljust(7, '0')}{offset}"


def value_difference(name, source, target, actual_column, *, case=STANDARD_TYPES):
    actual_type, _, precision, scale, nullable = actual_column
    if target is None and not nullable:
        return "NULL in non-nullable destination column"
    if source is None or target is None:
        return "NULL mismatch" if source is not target else None
    kind = case.columns[name][0]
    if kind in EXACT_TYPES:
        if type(source) not in (int, Decimal) or not Decimal(source).is_finite():
            return "invalid exact source representation"
        if actual_type in FLOAT_MAX:
            return "approximate destination for exact value"
    if case.numeric_fixture is not None:
        if kind in FLOAT_MAX:
            if actual_type not in FLOAT_MAX:
                return "unexpected floating-point destination type"
            return floating_difference(source, target, actual_type, case.float_relative_tolerances[kind])
        declaration = next(column.declaration for column in case.numeric_fixture.columns if column.name == name)
        source_bits = MYSQL_INTEGER_BITS.get(declaration.split()[0])
        if actual_type in INTEGER_RANGES:
            return integer_difference(source, target, actual_type, source_bits=source_bits)
        if actual_type == "decimal":
            return decimal_difference(source, target, precision, scale, source_bits=source_bits)
        return "unexpected exact numeric destination type"
    if actual_type in INTEGER_RANGES:
        if type(target) is not int:
            return "integer representation mismatch"
        lo, hi = INTEGER_RANGES[actual_type]
        if not lo <= target <= hi or (kind in NUMERIC_TYPES and not lo <= source <= hi):
            return f"numeric overflow for SQL Server {actual_type}"
    if actual_type == "decimal":
        if type(target) not in (int, Decimal) or not Decimal(target).is_finite():
            return "decimal representation mismatch"
        ceiling = Decimal(f"1e{precision - scale}")
        if Decimal(target).copy_abs() >= ceiling or (
            kind in NUMERIC_TYPES and Decimal(str(source)).copy_abs() >= ceiling
        ):
            return f"numeric overflow for SQL Server decimal({precision},{scale})"

    if name in case.temporal_columns:
        source_text = temporal_text(source)
        target_text = temporal_text(target)
        if source_text is None or target_text is None:
            return "invalid temporal representation"
        if source_text != target_text:
            return "temporal value or fractional precision mismatch"
    elif kind in {"binary", "varbinary"}:
        if not isinstance(target, (bytes, bytearray, memoryview)) or bytes(source) != bytes(target):
            return "binary discrepancy or truncation"
    elif kind in {"char", "varchar", "nchar", "nvarchar"}:
        if not isinstance(target, str):
            return "text representation mismatch"
        # Fixed-width CHAR values may have provider-added trailing padding.
        if kind == "nchar":
            source, target = source.rstrip(" "), target.rstrip(" ")
        if source != target:
            return "text discrepancy or truncation"
    elif kind in {"real", "float"}:
        if type(target) not in (int, float, Decimal):
            return "floating-point representation mismatch"
        tolerance = case.float_relative_tolerances.get(kind, 0.0)
        try:
            matches = math.isfinite(target) and math.isclose(source, target, rel_tol=tolerance, abs_tol=0)
        except (OverflowError, ValueError):
            matches = False
        if not matches:
            return "floating-point discrepancy or overflow"
    elif kind == "date" and type(target) is not date:
        return "date representation mismatch"
    elif source != target:
        return "value mismatch"
    return None


def compare_rows(checks, source_rows, target_count, target_rows, columns, *, case=STANDARD_TYPES):
    for label, rows in (("MySQL", source_rows), ("SQL Server", target_rows)):
        if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray, memoryview)):
            checks.check("rows", False, f"{label} rows must be a sequence of mappings.")
            return
    if type(target_count) is not int or target_count < 0:
        checks.check("rows", False, "SQL Server row count must be a non-negative integer.")
    elif case.row_id in columns and target_count != len(target_rows):
        checks.check("rows", False, "SQL Server row count disagrees with the supplied rows.")
    elif case.numeric_fixture is not None and target_count > len(source_rows):
        checks.check("rows", False, "SQL Server has more rows than the numeric fixture.")
    else:
        checks.check("rows", len(source_rows) == target_count,
                     f"MySQL has {len(source_rows)} rows, SQL Server has {target_count}.")
    checks.check("rows", bool(source_rows), f"The MySQL fixture {case.fixture} is empty.")
    if case.row_id not in columns:
        print(f"Row ID and value checks skipped because the destination has no {case.row_id} column.")
        return
    source_by_id = index_rows(checks, source_rows, "MySQL", case.columns, row_id=case.row_id)
    target_by_id = index_rows(checks, target_rows, "SQL Server", columns, row_id=case.row_id)
    missing = sorted(source_by_id.keys() - target_by_id.keys())
    extra = sorted(target_by_id.keys() - source_by_id.keys())
    checks.check("rows", not (missing or extra),
                 f"Missing row IDs: {len(missing)}. Extra row IDs: {len(extra)}.")
    common_columns = [name for name in case.columns if name in columns and valid_column_metadata(columns[name])]
    for row_id in sorted(source_by_id.keys() & target_by_id.keys()):
        _, source = source_by_id[row_id]
        position, target = target_by_id[row_id]
        for name in common_columns:
            prefix = f"SQL Server row {position} {name}"
            if name not in source or name not in target:
                missing_from = "MySQL" if name not in source else "SQL Server"
                checks.check("values", False, f"{prefix}: missing value in {missing_from} row.")
                continue
            detail = value_difference(name, source[name], target[name], columns[name], case=case)
            checks.check("values", detail is None, f"{prefix}: {detail}.")


def compare_case(checks, case, columns, target_count, target_rows, *, verified_source_rows=None):
    """Validate a destination snapshot without opening a database connection."""
    if not isinstance(columns, Mapping):
        checks.check("schema", False, "SQL Server columns must be a mapping.")
        return
    if case.numeric_fixture is not None:
        fixture = case.numeric_fixture
        if verified_source_rows is not None:
            try:
                verify_numeric_rows(fixture, verified_source_rows)
            except FixtureError as exc:
                checks.check("source fixture", False, str(exc))
                return
        source_rows = fixture.row_dicts(fixture.rows)
    else:
        source_rows = case.expected_rows if verified_source_rows is None else verified_source_rows
    compare_schema(checks, columns, case=case)
    compare_rows(checks, source_rows, target_count, target_rows, columns, case=case)


def safe_error(phase, exc):
    # Report only codes, never the driver message or connection properties.
    details = [type(exc).__name__]
    if phase == "SQL Server destination":
        first_arg = exc.args[0] if exc.args else None
        for state in (getattr(exc, "sqlstate", None), first_arg):
            if isinstance(state, str) and re.fullmatch(r"[0-9A-Z]{5}", state):
                details.append(f"SQLSTATE {state}")
                break
    errno = getattr(exc, "errno", None)
    if isinstance(errno, int):
        details.append(f"database error {errno}")
    return f"ERROR [{phase}]: {', '.join(details)}."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", default="dbo", type=identifier)
    parser.add_argument("--table", type=identifier)
    parser.add_argument("--case", choices=NUMERIC_CASES)
    parser.add_argument("--source-only", action="store_true")
    args = parser.parse_args()
    case = NUMERIC_CASES.get(args.case, STANDARD_TYPES)
    fixture = case.numeric_fixture
    if fixture is not None and not args.source_only and (args.schema != "dbo" or args.table is None):
        parser.error("Numeric destination validation requires --table and the dbo schema.")
    if args.source_only and args.table is not None:
        parser.error("--source-only cannot be used with --table.")
    table = args.table or TABLE
    checks = Checks()
    phase = "MySQL source"
    try:
        if fixture is None:
            source_rows = read_source()
            source_table = TABLE
        else:
            source_rows = read_numeric_source(fixture)
            source_table = fixture.table
        checks.check("tables", True, "")
        checks.check("source fixture", True, "")
        print(f"MySQL {DATABASE}.{source_table}: verified schema and {len(source_rows)} fixture row(s).")
        if fixture is not None and fixture.predicted_rejection is not None:
            print(f"Predicted rejection probe: {fixture.predicted_rejection}. "
                  "Empirical rejection requires a reviewed live trial.")
        if args.source_only:
            return checks.finish()
        phase = "SQL Server destination"
        if fixture is None:
            destination = read_destination(args.schema, table)
        else:
            destination = read_destination(args.schema, table, case=case)
        qualified = f"{DATABASE}.{args.schema}.{table}"
        checks.check("tables", destination is not None,
                     f"SQL Server destination table {qualified} was not found or is not visible.")
        if destination is None:
            print("Destination schema, row and value checks skipped.")
        else:
            columns, count, target_rows = destination
            minimum = "at least " if fixture is not None and count > len(case.expected_rows) else ""
            print(f"SQL Server {qualified}: {minimum}{count} row(s).")
            phase = "comparison"
            compare_case(checks, case, columns, count, target_rows,
                         verified_source_rows=source_rows)
            if any(column[0] in FLOAT_MAX for column in case.columns.values()):
                print("Floating-point relative tolerances: REAL 2^-24, FLOAT(53) 2^-52.")
        return checks.finish()
    except FixtureError as exc:
        checks.check("source fixture", False, str(exc))
        print("Destination checks skipped because the source fixture failed validation.")
        return checks.finish()
    except ValidationError as exc:
        print(f"ERROR: {exc}")
    except Exception as exc:
        print(safe_error(phase, exc))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
