//! Core types modelling CTE queries.
//!
//! [`WithRecursive`] represents recursive CTEs and [`WithCte`] represents
//! non-recursive CTEs, both as raw query fragments. [`RecursiveBackend`] marks
//! Diesel backends that support recursive queries.

use std::collections::BTreeSet;

use diesel::{
    backend::Backend,
    query_builder::{AstPass, Query, QueryFragment, QueryId},
    result::{Error, QueryResult},
};

use crate::{
    columns::Columns,
    cte_search::{
        SearchColumnList, SearchColumnNames, SearchConfig, SearchStyle, supports_search_clause,
    },
};

macro_rules! impl_cte_traits {
    ($name:ident<$($gen:ident),*>, $body_ty:ident) => {
        impl<DB, Cols, $($gen),*> Query for $name<DB, Cols, $($gen),*>
        where
            DB: Backend,
            $body_ty: Query,
        {
            type SqlType = <$body_ty as Query>::SqlType;
        }

        // Diesel 2.4 and diesel-async 0.10 blanket-implement their
        // `RunQueryDsl` traits for types carrying this marker. Implementing
        // the marker grants both synchronous and asynchronous execution
        // without duplicating the extension traits.
        impl<DB, Cols, $($gen),*> diesel::query_dsl::RunQueryDslSupport
            for $name<DB, Cols, $($gen),*>
        where
            DB: Backend,
            Self: QueryFragment<DB> + QueryId + Query,
        {}
    };
}

fn push_identifiers<DB, Cols>(
    out: &mut AstPass<'_, '_, DB>,
    cols: &Columns<Cols>,
) -> QueryResult<()>
where
    DB: Backend,
{
    let ids = cols.names;
    if ids.is_empty() {
        return Ok(());
    }
    ensure_unique_columns(ids)?;
    out.push_sql(" (");
    push_identifier_list(out, ids)?;
    out.push_sql(")");
    Ok(())
}

fn push_identifier_list<DB: Backend>(
    out: &mut AstPass<'_, '_, DB>,
    ids: &[&str],
) -> QueryResult<()> {
    for (i, id) in ids.iter().enumerate() {
        if i > 0 {
            out.push_sql(", ");
        }
        out.push_identifier(id)?;
    }
    Ok(())
}

fn push_search_identifiers<DB>(
    out: &mut AstPass<'_, '_, DB>,
    names: SearchColumnNames,
) -> QueryResult<()>
where
    DB: Backend,
{
    match names {
        SearchColumnNames::Single(name) => out.push_identifier(name),
        SearchColumnNames::List(column_names) => {
            if column_names.is_empty() {
                return Err(Error::QueryBuilderError(
                    "recursive CTE SEARCH clauses require at least one search column".into(),
                ));
            }
            ensure_unique_columns(column_names)?;
            push_identifier_list(out, column_names)
        }
    }
}

fn ensure_unique_columns(names: &[&str]) -> QueryResult<()> {
    let mut seen = BTreeSet::new();
    for name in names {
        if !seen.insert(name) {
            return Err(Error::QueryBuilderError(
                format!("duplicate column name '{name}' in CTE").into(),
            ));
        }
    }
    Ok(())
}

/// Marker trait for backends that support `WITH RECURSIVE`.
pub trait RecursiveBackend: Backend {}

#[cfg(feature = "sqlite")]
impl RecursiveBackend for diesel::sqlite::Sqlite {}

#[cfg(feature = "postgres")]
impl RecursiveBackend for diesel::pg::Pg {}

/// Specifies how the seed and recursive step queries are combined in a
/// recursive CTE.
///
/// - `All` corresponds to `UNION ALL`, preserving duplicate rows between the
///   seed and step results.
/// - `Distinct` corresponds to `UNION`, which removes duplicate rows.
#[derive(Debug, Clone, Copy)]
pub enum UnionKind {
    /// Use `UNION ALL` between the seed and step queries.
    All,
    /// Use `UNION` between the seed and step queries (duplicates removed).
    Distinct,
}
impl UnionKind {
    /// Returns the SQL fragment used to combine the seed and recursive step of a
    /// recursive CTE.
    ///
    /// The returned string includes leading and trailing spaces so it can be
    /// concatenated directly into the generated SQL without adding extra
    /// separators.
    ///
    /// - `UnionKind::All` -> `" UNION ALL "` (preserves duplicate rows)
    /// - `UnionKind::Distinct` -> `" UNION "` (removes duplicate rows)
    const fn as_sql(self) -> &'static str {
        match self {
            Self::All => " UNION ALL ",
            Self::Distinct => " UNION ",
        }
    }
}

/// Representation of a recursive CTE query.
#[derive(Debug, Clone)]
pub struct WithRecursive<DB: Backend, Cols, Seed, Step, Body> {
    pub(crate) cte_name: &'static str,
    pub(crate) columns: Columns<Cols>,
    pub(crate) seed: Seed,
    pub(crate) step: Step,
    pub(crate) body: Body,
    pub(crate) union_kind: UnionKind,
    pub(crate) search_config: Option<SearchConfig>,
    pub(crate) _marker: std::marker::PhantomData<DB>,
}

