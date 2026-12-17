//! The same bound is satisfied for `SqliteConnection`, which is selected, so
//! the compile-fail case cannot be passing for an unrelated reason.

use diesel::sqlite::SqliteConnection;
use diesel_cte_ext::RecursiveCTEExt;

fn main() {
    fn requires_extension<T: RecursiveCTEExt>() {}
    requires_extension::<SqliteConnection>();
}
