"""Generate public API tests from maintained Rust bodies and controlled drivers.

The generation module uses these builders to turn loader.Example bodies into
public-library contract tests. Registered drivers execute bounded SQLite and
PostgreSQL examples or verify illustrative SQL and column metadata. The emitted
source is written by generation.write_library and compiled by the documentation
contract Make targets after dependency warm-up.
"""

from documentation_contracts.loader import Example

PREAMBLE: str = """//! Executable contracts loaded from maintained documentation.
#[cfg(test)]
mod contracts {
//! Execute registered examples through controlled database fixtures.
fn database(name: &str) -> pgtestkit::BootstrapResult<pgtestkit::TemporaryDatabase> {
    let cluster = pgtestkit::fixtures::shared_cluster_handle()?;
    cluster.ensure_template_exists("documentation_template", |_| Ok(()))?;
    cluster.temporary_database_from_template(name, "documentation_template")
}
fn setup(conn: &mut diesel::PgConnection) -> diesel::QueryResult<()> {
    diesel::connection::SimpleConnection::batch_execute(conn, "
      CREATE TABLE categories(id BIGINT PRIMARY KEY, parent_category_id BIGINT);
      INSERT INTO categories VALUES (1,NULL),(2,1),(3,2),(4,3);
      CREATE TABLE edges(source_id INTEGER, target_id INTEGER);
      INSERT INTO edges VALUES (1,2),(1,2),(2,3);")
}
"""


def driver(identifier: str) -> str:
    """Return a controlled execution driver for a registered Rust example.

    Parameters
    ----------
    identifier : str
        Stable identifier of a registered maintained example.

    Returns
    -------
    str
        Rust driver that executes the bounded example or checks its semantic output.

    Raises
    ------
    KeyError
        The identifier has no registered driver.
    """
    if identifier == "guide-names":
        return (
            'assert_eq!(names()?, ["child", "root"], "non-recursive names are sorted");'
        )
    if identifier in ("readme-fragments", "guide-fragments"):
        return """let conn = diesel::sqlite::SqliteConnection::establish(":memory:")?;
        let query = conn.with_recursive("series", &["n"], parts);
        let rendered = diesel::debug_query::<diesel::sqlite::Sqlite, _>(&query).to_string();
        let sql = rendered.split(" -- binds:").next().ok_or("missing rendered SQL")?
            .replace(['`', '"'], "").split_whitespace().collect::<Vec<_>>().join(" ");
        assert_eq!(sql, "WITH RECURSIVE series (n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM series) SELECT n FROM series", "fragment wrappers preserve every SQL fragment");"""
    if identifier == "guide-columns":
        return """assert_eq!(manager_columns.names, ["id", "manager_id"], "explicit columns preserve order");
        assert_eq!(full_table.names, ["id", "manager_id"], "table columns preserve declaration order");"""
    if identifier == "guide-dsl":
        return """use diesel_cte_ext::RecursiveCTEExt;
        let mut conn = diesel::sqlite::SqliteConnection::establish(":memory:")?;
        diesel::connection::SimpleConnection::batch_execute(&mut conn,
          "CREATE TABLE categories(id INTEGER, parent_category_id INTEGER); INSERT INTO categories VALUES(1,NULL),(2,1),(3,2),(4,3);")?;
        let rows: Vec<i32> = conn.with_recursive_not_all("parents", &["id"], parts).load(&mut conn)?;
        assert_eq!(rows, [3,2,1], "typed SQLite parent traversal");"""
    if identifier == "guide-async":
        return """use diesel_async::AsyncConnection;
        let db = super::database("documentation_async")?;
        let mut sync = diesel::PgConnection::establish(db.url())?;
        super::setup(&mut sync)?;
        let runtime = tokio::runtime::Runtime::new()?;
        let rows = runtime.block_on(async {
            let mut conn = diesel_async::AsyncPgConnection::establish(db.url()).await?;
            Ok::<_, Box<dyn std::error::Error>>(parent_category_ids_async(&mut conn, 4).await?)
        })?;
        assert_eq!(rows, [3,2,1], "async PostgreSQL parent traversal");"""
    calls = {
        "readme-series": ("five_high(conn)", "[1,2,3,4,5]"),
        "readme-graph": ("reachable(conn)", "[1,2,3]"),
        "guide-parents": ("parent_category_ids(&mut conn, 4)", "[3,2,1]"),
        "guide-search": ("reachable_nodes(&mut conn)", "[1,2,3]"),
    }
    call, expected = calls[identifier]
    mutable = "mut " if "&mut" in call else ""
    ordering = "rows.sort_unstable();" if identifier == "readme-series" else ""
    rows_binding = "mut " if identifier == "readme-series" else ""
    return f'''let db = super::database("{identifier.replace("-", "_")}")?;
    let mut setup_conn = diesel::PgConnection::establish(db.url())?;
    super::setup(&mut setup_conn)?;
    let {mutable}conn = diesel::PgConnection::establish(db.url())?;
    let {rows_binding}rows = {call}?;
    {ordering}
    assert_eq!(rows, {expected}, "{identifier} database result");'''


def module(example: Example) -> str:
    """Compile an exact source body with its explicitly registered driver.

    Parameters
    ----------
    example : Example
        Parsed maintained example retaining its body and source location.

    Returns
    -------
    str
        Rust test module containing the exact source body and its controlled driver.

    Raises
    ------
    KeyError
        The identifier has no registered driver.
    """
    identifier = example.identifier
    # Item examples declare callable functions. Statement examples require the
    # driver's scope so their resulting parts remain available for assertions.
    items = identifier not in (
        "readme-fragments",
        "guide-fragments",
        "guide-dsl",
        "guide-columns",
    )
    source = example.body
    body = driver(identifier)
    if not items:
        source, body = "", source + body
    imports = (
        ""
        if identifier in ("guide-names", "guide-dsl")
        else "use diesel::Connection;\n"
    )
    if identifier == "guide-columns":
        imports = ""
    if identifier == "guide-fragments":
        imports += "use diesel_cte_ext::RecursiveCTEExt;\n"
    return f"""// Source {example.path}:{example.line}, contract {identifier}.
mod {identifier.replace("-", "_")} {{
//! Execute the maintained example through its public API.
{imports}{source}
#[test]
fn documented_behaviour() -> Result<(), Box<dyn std::error::Error>> {{
{body}
Ok(())
}}
}}
"""
