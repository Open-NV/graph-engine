# ADR 0003 Content-addressed cache and proposed locks

Status: accepted for the cache/lock increment; supersedes ADR 0002's temporary
refusal of locked validation.

Cache individual verified file bytes by SHA-256, deduplicating shared content.
Freeze the portable closure and module provenance in a strict, bounded lock.
Reuse composition validation through a cached Reader rather than implementing a
second semantic loader. Locked reads discover no installed packages and have no
network or draft fallback. Local authored files must still match the accepted lock.

Publish read-only cache entries and proposed locks exclusively; do not replace
existing entries or accepted locks. A proposal failure can leave reusable cache
entries. The maintainer accepts proposals through source control/filesystem actions.
No package install hook writes user workspaces. Integrity verification does not
authenticate a package publisher or original wheel.

Require exact engine-version agreement initially. Compatible cross-engine replay
needs separately specified migration/evidence rules. Successful locked composition
is not executable IR or release evidence. Storage paths are caller-owned, with
symlinks/reparse points rejected; hostile concurrent ancestor replacement is not
supported. Directory-wide crash durability and archive import/export are future
capabilities; incomplete/missing entries fail rather than trigger recovery writes.
