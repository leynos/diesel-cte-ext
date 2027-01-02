# Architectural decision record (ADR) 0008: Delegate prepared-statement cacheability to CTE fragments

## Status

Accepted on 2027-01-01. `WithCte` and `WithRecursive` keep a non-static query
identity, and `WithCte::walk_ast` leaves prepared-statement cacheability to its
constituent fragments instead of opting every statement out. Diesel 2.4 and
`diesel-async` 0.10 key non-static prepared statements by rendered SQL and bind
SQL types.

## Date

2027-01-01.

## Context and problem statement

`WithCte` and `WithRecursive` build SQL from runtime data that their Rust type
does not capture: the CTE name, the runtime column list, and, for recursive
CTEs, whether the recursive term uses `UNION ALL` or `UNION`. Reporting a
static query identity would let Diesel reuse a prepared statement prepared for
another name or projection under the same Rust type.

The v0.4.0-beta1 release fixed that risk by reporting
`HAS_STATIC_QUERY_ID = false`, but it also called `unsafe_to_cache_prepared()`
unconditionally from `WithCte::walk_ast`. That disables prepared-statement
caching for every non-recursive CTE, including fully typed queries whose
fragments are safe to cache. The original comment justified the blanket opt-out
with a claim that Diesel keys cached statements only by SQL text, which is not
accurate for the supported Diesel 2.4 line: its `StatementCacheKey::Sql`
contains both `sql` and `bind_types`.

Diesel's AST walk already propagates a cache opt-out from constituent
fragments. A fragment such as `SqlLiteral` from `diesel::dsl::sql` marks itself
unsafe to cache, so a `WithCte` containing it opts out without help from the
wrapper. The question is therefore whether the wrapper should add a second,
unconditional opt-out or trust the fragments and Diesel's dynamic key.

## Decision drivers

- Preserve the correctness guarantee that runtime CTE names and column lists
  never share a prepared statement across different rendered SQL.
- Restore normal prepared-statement caching for typed, cacheable fragments.
- Keep the public CTE API and feature surface unchanged.
- Rely on Diesel's documented cache contract rather than duplicating cache
  machinery in the extension.
- Keep raw-SQL fragments uncacheable when their constituent marks them unsafe.

## Requirements

### Functional requirements

- `WithCte` and `WithRecursive` must report `QueryId = ()` and
  `HAS_STATIC_QUERY_ID = false`.
- A cacheable typed `WithCte` query executed repeatedly on one connection must
  be inserted into Diesel's statement cache once and reused.
- Alternating runtime CTE column lists on the same connection must return the
  rows for the projection that was actually rendered.
- Two typed CTE queries that render identical SQL with distinct PostgreSQL bind
  SQL types must not reuse an incompatible prepared statement.
- A `WithCte` containing an uncacheable fragment must bypass the cache and
  still return correct rows.
- The behaviour must hold for synchronous SQLite and PostgreSQL connections
  and for `SyncConnectionWrapper<SqliteConnection>` and `AsyncPgConnection`.

### Technical requirements

- The extension must not implement a statement cache, a custom cache key, or
  process-wide cache state.
- Tests must observe Diesel's public `Instrumentation` API only and use real
  connections.
- The tests must discriminate against the beta1 blanket opt-out and against a
  static query identity implementation.

## Options considered

### Option A: Keep the blanket `unsafe_to_cache_prepared()` call

This preserves beta1 behaviour and cannot reintroduce a cache-key mismatch. It
also disables prepared-statement caching for every cacheable typed CTE,
contradicting the point of Diesel's dynamic cache key. Rejected because the
correctness risk belongs to the query identity and key, not to caching itself.

### Option B: Restore a static query identity

A static `QueryId` would let Diesel share a statement across runtime CTE names
or column lists that share a Rust type, returning rows from the wrong query.
Rejected because the runtime data is real and type-level identity cannot encode
it.

### Option C: Build an extension-owned SQL-only cache or key

A custom cache would need to reproduce Diesel's backend-specific bind metadata
and statement lifetime management. PostgreSQL's bind type metadata is precisely
what distinguishes otherwise identical rendered SQL, and SQLite already keys
non-static statements by SQL through Diesel. Rejected as duplicated, fragile
and unnecessary.

### Option D: Delegate cacheability to constituent fragments and Diesel's dynamic key

Remove the unconditional opt-out from `WithCte::walk_ast`, keep both CTE
builders non-static, and let Diesel 2.4's
`StatementCacheKey::Sql { sql, bind_types }` own caching. Raw-SQL fragments
continue to opt out through `AstPass::unsafe_to_cache_prepared()` propagation.
Chosen because it restores the normal cache without weakening the non-static
identity or adding extension-owned state.

## Decision outcome

- Keep `type QueryId = ()` and `const HAS_STATIC_QUERY_ID: bool = false` on
  `WithCte` and `WithRecursive`.
- Remove the unconditional `unsafe_to_cache_prepared()` call from
  `WithCte::walk_ast` and document the supported Diesel 2.4 / `diesel-async`
  0.10 statement-cache contract there.
- Leave cacheability to fragments so typed fragments cache normally and
  `SqlLiteral` or another uncacheable fragment still bypasses the cache.
- Cover cache reuse, alternating runtime column lists, identical SQL with
  distinct bind types, uncacheable fragments, asynchronous wrappers and bounded
  property sequences with Diesel instrumentation tests.
- Document the contract in the developer guide and the release notes.

## Consequences

- Cacheable typed `WithCte` queries use Diesel's prepared-statement cache again
  on SQLite and PostgreSQL, including through the asynchronous wrappers.
- Runtime CTE names and column lists remain safe because the query identity is
  non-static and Diesel keys the dynamic cache by rendered SQL and bind types.
- A fragment that marks itself unsafe to cache still disables caching for the
  whole statement; callers who use raw `sql::<T>()` fragments keep the old
  bypass behaviour.
- The extension remains free of cache state; future changes to Diesel's cache
  key contract must be rechecked against the integration tests.

## Architectural rationale

The wrapper should not own a policy that Diesel and its query fragments already
express. Keeping the builders non-static preserves the correctness boundary
introduced for runtime SQL, while removing the unconditional opt-out lets
Diesel's dynamic statement cache work as designed for the typed queries that
make up the extension's normal use.
