# AI review operation and identities

The repository defines three roles: a primary writer and two reviewers. Each
reviewer gets a separate context with the same requirement, base commit, head
commit, diff, and relevant tests. The project steward examines contribution
quality and scope; the technical reviewer examines behavior and security.

## Current mode

Role prompts are stored in `.agents/` and routed by root `AGENTS.md`.
Automatic PR reviews are **not configured**. The role registry is ordinary
project metadata; it does not register an account or start an agent. Codex reads
repository instructions from `AGENTS.md`; other tools can be given those files
explicitly. [OpenAI repository instructions](https://learn.chatgpt.com/docs/agent-configuration/agents-md)

For a local review, record `git rev-parse HEAD` and the base SHA. For the initial
root commit, review the complete tracked tree and state that there is no parent.
Ask each reviewer to read its role and return the report template. Save local
reports under ignored `review-results/`, then attach sanitized results to the PR
when authorized. New code invalidates review of the changed portions.

Reviewers must record their actual provider/tool and model if known; otherwise
record it as unknown. Two role prompts using one model are separate perspectives,
not proof of statistical or provider independence. The primary writer records
finding dispositions. The human maintainer decides whether the change is ready.

## GitHub identity choices

| Choice | Accounts required | What GitHub records |
| --- | --- | --- |
| Local review sessions | Existing maintainer account only | Human-authored commits/PRs and explicitly attributed advisory reports |
| GitHub Actions review jobs | No new human users | Separately named check jobs; comments can use the Actions bot with restricted permissions |
| Dedicated GitHub App | An app installation, not a new personal account | App/bot attribution and app-issued check runs |
| Separate people or managed machine users | Distinct authorized accounts | Their own reviews, subject to GitHub permissions and policy |

The same GitHub user cannot provide independent approving reviews of their own
PR. Changing a comment's display label or adding an AI role name does not change
its GitHub identity. Native approval requirements and AI check requirements are
different controls. Do not require two human approvals while the repository has
only one human maintainer and expect role prompts to satisfy them.
[GitHub review rules](https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/reviewing-proposed-changes-in-a-pull-request)

## Later automation

Select providers/models, authorize private-code access, establish API billing or
existing tool access, and store any credentials as scoped GitHub environment or
repository secrets. Never share the maintainer's personal token/password between
reviewer services. A ChatGPT subscription is not assumed to supply API billing.

Prefer two named checks, `review/project-steward` and
`review/technical-reviewer`, once real runners exist. Only configure them as
required after verifying that both produce results for the exact PR head and
fail on missing/incomplete reviews. A job that merely checks a report file or
prints a prompt must not report an AI review as passed.

Run untrusted PR inspection without write credentials or publication secrets.
Use a separate trusted reporting job with minimal check/comment permission;
bind results to repository, base/head, prompt version, and actual runner.
GitHub Actions provides a scoped workflow token; limit its permissions per job.
[GitHub token permissions](https://docs.github.com/en/actions/tutorials/authenticate-with-github_token)

Keep approval/merge/release authority with the human maintainer. A GitHub App can
provide distinct automation identity, but whether a provider's review counts
toward a native approval rule must be verified for that integration. Prefer
explicit check gates rather than assuming bot comments are approvals.
