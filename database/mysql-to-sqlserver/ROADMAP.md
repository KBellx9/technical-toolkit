# MySQL-to-SQL Server migration roadmap

## Current status

Phase 1A is complete. The hardened validator passed all 25 offline tests,
including malformed-snapshot rejection and safe diagnostics.
[Phase 1A results](test_results.md#phase-1a-offline-validation) · [Hardening results](test_results.md#phase-1a-snapshot-validation-hardening)

**Phase 1B is complete for `standard_types` v1.** Baseline 002 reproduced
the two historical temporal discrepancies. UTC 002 passed all 138 checks.
Session 002 matched all 22 original Baseline 002 definitions and values
and directly captured the five-hour fixture offset in the data-flow
session.
[Phase 1B closeout](test_results.md#session-002-execution-and-phase-1b-closeout)

**Phase 1C is complete for `standard_types` v1.** The fixed-schema
package passed offline verification, live preflight, a single approved
execution and all 138 live fixture checks. The generated package and
destination were retained.
[Results and binding](test_results.md#phase-1c-programmatic-ssis-package-generation)

**Phase 2A is complete.** All eight MySQL fixtures and 21 rows passed
independent stored verification, all 24 SQL Server readback values
passed, and the offline suite preserved the 138-check standard fixture
control. Phase 2B remains unstarted.
[Phase 2A closeout](test_results.md#phase-2a-closeout)

The starting evidence is the December 4, 2026 regression on one 22-column fixture row. The original Baseline, Precision, and UTC packages passed 20, 21, and 22 of 22 value checks, respectively. UTC 001 also passed 111 schema checks and five row checks. The runner binds the historical and Phase 1B publication copies to the destinations populated by their executed originals. Keep the original fixture, package artifacts, and execution records when preparing fresh trials. [Historical publication hashes](test_results.md#publication-package-hashes) · [Phase 1B publication hashes](test_results.md#phase-1b-publication-package-hashes)

| Phase | Status | Dependencies | Next task or current blocker |
| --- | --- | --- | --- |
| [1A](#phase-1a) Reusable validation and offline testing | Complete | Existing fixture contract, validator, and offline suite | Reusable case, snapshot hardening, and 25 passing offline tests. [Evidence](test_results.md#phase-1a-snapshot-validation-hardening) |
| [Package generation feasibility](#package-generation-feasibility) | Complete | Existing runner, environment inventory, and available documentation | ManagedDTS 160 template authoring is the recommended candidate for Phase 1C. [Feasibility findings](test_results.md#package-generation-feasibility) |
| [1B](#phase-1b) Live baseline reproduction | Complete | 1A complete. Baseline 002 reproduced the historical values, UTC 002 passed all checks, and Session 002 captured the comparable source session. | One-row fixture and recorded stack verified. [Closeout](test_results.md#session-002-execution-and-phase-1b-closeout) |
| [1C](#phase-1c) Programmatic SSIS Package Generation | Complete | Feasibility review, Phase 1B UTC 002 control, offline checks and live preflight passed. | The approved generated package ran once and passed all 138 fixture checks. [Closeout](test_results.md#phase-1c-execution-and-live-validation) |
| [2](#phase-2) Numeric range and precision | In progress | 1A, 1B and 1C complete | Phase 2A is complete. Phase 2B is the next eligible subdivision after approval. |
| [2A](#phase-2a--numeric-fixture-creation-and-validator-expansion) Numeric fixtures and validator | Complete | 1A, 1B and 1C complete | Eight MySQL fixtures, SQL Server driver readback, and the offline suite passed. [Evidence](test_results.md#phase-2a-closeout) |
| [3](#phase-3) NULLs, Unicode, and binary lengths | Ready | 1A and 1B | Define nullable and width-boundary fixtures. |
| [4](#phase-4) Temporal coverage and package correction | Ready | 1A and 1B | Define the scale and source-session matrix. |
| [5](#phase-5) Schema objects | Waiting | 1B and verified mappings for the types used in the schema fixture | Design the parent/child fixture and review the identity-loading path. |
| [6](#phase-6) Specialized types | Waiting | 1B and relevant comparators from 2–4 for each case | Start with JSON and BIT/BOOLEAN as soon as their comparators are ready. |
| [7](#phase-7) Alternate environments and handoffs | Waiting | 1B and stable regression cases for each capability being qualified | Select one already available environment difference and a control case. |

**Not started** marks a scheduled objective whose work has yet to begin.
**Ready** means technical dependencies are available. **Waiting** means a
prerequisite is open. Use **In progress** once a task starts, **Blocked**
when a specific condition prevents further in-scope work, and **Complete**
when the phase criteria are met and the evidence is linked. Record any
deferred cases and what would reopen them. After the Phase 1C closeout,
use the lowest numbered ready phase by default, with independent work
available when another phase is blocked. Phases 2–4 can proceed
independently of one another when their dependencies are met.

## Execution and approval boundaries

- Follow [AGENTS.md](AGENTS.md), the [migration-testing skill](.agents/skills/migration-testing/SKILL.md), and the [systematic-troubleshooting skill](../../.agents/skills/systematic-troubleshooting/SKILL.md). Use only the designated `migration_test` databases, `migration_agent`, and the existing connection helpers for Python. Use small, purpose-built fixtures, run sequentially, keep at most two simultaneous database connections, and close them after use. Release Python connections before the Wizard or runner connects.
- Count each requested preflight and execution launch as a separate attempt. Stages of one planned trial may form a single testing iteration. Apply the three-retry limit, the five-iteration cap per autonomous task, and any stricter applicable limits. Keep the diagnostic ledger. Require new evidence or a materially different hypothesis for a retry. If the same material failure recurs without new evidence that distinguishes hypotheses, switch that operation to diagnostic-only mode and retain its counts.
- Obtain explicit user approval for each reviewed SSIS package, exact destination, and authorized number of execution launches. Count requested execution launches even if startup or preflight prevents execution. Obtain fresh approval for changed package bytes, a different destination, or additional launches. Off-project writes remain prohibited by default. Obtain explicit approval for a narrowly scoped change to a specifically identified installed Microsoft mapping file or application resource. Proposed changes to operational permissions also require explicit user approval. Database users, permissions, and system configuration remain outside scope. [Approval rules](AGENTS.md#operational-restrictions) · [SSIS execution approval](AGENTS.md#ssis-execution-approval)

Offline package inspection, hash checks, and validator tests are available to future in-scope work. The fixture helper and live read-only validator support the one-row standard fixture. The reusable case contract supports broader in-memory snapshot checks. The runner can preflight and execute a reviewed, allowlisted package on x64 ManagedDTS 160, within the approval scope and with a fresh target. It checks for one destination rowset and one preparation statement beginning with `CREATE TABLE` for that target. Interactive SSMS 21 Wizard generation remains the documented path for a fresh Wizard baseline. [Fixture](scripts/create_test_fixture.py) · [Validator](scripts/validate_migration.py) · [Runner](scripts/BaselineMigrationRunner.cs) · [Environment inventory](.agents/skills/migration-testing/references/environment.md)

## Phase 1A

Build reusable validation infrastructure with offline tests. Start with the existing fixture definition, CLI, and comparison rules. Add a small case contract for fixture identity, expected schema and row IDs, values, and comparison rules. Keep the original one-row standard fixture as a supported case.

- Use synthetic snapshots derived from the recorded results. Include the passing UTC case, loss of microseconds, and the five-hour shift. Also cover a missing or extra row, duplicate IDs, wrong precision or scale, and truncated text or bytes.
- Reuse exact decimal and binary comparisons and the existing temporal checks. Add only the case-specific comparisons needed to make failures reproducible. The tests should exercise both successful and known-failing outcomes while preserving the standard validator entry point.
- Deliver the reusable case format, offline fixtures and checks, and a short record of how to reproduce the results. Complete when the existing offline suite passes and each seeded mismatch produces the expected diagnostic. Stop if the new path weakens the standard case or accepts a known mismatch. This phase needs no SSIS execution or installed-file approval.

The [case contract](README.md#offline-validation-cases) and
[offline fixtures](tests/test_validate_migration.py) meet these criteria.
The standard validator entry point was exercised with a mocked destination.
The hardened comparator also rejects the review's malformed cases and
reports discrepancies without row IDs or raw cell values.
[Reproduction command](test_results.md#phase-1a-offline-validation) · [Hardening ledger](test_results.md#phase-1a-snapshot-validation-hardening)

## Package generation feasibility

Schedule an optional early desk investigation alongside 1A. Bound it to one read-only review session of up to two hours. Compare any documented SSMS 21 Wizard automation interface with programmatic authoring through supported SSIS APIs such as ManagedDTS. Use the existing environment inventory and saved artifacts to identify which route could exercise installed Wizard XML mappings, and which would produce a separately authored package. Document runtime and provider compatibility, reviewability of the generated package, and any apparent licensing or installation constraints. [Existing compatibility findings](.agents/skills/migration-testing/references/environment.md#compatibility-limits)

The read-only investigation is complete. Microsoft documents how to create or
modify and save SSIS packages through its object model. [Phase 1C](#phase-1c)
will test the recommended authoring approach. The interactive SSMS 21
Wizard remains the baseline for testing installed Wizard XML mappings.
[Findings and limitations](test_results.md#package-generation-feasibility)

## Phase 1B

Reproduce the live baseline after 1A using the unchanged `standard_types` v1 row. Confirm the existing SSMS 21, Connector/NET, OLE DB, and x64 ManagedDTS 160 path and the installed mapping revision. Generate a fresh Wizard baseline interactively and prepare a separate UTC-corrected copy. Review and bind each filename, SHA-256, and fresh `dbo` destination. Keep the installed mappings fixed for this comparison.

- Use the recorded `.123456` temporal values as controls. Require the validator to identify the known precision loss in the Wizard baseline and the UTC discrepancy under comparable source-session conditions. Record the actual session when interpreting any offset. Require all 111 schema, five row, and 22 value checks to pass for the corrected case. Retain the Precision 001 record as the control for precision without UTC correction.
- Automate hash checks, preflight, and result comparisons. Package generation stays interactive. Obtain explicit launch approval for each package and destination before execution. A retained destination can support read-only value validation when authorized.
- Deliver the reviewed package bindings, environment details, and separate execution and validation summaries. Stop if the baseline cannot be reproduced under comparable conditions, the checker misses a known defect, or corrected UTC values differ. Record any partial destination before considering another launch.

### Source-session verification

The [diagnostic SELECT](scripts/inspect_source_session.sql) leaves the
22 Baseline 002 source projections unchanged and evaluates the connection
ID, session and system time zones, and fixture offset in the data-flow
query. Session 002 ran under x64 ManagedDTS 160 and matched the retained
Baseline 002 schema and original values. Its source connection reported
`SYSTEM`, `Eastern Standard Time`, and a fixture offset of `-18000`
seconds. This closes the session-evidence task through a comparable run.
The original Baseline 002 session setting remains unrecorded.
[Session 002 execution and Phase 1B closeout](test_results.md#session-002-execution-and-phase-1b-closeout)

## Phase 1C

Run a fixed-schema proof of concept for programmatic SSIS package generation
using the installed x64 ManagedDTS 160 stack. Use the
[UTC 002 publication copy](standard_types_utc_002_publication.dtsx) and its
recorded SHA-256 as the template. The [executed UTC 002 original](test_results.md#completed-live-trials)
establishes the expected results for the one-row, 22-column
`standard_types` v1 fixture. The publication copy has its own
artifact binding. [Publication hashes](test_results.md#phase-1b-publication-package-hashes)

1. **Generate offline.** Save a new credential-free `.dtsx` with
   `DontSaveSensitive`, using cached template metadata and the existing
   provider pair, connection settings, source query, and column contract.
   Update destination preparation DDL and the destination rowset together
   for a fresh `migration_test.dbo` target. Keep generation and review
   offline without opening database connections.
2. **Reload and verify structure.** Reload the output with x64 ManagedDTS
   160 and review a semantic diff. Verify the package and connection
   identities, one preparation task followed by the data flow, a single
   matching destination rowset, data-flow lineage, `DT_DBTIMESTAMP2`
   scale-6 metadata, and absence of credentials. Record the generated
   filename, SHA-256, and exact database, schema, and table for review.
3. **Authorize the binding and preflight.** Obtain explicit user
   authorization of the reviewed filename, SHA-256, and exact destination
   before updating the runner allowlist or requesting preflight. Add the
   authorized binding and use the existing runner to verify the package
   hash and scope, authenticate both connection managers, and confirm
   that the destination is absent.
4. **Authorize execution and validate the fixture.** After successful
   preflight, obtain separate explicit user approval for the reviewed
   package bytes, exact destination, and number of execution launches.
   Execute through the existing runner within that limit. Require the
   existing validator to pass all 138 checks, comprising 111 schema,
   five row, and 22 value checks for the unchanged fixture.
5. **Record the outcome.** Document the generated artifact binding,
   structural verification, approvals and launch counts, preflight,
   execution and validation results, and any discrepancies in
   [test_results.md](test_results.md#phase-1c-programmatic-ssis-package-generation).
   Assess which parts are suitable for reuse and which assumptions need
   further validation. Complete Phase 1C when the offline and live
   acceptance criteria pass and the results are recorded.

Apply the [execution and approval boundaries](#execution-and-approval-boundaries)
throughout the trial, including the existing credential flow, sequential
testing, connection limit, attempt ledger, and retry and iteration limits.
Scope any generalized generator separately, including schema discovery,
metadata and mapping rules, and support for additional templates or
from-scratch authoring.

Steps 1 through 5 passed for the first generated artifact. The generated
package matched the UTC 002 acceptance criteria on the one-row fixture.
The exact executed package remains local and hash-bound to the retained
destination. The closeout covers the recorded stack and that fixture.
[Execution and live validation](test_results.md#phase-1c-execution-and-live-validation)

## Phase 2

Qualify signed and unsigned integer widths, high-precision decimals, and
floating-point extremes. Phase 2A established the verified source
fixtures and numeric readback path. Phases 2B, 2C, and 2D can be
selected independently and their tests run sequentially under the
applicable approvals. Close out in 2E once each numeric family has a
recorded disposition.

### Package path and approval boundaries

Phase 1C verified offline authoring, hash binding and live execution
for the fixed `standard_types` v1 schema. Its generator preserves the
source query and cached column metadata from the pinned UTC 002 template
while retargeting the destination. Use the interactive SSMS 21 Wizard
for the first baseline of each new numeric schema on the recorded stack
with the existing mapping revision. Capture the declared MySQL types,
Connector/NET metadata and provider identifiers, SSIS intermediate
types with precision and scale, and SQL Server DDL before proposing a
mapping change. Phase 1C's offline reload and semantic comparison can
inform a fixture-specific authoring trial once a numeric template has
been reviewed. Schema discovery and general package generation require
separate scope. [Phase 1C evidence](test_results.md#phase-1c-programmatic-ssis-package-generation)

Keep the Phase 1 reference packages, fixtures and retained destinations.
Review each credential-free `DontSaveSensitive` package offline and
verify the source projection, connection identities, cached metadata
and lineage, and the matching preparation DDL and destination rowset.
Keep each trial within the runner's single target and single preparation
statement. Pause for separate review if the trial needs a different
package structure or runner behavior. [Runner](scripts/BaselineMigrationRunner.cs)

Use the [execution and approval boundaries](#execution-and-approval-boundaries).
Confine fixture creation to approved objects in the designated
`migration_test` databases through the existing account and connection
helpers. Obtain approval of the exact filename, SHA-256 and fresh
`migration_test.dbo` destination before updating the runner allowlist or
requesting live preflight. After preflight passes, obtain separate approval
for the reviewed bytes, destination and execution launch count. A changed
binding or additional launch requires fresh approval. If a trial requires
changing an installed mapping, obtain separate approval for the specific
file and change, then regenerate the Wizard baseline on the approved
revision. Keep the attempt ledger and stop on binding drift, failed
approval gates or exhausted limits. If a launch fails, record any partial
destination before considering another authorized attempt.
[Project authorization](AGENTS.md#operational-restrictions)

### Phase 2A — Numeric fixture creation and validator expansion

- **Objective.** Define or verify small, versioned, project-owned fixtures
  with stable integer row IDs for each numeric family. Automate boundary
  values and record the expected source declarations, stored values,
  destination metadata and per-case pass or rejection outcome. Keep
  expected rejection probes separate from passing cases where a failure
  would stop the data flow.
- **Prerequisites.** Use the Phase 1A `ValidationCase` and the Phase 1B
  and 1C controls. The offline comparator already accepts case-specific
  schema and rows. Extend the live readers and case selection, which
  currently depend on `standard_types`, while preserving the existing
  fixture helper and default validator behavior.
  [Fixture](scripts/create_test_fixture.py) · [Validator](scripts/validate_migration.py)
- **Acceptance.** Verify the source schema and stored rows against the
  fixture specification before using them for comparisons. Make live
  reads case-specific and read-only. Offline passing and seeded failing
  cases must distinguish overflow or wraparound, precision or scale loss,
  floating-point discrepancies, and missing or duplicate rows. Keep
  integers and decimals exact and diagnostics free of credentials and raw
  payloads. The existing standard-fixture tests must still pass.
- **Stop.** Pause before live transfer if the fixture differs from its
  definition, a reader can lose precision, or the validator accepts a
  seeded discrepancy.

The approved architectural revision uses one fresh-only InnoDB
`CREATE TABLE ... SELECT` per registered numeric fixture in MySQL
`migration_test`. For these eight fixtures only, mandatory independent
post-commit verification replaces pre-commit stored-value checking. A
fixture qualifies after confirmed creation, zero statement diagnostics,
and exact read-only schema and stored-row verification. Revalidate the
source immediately before migration and require the recorded creation
qualification. The numeric loader refuses existing objects. Any
separately reviewed existing-table write remains subject to the trigger
visibility gate.

Stop on unsafe session settings, name collisions, uncertain execution
outcomes, diagnostic conditions, or a definition or value mismatch.
Retain committed tables that fail qualification for investigation.

**Complete.** All eight MySQL create statements returned zero diagnostics
with no creation retries. Independent verification matched all 21 stored
rows to the fixture definitions. SQL Server returned all 24 probe values
through the native and validator readback paths across the six tested
types. All 70 offline tests passed, including the original 25 and the
exact 138-check `standard_types` v1 control.

The next eligible task after approval is the Phase 2B integer Wizard
baseline. Revalidate the retained source before migration. Numeric
Connector/NET and SSIS transfer behavior, landed destination schemas
and values, and actual rejection outcomes remain open in 2B–2D.
[Phase 2A closeout](test_results.md#phase-2a-closeout)

### Phase 2B — Signed and unsigned integer boundaries

- **Prerequisites.** 2A integer fixture and validator checks pass. Review
  the numeric Wizard baseline and provider and SSIS metadata before
  evaluating alternate mappings.
- **Objective.** Test signed minima and maxima and unsigned zero and
  maxima for `TINYINT`, `SMALLINT`, `MEDIUMINT`, `INT` and `BIGINT`.
  Include values below, at and above each corresponding signed maximum,
  with explicit `2^31−1`/`2^31`, `2^63−1`/`2^63` and `2^64−1` cases. Evaluate
  SQL Server `decimal(20,0)` as a candidate for `BIGINT UNSIGNED`.
  [MySQL integer ranges](https://dev.mysql.com/doc/refman/8.0/en/integer-types.html)
- **Acceptance.** Verify exact row IDs, values, target type and range
  for representable cases. For a decimal target, also verify its declared
  precision and scale. A value outside the selected target range
  needs an observed controlled rejection or a separately reviewed exact
  representation. Record whether any overflow originates at the source,
  provider, pipeline, destination or validation readback.
- **Stop.** Isolate unexplained overflow, wraparound or sign change
  before proposing a correction or requesting another launch.

### Phase 2C — Decimal precision and scale limitations

- **Prerequisites.** 2A decimal fixture and validator checks pass, with
  exact source and destination readback for the precision under test.
- **Objective.** Use the `DECIMAL(15,4)` control, positive and negative
  values at and across 38 significant digits, a 65-digit MySQL case,
  and the smallest nonzero value at a declared scale. Exercise overall
  precision and fractional scale as distinct boundaries. Capture provider
  identifier `246` when observed. SQL Server `decimal` supports up to
  38 digits of precision. The usable precision through Connector/NET,
  SSIS and the validator must be established by the trial.
  [MySQL decimal limits](https://dev.mysql.com/doc/refman/8.0/en/precision-math-decimal-characteristics.html) · [SQL Server precision limits](https://learn.microsoft.com/en-us/sql/t-sql/data-types/precision-scale-and-length-transact-sql?view=sql-server-ver16)
- **Acceptance.** Verify exact decimal values, declared precision and
  scale for representable cases. Observe deliberate rejection of values
  outside the selected representation or evaluate a separately reviewed
  exact representation with its own acceptance criteria.
- **Stop.** Isolate unexplained rounding, truncation, scale loss or
  overflow before changing mappings. A readback that loses digits cannot
  establish a passing transfer.

### Phase 2D — Floating-point values and extremes

- **Prerequisites.** 2A floating-point fixture and validator checks pass.
  Define a tolerance for each target type before the live comparison.
- **Objective.** Check MySQL `FLOAT` to SQL Server `REAL` and MySQL
  `DOUBLE` to `FLOAT(53)` using zero, small normal values and large finite
  magnitudes. Use the verified stored source values as the reference.
  [Verified sample mappings](README.md#verified-destination-data-type-mappings) · [SQL Server float and real](https://learn.microsoft.com/en-us/sql/t-sql/data-types/float-and-real-transact-sql?view=sql-server-ver16)
- **Acceptance.** Verify the intended target width and finite values
  within the declared tolerance. Preserve zero and detect unexpected
  nonzero-to-zero conversion, overflow and precision loss. Report the
  comparison rule and the observed error for boundary cases.
- **Stop.** Isolate unexplained underflow, overflow, non-finite output
  or an out-of-tolerance result before changing mappings or tolerances.

### Phase 2E — Regression testing and closeout

- **Prerequisites.** Record the disposition of each planned case in
  2B–2D, including reproduced failures, unsupported mappings and any
  deferred cases with the evidence or approval needed to reopen them.
- **Objective.** Rerun the offline suite and the affected numeric
  regressions, including signed minima and maxima, provider identifier
  `246`, and confirmed coercions. Recheck the 138-check
  `standard_types` v1 control using the retained Phase 1C destination
  when authorized for read-only validation. Any replay or regression
  transfer requires a fresh target and its own reviewed binding,
  preflight and execution approval.
- **Acceptance.** Deliver a range and precision matrix with the fixture
  revision, tested bounds, expected and observed schema and values,
  tolerances, supported and unsupported mappings, and the stage of any
  verified failure. Record versions, approvals, launch counts and retained
  target state. Reconcile the README, test results and roadmap using the
  [closeout requirements](#closeout-and-resumption).
- **Stop.** Leave closeout open if a required regression fails or a
  claimed supported case has unexplained rounding, wraparound or overflow.
  Record blocked or untested cases with their restart conditions.

## Phase 3

Validate SQL NULL, empty text and binary values, fixed-width padding, Unicode, and binary payload boundaries. Include trailing spaces, combining characters, and supplementary characters in `CHAR(10)` and `VARCHAR(100)`. Choose cases that fit the source character count but exceed the same number of target UTF-16 code units. Use payloads around 255/256 and 65,535/65,536 bytes in suitable adjacent text and BLOB types. [SQL Server collation and Unicode support](https://learn.microsoft.com/en-us/sql/relational-databases/collations/collation-and-unicode-support/)

- Capture target collation, SSIS width metadata, and destination definitions. Verify NULL and empty distinctions, exact variable-width text, byte-for-byte binary values, and the agreed fixed-width padding rule.
- Automate value, length, and digest checks, with direct byte comparison for the bounded binary fixture. Regress the standard text and binary samples and provider identifiers `752` and `753`. Deliver a width, padding, and NULL behavior matrix with explicit tested limits. Stop on truncation or conflation and leave larger payload coverage unverified beyond the small fixtures.
- Apply the execution approval rule and obtain any specific installed mapping-file approval needed for a correction.

## Phase 4

Extend the UTC and wall-clock contracts to fractional scales `0`, `3`, and `6`, fractions such as `.000001` and `.999999`, leap day, midnight rollover, and values near the MySQL `TIMESTAMP` endpoints. Compare UTC and a non-UTC source session. Where existing named zone data permits, include two UTC instants that share a local time at a DST transition. Verify the actual SSIS source session. [MySQL temporal ranges and timezone behavior](https://dev.mysql.com/doc/refman/8.0/en/datetime.html)

- Automate a repository-local correction of an interactively generated package copy. Review changes to source, error output, and destination metadata. Constrain the edits to the intended temporal columns and UTC projection. Require exact fractions, correct UTC instants, and preserved `DATETIME` wall time. Regress the known precision-loss and timezone-shift controls.
- Deliver the transformation, offline package diff, and session/scale matrix. Stop on unexpected package structure or an unverified source-session setting. Defer named-zone cases when the existing environment cannot exercise them. Obtain fresh execution approval for each corrected package and destination.

## Phase 5

Migrate schema objects using a small parent/child pair. Cover primary and unique keys, composite keys, nullable foreign keys, indexes, defaults, checks, and `AUTO_INCREMENT`/identity behavior. Include gapped IDs, omitted versus explicit default values, and isolated duplicate, orphan, and check-violation probes.

- Use verified scalar mappings for the fixture. Evaluate a reviewed SSIS transfer for each fresh table followed by reviewed SQL Server DDL in dependency order. Assess identity preservation separately, given the current runner's newly created target requirement. Use authorized test objects and the existing account.
- Automate catalog inventory, DDL comparisons, dependency ordering, and enforcement checks. Require matching row IDs and joins, correct key and index metadata, expected constraint rejections and default behavior, and the agreed next identity value. Regress both valid loads and negative probes.
- Deliver a schema support matrix, reviewed DDL, and a recovery note for partial application. Stop before dependent DDL if a prerequisite fails. Apply execution approval for each table package and confirm the DDL and negative probes are in scope. Stop if existing privileges are insufficient. Changes to database permissions remain outside project scope.

## Phase 6

Add specialized formats in separate cases. Start with JSON and BIT/BOOLEAN, then choose cases for ENUM/SET, signed `TIME`, and spatial values. Use nested JSON, ordered arrays, JSON `null` versus SQL NULL, and an exact large number. For bit and Boolean-style columns include the high bit and a source value outside `0`/`1`. For ENUM/SET include labels, empty selections, and multiple selections. Use negative durations, `24:00:00`, and `±838:59:59`. Use a point and a polygon with explicit spatial reference IDs. [Current JSON mapping](MySqlToMSSql.xml) · [MySQL temporal syntax](https://dev.mysql.com/doc/refman/8.0/en/date-and-time-type-syntax.html) · [SQL Server time range](https://learn.microsoft.com/en-us/sql/t-sql/data-types/time-transact-sql?view=sql-server-ver16)

- Test direct Wizard behavior first. Consider explicit source projections where direct mappings fail. Require semantic JSON equality with exact numbers and array order, exact bit patterns and labels, signed duration precision, and the agreed spatial type, coordinates, and SRID.
- Automate case-specific comparisons and preserve a focused regression for each confirmed correction. Deliver a decision per type, tagging direct mappings and projection-based representations separately and marking unsupported outcomes. Stop a case when no acceptable representation is agreed. Apply execution approval and obtain separate approval for any installed mapping change.

## Phase 7

Qualify alternate environments and automate handoffs. Use x64 ManagedDTS 160 as the control. Change one already available Wizard, runtime, or provider version at a time. Pair the standard fixture with one sensitive verified case from an earlier phase, such as a wide unsigned integer or an exact six-digit UTC timestamp. Preserve the unsuccessful SSMS-local SSIS 170 programmatic load in the compatibility history. [Environment limits](.agents/skills/migration-testing/references/environment.md#compatibility-limits)

- Automate version capture, reviewable package checks, and result collection. Keep interactive Wizard generation and user execution approval in the workflow. Use bounded negative cases for hash mismatch, wrong destination, and existing targets. Verify expected refusal and inspect any partial destination before retrying an approved execution.
- Deliver a versioned compatibility matrix and a handoff procedure. Mark combinations verified only after schema and value checks pass. Stop if required tooling is unavailable or the case depends on a prohibited configuration change. Apply the execution and installed-resource approval rules for each relevant case.

## Closeout and resumption

Record the following for each completed or stopped phase:

- Phase status, case IDs, which dependencies are satisfied, blockers, and the next eligible task.
- Fixture definition and revision, expected schema and values, tool and mapping versions, and references or hashes for the code and artifacts used.
- For live work, the reviewed package filename and SHA-256, exact target, approval reference and remaining launches, and observed target state.
- Diagnostic ledger, sanitized execution and validation results, exercised regression cases, and any unresolved or deferred coverage.

At phase closeout, reconcile the README and test results with verified implementation and evidence, preserve historical records, and update the status table and restart point here. On resumption, confirm the recorded artifacts and available approvals before acting. An authorized read-only check can validate a retained target's contents. Replay needs a fresh target, a reviewed package binding, and explicit launch approval. [Project documentation rules](AGENTS.md#documentation)
