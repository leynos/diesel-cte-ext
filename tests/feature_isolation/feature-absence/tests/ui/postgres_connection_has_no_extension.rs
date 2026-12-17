//! With only `sqlite` selected, `PgConnection` must not gain the extension.

use diesel::pg::PgConnection;
use diesel_cte_ext::RecursiveCTEExt;

fn main() {
    fn requires_extension<T: RecursiveCTEExt>() {}
    requires_extension::<PgConnection>();
}
