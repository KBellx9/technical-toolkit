# MySQL to SQL Server - Test Results

## Overview

This document records the testing and validation of the
custom MySQL-to-SSIS and MySQL-to-SQL Server XML data
type mapping files.

**Mapping Version:** 1.1

**Initial Test Date:** November 25, 2026

## Current authorized resources and regression environment

[AGENTS.md](AGENTS.md) authorizes the `migration_test` database in both
MySQL and SQL Server, the `migration_agent` account, and the
`agent-development` branch. The December 4, 2026 regression used
MySQL `migration_test.standard_types` and separate SQL Server targets in
`migration_test.dbo`. The baseline came from the interactive SSMS 21 Wizard.
The original baseline and both derived packages ran through registered
x64 ManagedDTS 160.
The runner used Connector/NET `26.7.0.0` and Microsoft OLE DB Driver 18
(`18.7.4.0`). The Python validator used ODBC Driver 17 for SQL Server.
[December 4 environment inventory](.agents/skills/migration-testing/references/environment.md)

## Historical testing environment - November 25, 2026

- Windows 10 (64-bit)
- MySQL Server 8.0.43
- MySQL Connector/NET 26.7
- Microsoft SQL Server 2022
- SQL Server Management Studio 21
- SSIS Import and Export Wizard bundled with SSMS 21
- Microsoft OLE DB Driver for SQL Server
- SQL Server Execute Package Utility 16.0.1000.6
- Windows PowerShell

## Initial Database Migration

Five tables from an existing MySQL database were
successfully imported into SQL Server.

Validation included:

- Inspection of destination column definitions using
  `sp_help`
- Preservation of fixed-length and variable-length
  character distinctions
- Preservation of decimal precision and scale
- Execution of multi-table joins and window functions

During decimal column conversion, Connector/NET exposed
the numeric type identifier `246` rather than the
conventional DECIMAL type name.

Adding this identifier to both XML mapping files
resolved the unrecognized destination type.

## Phase 1 - Standard Data Types

### Historical test configuration

The November 25 standard-types fixture used `ssis_mapping_test` in both
MySQL and SQL Server. Its name describes the historical setup.
The current authorized databases are listed above.

The source table, `standard_types`, contained 22 columns
representing common numeric, character, temporal, and
binary data types.

### Initial Mapping Results

Four columns initially returned unrecognized destination
data types.

| Source Column | MySQL Type | Reported Identifier |
| --- | --- | --- |
| test_text | TEXT | 752 |
| test_mediumtext | MEDIUMTEXT | 752 |
| test_longtext | LONGTEXT | 752 |
| test_varbinary | VARBINARY | 753 |

Both XML mapping files were updated to accommodate
these identifiers.

| Identifier | SSIS Type | SQL Server Type |
| --- | --- | --- |
| 752 | DT_NTEXT | NVARCHAR(MAX) |
| 753 | DT_BYTES | VARBINARY(n) |

Following these modifications, all 22 columns were
successfully mapped without manual column type adjustments.

### Destination Schema Validation

| MySQL Type | SQL Server Type | Result |
| --- | --- | --- |
| INT (test identifier) | INT | Pass |
| TINYINT | SMALLINT | Pass |
| SMALLINT | SMALLINT | Pass |
| MEDIUMINT | INT | Pass |
| INT | INT | Pass |
| BIGINT | BIGINT | Pass |
| FLOAT | REAL | Pass |
| DOUBLE | FLOAT(53) | Pass |
| DECIMAL(15,4) | DECIMAL(15,4) | Pass |
| CHAR(10) | NCHAR(10) | Pass |
| VARCHAR(100) | NVARCHAR(100) | Pass |
| TINYTEXT | NVARCHAR(MAX) | Pass |
| TEXT | NVARCHAR(MAX) | Pass |
| MEDIUMTEXT | NVARCHAR(MAX) | Pass |
| LONGTEXT | NVARCHAR(MAX) | Pass |
| DATE | DATE | Pass |
| DATETIME(6) | DATETIME2(6) | Pass |
| TIMESTAMP(6) | DATETIME2(6) | Pass |
| YEAR | SMALLINT | Pass |
| BINARY(4) | BINARY(4) | Pass |
| VARBINARY(100) | VARBINARY(100) | Pass |
| BLOB | VARBINARY(MAX) | Pass |

### Numeric Data Validation

| MySQL Type | Source Value | Destination Value | Result |
| --- | --- | --- | --- |
| TINYINT | -128 | -128 | Pass |
| SMALLINT | -32768 | -32768 | Pass |
| MEDIUMINT | -8388608 | -8388608 | Pass |
| INT | -2147483648 | -2147483648 | Pass |
| BIGINT | -9223372036854775808 | -9223372036854775808 | Pass |
| FLOAT | 12.345 | 12.345 | Pass |
| DOUBLE | 12345.678901234 | 12345.678901234 | Pass |
| DECIMAL(15,4) | 123456789.1234 | 123456789.1234 | Pass |

Floating-point values were verified at displayed precision.
Exact binary floating-point representation was not tested.

### Binary Data Validation

| MySQL Type | Source Value | Destination Value | Result |
| --- | --- | --- | --- |
| BINARY(4) | 0x01020304 | 0x01020304 | Pass |
| VARBINARY(100) | 0x0102030405 | 0x0102030405 | Pass |
| BLOB | 0x48656C6C6F | 0x48656C6C6F | Pass |

### Initial Temporal Data Validation

| MySQL Type | Source Value | Destination Value | Result |
| --- | --- | --- | --- |
| DATETIME(6) | 12:30:45.123456 | 12:30:45.123000 | Fail |
| TIMESTAMP(6) | 12:30:45.123456 | 12:30:45.123000 | Fail |

Although the destination columns were correctly defined
as DATETIME2(6), fractional-second precision was lost
during the transfer.

## Temporal Precision Investigation

### Component Isolation

Independent Connector/NET testing was performed through
Windows PowerShell using the MySQL data reader.

The `GetDateTime()` method successfully returned all six
fractional-second digits.

A second import was performed using the .NET Framework
Data Provider for SQL Server instead of the Microsoft
OLE DB Driver for SQL Server.

The same precision loss occurred.

| Test | Fractional Seconds | Result |
| --- | --- | --- |
| MySQL source database | .123456 | Pass |
| Direct Connector/NET retrieval | .123456 | Pass |
| SSIS with OLE DB destination | .123000 | Fail |
| SSIS with .NET destination | .123000 | Fail |

These results isolated the issue to the SSIS transfer
process in the tested configuration.

### Root Cause

Inspection of the generated SSIS package revealed that
the wizard assigned DT_DBTIMESTAMP to the internal
temporal data flow columns.

| SSIS Type | Maximum Fractional-Second Digits |
| --- | --- |
| DT_DBTIMESTAMP | 3 |
| DT_DBTIMESTAMP2 | 7 |

The lower-precision internal representation resulted in
the loss of microsecond precision before the values were
stored in the destination columns.

### Package-Level Correction

A copy of the generated SSIS package was modified to
replace the affected temporal metadata.

Original XML attribute:

`dataType="dbTimeStamp"`

Corrected XML attributes:

`dataType="dbTimeStamp2" scale="6"`

The corresponding source, data flow, and destination
metadata references were updated consistently.

The modified package was executed through Windows
PowerShell using `DTExec.exe`.

Execution returned:

`DTSER_SUCCESS (0)`

### Corrected Temporal Data Validation

| MySQL Type | Source Value | Destination Value | Result |
| --- | --- | --- | --- |
| DATETIME(6) | 12:30:45.123456 | 12:30:45.123456 | Pass |
| TIMESTAMP(6) | 12:30:45.123456 | 12:30:45.123456 | Pass |

The package-level correction successfully preserved
all six fractional-second digits.

### Conclusion

The custom XML mapping files correctly define the
destination temporal data types but do not independently
prevent the wizard from assigning a lower-precision
internal data flow type.

A separate package-level correction is required in the
tested configuration.

Automation of this correction through a reusable
PowerShell script was planned. The December 4 runner executes reviewed
packages. Automated generation of the correction remains unverified.

## Coverage status

