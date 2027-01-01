//! Diesel instrumentation test support for prepared-statement cache assertions.
//!
//! The recorder observes Diesel's public `StartQuery` and `CacheQuery` events.
//! `CacheQuery` fires when a statement is inserted into the connection-local
//! prepared-statement cache, so a cached query emits one event on its first
//! execution and none on later executions of the same cache key.

use std::sync::{Arc, Mutex, PoisonError};

use diesel::connection::{Instrumentation, InstrumentationEvent};

/// Thread-safe event log shared between a [`CacheRecorder`] and its test.
#[derive(Debug, Default)]
struct EventLog {
    started: usize,
    cached_sql: Vec<String>,
}

/// Instrumentation that records cache insertions and query starts.
#[derive(Debug, Clone, Default)]
pub(crate) struct CacheRecorder {
    log: Arc<Mutex<EventLog>>,
}

impl CacheRecorder {
    /// Construct an empty recorder.
    pub(crate) fn new() -> Self {
        Self::default()
    }

    /// Return the number of `StartQuery` events observed.
    pub(crate) fn started_count(&self) -> usize {
        self.lock().started
    }

    /// Return the SQL of every `CacheQuery` insertion event observed.
    pub(crate) fn cached_sql(&self) -> Vec<String> {
        self.lock().cached_sql.clone()
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, EventLog> {
        self.log.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

impl Instrumentation for CacheRecorder {
    fn on_connection_event(&mut self, event: InstrumentationEvent<'_>) {
        let mut log = self.lock();
        match event {
            InstrumentationEvent::StartQuery { .. } => log.started += 1,
            InstrumentationEvent::CacheQuery { sql, .. } => log.cached_sql.push(sql.to_owned()),
            _ => {}
        }
    }
}
