# Migration guide: v0.3.0 to v0.4.0-beta1

## Who should read this

Consumers that enabled a backend feature and relied on it also enabling
`diesel-async`, or use Diesel 2.3 or Rust older than 1.88. Backend features no
longer activate the optional asynchronous stack; only the `async` feature does.
The dependency lines move to Diesel 2.4 and `diesel-async` 0.10, and the
declared MSRV moves to Rust 1.88 so fresh synchronous Diesel 2.4 consumers
resolve. Synchronous consumers that never relied on the removed feature
behaviour need no feature change, but must use Diesel 2.4 and Rust 1.88 or
newer.

The rationale and rejected alternatives are in
[ADR 0004](adrs/adr-0004-independent-diesel-backend-features.md) and
[ADR 0006](adrs/adr-0006-diesel-2-4-and-diesel-async-0-10.md).

Once the beta is available, use `=0.4.0-beta1` for the migration trial. Cargo
excludes prereleases from the stable `0.4` requirement. Regenerate the consumer
lockfile and inspect the normal dependency tree for the selected backend. A
synchronous consumer should resolve Diesel 2.4 without `diesel-async`. The
packaged consumers with Diesel 2.4.1 resolved `libsqlite3-sys` 0.39.1 for
bundled SQLite and 0.40.0 for system SQLite.

## Impact at a glance

| Priority    | Area                       | What to do                                        |
| ----------- | -------------------------- | ------------------------------------------------- |
| Required    | Async connections          | Add `async` alongside the backend feature.        |
| Required    | Dependencies and toolchain | Use Diesel 2.4, diesel-async 0.10, and Rust 1.88. |
| Recommended | Single-backend consumers   | Disable default features and pick a backend.      |

_Table 1: Obligations when moving from v0.3.0 to v0.4.0-beta1._

## 1. Enable the extension's asynchronous implementations

In v0.3.0, backend selection activated the optional dependency through strong
feature forwarding. The extension's async implementations still required
`async`. The following change enables those implementations explicitly.

### Before

<!-- tested-example: migration-before-async -->
```toml
[dependencies]
diesel-cte-ext = { version = "0.3", features = ["postgres"] }
```

### After

<!-- tested-example: migration-after-async -->
```toml
[dependencies.diesel-cte-ext]
version = "=0.4.0-beta1"
features = ["postgres", "async"]
```

## 2. Keep an existing async configuration

Both versions expose `async` and use `dep:diesel-async`, which suppresses
Cargo's implicit feature for that dependency. A consumer already using `async`
with the default backends can keep its feature list.

### Before

<!-- tested-example: migration-before-feature -->
```toml
[dependencies]
diesel-cte-ext = { version = "0.3", features = ["async"] }
```

### After

<!-- tested-example: migration-after-feature -->
```toml
[dependencies.diesel-cte-ext]
version = "=0.4.0-beta1"
features = ["async"]
```

## 3. Optionally select a single backend

Consumers that use only one backend can stop compiling the other. The
v0.4.0-beta1 release adds this selection; before it is published, pin a
validated revision of the release candidate, then use the version requirement
below.

### Before

<!-- tested-example: migration-before-backend -->
```toml
[dependencies]
diesel-cte-ext = { version = "0.3" }
```

### After

<!-- tested-example: migration-after-backend -->
```toml
[dependencies.diesel-cte-ext]
version = "=0.4.0-beta1"
default-features = false
features = ["postgres"]
```

## What does not need to change

Synchronous `RecursiveCTEExt` implementations for `PgConnection` and
`SqliteConnection` are unchanged. The default feature set remains
`["sqlite", "postgres"]`, so existing consumers keep both synchronous backends.
The CTE helper signatures remain available.

## Dependency and toolchain changes

- `diesel-cte-ext` now requires Diesel `2.4`; the previous resolution could use
  Diesel 2.3 through `diesel-async` 0.9. A synchronous consumer that requires
  Diesel `~2.4.0` can select it with either backend, and Diesel 2.4.1 requires
  `libsqlite3-sys` below 0.41.0 for SQLite.
- The `async` feature now uses `diesel-async` `0.10`. Async consumers must use
  a matching `diesel-async` 0.10 dependency when they name it directly.
- The beta declares Rust 1.88 as its MSRV because Diesel 2.4 and
  `diesel-async` 0.10 both require Rust 1.88. Cargo's `rust-version` applies to
  the whole package, including synchronous-only builds.
- `WithCte` and `WithRecursive` now implement Diesel 2.4's
  `RunQueryDslSupport` marker trait; execution through synchronous and
  asynchronous Diesel traits continues to work without source changes.

See [ADR 0006](adrs/adr-0006-diesel-2-4-and-diesel-async-0-10.md) for the full
decision.

## Migration checklist

- [ ] Add `async` to every dependency that opens `diesel_async` connections.
- [ ] Update Diesel to 2.4, `diesel-async` to 0.10, and the toolchain to Rust
      1.88 or newer.
- [ ] Run the build and confirm the expected backend crates are present.
- [ ] If only one backend is needed, disable default features and select it.

## Common errors and fixes

- **Error:** `error[E0433]: failed to resolve: use of undeclared crate or
  module 'diesel_async'`
  - **Fix:** Enabling `diesel-cte-ext`'s `async` feature does not make
    `diesel_async` importable by itself; it activates the dependency for the
    crate's own async implementations. Declare `diesel-async` as a direct
    dependency in your manifest and keep `async` enabled on `diesel-cte-ext`.
- **Error:** `error: package 'diesel-cte-ext' does not have the feature
  'diesel-async'`
  - **Fix:** Replace `diesel-async` with `async` in the feature list.
- **Error:** Cargo fails to select a version for a `diesel = "~2.4.0"`
  requirement, or rejects the package's `rust-version` of 1.88
  - **Fix:** Upgrade to `diesel-cte-ext` 0.4.0-beta1 (or the validated
    revision) and
    use Rust 1.88 or newer; Diesel 2.4 and diesel-async 0.10 require it.
- **Error:** an async build reports `AsyncPgConnection` or
  `SyncConnectionWrapper` missing after the upgrade
  - **Fix:** Upgrade the direct `diesel-async` dependency to 0.10 and keep the
    `async` feature alongside the backend feature.
