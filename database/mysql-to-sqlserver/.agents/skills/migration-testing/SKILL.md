---
name: migration-testing
description: Baseline, diagnose, and regression-test this project's MySQL-to-SQL Server type mappings using the SQL Server Import and Export Wizard and SSIS. Use for migration test design, execution, package validation, and result review.
---

# Migration testing

Read the project `AGENTS.md` for authorization and `README.md` and `test_results.md` for the existing mapping behavior and coverage. Consult [the environment reference](references/environment.md) when selecting the Wizard, runtime, and providers. For planning or read-only requests, stop before running the Wizard, opening database connections, or creating test fixtures.

## Scope and approvals

- Follow the project [authorization rules and resource limits](../../../AGENTS.md).
- Use the existing functions in `scripts/db_connections.py` for Python
  fixture setup and validation. Release Python connections before the
  Wizard or SSIS runner connects. Keep passwords out of saved packages,
  command arguments, files, and logs. If unattended SSIS execution lacks
  an approved runtime authentication method, keep that step interactive
  or report the blocker.
- Before proposing broader access or administrator intervention, evaluate
  safe alternatives within existing authorization and grants. Where
  supported, consider atomic creation limited to fresh fixtures, with
  independent verification. Stop before writing to an existing object if
  its write safety cannot be established. Obtain explicit approval before
  changing an approved verification requirement or its timing.
- Apply the [systematic-troubleshooting definitions](../../../../../.agents/skills/systematic-troubleshooting/SKILL.md#count-work-consistently).
  Count each requested preflight or execution launch as a separate
  attempt. Preflight, execution, and validation can form one testing
  iteration when they evaluate the same planned trial. Report outstanding
  failures when a limit is reached.

## Workflow

1. Define authoritative source and destination expectations for schema,
   stable row IDs, and values before running the test. Use a uniquely
   named fixture table or an identified project-owned fixture with a
   small set of representative and boundary values relevant to the mapping.
2. Establish and record a baseline before changing any mappings. Generate and save a package interactively from the SSMS 21 Import and Export Wizard using Connector/NET and Microsoft OLE DB Driver for SQL Server. Confirm which mapping revision the Wizard uses. After an approved change to installed mappings, restart the Wizard and generate a fresh package so the new rules are exercised.
3. Save the baseline with `DontSaveSensitive`. Keep each correction in a separate package and use a fresh destination. Review and bind the package filename, SHA-256, and exact `dbo` destination in the allowlist. For the temporal cases, keep `DT_DBTIMESTAMP2` at scale 6 throughout the data flow, project MySQL `TIMESTAMP` to UTC, and preserve `DATETIME` wall-clock values.
4. Use `scripts/run_baseline_migration.ps1` with registered x64 ManagedDTS
   160. Run preflight, then request execution only within the
   [explicit user approval and launch limit](../../../AGENTS.md#ssis-execution-approval).
   Match the approval to the reviewed filename, SHA-256, and destination.
   The runner uses the existing Windows Credential Manager entries over a
   private pipe, verifies both connection managers and destination absence,
   and checks the reviewed package hash before and after.
5. Verify source and destination schema and data programmatically, each
   against its authoritative expectations. Check row counts and row IDs, column
   types, lengths, precision, scale, nullability, and values as applicable.
   Keep expected values and row IDs independent of observed rows. Include
   comparator regressions where both sides have the same incorrect values
   or row-set defects. Check binary values byte-for-byte, integers and decimals
   exactly, and temporal values at full declared fractional precision.
   Report floating-point comparison tolerance when relevant. A successful
   process exit is only an execution check.

   Reuse established exact-value serializers and parsers in permanent code,
   temporary diagnostics, and qualification probes. Before executing a live
   probe, round-trip each exact numeric parameter offline through the
   intended serializer and an exact parser.

   Establish expected precision, scale, and units independently before
   asserting on driver metadata. Distinguish binary precision from decimal
   digits and account for driver-specific reporting conventions. Consult
   the server catalog or provider documentation and, when needed, confirm
   the driver's representation with a separate minimal authorized typed
   projection. Check metadata and value fidelity separately.
6. During development, review the affected paths and run targeted tests
   for changed behavior and relevant baselines. Reuse qualification
   evidence that still applies. Repeat a previously passing live check
   only when a relevant change invalidates the evidence or the approved
   plan requires it.
   Record the mapping revision, tool and provider versions, fixture,
   expected and observed results, and failures in `test_results.md`. Label
   hypotheses and untested cases. At phase closeout, run the complete
   required offline regression suite and verify every named baseline control.
   Follow the project [documentation requirements](../../../AGENTS.md#documentation).
