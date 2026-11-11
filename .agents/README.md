# Three contributor roles

These are versioned, provider-neutral instructions. They are not GitHub user
accounts, installed bots, or automatically running services. `roles.toml` is a
project registry, not a Codex configuration file. `AGENTS.md` routes a capable
coding assistant to the selected role.

| Role | Definition | Authority |
| --- | --- | --- |
| Primary writer | [primary-writer.md](primary-writer.md) | Implement authorized changes and resolve findings |
| Project steward | [project-steward.md](project-steward.md) | Review scope, maintainability, contribution policy, packaging, and documentation |
| Technical reviewer | [technical-reviewer.md](technical-reviewer.md) | Review correctness, security boundaries, tests, performance, and dead code |

The initial primary writer is Codex. Review providers are deliberately
unconfigured so the maintainer can choose tools/models independently. The same
provider can fill both reviewer roles in separate sessions; record that fact and
do not describe it as independent vendor assurance.

To use a role, supply its file, `AGENTS.md`, the requirement, exact base/head
commit IDs, and the diff to a separate assistant session. Use the report template
in `docs/contributing/review-template.md`. Do not supply another reviewer's
findings until both initial passes are complete.

See [review operation and identities](../docs/contributing/ai-review.md).
