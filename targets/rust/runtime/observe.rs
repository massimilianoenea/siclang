// SPDX-License-Identifier: 0BSD
// Copied into a project's build: the project's to use as it likes (LICENSE-0BSD).
// What the application lets a project watch, for the rust@0.1 target pack
// (docs/observability.md). Written by hand and versioned with the pack.
//
// Every operation, query, reaction and schedule of the spec that runs is a unit, named as
// in the spec, with the spec line it comes from. The project may give an observer (the
// Service's `observe` option): it is called when each unit starts, and the closure it
// gives back when the unit ends, with its error if it failed. What it does with them
// (spans with the tracing library it picked, metrics, logs) is the project's choice.
// SicLang itself depends on no telemetry library.
#![allow(dead_code)]
use crate::runtime::{Res, SpecError};
use std::cell::{Cell, RefCell};
use std::sync::Arc;

/// A declaration of the spec that runs.
pub struct Unit {
    /// operation, query, reaction, schedule
    pub kind: &'static str,
    pub name: &'static str,
    /// The declaration's spec line.
    pub at: &'static str,
    pub module: &'static str,
    /// It creates records of an unlinkable entity (D40): the observer is not told who
    /// runs it.
    pub unlinkable: bool,
}

/// A unit as the observer sees it.
pub struct Observed<'a> {
    pub unit: &'a Unit,
    /// the user it runs for
    pub user: Option<i64>,
    /// what the caller of the Service gave (service::Who::context): its trace context,
    /// for instance
    pub context: &'a [(String, String)],
}

/// The project's observer: called when a unit starts; what it gives back is called when
/// the unit ends, with the error if it failed (its `at` is the rule that rejected, or
/// the step that was running for an unexpected error).
/// The calls run on the threads that make them, at the same time: Send + Sync.
pub type Observe = Box<dyn Fn(&Observed) -> Box<dyn FnOnce(Option<&SpecError>)> + Send + Sync>;

thread_local! {
    /// The spec line of the step running on this thread: where an unexpected error comes
    /// from. The generated code writes it before each step.
    static STEP: Cell<&'static str> = const { Cell::new("") };
    /// The observer of the Service whose call runs on this thread.
    static OBSERVER: RefCell<Option<Arc<Observe>>> = const { RefCell::new(None) };
    /// The caller's context, for the call running on this thread.
    static CONTEXT: RefCell<Vec<(String, String)>> = const { RefCell::new(Vec::new()) };
}

/// The generated code is at this step of the spec.
pub fn step(at: &'static str) {
    STEP.with(|s| s.set(at));
}

/// The caller's context of the call running on this thread (service::Who::context): the
/// project's integrations and its report read it there, as the observer does (its trace
/// context, for instance). Empty outside a call.
pub fn context() -> Vec<(String, String)> {
    CONTEXT.with(|c| c.borrow().clone())
}

/// The spec line of the step running on this thread ("" outside a unit).
pub fn current_step() -> &'static str {
    STEP.with(|s| s.get())
}

/// What within puts back when f ends, even by a panic.
struct Restore(Option<Arc<Observe>>, Vec<(String, String)>);

impl Drop for Restore {
    fn drop(&mut self) {
        OBSERVER.with(|o| *o.borrow_mut() = self.0.take());
        CONTEXT.with(|c| *c.borrow_mut() = std::mem::take(&mut self.1));
    }
}

/// Runs f (a call of the Service) on this thread with this observer and the caller's
/// context.
pub fn within<T>(observe: Option<Arc<Observe>>, context: Vec<(String, String)>, f: impl FnOnce() -> T) -> T {
    let before = OBSERVER.with(|o| std::mem::replace(&mut *o.borrow_mut(), observe));
    let context = CONTEXT.with(|c| std::mem::replace(&mut *c.borrow_mut(), context));
    let _restore = Restore(before, context);
    f()
}

/// An unexpected error without a rule keeps the step it came from.
fn with_step<T>(result: Res<T>, unit: &Unit) -> Res<T> {
    result.map_err(|mut e| {
        if e.code == "internal" && e.at.is_none() {
            let s = current_step();
            e.at = Some((if s.is_empty() { unit.at } else { s }).to_string());
        }
        e
    })
}

/// The observer's end of a unit, called once: with the unit's result, or, if the unit
/// panics, with an internal error at the step that was running.
struct Ending {
    end: Option<Box<dyn FnOnce(Option<&SpecError>)>>,
    unit_at: &'static str,
}

impl Drop for Ending {
    fn drop(&mut self) {
        if let Some(end) = self.end.take() {
            let s = current_step();
            let mut e = SpecError::new("internal", "panicked");
            e.at = Some((if s.is_empty() { self.unit_at } else { s }).to_string());
            end(Some(&e));
        }
    }
}

/// Runs f as the unit, for the observer if there is one.
pub fn run<T>(unit: &Unit, me: Option<i64>, f: impl FnOnce() -> Res<T>) -> Res<T> {
    let outer = current_step();
    step(unit.at);
    let end = OBSERVER.with(|o| {
        o.borrow().as_ref().map(|observe| CONTEXT.with(|c| observe(&Observed { unit, user: if unit.unlinkable { None } else { me }, context: &c.borrow() })))
    });
    // a panic unwinds through here: the guard tells the observer, and the step stays the
    // one that panicked, for the incident
    let mut ending = Ending { end, unit_at: unit.at };
    let result = with_step(f(), unit);
    if let Some(end) = ending.end.take() {
        end(result.as_ref().err());
    }
    step(outer);
    result
}
