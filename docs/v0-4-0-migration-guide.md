# Migration guide: v0.3.0 to v0.4.0

## Who should read this

Consumers that enabled a backend feature and relied on it also enabling
`diesel-async`, or that named the implicit `diesel-async` feature directly.
Backend features no longer activate the optional asynchronous stack; only the
`async` feature does. Consumers that never used `diesel_async` connections need
no change, because the default backend set is unchanged.

The rationale and rejected alternatives are in
[ADR 0004](adrs/adr-0004-independent-diesel-backend-features.md).

## Impact at a glance

| Priority    | Area                        | What to do                                   |
| ----------- | --------------------------- | -------------------------------------------- |
| Required    | Async connections           | Add `async` alongside the backend feature.   |
| Required    | `diesel-async` feature name | Remove it; use `async` instead.              |
| Recommended | Single-backend consumers    | Disable default features and pick a backend. |

_Table 1: Obligations when moving from v0.3.0 to v0.4.0._

## 1. Add `async` where asynchronous connections are used

### Before

```toml
[dependencies]
diesel-cte-ext = { version = "0.3", features = ["postgres"] }
```

### After

```toml
[dependencies.diesel-cte-ext]
git = "https://github.com/leynos/diesel-cte-ext"
rev = "f5ed01e98e9fd508ba761444a12ee70ebf5aec9c"
features = ["postgres", "async"]
```

## 2. Replace the implicit `diesel-async` feature

### Before

```toml
[dependencies]
diesel-cte-ext = { version = "0.3", features = ["postgres", "diesel-async"] }
```

### After

```toml
[dependencies.diesel-cte-ext]
git = "https://github.com/leynos/diesel-cte-ext"
rev = "f5ed01e98e9fd508ba761444a12ee70ebf5aec9c"
features = ["postgres", "async"]
```

## 3. Optionally select a single backend

Consumers that use only one backend can stop compiling the other. Until a
release contains this change, depend on the repository and pin a revision you
validated; then swap the Git source for the version requirement below.

### Before

```toml
[dependencies]
diesel-cte-ext = { version = "0.3" }
```

### After

```toml
[dependencies.diesel-cte-ext]
git = "https://github.com/leynos/diesel-cte-ext"
rev = "f5ed01e98e9fd508ba761444a12ee70ebf5aec9c"
default-features = false
features = ["postgres"]
```

## What does not need to change

Synchronous `RecursiveCTEExt` implementations for `PgConnection` and
`SqliteConnection` are unchanged. The default feature set remains
`["sqlite", "postgres"]`, so existing consumers keep both synchronous backends.
The declared Rust 1.86 minimum supported Rust version does not move.

## Migration checklist

- [ ] Add `async` to every dependency that opens `diesel_async` connections.
- [ ] Replace any `diesel-async` feature name with `async`.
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