impl<DB: Backend, Cols, Seed, Step, Body> WithRecursive<DB, Cols, Seed, Step, Body> {
    /// Specify recursive CTE search ordering for the `PostgreSQL` backend.
    ///
    /// `style` selects breadth-first or depth-first traversal.
    /// `search_columns` supplies the column or columns rendered after
    /// `SEARCH ... BY`, and `output_column` names the generated ordering column
    /// rendered after `SET`.
    ///
    /// The `PostgreSQL` backend is the only supported backend for
    /// `SEARCH ... BY ... SET`.
    /// Rendering or executing a searched recursive CTE on another backend fails
    /// with [`Error::QueryBuilderError`].
    #[must_use]
    pub fn with_search<SearchCols>(
        self,
        style: SearchStyle,
        search_columns: SearchCols,
        output_column: &'static str,
    ) -> Self
    where
        SearchCols: Into<SearchColumnList>,
    {
        Self {
            search_config: Some(SearchConfig {
                style,
                search_columns: search_columns.into(),
                output_column,
            }),
            ..self
        }
    }
}

impl<DB, Cols, Seed, Step, Body> QueryFragment<DB> for WithRecursive<DB, Cols, Seed, Step, Body>
where
    DB: Backend + 'static,
    Seed: QueryFragment<DB>,
    Step: QueryFragment<DB>,
    Body: QueryFragment<DB>,
{
    fn walk_ast<'b>(&'b self, mut out: AstPass<'_, 'b, DB>) -> QueryResult<()> {
        out.push_sql("WITH RECURSIVE ");
        out.push_identifier(self.cte_name)?;
        push_identifiers(&mut out, &self.columns)?;
        out.push_sql(" AS (");
        self.seed.walk_ast(out.reborrow())?;
        out.push_sql(self.union_kind.as_sql());
        self.step.walk_ast(out.reborrow())?;
        out.push_sql(") ");
        if let Some(SearchConfig {
            style,
            search_columns,
            output_column,
        }) = &self.search_config
        {
            if !supports_search_clause::<DB>() {
                return Err(Error::QueryBuilderError(
                    "recursive CTE SEARCH clauses are only supported by PostgreSQL".into(),
                ));
            }
            out.push_sql("SEARCH ");
            out.push_sql(style.as_str());
            out.push_sql(" BY ");
            push_search_identifiers(&mut out, search_columns.names())?;
            out.push_sql(" SET ");
            out.push_identifier(output_column)?;
            out.push_sql(" ");
        }
        self.body.walk_ast(out.reborrow())
    }
}

/// Representation of a non-recursive CTE query.
#[derive(Debug, Clone)]
pub struct WithCte<DB: Backend, Cols, Cte, Body> {
    pub(crate) cte_name: &'static str,
    pub(crate) columns: Columns<Cols>,
    pub(crate) cte: Cte,
    pub(crate) body: Body,
    pub(crate) _marker: std::marker::PhantomData<DB>,
}

impl<DB, Cols, Cte, Body> QueryFragment<DB> for WithCte<DB, Cols, Cte, Body>
where
    DB: Backend,
    Cte: QueryFragment<DB>,
    Body: QueryFragment<DB>,
{
    fn walk_ast<'b>(&'b self, mut out: AstPass<'_, 'b, DB>) -> QueryResult<()> {
        // `WithCte` can render SQL identical to another query while carrying
        // different bind SQL types in its fragments. Diesel's dynamic
        // statement-cache key for such queries is SQL text only, so caching can
        // reuse a prepared statement with mismatched parameter types.
        out.unsafe_to_cache_prepared();

        out.push_sql("WITH ");
        out.push_identifier(self.cte_name)?;
        push_identifiers(&mut out, &self.columns)?;
        out.push_sql(" AS (");
        self.cte.walk_ast(out.reborrow())?;
        out.push_sql(") ");
        self.body.walk_ast(out.reborrow())
    }
}

// Diesel keys its prepared-statement cache by `QueryId` when a query reports a
// static identifier. CTE SQL depends on runtime data that its type does not
// capture (the CTE name and column list, plus the union kind for recursive
// CTEs), so both CTE builders report a non-static identifier.
//
// For `WithCte`, SQL text alone is not enough to cache safely because distinct
// queries can render the same SQL while binding different SQL types. Its
// `walk_ast` therefore opts out of prepared-statement caching.
impl<DB, Cols, Cte, Body> QueryId for WithCte<DB, Cols, Cte, Body>
where
    DB: Backend + 'static,
    Cols: 'static,
    Cte: 'static,
    Body: 'static,
{
    type QueryId = ();
    const HAS_STATIC_QUERY_ID: bool = false;
}

impl<DB, Cols, Seed, Step, Body> QueryId for WithRecursive<DB, Cols, Seed, Step, Body>
where
    DB: Backend + 'static,
    Cols: 'static,
    Seed: 'static,
    Step: 'static,
    Body: 'static,
{
    type QueryId = ();
    const HAS_STATIC_QUERY_ID: bool = false;
}

impl_cte_traits!(WithCte<Cte, Body>, Body);
impl_cte_traits!(WithRecursive<Seed, Step, Body>, Body);

#[cfg(test)]
#[path = "cte_tests.rs"]
mod tests;
