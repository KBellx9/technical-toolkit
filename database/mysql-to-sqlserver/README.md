# MySQL to SQL Server - Custom SSIS Data Type Mappings

## Overview

Custom XML data type mapping files that facilitate the
transfer of MySQL tables into Microsoft SQL Server using
the SQL Server Import and Export Wizard.

## Background

Two issues were initially encountered when attempting to
import MySQL tables into SQL Server:

- The MySQL ODBC driver returned inconsistent and
  corrupted data type metadata
- The SQL Server Import and Export Wizard lacked native
  MySQL data type mapping files

The ODBC connection was replaced with MySQL Connector/NET,
and custom XML mapping files were developed using existing
Microsoft SSIS mapping files as structural templates.

## Files

| File | Description |
| --- | --- |
| [MySqlToSSIS.xml](MySqlToSSIS.xml) | Maps MySQL source data types to intermediate SSIS data types. |
| [MySqlToMSSql.xml](MySqlToMSSql.xml) | Defines corresponding SQL Server destination data types. |
| [test_results.md](test_results.md) | Historical regression results, Phase 1B and 1C closeouts, and reviewed package hashes. |
| [ROADMAP.md](ROADMAP.md) | Development phases, dependencies, completion criteria, and the next objective. |
| [create_test_fixture.py](scripts/create_test_fixture.py) | Creates or verifies the project-owned MySQL fixture. |
| [numeric_fixtures.py](scripts/numeric_fixtures.py) | Defines Phase 2A numeric source fixtures, candidate destination schemas, and comparison rules. |
| [generate_standard_types_package.ps1](scripts/generate_standard_types_package.ps1) | Builds the x64 ManagedDTS host and generates or verifies the fixed Phase 1C package offline. |
| [run_baseline_migration.ps1](scripts/run_baseline_migration.ps1) | Compiles and launches the reviewed-package SSIS runner. |
| [validate_migration.py](scripts/validate_migration.py) | Checks the MySQL source and SQL Server destination without writing to either. |
| [inspect_source_session.sql](scripts/inspect_source_session.sql) | Appends the source-session settings and fixture offset to the Wizard diagnostic query. |

Both XML files contain 31 data type mapping entries.

## Tested Environment

- Windows 10 (64-bit)
- MySQL Server 8.0.43
- MySQL Connector/NET 26.7
- Microsoft SQL Server 2022
- SQL Server Management Studio (SSMS) 21
- SQL Server Import and Export Wizard bundled with SSMS 21
- Microsoft OLE DB Driver for SQL Server

The verified baselines were generated with the SSMS 21 Wizard. The tested
execution path uses registered **x64 SQL Server 2022 ManagedDTS 160**
(assembly version `16.0.0.0`), 64-bit Windows PowerShell, and the Windows
.NET Framework C# compiler. The Wizard and SSIS connection managers use Connector/NET
`26.7.0.0` and Microsoft OLE DB Driver 18 (`18.7.4.0`).

The fixture, credential helper, and validator use the Windows Python launcher
with Python 3.13 and the `keyring`, `mysql-connector-python`, and `pyodbc`
packages. The validator uses ODBC Driver 17 for SQL Server. Provision the
existing `MySQL` and `SQLServer` Windows Credential Manager entries for
`migration_agent` under the account that runs the tools.
[Environment inventory](.agents/skills/migration-testing/references/environment.md)

## Installation

