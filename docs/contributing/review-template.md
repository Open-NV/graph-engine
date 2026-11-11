# Review report template

Use this format for both independent reviewer roles. A report must describe the
actual reviewed commit, including any limitations. These are advisory verdicts.

```text
Role: project-steward | technical-reviewer
Provider/tool:
Model: actual value, or unknown
Instruction version: role-file Git blob ID or commit
Base commit: exact SHA, or none for root commit
Head commit: exact SHA
Requirement/scope:
Verdict: pass | changes_requested | incomplete

Findings:
- ID and severity: critical | high | medium | low
- File and line:
- Trigger/evidence:
- Impact:
- Suggested correction:

Checks actually run:
Areas not reviewed / unresolved uncertainty:
Nonblocking suggestions:
```

Use “No findings” when appropriate. Critical/high findings block the project
policy recommendation until fixed or explicitly resolved by the maintainer.
Severity describes impact and likelihood, not how much code the fix requires.
For a medium finding, state whether it should block this change and why.

The writer appends a separate disposition for each finding: fixed (with commit),
rejected (with evidence), or deferred (with owner and tracked follow-up). The
writer must not rewrite the reviewer's original conclusion. Do not publish
credentials or confidential source data in a report.