The historical temporal correction verified six fractional digits for the
sample values. The [December 4 UTC 001 run](#utc-001-execution---december-4-2026)
additionally verified the expected UTC `TIMESTAMP` value for one fixture row.

| Test Category | Status |
| --- | --- |
| Initial five-table migration | Pass |
| Standard destination data type mappings | 22/22 Pass |
| Minimum signed integer values | Pass |
| Decimal sample precision and scale | Pass |
| Floating-point sample values | Pass |
| Fixed-length and variable-length character definitions | Pass |
| Binary sample values | Pass |
| Temporal destination column definitions | Pass |
| Unmodified temporal data transfer | Fail |
| Corrected temporal data transfer | Pass |
| Comprehensive text and Unicode validation | Pending |
| NULL value testing | Pending |
| Unsigned integer testing | Pending |
| Specialized data type testing | Pending |
| Maximum-length value testing | Pending |
| Automated temporal precision correction | Pending |
| Schema object migration | Pending |
| Additional SSIS version compatibility | Pending |

## Planned Testing

### Phase 2 - Unsigned Integers

- TINYINT UNSIGNED
- SMALLINT UNSIGNED
- MEDIUMINT UNSIGNED
- INT UNSIGNED
- BIGINT UNSIGNED
- Maximum values and overflow prevention

### Phase 3 - Specialized Data Types

- BIT and BOOLEAN
- ENUM and SET
- JSON
- TIME and extended duration values
- Spatial data types

### Phase 4 - Boundary Conditions

- NULL values
- Minimum and maximum numeric values
- High-precision decimal values
- Unicode and supplementary characters
- Maximum-length character and binary values
- Temporal range and time zone behavior

### Phase 5 - Schema Migration

- Primary keys
- Foreign keys
- Indexes
- Default values
- Auto-increment and identity properties
- Check constraints

### Phase 6 - Compatibility Testing

- Additional Import and Export Wizard versions
- Additional Connector/NET versions
- Automated SSIS package correction

## Baseline 001 - December 4, 2026

The original `standard_types_baseline_001.dtsx` package ran once through
registered x64 ManagedDTS 160 using in-memory credential injection.
The runner verified the destination was absent before execution.
SSIS returned `Success` with zero error events, and the runner exited
with code `0`. The package SHA-256 matched the reviewed baseline before
and after execution.

The validator checked the MySQL `migration_test.standard_types` fixture
and SQL Server `migration_test.dbo.standard_types_baseline_001`.
There was one destination row with ID `1`. All 111 schema checks,
all 5 row checks, and 20 of 22 value checks passed. The validator
exited with code `1` for the two temporal discrepancies below.

| Column | MySQL fixture value | SQL Server value |
| --- | --- | --- |
| `test_datetime` | `2026-11-25 12:30:45.123456` | `2026-11-25 12:30:45.123000` |
| `test_timestamp` | `2026-11-25 12:30:45.123456` (UTC) | `2026-11-25 07:30:45.123000` |

Both destination columns were `datetime2(6)`, and both values lost
microseconds. The five-hour `TIMESTAMP` difference is consistent with
the previously observed MySQL default-session wall time. SQL Server
`datetime2` carries no time-zone offset. The destination was left in
place for inspection.

## Precision 001 - Package preparation

`standard_types_precision_001.dtsx` was derived from the reviewed
Baseline 001 package. It has a new package ID
`{EE78A36D-87E9-4EE3-BAAD-FB18A1C6E86F}` and original SHA-256
`CA19A44527FE8540C77F7F42241B1FBCD6E23EDBDE96B1002C8A04A2BE6FAF74`.
The preparation SQL task and the OLE DB destination `OpenRowset`
both target `[dbo].[standard_types_precision_001]`. The destination
component name and its internal references were renamed together.

For **each** of `test_datetime` and `test_timestamp`:

| Metadata location | XML change |
| --- | --- |
| ADO.NET source regular output, external metadata, and error output | Changed `dataType="dbTimeStamp"` to `dataType="dbTimeStamp2"` and added `scale="6"` at all three locations. |
| OLE DB destination input | Changed `cachedDataType="dbTimeStamp"` to `cachedDataType="dbTimeStamp2"` and added `cachedScale="6"`. |
| OLE DB destination external metadata | Changed `dataType="dbTimeStamp"` to `dataType="dbTimeStamp2"` and retained its existing `scale="6"`. |

An offline comparison verified all ten metadata changes, the unchanged
source query, connection managers, package protection, and baseline hash.
The SQL declarations remain `datetime2(6)` and `test_date` keeps its
baseline metadata. Registered x64 ManagedDTS 160 loaded the copy
without execution. No database objects were changed.

The pre-execution expectation was `12:30:45.123456` for `DATETIME` and
`07:30:45.123456` for `TIMESTAMP` if the baseline session offset repeated.
The execution record below confirms both values for the fixture and records
the remaining UTC discrepancy. At preparation time the runner accepted
Baseline 001 only. The [current allowlist](#publication-package-hashes)
includes the Precision 001 publication copy.

### Precision 001 execution - December 4, 2026

The MySQL fixture schema and its single row passed verification. The
registered x64 ManagedDTS 160 runner authenticated both connection
managers using in-memory credentials and verified that
`migration_test.dbo.standard_types_precision_001` was absent. The
precision package ran once. SSIS returned `Success` with zero error
events, and the runner exited with code `0`.

| Column | MySQL fixture | Baseline 001 | Precision 001 |
| --- | --- | --- | --- |
| `test_datetime` | `2026-11-25 12:30:45.123456` | `2026-11-25 12:30:45.123000` | `2026-11-25 12:30:45.123456` |
| `test_timestamp` | `2026-11-25 12:30:45.123456` (UTC) | `2026-11-25 07:30:45.123000` | `2026-11-25 07:30:45.123456` |

Both destination columns preserved all six fractional-second digits.
The validator passed all 111 schema checks, all five row checks, and
21 of 22 value checks. It returned code `1` for the existing five-hour
`TIMESTAMP` displacement against UTC. Baseline 001 passed 20 of 22
value checks. The precision run introduced no additional discrepancies
within this fixture.

Both package SHA-256 hashes matched their reviewed values before and
after execution. The baseline destination was left in place, and the
`TIMESTAMP` time-zone behavior was left unresolved.

## UTC 001 - Package preparation

`standard_types_utc_001.dtsx` was derived from Precision 001 and targets
`migration_test.dbo.standard_types_utc_001`. Its original reviewed SHA-256 was
`C0081742C9BEBD88ADD3BB1EE412D86DF9B9F2C7B201A32041F103F230DF2D40`.
The [current allowlist](#publication-package-hashes) binds the UTC 001
publication copy to the same destination using its publication hash.

The source query explicitly lists all 22 columns in the original
order with the original names. The only transformed projection is:

```sql
TIMESTAMPADD(
    MICROSECOND,
    CAST(UNIX_TIMESTAMP(test_timestamp) * 1000000 AS SIGNED),
    CAST('1970-01-01 00:00:00.000000' AS DATETIME(6))
) AS test_timestamp
```

Connector/NET 26.7 returned this expression as `DATETIME` at scale 6,
with the fixture value `2026-11-25 12:30:45.123456` UTC. The copy retains
all ten Precision 001 `DT_DBTIMESTAMP2` scale-6 entries. Reversing the
query, destination and package identity edits reproduces Precision 001
byte-for-byte. The end-to-end result for the original UTC 001 package
is recorded below.

### UTC 001 execution - December 4, 2026

The MySQL fixture schema and its single row passed verification.
The registered x64 ManagedDTS 160 runner authenticated both connection
managers using in-memory credentials and verified that
`migration_test.dbo.standard_types_utc_001` was absent. The package
ran once. SSIS returned `Success` with zero error events, and the
runner exited with code `0`.

| SQL Server value for row 1 | Baseline 001 | Precision 001 | UTC 001 |
| --- | --- | --- | --- |
| `test_datetime` | `2026-11-25 12:30:45.123000` | `2026-11-25 12:30:45.123456` | `2026-11-25 12:30:45.123456` |
| `test_timestamp` | `2026-11-25 07:30:45.123000` | `2026-11-25 07:30:45.123456` | `2026-11-25 12:30:45.123456` |

The UTC query projection preserved the source `TIMESTAMP` value in UTC
with all six fractional-second digits. SQL Server stores the result
as `datetime2(6)` without a time-zone offset. `DATETIME` and all other
fixture values matched. The validator exited with code `0`, passing
111 schema checks, five row checks, and all 22 value checks, compared
with 20 of 22 for Baseline 001 and 21 of 22 for Precision 001.

All three package SHA-256 hashes matched their reviewed values before
and after execution. Both prior destinations remained in place, and the
runner did not retry the migration.

## Phase 1A offline validation

Phase 1A introduced a reusable `ValidationCase` and in-memory snapshot
comparison. The standard case derives its expected row from the original
`standard_types` v1 fixture definition. The live CLI still compares
against verified MySQL values. A second synthetic case uses its own
schema, row key, temporal column, and floating-point tolerance. The offline
suite guards both live validator connection functions and uses mocks
for the CLI and source-reader checks.

| Offline snapshot or check | Expected and observed result |
| --- | --- |
| UTC 001 values | 111 schema, five row, and 22 value checks passed. |
| Baseline 001 values | 20 of 22 value checks passed. The two failures identified microsecond loss and the shifted `TIMESTAMP`. |
| Precision 001 values | 21 of 22 value checks passed. The sole failure identified the shifted `TIMESTAMP` even with all six fractional digits present. |
| Seeded discrepancies | Missing, extra, and duplicate row IDs, missing columns and snapshot values, incorrect precision or scale, and text or binary truncation produced the expected failures. |
| Alternate case and standard CLI | The alternate row key and comparison rules were applied. The standard command still selected the requested target and passed all value checks for the mocked matching destination. |

The following ledger records the offline suite invocations. Each row counts one
testing iteration, including the launcher failure.

| Operation | Attempt | Retry | Iteration | Hypothesis | Expected outcome | Observed outcome | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Original offline suite via `py -3` | 1 | 0 | 1 | The launcher can locate Python in the current session. | Run nine existing tests. | The launcher reported `No installed Python found!`. | No test ran. Locate the executable without changing installation or registration. |
| Original offline suite via the discovered executable | 2 | 1 | 2 | The installed interpreter can run the suite directly. | Nine tests pass. | Nine tests passed with Python 3.13.5. | Baseline confirmed. |
| Expanded offline suite via the discovered executable | 1 | 0 | 3 | The reusable case preserves the standard checks and catches each seeded mismatch. | All 16 tests pass, including the recorded failure controls. | All 16 tests passed. | Phase 1A complete. |

Reproduce from the project directory with
`py -3 -B -m unittest discover -s tests -v`. This session used
`& 'C:\Program Files\Python313\python.exe' -B -m unittest discover -s tests -v`
after finding the installed interpreter. The snapshot results verify the
validator only. The state of the live fixture and fresh SSIS package results
remain for [Phase 1B](ROADMAP.md#phase-1b).

## Phase 1A snapshot validation hardening

The Phase 1A review identified malformed snapshots that could pass value
comparison and diagnostics that exposed row data. The regression run against
the original comparator reproduced false passes for undeclared fields,
non-integer row counts, type-coerced metadata and numeric values, NULLs in
non-nullable columns, and a bare temporal fractional separator. Malformed
decimal precision also raised an exception. The diagnostic checks detected
raw row IDs and cell values in the original output.

The corrected comparator checks the supplied row shape, count, metadata
types, SQL value representations, nullability, and ISO temporal syntax.
Diagnostics use row positions, expected column names, counts, and failure
reasons. The regression suite verifies that row IDs, raw values, undeclared
field names, and unexpected type text stay out of diagnostics. Positive
controls cover nullable NULLs, equivalent fractional forms, exact decimal
and integer representations, approximate numeric comparisons, and
byte-for-byte comparison across supported binary representations. A
38-digit decimal snapshot comparison passed offline with exact arithmetic.
The original UTC case still passes all 138 checks and the recorded Baseline
and Precision snapshots still fail two and one value checks, respectively.

| Operation | Attempt | Retry | Iteration | Hypothesis | Expected outcome | Observed outcome | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- |
| New regressions against the original comparator | 1 | 0 | 1 | The reviewed malformed inputs can pass and mismatch output exposes row data. | The new regressions distinguish the faulty behavior; the original controls pass. | 23 tests ran, with 13 failed subtests or assertions and one malformed-metadata exception. The original controls passed. | False passes and unsafe diagnostics reproduced. |
| Expanded suite against the corrected comparator | 1 | 0 | 2 | Structural and value checks reject the malformed inputs and preserve valid cases. | All 25 tests pass. | An indentation error in the validator prevented test collection. | Corrected the indentation at the reported line. |
| Expanded suite after the indentation correction | 2 | 1 | 3 | The corrected validator imports and runs the expanded suite. | All 25 tests pass. | All 25 tests passed, including the malformed-input, redaction, and valid-representation controls. | Hardening verified offline. |

The reproduction command above was run directly with Python 3.13.5.
This work used synthetic snapshots and mocked connections. The historical
execution records and Phase 1B live verification status remain unchanged.

## References

- [Integration Services Data Types](https://learn.microsoft.com/en-us/sql/integration-services/data-flow/integration-services-data-types)
- [DTExec Utility](https://learn.microsoft.com/en-us/sql/integration-services/packages/dtexec-utility)
- [MySQL Connector/NET Documentation](https://dev.mysql.com/doc/connector-net/en/)

## Publication package hashes

The execution records above refer to the original package bytes. For public
publication, the `DTS:CreatorName` and `DTS:CreatorComputerName` values in
each reviewed package were cleared. Reinstating those two values reproduced
the original bytes exactly. No functional metadata changed, and none of the
publication copies was executed. The current
[runner allowlist](scripts/BaselineMigrationRunner.cs) pins each
publication filename and SHA-256 to its exact SQL Server destination.

| Package | SQL Server destination | Publication SHA-256 |
| --- | --- | --- |
| `standard_types_baseline_001.dtsx` | `migration_test.dbo.standard_types_baseline_001` | `BDA8147A895BBB94976969DE4F6072B462C69545F455E269199A79C24CF61A7C` |
| `standard_types_precision_001.dtsx` | `migration_test.dbo.standard_types_precision_001` | `BD4BEEE5DF97E2B97CAE716D921BFDEF5FBE7BCCE7F86DD232F13C7782996234` |
| `standard_types_utc_001.dtsx` | `migration_test.dbo.standard_types_utc_001` | `89EB630C7974010C835BA1373696B0DC1657791115E9CB7EAC89F9C76B00E0E6` |

## Phase 1B live baseline reproduction

Phase 1B completed on December 6, 2026 for the unchanged
`migration_test.standard_types` v1 fixture. It contains one row (`id=1`)
and 22 columns, including `DATETIME(6)` and `TIMESTAMP(6)` controls with
six fractional digits. The directly observed source-session result is
from Session 002.

### Environment and fixture controls

The source was MySQL `8.0.43` and the destination was SQL Server
`16.0.1220.3`. Package generation used the interactive SSMS 21 Wizard
`17.0.817.0`, Connector/NET `26.7.0.0`, and OLE DB Driver 18
(`18.7.4.0`). Execution used registered x64 ManagedDTS `16.0.0.0`.
The Python validator used ODBC Driver 17. Both installed 31-entry
mapping files matched the parsed repository XML after whitespace
normalization, and their installed hashes remained unchanged throughout
the phase. [Environment inventory](.agents/skills/migration-testing/references/environment.md)

The fixture's `DATETIME` wall time and stored UTC `TIMESTAMP` were both
`2026-11-25 12:30:45.123456`. The Python source control reported
`SYSTEM`, `Eastern Standard Time`, and the session-rendered
`TIMESTAMP` of `2026-11-25 07:30:45.123456`.

The runner's Python launcher depends on the Python 3.13 registration in
the Windows account that holds the existing Credential Manager entries.
In the command sandbox's separate Windows account, the same launcher
could not find that per-user registration and `py.exe -3` exited `112`.
The redirected launcher resolved Python 3.13.5 under the usual Windows
account. The launcher code remained unchanged.

### Completed live trials

Each case used one explicitly approved launch of its reviewed original
bytes into an absent SQL Server target. The runner verified the package
hash before and after execution. All three executions returned SSIS
`Success`, zero error events, and runner exit `0`. All three targets
were retained. All approved launches were consumed.

| Case | Exact SQL Server destination | Schema checks | Row checks | Original value checks against MySQL | Validation |
| --- | --- | --- | --- | --- | --- |
| Baseline 002 | `migration_test.dbo.standard_types_baseline_002` | 111/111 | 5/5 | 20/22 | Exit `1` for the expected temporal mismatches. |
| UTC 002 | `migration_test.dbo.standard_types_utc_002` | 111/111 | 5/5 | 22/22 | Exit `0`. |
| Session 002 | `migration_test.dbo.standard_types_session_002` | 111/111 | 5/5 | 20/22 | Diagnostic exit `0`. The original columns reproduced both expected baseline mismatches. |

| SQL Server value for row 1 | Baseline 002 | UTC 002 | Session 002 |
| --- | --- | --- | --- |
| `test_datetime` | `2026-11-25 12:30:45.123000` | `2026-11-25 12:30:45.123456` | `2026-11-25 12:30:45.123000` |
| `test_timestamp` | `2026-11-25 07:30:45.123000` | `2026-11-25 12:30:45.123456` | `2026-11-25 07:30:45.123000` |

Baseline 002 used the Wizard's `DT_DBTIMESTAMP` data flow and declared
both destination columns as `datetime2(6)`. Both values lost 456
microseconds. The landed `TIMESTAMP` clock time was five hours behind
the source UTC clock. UTC 002 changed the ten affected metadata entries
to `DT_DBTIMESTAMP2` at scale 6 and projected the stored `TIMESTAMP`
epoch to UTC. It preserved `DATETIME` wall time and reproduced the
[UTC 001 result](#utc-001-execution---december-4-2026).
[Precision 001](#precision-001-execution---december-4-2026) remains the
historical precision-only control.

### Session 002 execution and Phase 1B closeout

The [diagnostic source query](scripts/inspect_source_session.sql) leaves
the original 22 projections unchanged and writes same-query session
evidence into one `nvarchar(256) NOT NULL` JSON field. Read-only
validation verified the captured connection ID and the one fixture row.
All 22 original column definitions, their order, and all 22 landed
values matched Baseline 002 exactly.

| Data-flow capture | Observed |
| --- | --- |
| MySQL connection ID | `189` |
| Session time zone | `SYSTEM` |
| System time zone | `Eastern Standard Time` |
| Effective fixture offset | `-18000` seconds |

This direct capture from a comparable run verifies the five-hour
fixture offset. The exact setting on the earlier Baseline 002
connection remains unrecorded. The initial Session 002 preflight returned
a MySQL connection-manager error (`MySqlException`, HRESULT
`0x80004005`, exit `5`). The isolated login checks, subsequent
preflight, and approved execution passed. The cause remains unverified.

Phase 1B is complete for this one-row fixture, two scale-6 temporal
controls, and the recorded tool stack. Other fixture values, session
settings, and runtime combinations require their own evidence.
[Current development sequence](ROADMAP.md#current-status)

### Phase 1B publication package hashes

The execution SHA-256 identifies the original bytes used for each live
trial. Those packages and the full working execution record are
retained locally under Git ignore rules. The publication copies clear
`DTS:CreatorName` and `DTS:CreatorComputerName`. Restoring those two
fields reproduced each execution artifact byte-for-byte. No publication
copy was executed.

| Case | Local execution package | Execution SHA-256 |
| --- | --- | --- |
| Baseline 002 | `standard_types_baseline_002_driver18.dtsx` | `FFAF8B553592C2BA89516E3CEE91DFDA72B447F4A3BB24E0A657CEFF8ECB7B50` |
| UTC 002 | `standard_types_utc_002.dtsx` | `ED84F11007A9C6328D7748BFC62DD728A629B93C5C89B8025C8B1D9CA72E687C` |
| Session 002 | `standard_types_session_002.dtsx` | `A9CBA5175C210D3096A2F2943313637F689EBDF8F56F7B6819816418DA1F9DEE` |

| Publication package | Exact bound SQL Server destination | Publication SHA-256 |
| --- | --- | --- |
| [standard_types_baseline_002_driver18_publication.dtsx](standard_types_baseline_002_driver18_publication.dtsx) | `migration_test.dbo.standard_types_baseline_002` | `E7C735D651CB63D220B4A43A425F7C1C49323EE97CA71C5F4927FED1D12FFD7F` |
| [standard_types_utc_002_publication.dtsx](standard_types_utc_002_publication.dtsx) | `migration_test.dbo.standard_types_utc_002` | `03053E44450F5F514C81A80F8C2A6710E47AC354B6C6D3B03E48588555C52A5A` |
| [standard_types_session_002_publication.dtsx](standard_types_session_002_publication.dtsx) | `migration_test.dbo.standard_types_session_002` | `534D6C290717AC5E7365AE796A46ADF631A21ABEC7CE67A67CF0D7EF44A46B4C` |

The runner binds these publication filenames and hashes to the retained
targets, and Git preserves their exact bytes. The targets contain the
original execution results. Any replay requires a fresh destination, a
new reviewed package binding, and explicit launch approval.

Publication preparation verified all six historical and Phase 1B
publication bindings against the saved package hashes and XML targets.
The x64 runner compiled offline and all 25 validator regression tests
passed with Python 3.13.5. No package preflight or execution was launched
for publication verification.

## Package generation feasibility

The December 7, 2026 desk review found a documented path to generate
`.dtsx` files without opening the Wizard. Microsoft supports creating a new
SSIS package or loading and modifying an existing one, then saving it with
`Application.SaveToXml`. For this project, the best first implementation
candidate is a C# .NET Framework authoring tool that uses x64 ManagedDTS
160 and a reviewed copy of UTC 002 as a template. Creating packages from
scratch is also documented and needs more work to establish the provider
metadata and mappings. Local authoring and round-trip compatibility still
need a separate trial.
[Programmatic authoring](https://learn.microsoft.com/en-us/sql/integration-services/building-packages-programmatically/building-packages-programmatically?view=sql-server-ver17) · [Saving a package](https://learn.microsoft.com/en-us/sql/integration-services/building-packages-programmatically/saving-a-package-programmatically?view=sql-server-ver17)

### Approaches compared

| Approach | Applicability to this project |
| --- | --- |
| Interactive SSMS 21 Import and Export Wizard | The verified route for fresh baselines that exercise the installed Wizard XML. Microsoft documents command-prompt startup of the standalone Wizard and interactive package saving. The review found no documented SSMS 21 interface that accepts the source, destination and mapping choices and saves a package unattended. GUI automation would still depend on the Wizard and its dialogs. [Wizard startup](https://learn.microsoft.com/en-us/sql/integration-services/import-export-data/start-the-sql-server-import-and-export-wizard?view=sql-server-ver17) · [Wizard save options](https://learn.microsoft.com/en-us/sql/integration-services/import-export-data/save-and-run-package-sql-server-import-and-export-wizard?view=sql-server-ver17) |
| ManagedDTS 160 with a reviewed template | Recommended first. `Application.LoadPackage` and `SaveToXml` provide the load and save path. Reusing the existing graph carries forward the connection and column metadata for a fixed schema. The template originated in the Wizard. Each subsequent authoring run can reuse the saved metadata without opening it. [Load API](https://learn.microsoft.com/en-us/dotnet/api/microsoft.sqlserver.dts.runtime.application.loadpackage?view=sqlserver-2019) · [Save API](https://learn.microsoft.com/en-us/dotnet/api/microsoft.sqlserver.dts.runtime.application.savetoxml?view=sqlserver-2019) |
| ManagedDTS 160 and pipeline APIs from scratch | The documented route when no template fits. Create a `Package` with connection managers, an Execute SQL Task and a Data Flow Task. Use `MainPipe` and the component design-time APIs to configure the source and destination, attach the path, and map columns by lineage and external metadata. The authoring code supplies types and DDL. [Data Flow Task](https://learn.microsoft.com/en-us/sql/integration-services/building-packages-programmatically/adding-the-data-flow-task-programmatically?view=sql-server-ver17) · [Adding components](https://learn.microsoft.com/en-us/sql/integration-services/building-packages-programmatically/adding-data-flow-components-programmatically?view=sql-server-ver17) · [Connecting components](https://learn.microsoft.com/en-us/sql/integration-services/building-packages-programmatically/connecting-data-flow-components-programmatically?view=sql-server-ver17) |
| Edit the `.dtsx` XML directly | Prior package-level corrections demonstrate that bounded edits can work. General authoring would require maintaining the versioned schema, task and component properties, IDs, lineage, and metadata references. Use XML for review and verification of saved output. [DTSX format](https://learn.microsoft.com/en-us/openspecs/sql_data_portability/ms-dtsx2/fb216aa4-62ab-41c8-a6d5-5b1002739d21) · [Precision 001 edits](#precision-001---package-preparation) |
| `DTExec` | Microsoft documents loading and running existing packages, including configurations or parameter overrides. This utility addresses execution. [DTExec documentation](https://learn.microsoft.com/en-us/sql/integration-services/packages/dtexec-utility?view=sql-server-ver17) |

### Local availability and package compatibility

- The SQL Server 2022 `160\DTS\Setup` registry entry reports Developer
  Edition, base version `16.0.1000.6` and patch level `16.0.1220.3`.
  The x64 .NET Framework compiler and GAC assemblies `ManagedDTS`,
  `PipelineHost`, `DTSPipelineWrap` and x64 `DTSRuntimeWrap` are present.
  All four assemblies are version `16.0.0.0`. The 160 install also contains
  the ADO.NET source, OLE DB destination, and Execute SQL Task binaries.
  The documented authoring assemblies are therefore available locally
  for a trial. SSMS `21.6.17` bundles Wizard `17.0.817.0`. The SSMS-local
  170 host historically failed programmatic loading. Use the registered
  160 stack for the first trial.
  Microsoft lists the Client Tools SDK as an option for installing the
  programming assemblies and licenses Developer Edition for development
  and testing. Confirm runtime, provider and licensing prerequisites for
  any other host or production deployment.
  [Environment inventory](.agents/skills/migration-testing/references/environment.md) · [SSIS installation](https://learn.microsoft.com/en-us/sql/integration-services/install-windows/install-integration-services?view=sql-server-ver17) · [SQL Server 2022 editions](https://learn.microsoft.com/en-us/sql/sql-server/editions-and-components-of-sql-server-2022)
- All six tracked packages declare format version `8` and
  `DontSaveSensitive`. Each has a preparation `CREATE TABLE` task with a
  precedence constraint to a single data flow. That flow links the
  `Microsoft.DataReaderSourceAdapter` ADO.NET source to an OLE DB
  destination whose rowset matches the preparation task. The source
  connection manager specifies Connector/NET `MySql.Data 26.7.0.0`, which
  is in the GAC. The destination uses `MSOLEDBSQL.1` (Driver 18,
  `18.7.4.0`). Its x64 registration resolves to the installed driver DLL.
  The checked x64 registry view has no `MSOLEDBSQL19` registration.
  The validator's ODBC Driver 17 is a separate path. Prior execution
  establishes compatibility of the original packages with this provider
  pair and runtime. Saving through the API may change serialization, so
  verify the new artifact on 160 and review its own hash and exact target.
  [Phase 1B execution](#completed-live-trials) · [Package hashes](#phase-1b-publication-package-hashes) · [OLE DB driver differences](https://learn.microsoft.com/en-us/sql/connect/oledb/major-version-differences?view=sql-server-ver16)

### Mapping, precision, session and credentials

- **Mappings.** The two 31-entry XML files in the SSMS 21 `170\MappingFiles`
  directory match the repository files after XML whitespace normalization.
  The matching files are absent from the inspected x64
  `160\DTS\MappingFiles` directory. The Wizard uses mapping files for its
  provider conversion and destination design. The documented authoring
  APIs have no Wizard mapping import step. A generalized authoring tool
  would need explicit, versioned rules for provider metadata, SSIS types,
  destination DDL, lengths, precision, scale, nullability and column
  mappings. Include provider IDs `246`, `752` and `753` in that contract
  when covered. Microsoft's example refreshes source metadata with
  `AcquireConnections` and `ReinitializeMetaData`. That requires live
  access and can rebuild column metadata. The fixed-schema prototype can
  start with the template's cached metadata. Authoring unfamiliar schemas
  from offline metadata remains unverified.
  [MySQL-to-SSIS XML](MySqlToSSIS.xml) · [MySQL-to-SQL Server XML](MySqlToMSSql.xml) · [Wizard mapping files](https://learn.microsoft.com/en-us/sql/integration-services/import-export-data/data-type-mapping-in-the-sql-server-import-and-export-wizard?view=sql-server-ver17) · [External metadata](https://learn.microsoft.com/en-us/sql/integration-services/extending-packages-custom-objects/data-flow/implementing-external-metadata?view=sql-server-ver17)
- **Temporal precision.** The XML specifies `DT_DBTIMESTAMP2` and
  `datetime2` using source scale. The saved Wizard baseline still uses
  `DT_DBTIMESTAMP`, which carries at most three fractional digits, and
  loses 456 microseconds on both fixture values despite the
  `datetime2(6)` target. UTC 002 carries `DT_DBTIMESTAMP2` at scale 6 in
  all ten affected locations across the source output, source external
  metadata, error output, destination input and destination external
  metadata. Keep those locations and the target DDL in sync. UTC 002's
  executed original passed all 138 checks for the standard fixture.
  [SSIS data types](https://learn.microsoft.com/en-us/sql/integration-services/data-flow/integration-services-data-types?view=sql-server-ver16) · [Metadata changes](#precision-001---package-preparation) · [Phase 1B execution](#completed-live-trials)
- **MySQL source session.** UTC 002 projects the stored `TIMESTAMP` epoch
  with microsecond arithmetic, preserves the column alias, and passes
  `DATETIME` through as wall time. MySQL documents that
  `UNIX_TIMESTAMP(timestamp_column)` reads the internal value directly.
  Session 002 captured `SYSTEM`, `Eastern Standard Time` and an offset of
  `-18000` seconds from the data-flow query. Baseline 002's actual session
  setting is unknown. Use the verified epoch projection for the first
  template trial. A future session-based approach could issue
  `SET SESSION time_zone = '+00:00'`. It would require proving that the
  setting reaches the physical connection used by the source SELECT
  and survives reopen or reset behavior. Capture `CONNECTION_ID()` and
  `@@session.time_zone` in the source SELECT itself. The current runner
  expects exactly one destination preparation statement, so a separate
  Execute SQL Task would require a reviewed runner change.
  [Session 002 capture](#session-002-execution-and-phase-1b-closeout) · [MySQL time zones](https://dev.mysql.com/doc/refman/8.0/en/time-zone-support.html) · [MySQL epoch semantics](https://dev.mysql.com/doc/refman/8.0/en/date-and-time-functions.html#function_unix-timestamp)
- **Credentials.** The inspected connection strings have no password
  keywords and their password placeholders are empty. For template
  authoring, save a credential-free `DontSaveSensitive` package and verify
  the serialized properties. The protection level suppresses marked
  sensitive properties, so keep secrets out of SQL text, expressions and
  other ordinary fields as well. For an authorized run, the existing
  runner reads Windows Credential Manager entries through a private pipe
  under the account that owns them, injects credentials into the two
  managers in memory, disables pooling and package logging, and emits
  sanitized diagnostics. Reuse this flow for preflight and execution.
  Derive the fixed-schema package from cached metadata so that credential
  retrieval stays in the runner.
  [Runner](scripts/BaselineMigrationRunner.cs) · [Credential controls](README.md#security-controls-and-limits) · [SSIS protection levels](https://learn.microsoft.com/en-us/sql/integration-services/security/access-control-for-sensitive-data-in-packages?view=sql-server-ver17)

The evidence ledger for this review consists of local file and registry
reads, read-only XML and hash inspection of the tracked artifacts, review
of prior execution records, and public documentation review. These used
zero testing iterations, preflight or execution attempts, and retries of
tracked operations. The review stopped before authoring, loading or running
a package, launching the Wizard, connecting to databases, retrieving
credentials or installing components. The prior 170 load result and the
open metadata and session questions require separate scope to investigate
further.

## Phase 1C programmatic SSIS package generation

**Complete for `standard_types` v1 as of December 10, 2026.** The
fixed-schema package passed offline generation and verification, live
preflight, the approved execution and all 138 fixture checks. The executed
UTC 002 original supplies the one-row, 22-column control. The acceptance
criteria are 111 schema, five row and 22 value checks. The source
`DATETIME` wall time and projected UTC `TIMESTAMP` must both retain
`2026-11-25 12:30:45.123456`. [Phase 1C plan](ROADMAP.md#phase-1c)

| Artifact | SHA-256 | Exact SQL Server destination |
| --- | --- | --- |
| `standard_types_utc_002_publication.dtsx` (template) | `03053E44450F5F514C81A80F8C2A6710E47AC354B6C6D3B03E48588555C52A5A` | `migration_test.dbo.standard_types_utc_002` |
| `standard_types_phase1c_001.dtsx` (local generated package) | `75F724F3FEDAE66F4E323A3898693F62BC192176CFBCB2FFE699013A40A395BD` | `migration_test.dbo.standard_types_phase1c_001` |

The generated package ID is `{89F3790A-E546-4C99-A8A5-B489C3617E93}`
and its version GUID is `{684E0C55-B0FF-4157-9D8F-2DD1053CC106}`.
The installed x64 ManagedDTS and authoring assemblies report `16.0.0.0`.
The local SSIS 160 setup registry reports patch level `16.0.1230.4`.
The saved package reports format `8` and product version `16.0.1000.6`.
Read-only inventory confirmed Connector/NET `26.7.0.0` and x64
`MSOLEDBSQL.1` registration for OLE DB Driver 18 (`18.7.4.0`).

### Offline structure and semantic diff

The authoring host used `LoadPackage` and `SaveToXml` on the pinned
template, changing the table identifier in the preparation SQL and the
destination rowset. The semantic comparison accepted the new package
name, package ID and version GUID, the 160 version stamp, and the removal
of two empty password placeholders. It compared the remaining XML against
the template, including the source query, both connection identities and
settings, the two tasks and precedence constraint, and all cached column
metadata and lineage. The existing destination component label is a
template label. The matched DDL and rowset identify the actual target.

The saved package uses `DontSaveSensitive` and has no
password fields or connection-string password keywords. An independent
artifact check verified one data-flow path, 22 destination input mappings
with resolved lineage and external metadata, and all ten
`DT_DBTIMESTAMP2` entries at scale 6. The generated package reloaded
successfully through ManagedDTS 160. A second offline invocation and an
independent file hash both reported the SHA-256 above. The three Phase 1B
publication hashes still match their recorded values.
[Reproduction commands](README.md#phase-1c-offline-package-generation)

### Offline test ledger

| Operation | Attempt | Retry | Iteration | Hypothesis and expected outcome | Observed outcome and disposition |
| --- | --- | --- | --- | --- | --- |
| Initial authoring probe | 1 | 0 | 1 | The pinned template can be retargeted, saved and reloaded using cached metadata. | The scratch package saved and reloaded. Review identified the 160 version stamp and the removal of the empty password placeholders. |
| Generation with the semantic comparison | 2 | 0 | 2 | The approved XML differences account for the round trip. The final artifact should publish only on a match. | The comparison refused the candidate and no final package was published. A read-only comparison of the probe isolated indentation kept by the XML reader around the removed placeholders. |
| Generation after XML reader correction | 3 | 1 | 3 | Ignoring insignificant indentation lets the reviewed round trip match while preserving package property values. | The comparison and ManagedDTS reload passed. The launcher published the final artifact. |
| Verification of the published bytes | 1 | 0 | 3 | A separate offline invocation reports the same package ID, hash and destination. | `-VerifyOnly` passed and reported the same binding. |
| Existing Python validator suite | 1 | 0 | 4 | The unchanged offline validator suite passes, including the recorded temporal controls. | All 25 tests passed with Python `3.13.5` invoked directly. The sandbox's `py.exe` inventory found no registered interpreter. |
| Negative temporal metadata control | 1 | 0 | 5 | Changing only the cached `test_timestamp` destination input scale from 6 to 3 in an isolated copy causes refusal before reload. | The verifier rejected the copy at the semantic comparison with exit `1`. The reviewed package hash was verified independently afterward. |

### Approved live preflight

After the offline handoff, the user explicitly approved the exact
generated filename, SHA-256 and SQL Server destination above for runner
allowlisting and live preflight only. The runner received that single
binding. The existing launcher ran in `Preflight` mode under the Windows
account holding the project's Credential Manager entries.
[Runner allowlist](scripts/BaselineMigrationRunner.cs)

| Operation | Attempt | Retry | Live iteration | Expected outcome | Observed outcome |
| --- | --- | --- | --- | --- | --- |
| Approved Phase 1C preflight | 1 | 0 | 1 | SSIS 160 loads the allowlisted package, both connection managers authenticate to the designated test environment, the exact target is absent, and the package hash stays fixed. | Exit `0`. The runner verified the SHA-256 before setup and after preflight, loaded the package, verified both provider logins and the designated database and account, and reported `migration_test.dbo.standard_types_phase1c_001` absent. |

Preflight requested one launch. It ran read-only probes and completed
without invoking package execution. The target absence finding applies
to the time of preflight.

### Phase 1C execution and live validation

After the passing preflight, the user authorized exactly one execution
launch for `standard_types_phase1c_001.dtsx`, the SHA-256 in the binding
table and `migration_test.dbo.standard_types_phase1c_001`. The existing
runner verified both provider logins and destination absence again
immediately before execution. The package hash matched the reviewed
binding before and after the launch. The one authorized launch was
requested and used, with zero retries and zero remaining launches.

| Operation | Attempt | Retry | Live iteration | Expected outcome | Observed outcome |
| --- | --- | --- | --- | --- | --- |
| Authorized SSIS execution | 1 | 0 | 1 | The hash-bound package runs on x64 ManagedDTS 160 against the exact absent destination. | SSIS `Success`, zero error events, runner exit `0`. |
| Read-only fixture validation | 1 | 0 | 1 | MySQL `standard_types` v1 matches the fixture contract and the landed row passes all 138 checks. | Validator exit `0`. The source fixture, both table checks and all destination checks passed. |

| Destination checks | Passed | Failed |
| --- | ---: | ---: |
| Schema | 111 | 0 |
| Rows | 5 | 0 |
| Values | 22 | 0 |
| Total | 138 | 0 |

The destination contained one row with the expected `id=1`. The
`test_datetime` wall time and the projected UTC `test_timestamp` both
matched `2026-11-25 12:30:45.123456` in `datetime2(6)`, reproducing the
executed UTC 002 control. The validator used relative tolerances of
`2^-24` for `REAL` and `2^-52` for `FLOAT(53)`.

The generated package and the SQL Server destination were retained. The
hash pinning, offline save and reload, semantic comparison, and live
transfer are verified for this template, fixture and tool stack. Schema
discovery, additional templates and generalized mapping behavior require
separate validation. A replay requires a fresh reviewed destination and
package binding, preflight and separate execution approval.
[Offline verification commands](README.md#phase-1c-offline-package-generation)

### Final offline closeout review

The three Phase 1B publication packages and their three executed originals
matched the recorded SHA-256 values. The two earlier Phase 1B scratch
packages also matched the hashes in the retained local Phase 1B record.
The Phase 1C package passed `-VerifyOnly` and retained the approved
SHA-256 and destination. Its creator fields and inherited OLE DB access
token setting are empty. The source and documentation scan found no
credential material, and the runner diff contains only the approved
binding. All 25 existing offline validator tests passed again. The
review used local files and requested no live operations.

The exact executed Phase 1C bytes remain local under the package ignore
rule. The repository change includes the generator source and launcher,
the runner binding, the closeout documentation, and an ignore rule for
transient generator executables.

## Phase 2A offline numeric fixtures and validation

**Offline implementation passed.** Live fixture creation and verification
were pending at this stage. Work started from `196750c1540134fe5ccd8ac2962e700f658063c0`
with the recorded mapping revision 1.1. The tests used synthetic
snapshots and mocked cursors. MySQL, SQL Server, and SSIS were unused.
[Phase 2A criteria](ROADMAP.md#phase-2a--numeric-fixture-creation-and-validator-expansion)

| v1 MySQL fixture | Rows | Boundary and candidate destination outcome |
| --- | ---: | --- |
| `numeric_integers_v1` | 5 | Signed minima, −1, 0, 1, and maxima at all five widths. Unsigned zero, the values immediately below, at, and above the corresponding signed maximum, and the unsigned maximum. Candidate exact representations include `decimal(20,0)` for `BIGINT UNSIGNED`. |
| `numeric_decimals_v1` | 4 | `DECIMAL(15,4)` control, positive and negative 38-digit whole and fixed-scale values, and the smallest nonzero magnitude at scales 4 and 30. Candidate decimal types preserve declared precision and scale. |
| `numeric_floats_v1` | 6 | Zero, an ordinary positive value, and both signs of small normal and large finite values for each width. Candidate `REAL` and `FLOAT(53)` use relative tolerances of `2^-24` and `2^-52` with zero absolute tolerance. |
| `numeric_int32_overflow_v1` and `numeric_int64_overflow_v1` | 1 each | Predict overflow for unsigned `2^31` in SQL Server `int` and unsigned `2^63` in `bigint`. |
| `numeric_decimal39_overflow_v1` and `numeric_decimal65_overflow_v1` | 2 and 1 | Predict overflow for positive and negative `10^38` and a 65-digit integer decimal in `decimal(38,0)`. |
| `numeric_decimal_scale_loss_v1` | 1 | Predict a validation failure from scale loss for `1.0001` in `decimal(15,3)`. |

All fixtures have stable integer primary-key IDs. Offline passing
snapshots matched their candidate destination contracts. Seeded snapshots
produced distinct failures for overflow, wraparound, decimal precision and
scale loss, missing or duplicate rows, and floating-point overflow,
underflow to zero, sign changes, non-finite results, and discrepancies
beyond tolerance. The exact-value tests use a low-precision decimal
context with a trap for float use in decimal operations, cover unsigned
64-bit and 65-digit text round trips, and reject approximate values on
exact paths. Rejection predictions have no empirical migration outcome.
[Fixture specifications](scripts/numeric_fixtures.py) · [Offline tests](tests/test_numeric_validation.py)

| Operation | Attempt | Retry | Iteration | Expected outcome | Observed outcome |
| --- | ---: | ---: | ---: | --- | --- |
| Initial expanded offline suite | 1 | 0 | 1 | Existing controls pass and the numeric snapshots and mocked readers distinguish seeded failures. | 53 tests passed. |
| Offline suite with additional reader and compatibility checks | 2 | 0 | 2 | Exact ASCII readback, native float readback, CLI selection, and refusal of approximate exact values preserve the controls. | 56 tests passed, comprising all 25 original tests and 31 new tests. |

Python 3.13.5 ran the suite with
`& 'C:\Program Files\Python313\python.exe' -B -m unittest discover -s tests -v`.
The `standard_types` v1 passing snapshot retained all 138 checks
(111 schema, five rows, and 22 values), and the historical Baseline and
Precision snapshots still reported two and one temporal value failures,
respectively. The default fixture command and validator selection passed
mocked entry-point tests. Historical execution records and packages were
preserved.

The next planned review covered creation of the exact named MySQL objects
and read-only source validation via `--source-only`. At this stage, exact
parameter storage and full-width readback on the recorded drivers were
still pending. A fixture mismatch, lossy readback, or an accepted seeded
discrepancy blocks live transfer. Connector/NET and SSIS behavior remain
for later subdivisions.

### Phase 2A corrective offline review

The read-only review found that identical source and destination
discrepancies could pass through the reusable comparator's supplied-source
path. It also found that a compatible-looking empty table could reach
`INSERT` without constraint, index, or trigger verification, and that
wraparound in a sufficiently wide destination was reported as a generic
value mismatch. Corrective work used the same v1 fixture definitions and
candidate destination schemas.

| Finding | Correction and offline evidence |
| --- | --- |
| Comparator integrity | Independently check supplied source rows against the fixture and always use the authoritative fixture rows for numeric destination comparison. Regressions reject mirrored corruption, missing rows, extra rows, duplicate rows, and substituted IDs. Native floating-point sources still pass when they match the fixture. A mirrored floating-point change within destination tolerance fails source verification. |
| Existing-table safety | Pin the table definition within the transaction, verify its ownership and table options, require the expected constraints and index, and establish visibility of trigger metadata before accepting zero triggers. Mocked unsafe or unreadable metadata stops before `INSERT`, including checks, foreign keys, additional indexes, triggers, uncertain visibility, and autocommit. A fresh fixture stops before `CREATE TABLE` if trigger visibility is unproven. [Metadata queries](README.md#mysql-fixture-safety-checks) |
| Wraparound diagnostics | Identify values consistent with signed or unsigned width conversion in correctly sized integer and decimal columns. The diagnostic reports the numerical pattern. The responsible stage remains unverified. |

| Operation | Attempt | Retry | Iteration | Observed outcome |
| --- | ---: | ---: | ---: | --- |
| Corrective offline suite | 1 | 0 | 1 | 62 tests ran. One assertion classified the catalog query's `ORDER BY` as a fixture data read. |
| Corrective suite after refining the query assertion | 2 | 1 | 2 | All 63 tests passed, comprising 25 original tests and 38 numeric tests. This run included a regression for redaction and connection closure after a metadata query error. |
| Corrective suite after binding privilege proof to the active session | 3 | 0 | 3 | All 63 tests passed. The metadata query derives the grant identity directly from `CURRENT_USER()`. |

Python 3.13.5 ran the full suite with the same command as the initial
Phase 2A tests. The passing `standard_types` v1 snapshot retained exactly
111 schema, five row, and 22 value checks. The historical Baseline and
Precision controls still produced their two and one expected temporal
failures, respectively.

The two-step implementation at this stage required authorization for
session and privilege metadata reads as `migration_agent` in MySQL
`migration_test`, followed by creation of absent tables, insertion into
verified empty fixtures, and read-only source verification. The eight
v1 tables and their 21 fixture rows were the same as in the initial plan.
A restricted or role-only grant could leave trigger visibility unproven.
No privilege change was part of the fixture operation. Actual MySQL
metadata visibility, storage, and driver readback were pending.

### Phase 2A atomic numeric fixture creation

The read-only MySQL 8.0.43 inventory confirmed all eight registered
numeric tables absent on `migration_test`. The applicable database
grant used the escaped spelling `migration\_test` and included
`SELECT`, `CREATE`, and `INSERT`. The account lacked `TRIGGER`.
The inventory established the blocker for the prior two-step creation
design. It performed no fixture writes.

The user approved fresh-only atomic InnoDB `CREATE TABLE ... SELECT` and
explicitly approved independent post-commit verification in place of
pre-commit stored-value verification for the eight registered numeric
fixtures only. The SQL builder preserves all source declarations, the
ownership comment, column order and primary key. The seed projection
uses typed bound constants and uniform casts in every `UNION ALL`
branch. `BIGINT UNSIGNED` and 65-digit decimals use exact base-ten text.

The loader rejects existing objects, captures statement diagnostics
before issuing verification queries, and requires zero diagnostics.
Offline tests distinguish a name collision, a confirmed server rejection,
and an unknown outcome. They verify that missing diagnostics or a
post-commit mismatch prevent qualification without emitting follow-up
writes. The readback uses a new read-only transaction and compares the
actual schema and stored rows with the authoritative fixture. The
existing-table trigger proof recognizes the escaped literal schema grant
and leaves overlapping wildcard-grant evidence unproven.

| Operation | Attempt | Retry | Iteration | Observed outcome |
| --- | ---: | ---: | ---: | --- |
| Atomic creation offline suite | 1 | 0 | 1 | All 68 tests passed. |
| Full suite with post-commit schema and cleanup-error regressions | 2 | 0 | 2 | All 70 tests passed, comprising the original 25 tests and 45 numeric tests. |

Both runs used Python 3.13.5, offline snapshots, and mocked connections.
The `standard_types` v1 passing snapshot retained exactly 111 schema,
five row, and 22 value checks. The historical Baseline and Precision
snapshots still produced their expected two and one temporal failures,
respectively.

The approved live qualification proceeded in stages using
`migration_agent` and the existing connection helper. Read-only identity,
session, fresh-name and seed projection checks preceded the separately
approved `migration_test.numeric_integers_v1` pilot. The pilot's statement
diagnostics and exact post-commit readback were reviewed before creation
of the remaining seven fixtures was approved.

### Phase 2A live MySQL fixture qualification

MySQL **8.0.43** and Connector/Python **26.10.0** used
`MySQLCursorPrepared` as `migration_agent@localhost` in `migration_test`.
The session was `REPEATABLE-READ`, with autocommit off and a writable
creation transaction. The SQL modes were `ONLY_FULL_GROUP_BY`,
`STRICT_TRANS_TABLES`, `NO_ZERO_IN_DATE`, `NO_ZERO_DATE`,
`ERROR_FOR_DIVISION_BY_ZERO`, and `NO_ENGINE_SUBSTITUTION`. SQL notes were
enabled. Connector/Python automatic warning retrieval and
raise-on-warning were both disabled. The direct escaped schema grant
`migration\_test` included `SELECT`, `CREATE`, and `INSERT`, with no
`TRIGGER` privilege, active roles, or partial revokes.

| Read-only stage | Attempt | Retry | Observed outcome |
| --- | ---: | ---: | --- |
| Initial MySQL inventory | 1 | 0 | The sandbox could not access the existing MySQL Credential Manager entry. No connection opened. |
| MySQL inventory in the authorized credential context | 2 | 1 | All eight names returned MySQL error `1146`. The original direct grant check could not establish trigger visibility for any fixture. |
| Grant cross-check | 1 | 0 | `SHOW GRANTS` and the grant catalog showed the escaped schema spelling and confirmed the account lacked `TRIGGER`. This blocked the two-step creation plan and led to the approved atomic revision. |
| First typed seed projection preflight | 1 | 0 | The harness expected an exact three-privilege grant list. The prior evidence established those three privileges were included. Preflight stopped before any projection ran. |
| Corrected typed seed projection preflight and execution | 2 | 1 | Reconfirmed the required direct grants, absence of `TRIGGER`, and absence of all eight names. All 21 prepared projection rows matched the registered values, aliases, and order with zero diagnostics. Exact columns returned decimal metadata with the expected scale. The two floating-point columns returned native `FLOAT` and `DOUBLE`. The projection's nullable flags described expressions. |

The separately approved five-row integer pilot passed first. The seven
remaining fixtures were then created in the approved sequence, with
each fixture fully qualified before the next statement. Each target in
the table below was absent immediately before its single
`CREATE TABLE ... SELECT`. The loader captured **zero creation
diagnostics** before post-commit readback. All creates were acknowledged
and **no creation retries** were requested.

| Retained table in MySQL `migration_test` | Rows | Columns | Statement and ordered parameters SHA-256 |
| --- | ---: | ---: | --- |
| `numeric_integers_v1` | 5 | 11 | `27a1dac549c1009dd7c888c8f2eb5093eb212e439e673064fc986b9d52ca04b8` |
| `numeric_decimals_v1` | 4 | 4 | `12d33ed823b3fdb87ad8a1bf9c2eef1622bb443a38b6bb39b43334f9b50bcf2a` |
| `numeric_floats_v1` | 6 | 3 | `ec88c21f521c3af401ed8d72b0638c221515b37f39a1e8caa387a90cc1926ea6` |
| `numeric_int32_overflow_v1` | 1 | 2 | `4fa1daeba90d7b51143855032056ed2b41c1ef030a3b57a3103986b2f20f0e3c` |
| `numeric_int64_overflow_v1` | 1 | 2 | `84e342e9b364037038b61b949b8a1a9cda3933a06a189ab51d0c9733b22da19a` |
| `numeric_decimal39_overflow_v1` | 2 | 2 | `edbd09b65fbac38fc3cf87515a09d3f4367ed298982f9a6a82abada4cdf607a6` |
| `numeric_decimal65_overflow_v1` | 1 | 2 | `a3fc9da156ceed69e315518d77be438db3a31ec1244187c46095dcbc9031fd66` |
| `numeric_decimal_scale_loss_v1` | 1 | 2 | `16a09bbf7a936ba31b7b759c1d5db69b4e8c1d23dc5a06bd867fe83e7775c832` |
| **Total** | **21** | | |

Each fingerprint covers the compact ASCII JSON encoding of the generated
statement and its ordered bound parameters. The loader verified the
committed InnoDB base table, ownership marker, exact column order,
declared widths, signedness, precision, scale and nullability, and the
primary key and sole index. Its read-only comparison and each separate
`--source-only` invocation matched every registered row ID and stored
value. All eight source-only invocations returned exit code `0`. Checks
included the unsigned 64-bit maximum, the 65-digit MySQL decimal, and
the registered finite `FLOAT` and `DOUBLE` values at their source
widths. The five rejection probes represent verified MySQL inputs and
retain their predicted downstream outcomes.

### Phase 2A live SQL Server numeric readback

Read-only SQL Server qualification used `migration_agent` in
`migration_test` on **SQL Server 2022 `16.0.1230.4`** (reported product
level `RTM`) at compatibility level `160`, with **Microsoft ODBC
Driver 17 `17.10.0006`** (`msodbcsql17.dll`) and **pyodbc `5.5.0`**.
The session used `READ COMMITTED` with connection autocommit off.
`IMPLICIT_TRANSACTIONS` was off, the observed transaction count was
one, `ANSI_WARNINGS` was on, and `ARITHABORT` and
`NUMERIC_ROUNDABORT` were off.

| SQL Server type | Values | Boundary coverage | Server and driver precision / scale | Observed readback |
| --- | ---: | --- | --- | --- |
| `BIGINT` | 2 | Signed minimum and maximum | 19 / 0 | Native Python `int` and validator text parsed to `int`, both exact |
| `DECIMAL(20,0)` | 4 | Zero, unsigned 64-bit maximum, and both signed 20-digit boundaries | 20 / 0 | Native `Decimal` and validator text parsed to `Decimal`, both exact |
| `DECIMAL(38,0)` | 2 | Positive and negative 38-digit boundaries | 38 / 0 | Native `Decimal` and validator text parsed to `Decimal`, both exact |
| `DECIMAL(38,30)` | 4 | Both signed boundaries and both signs of the smallest nonzero magnitude | 38 / 30 | Native `Decimal` and validator text parsed to `Decimal`, both exact at scale 30 |
| `REAL` | 6 | Zero, ordinary value, and both signs of `2^-126` and `2^127` | 24 binary bits / 0 | Native Python `float` and validator native readback matched expected hexadecimal values |
| `FLOAT(53)` | 6 | Zero, ordinary value, and both signs of `2^-1022` and `2^1023` | 53 binary bits / 0 | Native Python `float` and validator native readback matched expected hexadecimal values |
| **Total** | **24** | | | **Zero diagnostics across the passing probes** |

The probes compared native ODBC values against independently specified
expected values. The validator ran its normal numeric reader over the
same typed, derived `SELECT` inputs. The exact path used
`CONVERT(varchar(80), ...)` and the existing exact-text parser. The
floating-point path compared hexadecimal representations on both
readbacks. Each connection closed after its attempt.

| Authorized SQL Server attempt | Observed outcome and disposition |
| --- | --- |
| Initial read-only qualification | `BIGINT` passed both readback paths with zero diagnostics. The four-value `DECIMAL(20,0)` probe stopped with `DataError`, SQLSTATE `22003`, before any result was evaluated. Later probes did not run on this attempt. |
| Corrected read-only retry for the five outstanding types | All 22 planned bindings passed exact offline round-trip checks. The three decimal probes qualified all 10 values with zero diagnostics. `REAL` returned six native floats with zero diagnostics and precision 24, scale 0. The probe's expectation of a precision field of 7 stopped it before value comparison. `FLOAT(53)` did not run on this attempt. |
| Targeted read-only qualification for `REAL` and `FLOAT(53)` | All 12 native parameters passed the offline hexadecimal round trip. Server type catalog metadata and a zero-row typed ODBC query independently confirmed 24-bit `REAL` and 53-bit `FLOAT(53)`, both with scale 0. All 12 values matched through both live readbacks with zero diagnostics. The previously qualified integer and decimal probes were retained. |

The initial decimal probe applied Python's `f` format to integer
parameters, which coerced them through binary floating point. The
20-digit integer boundary could round to a 21-digit value before binding.
The corrected probe used the existing exact serializer, which uses
`str()` for integers and fixed-point formatting for `Decimal`.
All four `DECIMAL(20,0)` input strings round-tripped locally, followed
by the live pass through both readbacks. [Python integer formatting rules](https://docs.python.org/3.13/library/string.html#format-specification-mini-language)

The first `REAL` assertion used the seven-decimal-digit precision
convention for `REAL` to check a driver field that reported binary
precision. The targeted probe checked the server's `sys.types` metadata
and a zero-row typed driver description before testing values. They
agreed with the registry at 24 binary bits for `REAL` and 53 for
`FLOAT(53)`. Both runtime result sets retained that metadata. The
hexadecimal equality requirement stayed in force.
[SQL Server floating-point precision](https://learn.microsoft.com/en-us/sql/t-sql/data-types/float-and-real-transact-sql?view=sql-server-ver16) · [SQL Server value precision and scale](https://learn.microsoft.com/en-us/sql/t-sql/functions/sql-variant-property-transact-sql?view=sql-server-ver16)

### Phase 2A closeout

**Complete.** The eight MySQL fixtures and 21 stored rows satisfy
source qualification. SQL Server read-only probes satisfy driver and
validator readback qualification for the six tested types and 24 values.
The closeout reran all **70 offline tests** with Python 3.13.5 using
`& 'C:\Program Files\Python313\python.exe' -B -m unittest discover -s tests -v`.
The original 25 tests and 45 numeric tests passed. The
`standard_types` v1 control passed exactly **111 schema, 5 row, and 22
value checks**. The historical Baseline and Precision snapshots retained
their expected two and one temporal failures. Passing and seeded failing
cases continued to cover overflow, wraparound, precision and scale loss,
floating-point discrepancies, and missing or duplicate rows. The default
Phase 1 fixture and validation paths passed their compatibility controls.

The closeout recomputed all eight statement fingerprints from the
current fixture registry and loader. They matched the live records.
All ten recorded Phase 1 package hashes and both repository XML mapping
hashes also matched. The original Phase 1 test file was unchanged.
The closeout used existing evidence and offline checks. All live work
recorded above used separately approved MySQL creation or read-only
database scopes, with connections closed at the end of each operation.

Phase 2A qualified source storage and SQL Server driver readback.
Connector/NET, Wizard metadata, SSIS conversion, generated numeric
packages, and landed destination schemas and values remain untested.
The predicted integer overflow, decimal overflow, and scale-loss
outcomes still need observed evidence. The retained MySQL fixtures
require fresh read-only source validation before any migration. Phase 2B
remains unstarted. Its next eligible task is the integer Wizard baseline
under the applicable approvals.
[Phase 2 roadmap and approval boundaries](ROADMAP.md#phase-2)
