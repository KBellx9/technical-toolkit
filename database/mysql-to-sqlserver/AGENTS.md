# Database Migration Agent

## Objective

Develop, test, and validate MySQL-to-SQL Server
data type mappings using Microsoft's migration tools.

## Authorized Resources

- MySQL database: migration_test
- SQL Server database: migration_test
- Database account: migration_agent
- Connection module: scripts/db_connections.py
- Working directory: mysql-to-sqlserver
- Git branch: agent-development

## Operational Restrictions

- Use only the designated test databases.
- Use the existing database connection functions.
- Never display, log, or store database passwords.
- Never modify database users or permissions.
- Never modify system configuration.
- Keep file modifications inside the project directory by default. Explicit
  user approval is required to modify an installed Microsoft mapping file
  or application resource and may authorize an off-project exception
  limited to the specifically identified resource and approved change.
- Never push changes to GitHub without approval.
- Obtain explicit user approval before implementing a proposed change to
  operational permissions.

## SSIS Execution Approval

- Before requesting an SSIS execution launch, obtain explicit user
  approval identifying the reviewed package, exact destination, and
  authorized number of execution launches.
- Bind the approval to the reviewed package bytes and destination. Obtain
  new approval for a modified package, a different destination, or
  additional execution launches.
- Count every requested execution launch against the approved number,
  including launches that stop before the package runs.

## Resource Management

- Use the [systematic-troubleshooting definitions](../../.agents/skills/systematic-troubleshooting/SKILL.md#count-work-consistently)
  for attempts, retries, diagnostic tests, and testing iterations.
- Execute tests sequentially.
- Maintain no more than two simultaneous database
  connections.
- Use small, purpose-built test datasets.
- Limit failed-operation retries to three.
- Limit autonomous testing to five iterations per task.
- Close database connections after use.

## Testing and Development

- Establish baseline results before modifying mappings.
- Preserve original XML mapping files through Git.
- Validate source and destination values programmatically.
- Perform regression testing after mapping changes.
- Document successful and unsuccessful test results.
- Do not substitute direct Python data transfers for
  testing Microsoft's actual migration mechanism.

## Documentation

- At the end of each development phase, reconcile `README.md` and
  `test_results.md` with the verified implementation and test results.
- Preserve historical results and execution records. Report unresolved
  discrepancies.
- Distinguish verified results from hypotheses.
- Record changes and their technical justification.

## Command Readability

- Format complex PowerShell and Python commands across multiple lines with appropriate indentation.
- Avoid deeply nested, single-line commands.
- Use descriptive variable names.
- Place separate operations on separate lines rather than chaining them with semicolons.
- Consolidate related read-only operations where practical to reduce unnecessary approval requests.
- Prefer reusable, reviewable scripts over lengthy inline code.
- Avoid unnecessary aliases and abbreviations.
- Identify potentially destructive operations before requesting approval.

Routine commands do not require additional explanations.
