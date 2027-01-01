//! Shared runtime-projection strategy and expectations for cache properties.
//!
//! Both backend property modules generate sequences of forward and swapped
//! runtime column lists and compare every step with the same explicit
//! projections, so the generator and expectations live in one support module.

use proptest::prelude::*;

/// A runtime column list passed to `with_cte`.
pub(crate) type ProjectionCase = &'static [&'static str];

/// Forward `(a, b)` runtime column list.
pub(crate) const FORWARD_COLUMNS: ProjectionCase = &["a", "b"];
/// Swapped `(b, a)` runtime column list.
pub(crate) const SWAPPED_COLUMNS: ProjectionCase = &["b", "a"];

/// Runtime projection choice: forward selects `(a, b)` and swapped `(b, a)`.
#[derive(Debug, Clone, Copy)]
pub(crate) enum ProjectionChoice {
    /// Select `(a, b)`.
    Forward,
    /// Select `(b, a)`.
    Swapped,
}

impl ProjectionChoice {
    /// Return the runtime columns selected by this choice.
    pub(crate) const fn columns(self) -> ProjectionCase {
        match self {
            Self::Forward => FORWARD_COLUMNS,
            Self::Swapped => SWAPPED_COLUMNS,
        }
    }
}

/// Explicit expected rows for one runtime column list.
pub(crate) fn expected_projection(columns: ProjectionCase) -> Vec<(i32, i32)> {
    if columns == FORWARD_COLUMNS {
        vec![(1, 30)]
    } else {
        vec![(30, 1)]
    }
}

fn projection_choice() -> impl Strategy<Value = ProjectionChoice> {
    any::<bool>().prop_map(|is_swapped| {
        if is_swapped {
            ProjectionChoice::Swapped
        } else {
            ProjectionChoice::Forward
        }
    })
}

/// Generate a bounded non-empty sequence of runtime projection choices.
pub(crate) fn projection_steps(max_steps: usize) -> impl Strategy<Value = Vec<ProjectionChoice>> {
    proptest::collection::vec(projection_choice(), 1..=max_steps)
}
