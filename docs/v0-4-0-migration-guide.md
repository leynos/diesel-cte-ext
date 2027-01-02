# Migration guide: v0.3.0 to v0.4.0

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

Pin `=0.4.0` for the migration trial. Regenerate the consumer lockfile and
inspect the normal dependency tree for the selected backend. A synchronous
consumer should resolve Diesel 2.4 without `diesel-async`. Keep the regenerated
lockfile and the normal dependency tree as the record of the versions selected
in that consumer's environment.

## Impact at a glance

| Priority    | Area                       | What to do                                        |
| ----------- | -------------------------- | ------------------------------------------------- |
| Required    | Async connections          | Add `async` alongside the backend feature.        |
| Required    | Dependencies and toolchain | Use Diesel 2.4, diesel-async 0.10, and Rust 1.88. |
| Recommended | Single-backend consumers   | Disable default features and pick a backend.      |

_Table 1: Obligations when moving from v0.3.0 to v0.4.0._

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
version = "=0.4.0"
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
version = "=0.4.0"
features = ["async"]
```

## 3. Optionally select a single backend

Consumers that use only one backend can stop compiling the other. The v0.4.0
release adds this selection; use the version requirement below.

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
version = "=0.4.0"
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
- The release declares Rust 1.88 as its MSRV because Diesel 2.4 and
  `diesel-async` 0.10 both require Rust 1.88. Cargo's `rust-version` applies to
  the whole package, including synchronous-only builds.
- `WithCte` and `WithRecursive` now implement Diesel 2.4's
  `RunQueryDslSupport` marker trait; execution through synchronous and
  asynchronous Diesel traits continues to work without source changes.

See [ADR 0006](adrs/adr-0006-diesel-2-4-and-diesel-async-0-10.md) for the full
decision.

## SQLite linkage troubleshooting

Selecting the SQLite backend does not decide whether the build uses the bundled
SQLite copy or an installed system library. On non-Windows targets, the
`bundled` feature on `libsqlite3-sys` selects between them by default: without
`bundled`, the `libsqlite3-sys` build script probes `pkg-config` for a
sufficiently recent SQLite (3.45.3 or newer in the consulted configuration) and
links the system library; with `bundled`, it compiles its own SQLite copy. On
Windows, `bundled-windows` compiles the bundled copy even when `bundled` is
absent. If the probe fails, including when it finds only an older SQLite, the
build script falls back to a direct linker request, so the probe does not
guarantee that the linked library meets the 3.45.3 minimum. Explicit overrides
take precedence over these defaults: `LIBSQLITE3_SYS_USE_PKG_CONFIG=1` selects
the external-library path even when `bundled` is enabled, and enabling
`sqlcipher` with `bundled` or `bundled-windows` without `bundled-sqlcipher`
selects external SQLCipher rather than a bundled SQLCipher build. With Diesel
2.4.1 and `libsqlite3-sys` 0.40.0, Diesel enables `bundled_bindings` regardless
of which SQLite source is linked. Inspect
`cargo tree -e features -i libsqlite3-sys` and the generated `Cargo.lock` to
see the declared features, and treat the build-script output and resulting
linkage as authoritative when any override is set. Selecting `libsqlite3-sys`
0.40.0 alone does not change the SQLite source.

Explicit static-archive selection is more configuration-dependent than the
Cargo feature list suggests. On the host and toolchain where this was
investigated, setting `SQLITE3_LIB_DIR` and `SQLITE3_STATIC=1` was not
sufficient on its own: although `pkg-config` 0.3.32 read `SQLITE3_STATIC` and
passed `--static`, the probe still emitted a non-static
`cargo:rustc-link-lib=sqlite3` directive, which left the binary linked to the
system shared library. Adding `SQLITE3_NO_PKG_CONFIG=1` bypassed that probe and
let `libsqlite3-sys` use its fallback path, which emitted
`cargo:rustc-link-lib=static=sqlite3` for the archive under `SQLITE3_LIB_DIR`.
This is an observation about that host and configuration, not a universal rule
about `pkg-config` or `libsqlite3-sys`; verify the emitted directive on the
target build host rather than relying on a single variable in isolation. The
underlying library-selection precedence when `SQLITE3_LIB_DIR` is set is
tracked by rusqlite issue #510[^1] and pull request #2057[^2].

To verify which library the finished binary actually uses, run `ldd` (or
`readelf -d`) on the downstream executable and confirm whether `libsqlite3.so`
is a runtime dependency, and inspect the verbose build-script output for the
final `rustc-link-lib` directive. `pkg-config --modversion sqlite3` reports
only what the probe found, and the `sqlite3` command-line shell's version says
nothing about the library linked into the downstream binary.

Consider the advisory scope when choosing between linkage paths.
RUSTSEC-2026-0459[^3] concerns the bundled SQLite copy shipped inside
`libsqlite3-sys` before 0.39.0; selecting a patched `libsqlite3-sys` 0.40.0
without `bundled` avoids that copy but does not establish that an independently
installed system SQLite is patched. The advisory also covers the
`bundled-sqlcipher` feature of `libsqlite3-sys` 0.39.0 and 0.39.1, which
depends on `sqlcipher-src =419.0.6`, a SQLCipher build on SQLite 3.53.4; check
the resolved `sqlcipher-src` version in `Cargo.lock` for a bundled SQLCipher
build (RUSTSEC-2026-0502[^4] fixes `sqlcipher-src` from 420.0.0). The advisory
references are the source for the fixed SQLite release and vulnerability
identifier; if an installed system SQLite library predates the fixed SQLite
release, the exposure is to the system library version, and updating it belongs
to the system distributor or consumer. `diesel-cte-ext` does not add a SQLite
linkage workaround or change native dependency features; configure SQLite
through the consumer manifest and build environment and patch the selected
library through its normal distribution channel.

[^1]: [rusqlite issue #510](https://github.com/rusqlite/rusqlite/issues/510)
[^2]: [rusqlite pull request #2057](https://github.com/rusqlite/rusqlite/pull/2057)
[^3]: [RUSTSEC-2026-0459](https://rustsec.org/advisories/RUSTSEC-2026-0459.html)
[^4]: [RUSTSEC-2026-0502](https://rustsec.org/advisories/RUSTSEC-2026-0502.html)

## Migration checklist

- [ ] Add `async` to every dependency that opens `diesel_async` connections.
- [ ] Update Diesel to 2.4, `diesel-async` to 0.10, and the toolchain to Rust
      1.88 or newer.
- [ ] Run the build and confirm the expected backend crates are present.
- [ ] If only one backend is needed, disable default features and select it.
- [ ] If SQLite linkage matters for the deployment, verify whether the build is
      linked to system or bundled SQLite and select the intended library.

## Common errors and fixes

- **Error:** `error[E0433]: failed to resolve: use of undeclared crate or
  module 'diesel_async'`
  - **Fix:** Enabling `diesel-cte-ext`'s `async` feature does not make
    `diesel_async` importable by itself; it activates the dependency for the
    crate's own async implementations. Declare `diesel-async` as a direct
    dependency in the consumer manifest and keep `async` enabled on
    `diesel-cte-ext`.
- **Error:** `error: package 'diesel-cte-ext' does not have the feature
  'diesel-async'`
  - **Fix:** Replace `diesel-async` with `async` in the feature list.
- **Error:** Cargo fails to select a version for a `diesel = "~2.4.0"`
  requirement, or rejects the package's `rust-version` of 1.88
  - **Fix:** Upgrade to `diesel-cte-ext` 0.4.0 and use Rust 1.88 or newer;
    Diesel 2.4 and diesel-async 0.10 require it.
- **Error:** an async build reports `AsyncPgConnection` or
  `SyncConnectionWrapper` missing after the upgrade
  - **Fix:** Upgrade the direct `diesel-async` dependency to 0.10 and keep the
    `async` feature alongside the backend feature.
- **Symptom:** the binary links the system `libsqlite3.so` despite setting
  `SQLITE3_LIB_DIR` and `SQLITE3_STATIC=1`, or the linked SQLite library is
  unknown.
  - **Fix:** Verify the linkage with `ldd` or `readelf -d` and inspect the
    `rustc-link-lib` build-script output. On the host where this was
    investigated, adding `SQLITE3_NO_PKG_CONFIG=1` bypassed the `pkg-config`
    probe so the static archive under `SQLITE3_LIB_DIR` was selected. This is
    host/configuration-dependent; see
    [SQLite linkage troubleshooting](#sqlite-linkage-troubleshooting).