The Wizard workflow requires [MySQL Connector/NET](https://dev.mysql.com/downloads/connector/net/).

Copy both XML mapping files into the SSIS `MappingFiles` directory after
obtaining explicit user approval for the specific installed files and
changes. Follow the [off-project exception rules](AGENTS.md#operational-restrictions).

### Verified Installation Directory (SSMS 21)

`C:\Program Files\Microsoft SQL Server Management Studio 21\Release\Common7\IDE\CommonExtensions\Microsoft\SSIS\170\MappingFiles`

**Note:** The installation directory may vary depending on
the SSMS or SSIS version. If the Import and Export Wizard
is already running, restart it to load the new mapping files.

## Migration testing workflow

Use only the designated MySQL and SQL Server `migration_test` databases
with `migration_agent`. Run commands from this project directory on
`agent-development`. These are the current [authorized resources](AGENTS.md).
The November 25 standard-types fixture used `ssis_mapping_test` in both
database engines. That name is retained in the
[historical test record](test_results.md#phase-1---standard-data-types).

1. Create or verify the MySQL fixture with
   `py -3 -B scripts/create_test_fixture.py`. The fixture has 22 columns and
   one row keyed by `id=1`. The script verifies an existing fixture and
   refuses unrelated or incompatible tables.
2. In SSMS 21, select **Tasks > Import Data** on the SQL Server test database.
   Use **.NET Framework Data Provider for MySQL** as the source and
   **Microsoft OLE DB Driver for SQL Server** as the destination. Review the
   query, target table, and column mappings. On **Save and Run Package**,
   clear **Run immediately** and save a local `.dtsx` with **Do not save
   sensitive data** (`DontSaveSensitive`).
3. Keep the unmodified Wizard package as the baseline. Apply corrections in
   a separate copy. For each fresh run, review the source query, preparation
   SQL, destination rowset, connection settings, and package protection, then
   bind the filename, SHA-256, and exact fresh `dbo` destination in the
   runner allowlist. The runner's [historical publication bindings](test_results.md#publication-package-hashes)
   and [Phase 1B publication bindings](test_results.md#phase-1b-publication-package-hashes)
   pin sanitized copies to the destinations populated by the original
   executions. Git preserves the publication bytes and ignores the raw
   standard-types packages and local working records. A replay needs a
   fresh reviewed package binding and destination. The runner refuses
   existing targets.
4. Run preflight and review the result. Use `Execute` mode only within the
   [explicit user approval and launch limit](AGENTS.md#ssis-execution-approval)
   for the reviewed package and destination. After SSIS succeeds, validate
   the exact target table and record the results.

```powershell
$package = 'your-reviewed-package.dtsx'
$destination = 'your_reviewed_destination'

powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\run_baseline_migration.ps1 -Mode Preflight -Package $package
# After successful preflight and explicit approval for this execution launch:
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\run_baseline_migration.ps1 -Mode Execute -Package $package
# After successful execution:
py -3 -B scripts/validate_migration.py --schema dbo --table $destination
```

The validator exits `0` on a match, `1` for a validation failure such as
an absent destination or mismatched values, and `2` for an operational error.
The CLI expects the 22-column standard destination. The Session 002
validation compared those 22 columns with Baseline 002 and checked the
added JSON capture separately.

### Security controls and limits

- The runner checks package SHA-256 before and after each operation and
  checks the declared destination, local endpoints, database names, and
  account. Preflight authenticates both SSIS connection managers and checks
  destination absence with read-only queries.
- Credentials travel through redirected private pipes to in-memory connection
  managers. The runner disables package logging, reports sanitized diagnostics,
  and sets `Persist Security Info=False` for SQL Server. Passwords remain
  present in process memory during authentication. The pipe guard does not
  authenticate callers, and these controls do not protect against process
  inspection or a compromised Windows account.
- The December 4 destination connections use `Trust Server Certificate=True`
  on localhost. The regenerated Phase 1B packages retain the Driver 18
  settings saved by their Wizard baseline. Outside this test setup, review
  TLS certificate validation.
  Destination absence can change between the check and table creation, and
  a failed execution can leave a partial table. Inspect the result before
  authorizing another run.

## Offline validation cases

Use `ValidationCase` in [validate_migration.py](scripts/validate_migration.py)
to describe a fixture revision, expected destination columns, expected rows
keyed by a stable integer column, temporal columns, and floating-point
relative tolerances. Column metadata is a tuple of SQL Server type, length,
precision, scale, and nullability. Use UTF-16 code units for Unicode column
lengths and `-1` for `MAX`.

`compare_case` takes the case, a `Checks` collector, and a destination
snapshot of column metadata, row count, and row dictionaries. It compares
the snapshot with the case's expected rows in memory. Use a non-negative
integer row count that matches the supplied rows and row fields declared by
the snapshot schema. Supply integer metadata as integers, nullability as a
Boolean, and temporal values as ISO datetime text or Python `datetime`
objects. ISO text preserves a seventh fractional digit when present.
Numeric comparison preserves exact decimal and integer values and uses the
case's tolerance for floating-point values. The live CLI defaults to
`standard_types` v1 and uses its verified MySQL values for comparison.
Use `--case` to select a registered numeric fixture.

Mismatch diagnostics report row positions, expected column names, counts,
and failure reasons. Row IDs, source and destination payloads, and names of
undeclared fields stay out of the output. [Offline examples](tests/test_validate_migration.py)

Run the offline suite with `py -3 -B -m unittest discover -s tests -v`.
If the launcher cannot find Python, invoke the installed Python 3.13
executable directly with the same arguments. [Phase 1A results](test_results.md#phase-1a-offline-validation) · [Snapshot hardening results](test_results.md#phase-1a-snapshot-validation-hardening)

### Phase 2A numeric fixtures

**Phase 2A is complete.** MySQL 8.0.43 and Connector/Python 26.10.0
created all eight v1 fixtures in `migration_test` under the existing
`migration_agent` grants. Each atomic create returned zero diagnostics
and required zero retries. The loader and a separate source-only run
independently verified the schema and all 21 stored rows.
[Fixture definitions](scripts/numeric_fixtures.py) · [MySQL results and statement fingerprints](test_results.md#phase-2a-live-mysql-fixture-qualification)

Read-only probes on SQL Server `16.0.1230.4`, ODBC Driver 17
(`17.10.0006`), and pyodbc `5.5.0` verified 24 values across `BIGINT`,
`DECIMAL(20,0)`, `DECIMAL(38,0)`, `DECIMAL(38,30)`, `REAL`, and
`FLOAT(53)` through native and validator readback. The decimal
serialization and `REAL` metadata assertion failures and subsequent
passing probes are recorded in the test ledger. Destination schemas
remain candidate contracts for migration. The five rejection probes
are qualified MySQL inputs, with SQL Server and SSIS outcomes pending
the corresponding migration trials.
[SQL Server readback and diagnostic ledger](test_results.md#phase-2a-live-sql-server-numeric-readback)

The default fixture and validation commands still select
`standard_types` v1. The integer fixture is already retained. Use
`--case` and `--source-only` to revalidate its schema and stored rows
read-only. Supply an explicit SQL Server destination once its data is
available for authorized validation.

```powershell
py -3 -B scripts/validate_migration.py --case numeric_integers_v1 --source-only
$reviewedDestination = 'your_reviewed_destination'
py -3 -B scripts/validate_migration.py --case numeric_integers_v1 --table $reviewedDestination
```

Numeric validation checks MySQL ownership, column declarations and stored
rows before reading SQL Server. It uses exact-text projections for
integers and decimals and native readback for floating-point values.
For landed destinations, SQL Server catalog metadata supplies the
declared type, precision, scale and nullability. Phase 2A qualified
the readback expressions and comparisons using typed `SELECT` probes.
Decimal comparison checks exact value and representability without
decimal-context rounding. The `REAL` and `FLOAT(53)` qualification
values matched bit-for-bit at their registered widths. Their migration
comparison tolerances remain `2^-24` and `2^-52`, with zero absolute
tolerance. Diagnostics use fixture column names, row positions, and
failure reasons.
[Phase 2A roadmap](ROADMAP.md#phase-2a--numeric-fixture-creation-and-validator-expansion)

#### MySQL fixture safety checks

Phase 2A used one approved fresh-only InnoDB `CREATE TABLE ... SELECT`
statement per registered numeric fixture in MySQL `migration_test`.
The statement explicitly declares the schema, primary key, engine, and
ownership comment. Its inputs are bound fixture constants. Every branch
uses the same explicit cast for each column. Integer and decimal
parameters use exact base-ten text. The loader checks session identity,
the server version, autocommit, strict SQL mode, `NO_ENGINE_SUBSTITUTION`,
and SQL notes. Connector/Python statement diagnostics are captured
immediately after execution. The diagnostic count must be zero.

A successful statement commits the new table and its seed rows. The
loader then opens a separate read-only transaction and verifies the
actual definition and complete row set against the registered source
contract. A zero-row table read pins the definition while the loader
checks `information_schema.TABLES`, `COLUMNS`, `TABLE_CONSTRAINTS`, and
`STATISTICS`. The only constraint and index are the declared primary
key and its index. Qualification also requires the exact row count,
row ID set, and stored values.

A catalog match for a preexisting object and a concurrent name collision
both stop creation. A confirmed server rejection and an unknown
execution outcome have separate diagnostics. Resolve an unknown outcome
read-only once the original statement has ended. A retry requires
confirmed absence and review under the project retry limits. A committed
unqualified fixture remains in place for investigation.

Require the recorded creation qualification and rerun `--source-only`
immediately before any separately approved migration activity. A
source-only match establishes schema and data at the time of the read.
Creation provenance and trigger visibility require their own evidence.
The fresh-only loader refuses all writes to existing numeric fixtures.
Any separately reviewed existing-table write requires proof of trigger
visibility and zero triggers while the definition is pinned. The
existing-table check recognizes the literal escaped database grant
`migration\_test` when `@@GLOBAL.partial_revokes` is off and rejects
ambiguous overlapping wildcard grant evidence.
[Fixture safety checks](scripts/create_test_fixture.py) · [Atomic creation evidence](test_results.md#phase-2a-atomic-numeric-fixture-creation)

The comparator independently verifies any supplied numeric source rows
against the fixture, including the full row ID set and exact stored
values. Destination comparison uses the fixture as its reference.
Integer wraparound diagnostics report values consistent with a signed or
unsigned width conversion. Establishing the provider or pipeline cause
requires separate evidence. [Corrective offline results](test_results.md#phase-2a-corrective-offline-review)

## Verified Destination Data Type Mappings

| MySQL | SQL Server |
| --- | --- |
| TINYINT (signed) | SMALLINT |
| SMALLINT (signed) | SMALLINT |
| MEDIUMINT (signed) | INT |
| INT (signed) | INT |
| BIGINT (signed) | BIGINT |
| FLOAT | REAL |
| DOUBLE | FLOAT(53) |
| DECIMAL(p,s) | DECIMAL(p,s) |
| CHAR(n) | NCHAR(n) |
| VARCHAR(n) | NVARCHAR(n) |
| TINYTEXT | NVARCHAR(MAX) |
| TEXT | NVARCHAR(MAX) |
| MEDIUMTEXT | NVARCHAR(MAX) |
| LONGTEXT | NVARCHAR(MAX) |
| DATE | DATE |
| DATETIME(6) | DATETIME2(6) |
| TIMESTAMP(6) | DATETIME2(6) |
| YEAR | SMALLINT |
| BINARY(n) | BINARY(n) |
| VARBINARY(n) | VARBINARY(n) |
| BLOB | VARBINARY(MAX) |

Unicode character types were selected to preserve character
data while maintaining fixed-length and variable-length
distinctions.

Verification covered destination column definitions and representative
values. The fixture used `DECIMAL(15,4)`, `CHAR(10)`, `VARCHAR(100)`,
`DATETIME(6)`, `TIMESTAMP(6)`, `BINARY(4)`, and `VARBINARY(100)`.
Full ranges and boundary conditions remain untested.

## Additional Provider Type Identifiers

The mapping files accommodate numeric type identifiers
observed during Connector/NET metadata processing.

| Identifier | MySQL Source Type | SQL Server Type |
| --- | --- | --- |
| 246 | DECIMAL | DECIMAL |
| 752 | TEXT, MEDIUMTEXT, LONGTEXT | NVARCHAR(MAX) |
| 753 | VARBINARY | VARBINARY(n) |

## Regression results

The November 25, 2026 tests covered an initial five-table import and a
separate 22-column fixture in `ssis_mapping_test`. They checked destination
definitions, signed integer minima, sample decimal and binary values,
and SQL queries against the imported data. The original fixture transfer
lost microseconds. A corrected package preserved all six fractional digits
in that test. [Historical results](test_results.md#initial-database-migration)

The December 4, 2026 regression used `migration_test` and covered one
representative row in the 22-column fixture. All three original packages
ran successfully in SSIS. All three destinations passed 111 schema checks
and five row checks. Only UTC 001 passed every value check.

| Reviewed package | Value checks | Temporal result |
| --- | --- | --- |
| `standard_types_baseline_001.dtsx` | 20/22 | Both temporal values lost microseconds. `TIMESTAMP` also shifted five hours. |
| `standard_types_precision_001.dtsx` | 21/22 | Both retained six digits. The `TIMESTAMP` shift remained. |
| `standard_types_utc_001.dtsx` | 22/22 | Both matched the fixture, including UTC `TIMESTAMP` and all six digits. |

The checked-in publication copies differ from the executed originals in
two creator metadata fields. The execution records apply to the original
bytes. The current allowlist pins the publication copies, which have no
recorded execution. [Execution records and publication hashes](test_results.md#publication-package-hashes)

The three Phase 1B runs completed successfully. Baseline 002 reproduced
the Baseline 001 result with 20 of 22 value checks passing. UTC 002 passed
all 22 and matched the recorded UTC 001 temporal values. Both passed all
111 schema and five row checks on the single 22-column `standard_types`
v1 fixture row. Session 002 matched all 22 original Baseline 002
definitions and values. Its MySQL data-flow connection reported `SYSTEM`,
`Eastern Standard Time`, and a fixture offset of `-18000` seconds. This
confirms the observed five-hour shift in a comparable run. Phase 1B is
complete for this fixture and recorded stack. The executed originals and
their sanitized publication copies have distinct SHA-256 bindings.
[Session 002 execution and Phase 1B closeout](test_results.md#session-002-execution-and-phase-1b-closeout)

## Temporal conventions

- **MySQL `TIMESTAMP`** represents an instant. Project it to UTC in the
  source query and store the UTC clock value in SQL Server `datetime2(6)`.
  SQL Server `datetime2` carries no offset, so consumers must interpret
  this column as UTC.
- **MySQL `DATETIME`** represents a wall-clock value. Keep the original
  clock value and apply no time-zone conversion.

The Wizard generated `DT_DBTIMESTAMP` in the data flow even when the
destination was `datetime2(6)`. The tested package correction uses
`DT_DBTIMESTAMP2` at scale 6. The UTC package also replaces the
`test_timestamp` projection with a conversion from its stored Unix epoch,
preserving the original column name and order. Both corrections are
package-level changes. [UTC projection](test_results.md#utc-001---package-preparation) · [Verified fixture result](test_results.md#utc-001-execution---december-4-2026)

## Package generation feasibility

Microsoft documents programmatic SSIS authoring and saving to `.dtsx`.
The completed feasibility investigation identified UTC 002 and the
installed x64 ManagedDTS 160 stack for a fixed-schema proof of concept.
The project uses interactive SSMS 21 Wizard generation for fresh baselines
that exercise the installed XML mappings.
[Feasibility findings](test_results.md#package-generation-feasibility)

## Phase 1C offline package generation

The [authoring host](scripts/GenerateStandardTypesPackage.cs) pins the
UTC 002 publication template by SHA-256 and reuses its cached 22-column
metadata. It updates the preparation DDL and destination rowset for
`migration_test.dbo.standard_types_phase1c_001`, then uses ManagedDTS
`Application.SaveToXml`. The launcher compares the saved package with the
template and reloads it on the registered x64 SSIS 160 runtime. Generation
and verification use local files without fetching credentials or opening
database connections. [SaveToXml documentation](https://learn.microsoft.com/en-us/dotnet/api/microsoft.sqlserver.dts.runtime.application.savetoxml?view=sqlserver-2019)

Run from the project directory in 64-bit Windows PowerShell. The
launcher uses the x64 .NET Framework C# compiler and the registered
SSIS 160 `ManagedDTS`, `DTSPipelineWrap` and `SQLTask` assemblies.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\generate_standard_types_package.ps1
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\generate_standard_types_package.ps1 -VerifyOnly
```

The first command writes `standard_types_phase1c_001.dtsx` in the project
root only after the checks pass. Generation refuses to overwrite an
existing output. Use `-VerifyOnly` to reload the retained file and report
its binding. Keep the exact executed bytes locally under the Git ignore
rule. A fresh generation produces a different identity and hash and
requires a new review before live use.

Phase 1C is complete for `standard_types` v1 on the recorded stack. The
generated package passed offline verification, live preflight, and its
single approved execution. The destination passed all 138 fixture checks
and preserved the six fractional digits in both the `DATETIME` wall time
and the projected UTC `TIMESTAMP`. The local package and its SQL Server
destination were retained.
[Recorded binding and results](test_results.md#phase-1c-programmatic-ssis-package-generation) · [Phase 1C acceptance criteria](ROADMAP.md#phase-1c)

## Coverage limits and untested cases

- Phase 1C reuses cached metadata from one reviewed template for one
  fixture. Schema discovery, other templates, and other provider or
  runtime combinations require separate verification. Interactive Wizard
  testing remains the path for exercising the installed XML mappings.
- The documented Wizard configuration requires a package-level correction
  to preserve microseconds. The runner executes reviewed packages.
  Automated package correction and unattended Wizard package generation
  remain unverified.
- The SSIS regression verifies representative `standard_types` values.
  Numeric boundary transfers still need qualification, including unsigned
  maxima, signed maxima, overflow, high-precision decimals, and
  floating-point extremes. NULL handling also remains untested.
- Untested specialized types include BIT and BOOLEAN, ENUM and SET, JSON,
  TIME and extended durations, spatial values, and the additional BLOB sizes.
- Empty values, supplementary Unicode, maximum text and binary lengths,
  temporal range limits, different fractional scales, DST transitions,
  and other session time zones require separate coverage.
- MySQL and SQL Server data type ranges, encodings, and
  temporal semantics differ
- Primary keys, foreign keys, indexes, defaults, and other
  schema objects require separate migration
- End-to-end compatibility with other provider and runtime combinations
  remains unverified. A historical .NET Framework SQL Server destination
  run reproduced the temporal precision loss. Programmatic loading with
  the SSMS application-local SSIS 170 host was unsuccessful.
  [Historical provider check](test_results.md#component-isolation) · [Runtime inventory](.agents/skills/migration-testing/references/environment.md#compatibility-limits)
- Software upgrades may require reinstallation or
  modification of the mapping files

## References

- [MySQL Connector/NET Documentation](https://dev.mysql.com/doc/connector-net/en/)
- [MySQL ODBC Bug #117005](https://bugs.mysql.com/bug.php?id=117005)
- [SQL Server Integration Services Documentation](https://learn.microsoft.com/en-us/sql/integration-services/)
- [Integration Services Data Types](https://learn.microsoft.com/en-us/sql/integration-services/data-flow/integration-services-data-types)

## Version History

### Version 1.1 - November 25, 2026

- Expanded mapping coverage to 31 entries per file
- Added provider type identifiers `752` and `753`
- Successfully mapped all 22 standard test columns
- Identified and verified a package-level correction for
  temporal precision loss
- Added separate testing documentation

### Version 1.0 - November 25, 2026

- Initial release of custom XML mapping files
- Preserved character lengths and numeric precision
- Added support for provider type identifier `246`
- Successfully imported five MySQL tables
