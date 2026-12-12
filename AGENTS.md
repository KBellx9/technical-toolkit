# Technical Toolkit Agent Instructions

## Independent review handoffs

When the user requests an execution candidate, proposed implementation, or
preparation of an operation for independent review, include the following in
the initial handoff:

- The complete readable source of any newly created script. For revisions to
  previously reviewed source, provide the complete implementation diff.
  Provide the full revised source when necessary for independent review.
- Verified SHA-256 fingerprints for the proposed execution candidate and
  any reused executable dependencies.
- Offline test results tied to the proposed revision, including outstanding
  uncertainties and any checks that remain unverified.
- A concise fingerprint-verifying launcher when appropriate. The launcher
  must verify the same bytes it executes.

Refer to unchanged, previously reviewed source by its name and fingerprint.
Stop after presenting the handoff when execution requires separate approval.
Existing project instructions and runtime authorization requirements apply.
