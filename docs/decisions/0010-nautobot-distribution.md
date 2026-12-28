# ADR 0010 Separate model distribution

Accepted for the evaluation alpha. One repository and CI gate test the engine
and the independently versioned data wheel from packs/nautobot together.
The data wheel depends on the engine. The engine has no mandatory Nautobot,
Django or model dependency. A fixed template path and distribution file manifest
allow offline initialization without importing pack code. An explicit upgrade
replays the accepted cache to check old semantics, allowing a prior resolver
version only during migration. Normal replay still requires the exact version.
Staging and backups protect local extensions. See [workspace operations](../nautobot-pack.md).

An explicit maintainer instruction can authorize a release through both
advisory reviews, CI, main-only dispatch, checked release assets and trusted
publishing. No additional personal comment or deployment review is required.
