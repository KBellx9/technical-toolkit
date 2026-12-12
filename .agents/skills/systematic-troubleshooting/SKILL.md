---
name: systematic-troubleshooting
description: Investigate reproducible or intermittent discrepancies in systems, workflows, and data. Use when diagnosing a failed operation, choosing an isolated test, deciding whether a retry is justified, or verifying a correction.
---

# Systematic troubleshooting

Apply the user's scope, applicable AGENTS.md instructions, project procedures,
and tool restrictions. Use the relevant domain skill for execution and
validation. Obtain any required approvals before acting. Follow project
counting definitions where specified and track every applicable limit. If an
ambiguity affects whether another operation is permitted, use the more
restrictive reasonable interpretation until it is resolved.

## Define the discrepancy and preserve the baseline

Record the expected and observed outcomes, the source of the expectation,
and the conditions under which the discrepancy occurred. Quantify it with
the relevant units, counts, tolerances, error codes, or timing. For
intermittent failures, record the number of failures and observations when
known. Label an unverified expectation or suspected cause as such.

Identify the last verified known-good state and preserve its inputs,
configuration, artifacts, and results as applicable. Keep the failing
case available for comparison. Use an isolated copy or fresh target for
changes where practical and authorized. If no known-good baseline exists,
record that gap and capture the current behavior before changing it.

## Count work consistently

| Term | Definition |
| --- | --- |
| Attempt | One requested launch or invocation of a tracked operation. Count it when requested, even if it fails during startup or preflight. Separately requested stages each count at their applicable scope. |
| Retry | A subsequent attempt to perform the same substantive operation after a failed attempt. The initial attempt counts toward attempt limits. Later attempts count toward both applicable attempt and retry limits. Renaming the operation, changing tools, or making a minor input change leaves the retry count intact. |
| Diagnostic test | A bounded check designed to produce evidence that supports or eliminates a hypothesis. It can use existing evidence or involve an authorized active probe. An active probe counts as an attempt at its applicable scope. |
| Testing iteration | One planned trial and review of its outcome. Setup, preflight, execution, and validation can belong to one iteration when they evaluate the same trial. A new trial counts as a new iteration, even when it repeats the same conditions. Count trials that stop early. Reviewing evidence already collected uses no additional iteration. |

A limit of three retries permits at most four attempts, including the
initial attempt, unless a stricter applicable limit is specified. Carry
counts forward across tools and mode changes within the same task.

Maintain a concise diagnostic ledger throughout troubleshooting. Record the
operation, attempt number, retry number, iteration number, hypothesis,
expected outcome, observed outcome, and disposition. Record the hypothesis
and expectation before acting, then update the entry with the result and
disposition. Use retry number `0` for the initial attempt. For review of
existing evidence, reference the relevant prior entry or mark the counters
as not applicable so the review leaves the counts unchanged.

## Diagnose before making a correction

1. State distinct hypotheses that can explain the measured discrepancy. For
   each, identify an observation that would support it and one that would
   rule it out under the test conditions.
2. Prefer existing evidence that can distinguish the hypotheses. When an
   active test is needed, use the smallest authorized probe that isolates
   the suspected variable. Hold relevant inputs and conditions constant,
   use a control where practical, and state the expected outcomes before
   running the test.
3. Record whether each result supports, rules out, or leaves the hypothesis
   inconclusive. Keep diagnostic interventions isolated and restore test
   state where appropriate and authorized. Decide whether to remediate
   after reviewing the evidence.

Before correcting a failing assertion, establish the root cause and verify
the expected result using evidence independent of the failing observation.
Correct the assertion to match the stated requirement and preserve the
acceptance criteria. A passing result alone cannot justify weakening them.

## Gate retries and stop repeated failures

Before repeating a failed operation, record new evidence or a materially
different hypothesis. Explain what the next attempt will distinguish or why
it should behave differently. Check for partial effects from the previous
attempt and confirm that another launch is authorized, safe, and within
every applicable limit.

When a second attempt produces the same material failure and adds no
evidence that distinguishes hypotheses, switch the affected operation to
diagnostic-only mode. Suspend further launches of that operation and
remediation of the affected path. Review existing evidence and use other
authorized isolated checks to gather new evidence. Entering or leaving
diagnostic-only mode leaves all attempt, retry, and testing iteration limits
and counts in force. Charge active checks to the same applicable budgets.
Resume only when diagnostic evidence supports a revised trial and all
permissions and budgets still allow it. Reaching a limit ends the work
governed by that limit.

## Verify the correction and record what remains

Apply the smallest authorized correction supported by the evidence.
Recheck the original discrepancy against its stated acceptance criteria,
then verify relevant known-good behavior. Where practical, turn the
confirmed defect and correction into a regression test that detects the
original failure and passes with the correction. Use existing test
mechanisms and preserve the smallest representative case.

Record the discrepancy, evidence, actions and counts, verification results,
and any unresolved issue. For unresolved work, identify the evidence,
permission, or remaining budget needed to proceed. Continue authorized
independent work when it neither depends on the unresolved result nor
risks disturbing the affected state, and when the applicable limits allow it.
