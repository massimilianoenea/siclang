// SPDX-License-Identifier: 0BSD
// Copied into a project's build: the project's to use as it likes (LICENSE-0BSD).
//! The application as a service, without a transport (targets/driver/contract.py): calls
//! that take and give JSON values. Written by hand; the generated calls.rs gives it the
//! operations, the JSON of their inputs and the records.
//!
//! The application is synchronous: each call runs on the thread that makes it, in its
//! own transaction, on a store of its own that the Database gives (a connection of the
//! project's pool, for instance). A Service is cheap to clone, and Send + Sync: the calls
//! that run at the same time are as many as the threads the project's transport makes
//! them from. How the service is reached from outside (HTTP, WebSocket, a queue) is the
//! project's code (docs/native.md); from async code, call it in spawn_blocking. sic
//! reaches it through the driver (drive).

use crate::app::App;
use crate::model::{Database, Integrations, UserId};
use crate::observe::Observe;
use crate::runtime::*;
use serde_json::{Map, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::io::{BufRead, Write};
use std::sync::{Arc, Condvar, Mutex, RwLock};

// The JSON of the inputs: see "Values on the wire" in the contract.

const MAX_INT: f64 = 9_007_199_254_740_991.0;

fn bad(at: &str, what: &str) -> SpecError {
    SpecError::new("invalid_input", format!("{at} is not {what}"))
}

/// A value that is there and not null.
pub fn present(v: Option<&Value>) -> Option<&Value> {
    v.filter(|x| !x.is_null())
}

pub fn required<'a>(v: Option<&'a Value>, at: &str) -> Res<&'a Value> {
    present(v).ok_or_else(|| SpecError::new("invalid_input", format!("{at} is required")))
}

/// An object with only the given fields.
pub fn object<'a>(v: &'a Value, at: &str, fields: &[&str]) -> Res<&'a Map<String, Value>> {
    let o = v.as_object().ok_or_else(|| bad(at, "an object"))?;
    for key in o.keys() {
        if !fields.contains(&key.as_str()) {
            return Err(SpecError::new("invalid_input", format!("{at}.{key} is not a field")));
        }
    }
    Ok(o)
}

pub fn text(v: &Value, at: &str) -> Res<String> {
    v.as_str().map(str::to_string).ok_or_else(|| bad(at, "text"))
}

pub fn one_of(v: &Value, at: &str, values: &[&str]) -> Res<String> {
    let s = text(v, at)?;
    if !values.contains(&s.as_str()) {
        return Err(bad(at, &format!("one of {}", values.join(", "))));
    }
    Ok(s)
}

/// A number with no fractional part, |n| <= 2^53 - 1: 5.0 is 5.
pub fn int(v: &Value, at: &str) -> Res<i64> {
    let Value::Number(n) = v else {
        return Err(bad(at, "an integer"));
    };
    if let Some(i) = n.as_i64() {
        return if i.unsigned_abs() <= MAX_INT as u64 { Ok(i) } else { Err(bad(at, "an integer")) };
    }
    match n.as_f64() {
        Some(f) if !n.is_u64() && f.is_finite() && f.fract() == 0.0 && f.abs() <= MAX_INT => Ok(f as i64),
        _ => Err(bad(at, "an integer")),
    }
}

pub fn dec(v: &Value, at: &str) -> Res<f64> {
    match v {
        Value::Number(n) => n.as_f64().filter(|x| x.is_finite()).ok_or_else(|| bad(at, "a number")),
        _ => Err(bad(at, "a number")),
    }
}

pub fn boolean(v: &Value, at: &str) -> Res<bool> {
    v.as_bool().ok_or_else(|| bad(at, "a boolean"))
}

pub fn duration(v: &Value, at: &str) -> Res<Duration> {
    int(v, at).map(Duration)
}

pub fn time(v: &Value, at: &str) -> Res<Timestamp> {
    v.as_str().ok_or_else(|| bad(at, "a timestamp")).and_then(|s| parse_time(s, at))
}

pub fn list<T>(v: &Value, at: &str, item: impl Fn(&Value, &str) -> Res<T>) -> Res<Vec<T>> {
    let xs = v.as_array().ok_or_else(|| bad(at, "a list"))?;
    xs.iter().enumerate().map(|(i, x)| item(x, &format!("{at}[{i}]"))).collect()
}

fn digits(s: &str, n: usize) -> Option<i64> {
    if s.len() == n && s.bytes().all(|b| b.is_ascii_digit()) {
        s.parse().ok()
    } else {
        None
    }
}

fn days_in_month(y: i64, m: i64) -> i64 {
    match m {
        2 if (y % 4 == 0 && y % 100 != 0) || y % 400 == 0 => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    }
}

/// "YYYY-MM-DDTHH:MM:SS[.sss]Z", and nothing else.
pub fn parse_time(s: &str, at: &str) -> Res<Timestamp> {
    let wrong = || bad(at, "a timestamp");
    let b = s.as_bytes();
    if b.len() < 20 || b[4] != b'-' || b[7] != b'-' || b[10] != b'T' || b[13] != b':' || b[16] != b':'
        || *b.last().unwrap() != b'Z' || !s.is_ascii()
    {
        return Err(wrong());
    }
    let y = digits(&s[0..4], 4).ok_or_else(wrong)?;
    let mo = digits(&s[5..7], 2).ok_or_else(wrong)?;
    let d = digits(&s[8..10], 2).ok_or_else(wrong)?;
    let h = digits(&s[11..13], 2).ok_or_else(wrong)?;
    let mi = digits(&s[14..16], 2).ok_or_else(wrong)?;
    let sec = digits(&s[17..19], 2).ok_or_else(wrong)?;
    let rest = &s[19..s.len() - 1];
    let ms = if rest.is_empty() {
        0
    } else {
        let f = rest.strip_prefix('.').ok_or_else(wrong)?;
        if f.is_empty() || f.len() > 3 {
            return Err(wrong());
        }
        digits(f, f.len()).ok_or_else(wrong)? * [100, 10, 1][f.len() - 1]
    };
    if y < 1 || !(1..=12).contains(&mo) || d < 1 || d > days_in_month(y, mo) || h > 23 || mi > 59 || sec > 59 {
        return Err(wrong());
    }
    let base = Timestamp::parse(&format!("{y:04}-{mo:02}-{d:02}T{h:02}:{mi:02}:{sec:02}Z"))?;
    Ok(Timestamp(base.0 + ms))
}

/// Always with milliseconds, as JavaScript's toISOString.
pub fn show_time(t: Timestamp) -> String {
    let ms = t.0.rem_euclid(1000);
    let secs = t.0.div_euclid(1000);
    let (days, s) = (secs.div_euclid(86_400), secs.rem_euclid(86_400));
    // civil_from_days (Howard Hinnant)
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = yoe + era * 400 + if m <= 2 { 1 } else { 0 };
    format!("{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}.{ms:03}Z", s / 3600, s % 3600 / 60, s % 60)
}

pub fn number_json(x: f64) -> Value {
    serde_json::Number::from_f64(x).map(Value::Number).unwrap_or(Value::Null)
}

// The service.

/// What the generated calls.rs gives the runtime.
pub struct Calls {
    /// An operation or a query by name: None if there is none; then its output's JSON
    /// (null without output).
    pub call: fn(&mut App, &str, &Value, Option<UserId>, Timestamp) -> Option<Res<Value>>,
    /// An operation's permission alone, by name: None if there is none.
    pub allowed: fn(&mut App, &str, &Value, Option<UserId>, Timestamp) -> Option<Res<bool>>,
    /// The operations and queries: (name, kind, the errors it may answer with).
    pub operations: &'static [(&'static str, &'static str, &'static [&'static str])],
    /// The operations that create records of an unlinkable entity (D40): their incidents
    /// carry neither the caller nor the records.
    pub unlinkable: &'static [&'static str],
    pub entities: &'static [&'static str],
    /// (entity, field, the entity it points to): the fields that hold ids.
    pub references: &'static [(&'static str, &'static str, &'static str)],
    /// A record written directly: entity, values, state.
    pub seed: fn(&mut App, &str, &Value, &Value, Timestamp) -> Res<i64>,
    pub dump: fn(&App) -> Res<Value>,
    /// One record, as dump gives it: None if there is none.
    pub record: fn(&App, &str, i64) -> Res<Option<Value>>,
    pub schedule: fn(&mut App, &str, Timestamp) -> Option<Res<()>>,
    pub schedules: &'static [Schedule],
}

/// A schedule of the spec, for the project's scheduler: Service::schedule runs one.
#[derive(Clone, Copy, Debug)]
pub struct Schedule {
    pub name: &'static str,
    /// when it runs: minute hour day month weekday
    pub cron: &'static str,
    /// the time zone of the cron expression: the manifest's timezone, UTC without one
    pub time_zone: &'static str,
}

/// Who makes a call, as the project's login knows it: the id of a User, or the email a
/// login library verified, which names the User with that email.
#[derive(Clone, Debug, PartialEq)]
pub enum Identity {
    Id(i64),
    Email(String),
}

/// Who makes a call, and when (the clock if None). context: what the caller wants the
/// observer to see (for instance its trace context, as traceparent and tracestate).
#[derive(Clone, Debug, Default)]
pub struct Who {
    pub user: Option<Identity>,
    pub now: Option<Timestamp>,
    pub context: Vec<(String, String)>,
}

/// An error answer: the code, the detail, and the spec line of the rule that rejected
/// (or of the step that was running, for an unexpected error). The code retry: the
/// database gave the call up for another that ran at the same time, and nothing was
/// written; whether and when to run it again is the caller's choice.
#[derive(Clone, Debug, PartialEq)]
pub struct Failure {
    pub error: String,
    pub detail: String,
    pub at: Option<String>,
}

/// The answer to a call: its JSON (null without output), or the error.
pub type Answer = Result<Value, Failure>;

/// Gets the incident (sic-incident/0.1, for sic fix: docs/autofix.md) of each call that
/// ends in an unexpected error, and of each reaction that does, and keeps it where the
/// project chooses. It holds the users' data. It runs on the thread of the call, before
/// the call answers: a slow one should hand the incident to a thread of its own.
pub type Report = Box<dyn Fn(Value) + Send + Sync>;

/// When the reactions of a call run: it gets those of each transaction, in the
/// order of their events, as one job to run once, and runs it when the project decides
/// (a queue, a pool of threads). Without it they run before the call answers. The driver
/// never gives one: sic verify compares the data after each request. A job run after
/// Service::stop does nothing.
pub type Dispatch = Box<dyn Fn(Box<dyn FnOnce() + Send>) + Send + Sync>;

/// The project's hooks (docs/native.md).
#[derive(Default)]
pub struct Options {
    /// what becomes of the incidents; without it none is made
    pub report: Option<Report>,
    /// called around every unit of the spec that runs (observe.rs)
    pub observe: Option<Observe>,
    /// when the reactions run; without it, before the call answers
    pub dispatch: Option<Dispatch>,
}

#[derive(Clone)]
enum Ask {
    Call(String, Value),
    Allowed(String, Value),
    Seed(String, Value, Value),
    Dump,
    Schedule(String),
}

/// What a call turned out to be, for its incident.
#[derive(Clone, Default)]
struct Asked {
    me: Option<i64>,
    now: Option<Timestamp>,
    error: Option<SpecError>,
}

fn failure(e: &SpecError) -> Failure {
    Failure { error: e.code.clone(), detail: e.detail.clone(), at: e.at.clone() }
}

fn has_user(app: &App, id: i64) -> Res<bool> {
    match app.store.user(UserId(id)) {
        Ok(_) => Ok(true),
        Err(e) if e.code == "not_found" => Ok(false),
        Err(e) => Err(e),
    }
}

/// The User with this email (unique in the spec), if any: one query on Postgres, a scan
/// of the users in memory.
fn user_by_email(app: &App, email: &str) -> Res<Option<i64>> {
    let q = Query { sql: "SELECT \"id\" FROM \"user\" WHERE \"email\" = $1", params: Some(vec![Some(email.to_string())]) };
    let found = app.store.select("User", q)?;
    if found.applied {
        return Ok(found.ids.first().copied());
    }
    for id in found.ids {
        if app.store.user(UserId(id))?.email == email {
            return Ok(Some(id));
        }
    }
    Ok(None)
}

/// The User a call is made by: an id must be a User's, an email names the User with
/// that email; unauthenticated when there is none.
pub fn identify(app: &App, who: Option<Identity>) -> Res<Option<UserId>> {
    match who {
        None => Ok(None),
        Some(Identity::Id(id)) => {
            if !has_user(app, id)? {
                return Err(SpecError::new("unauthenticated", format!("no User#{id}")));
            }
            Ok(Some(UserId(id)))
        }
        Some(Identity::Email(email)) => match user_by_email(app, &email)? {
            Some(id) => Ok(Some(UserId(id))),
            None => Err(SpecError::new("unauthenticated", format!("no User has the email {email}"))),
        },
    }
}

fn clock() -> Timestamp {
    Timestamp(std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_millis() as i64).unwrap_or(0))
}

/// The pinned user and time: from the driver's pin, for the screens' gate.
type Pinned = Option<(Option<i64>, Option<Timestamp>)>;

fn work(app: &mut App, calls: &Calls, ask: &Ask, who: &Who, pinned: Pinned, asked: &mut Asked) -> Answer {
    let result = (|| -> Res<Value> {
        let user = match pinned {
            Some((u, _)) => u.map(Identity::Id),
            None => who.user.clone(),
        };
        let now = pinned.and_then(|(_, t)| t).or(who.now).unwrap_or_else(clock);
        let me = identify(app, user)?;
        asked.me = me.map(|u| u.0);
        asked.now = Some(now);
        match ask {
            Ask::Call(name, input) => (calls.call)(app, name, input, me, now)
                .unwrap_or_else(|| Err(SpecError::new("no_such_call", format!("no operation or query {name}")))),
            Ask::Allowed(name, input) => (calls.allowed)(app, name, input, me, now)
                .unwrap_or_else(|| Err(SpecError::new("no_such_call", format!("no operation {name}"))))
                .map(Value::from),
            Ask::Seed(entity, values, state) => {
                if !calls.entities.contains(&entity.as_str()) {
                    return Err(SpecError::new("no_such_call", format!("no entity {entity}")));
                }
                let empty = Value::Object(Map::new());
                let values = present(Some(values)).unwrap_or(&empty);
                (calls.seed)(app, entity, values, state, now).map(Value::from)
            }
            Ask::Dump => app.reading(now, |app, _| (calls.dump)(app)),
            Ask::Schedule(name) => (calls.schedule)(app, name, now)
                .unwrap_or_else(|| Err(SpecError::new("no_such_call", format!("no schedule {name}"))))
                .map(|_| Value::Null),
        }
    })();
    result.map_err(|e| {
        let f = failure(&e);
        asked.error = Some(e);
        f
    })
}

/// The records of an incident: those the call read, its user, and the records they point
/// to, again and again (a read the database ran may have looked at them), as they are
/// after the call: only these are loaded, in a read-only transaction. The replay of the
/// call reads the same.
fn incident_data(app: &mut App, calls: &Calls, read: &BTreeSet<(&'static str, i64)>, me: Option<i64>) -> Res<Value> {
    app.reading(clock(), |app, _| {
        let mut keep: BTreeMap<(String, i64), Value> = BTreeMap::new();
        let mut todo: Vec<(String, i64)> = read.iter().map(|(e, i)| (e.to_string(), *i)).chain(me.map(|m| ("User".to_string(), m))).collect();
        while let Some((entity, i)) = todo.pop() {
            if keep.contains_key(&(entity.clone(), i)) {
                continue;
            }
            let Some(row) = (calls.record)(app, &entity, i)? else { continue };
            for (_, f, to) in calls.references.iter().filter(|(from, _, _)| *from == entity) {
                match row.get(*f) {
                    Some(Value::Number(n)) => todo.extend(n.as_i64().map(|n| (to.to_string(), n))),
                    Some(Value::Array(xs)) => todo.extend(xs.iter().filter_map(Value::as_i64).map(|n| (to.to_string(), n))),
                    _ => {}
                }
            }
            keep.insert((entity, i), row);
        }
        let mut out = Map::new();
        for entity in calls.entities {
            let rows = keep.iter().filter(|((e, _), _)| e == entity).map(|(_, r)| r.clone()).collect();
            out.insert(entity.to_string(), Value::Array(rows));
        }
        Ok(Value::Object(out))
    })
}

/// The incident of a call that failed unexpectedly, or of a reaction that did after the
/// call's commit (reaction), for sic fix (docs/autofix.md): the call, its user and time,
/// the spec line of the rule or step, and the records it read with those they point to.
fn incident(app: &mut App, calls: &Calls, ask: &Ask, asked: &Asked, error: &SpecError, panic: Option<String>, reaction: Option<&str>, read: &BTreeSet<(&'static str, i64)>) -> Option<Value> {
    let (kind, name, input) = match ask {
        Ask::Call(name, input) => ("call", name.as_str(), input.clone()),
        Ask::Schedule(name) => ("schedule", name.as_str(), Value::Null),
        _ => return None,
    };
    // D40: an operation that creates unlinkable records does not pass its caller on
    let hidden = kind == "call" && calls.unlinkable.contains(&name);
    let me = if hidden { None } else { asked.me };
    let text = match (panic, &error.cause) {
        (Some(p), _) => format!("panicked: {p}"),
        (None, Some(cause)) => format!("{error}\ncaused by: {cause}"),
        (None, None) => error.to_string(),
    };
    let data = if hidden { Some(serde_json::json!({})) } else { incident_data(app, calls, read, me).ok() };
    let mut doc = serde_json::json!({
        "incident": "sic-incident/0.1",
        "target": "rust@0.1",
        "time": show_time(clock()),
        "at": error.at,
        "error": text,
        "request": {
            "kind": kind, "name": name, "user": me, "now": asked.now.map(show_time), "input": input,
        },
        "data": data,
    });
    if let (Some(r), Some(o)) = (reaction, doc.as_object_mut()) {
        o.insert("reaction".into(), Value::from(r));
    }
    Some(doc)
}

/// What the calls share.
struct Shared {
    calls: Calls,
    /// None once the service stops: the database goes with the last call under way.
    database: RwLock<Option<Arc<dyn Database>>>,
    integrations: Arc<Integrations>,
    report: Option<Report>,
    observe: Option<Arc<Observe>>,
    dispatch: Option<Dispatch>,
    pin: Mutex<Pinned>,
    /// the calls under way
    running: Mutex<usize>,
    idle: Condvar,
}

/// One call under way, while it lives.
struct Running<'a>(&'a Shared);

impl Drop for Running<'_> {
    fn drop(&mut self) {
        let mut n = self.0.running.lock().unwrap_or_else(|e| e.into_inner());
        *n -= 1;
        if *n == 0 {
            self.0.idle.notify_all();
        }
    }
}

impl<'a> Running<'a> {
    fn new(sh: &'a Shared) -> Running<'a> {
        *sh.running.lock().unwrap_or_else(|e| e.into_inner()) += 1;
        Running(sh)
    }
}

/// An App for one call, on a store of its own; None once the service stops.
fn app(sh: &Shared) -> Result<Option<App>, Failure> {
    let Some(database) = sh.database.read().ok().and_then(|d| d.clone()) else {
        return Ok(None);
    };
    let store = database.store().map_err(|e| failure(&e))?;
    Ok(Some(App::with(store, sh.integrations.clone())))
}

/// After a call or a dispatched job: the incidents of the reactions that failed, given
/// to the project's report with docs; the reactions deferred, to its dispatch.
fn reported(sh: &Arc<Shared>, app: &mut App, ask: &Ask, asked: &Asked, read: &BTreeSet<(&'static str, i64)>, mut docs: Vec<Value>) {
    let failed = std::mem::take(&mut app.failed);
    if sh.report.is_some() {
        for r in failed {
            docs.extend(incident(app, &sh.calls, ask, asked, &r.error, r.panic, Some(r.reaction), read));
        }
    }
    if let Some(report) = &sh.report {
        for doc in docs {
            // the project's report may fail: the call's answer stands
            let _ = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| report(doc)));
        }
    }
    if let Some(dispatch) = &sh.dispatch {
        for (events, now) in std::mem::take(&mut app.deferred) {
            let (sh2, ask, asked, context) = (sh.clone(), ask.clone(), asked.clone(), crate::observe::context());
            dispatch(Box::new(move || later(&sh2, &ask, &asked, context, events, now)));
        }
    }
}

/// The reactions of a transaction, run by the project's dispatch: on a store of their
/// own, each in its own transaction; their events go to the dispatch again.
fn later(sh: &Arc<Shared>, ask: &Ask, asked: &Asked, context: Vec<(String, String)>, events: Vec<crate::model::Event>,
         now: Timestamp) {
    let Ok(Some(mut app)) = app(sh) else { return };
    let _running = Running::new(sh);
    app.defer = true;
    crate::observe::within(sh.observe.clone(), context, || {
        app.store.reads().start();
        // a reaction's panic is caught by the App: nothing else runs here
        let _ = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| app.react_all(events, now)));
        let read = app.store.reads().stop();
        reported(sh, &mut app, ask, asked, &read, Vec::new());
    });
}

/// The application as a service: the calls of the spec, with JSON values. Clone it to
/// share it; Service::stop ends it.
#[derive(Clone)]
pub struct Service {
    shared: Arc<Shared>,
    /// The operations and queries: (name, kind, the errors it may answer with), for a
    /// transport to expose.
    pub operations: &'static [(&'static str, &'static str, &'static [&'static str])],
    /// The spec's schedules, for the project's scheduler.
    pub schedules: &'static [Schedule],
}

fn stopping() -> Failure {
    Failure { error: "internal".into(), detail: "the service is stopping".into(), at: None }
}

impl Service {
    /// The service on this database: it gives each call its store, and must work now.
    pub fn start(calls: Calls, options: Options, database: impl Database + 'static, integrations: Integrations) -> Result<Service, String> {
        drop(database.store().map_err(|e| e.to_string())?);
        let Options { report, observe, dispatch } = options;
        let (operations, schedules) = (calls.operations, calls.schedules);
        let shared = Shared {
            calls,
            database: RwLock::new(Some(Arc::new(database))),
            integrations: Arc::new(integrations),
            report,
            observe: observe.map(Arc::new),
            dispatch,
            pin: Mutex::new(None),
            running: Mutex::new(0),
            idle: Condvar::new(),
        };
        Ok(Service { shared: Arc::new(shared), operations, schedules })
    }

    fn ask(&self, ask: Ask, who: Who) -> Answer {
        let sh = &self.shared;
        let Some(mut app) = app(sh)? else {
            return Err(stopping());
        };
        let _running = Running::new(sh);
        let test = matches!(ask, Ask::Seed(..) | Ask::Dump);
        let pinned = if test { None } else { sh.pin.lock().ok().and_then(|p| *p) };
        app.defer = sh.dispatch.is_some();
        crate::observe::within(sh.observe.clone(), who.context.clone(), || {
            let mut asked = Asked::default();
            app.store.reads().start();
            let done = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| work(&mut app, &sh.calls, &ask, &who, pinned, &mut asked)));
            let (answer, panic) = match done {
                Ok(answer) => (answer, None),
                Err(p) => {
                    // the transaction did not end: undo what it wrote
                    let _ = app.store.rollback();
                    let step = crate::observe::current_step();
                    let mut e = SpecError::new("internal", "an unexpected error");
                    e.at = (!step.is_empty()).then(|| step.to_string());
                    let f = failure(&e);
                    asked.error = Some(e);
                    (Err(f), Some(crate::runtime::panic_text(&*p)))
                }
            };
            let read = app.store.reads().stop();
            let mut docs = Vec::new();
            if let (Err(f), Some(e), Some(_)) = (&answer, &asked.error, &sh.report) {
                if f.error == "internal" {
                    docs.extend(incident(&mut app, &sh.calls, &ask, &asked, e, panic, None, &read));
                }
            }
            reported(sh, &mut app, &ask, &asked, &read, docs);
            answer
        })
    }

    /// Runs an operation or a query.
    pub fn call(&self, name: &str, input: Value, who: Who) -> Answer {
        self.ask(Ask::Call(name.to_string(), input), who)
    }

    /// Whether the user may run an operation: its permission alone. It changes nothing.
    pub fn allowed(&self, name: &str, input: Value, who: Who) -> Answer {
        self.ask(Ask::Allowed(name.to_string(), input), who)
    }

    /// Runs a schedule now: the hook the project's scheduler calls. It blocks.
    pub fn schedule(&self, name: &str, now: Option<Timestamp>) -> Answer {
        self.ask(Ask::Schedule(name.to_string()), Who { user: None, now, context: Vec::new() })
    }

    /// Test data: a record written directly, as `given` does; its id.
    pub fn seed(&self, entity: &str, values: Value, state: Value, now: Option<Timestamp>) -> Answer {
        self.ask(Ask::Seed(entity.to_string(), values, state), Who { user: None, now, context: Vec::new() })
    }

    /// Every record of every entity, by id.
    pub fn dump(&self) -> Answer {
        self.ask(Ask::Dump, Who::default())
    }

    /// From now on every call runs as this user at this time, whoever makes it: a seam
    /// for the checks (the screens' gate plays an example's actor), never for
    /// production. None unpins.
    pub fn pin(&self, who: Option<(Option<i64>, Option<Timestamp>)>) {
        if let Ok(mut p) = self.shared.pin.lock() {
            *p = who;
        }
    }

    /// Ends the service once the calls under way are answered; the database is dropped
    /// with the last of them (a scratch schema goes with it). Calls after this answer
    /// "the service is stopping".
    pub fn stop(&self) {
        self.stop_within(None);
    }

    /// As stop, waiting at most this long for the calls under way: false if some are still
    /// running (they end on their own; the database goes with the last of them). How long
    /// to wait, and what to do then, is the project's choice.
    pub fn stop_within(&self, wait: Option<std::time::Duration>) -> bool {
        let sh = &*self.shared;
        let database = sh.database.write().ok().and_then(|mut d| d.take());
        let deadline = wait.map(|w| std::time::Instant::now() + w);
        let mut n = sh.running.lock().unwrap_or_else(|e| e.into_inner());
        while *n > 0 {
            match deadline {
                None => n = sh.idle.wait(n).unwrap_or_else(|e| e.into_inner()),
                Some(d) => {
                    let left = d.saturating_duration_since(std::time::Instant::now());
                    if left.is_zero() {
                        return false;
                    }
                    n = sh.idle.wait_timeout(n, left).map(|(n, _)| n).unwrap_or_else(|e| e.into_inner().0);
                }
            }
        }
        drop(n);
        drop(database);
        true
    }
}

// The driver (targets/driver/contract.py).

/// The project's serve hook (native/rust/src/serve.rs): its transport, on this service,
/// listening on port (0: any); the address it listens on.
pub type Serve = fn(Service, u16) -> Result<String, String>;

/// The project's session hook (native/rust/src/session.rs): what a browser needs to be this
/// user (their record in this driver's ids; Null: nobody) for the project's login, as
/// {"headers": {..}, "cookies": [{"name", "value", "url"?}], "storage": {..}}, for the
/// screens' gate.
pub type SessionHook = fn(&Service, Value) -> Result<Value, String>;

fn answer_json(a: Answer) -> Value {
    match a {
        Ok(v) => serde_json::json!({ "ok": v }),
        Err(f) => serde_json::json!({ "error": f.error, "detail": f.detail, "at": f.at }),
    }
}

fn wrong(code: &str, detail: impl Into<String>) -> Answer {
    Err(Failure { error: code.into(), detail: detail.into(), at: None })
}

fn now_of(v: Option<&Value>) -> Result<Option<Timestamp>, Failure> {
    match present(v) {
        None => Ok(None),
        Some(t) => time(t, "now").map(Some).map_err(|e| failure(&e)),
    }
}

fn user_of(v: Option<&Value>) -> Result<Option<Identity>, Failure> {
    match present(v) {
        None => Ok(None),
        Some(Value::Object(o)) if o.len() == 1 && o.get("email").is_some_and(Value::is_string) => {
            Ok(Some(Identity::Email(o["email"].as_str().unwrap_or("").to_string())))
        }
        Some(u) => match int(u, "user") {
            Ok(id) if id >= 0 => Ok(Some(Identity::Id(id))),
            _ => Err(Failure { error: "unauthenticated".into(), detail: format!("user: {u} is not an id or an email"), at: None }),
        },
    }
}

fn one(service: &Service, m: &Map<String, Value>, serve: Option<Serve>, session: Option<SessionHook>) -> Answer {
    let text = |k: &str| m.get(k).and_then(Value::as_str).map(str::to_string);
    let input = || present(m.get("input")).cloned().unwrap_or_else(|| Value::Object(Map::new()));
    // the time first, then the user: the order of the checks is the contract's
    let who = || -> Result<Who, Failure> {
        let now = now_of(m.get("now"))?;
        Ok(Who { user: user_of(m.get("user"))?, now, context: Vec::new() })
    };
    if let Some(name) = text("call") {
        return service.call(&name, input(), who()?);
    }
    if let Some(name) = text("allowed") {
        return service.allowed(&name, input(), who()?);
    }
    if let Some(entity) = text("seed") {
        let values = m.get("values").cloned().unwrap_or(Value::Null);
        return service.seed(&entity, values, m.get("state").cloned().unwrap_or(Value::Null), now_of(m.get("now"))?);
    }
    if m.contains_key("dump") {
        return service.dump();
    }
    if let Some(name) = text("schedule") {
        return service.schedule(&name, now_of(m.get("now"))?);
    }
    if let Some(p) = m.get("pin") {
        match p {
            Value::Null => service.pin(None),
            Value::Object(o) => {
                let user = match present(o.get("user")) {
                    None => None,
                    Some(u) => Some(int(u, "pin.user").map_err(|e| failure(&e))?),
                };
                service.pin(Some((user, now_of(o.get("now"))?)));
            }
            _ => return wrong("invalid_input", "pin is not an object"),
        }
        return Ok(Value::Null);
    }
    if let Some(s) = m.get("serve") {
        let Some(serve) = serve else {
            return wrong("no_such_call", "the project has no serve hook (native/rust/src/serve.rs)");
        };
        let port = match present(s.get("port")) {
            None => 0,
            Some(p) => match int(p, "serve.port") {
                Ok(n) if (0..=65535).contains(&n) => n as u16,
                _ => return wrong("invalid_input", "serve.port is not a port"),
            },
        };
        return serve(service.clone(), port).map(Value::from).map_err(|e| Failure { error: "internal".into(), detail: e, at: None });
    }
    if let Some(s) = m.get("session") {
        let Some(session) = session else {
            return wrong("no_such_call", "the project has no session hook (native/rust/src/session.rs)");
        };
        let user = s.get("user").cloned().unwrap_or(Value::Null);
        if !(user.is_null() || user.is_object()) {
            return wrong("invalid_input", "session.user is not a record");
        }
        return session(service, user).map_err(|e| Failure { error: "internal".into(), detail: e, at: None });
    }
    wrong("no_such_call", format!("no request {:?}", m.keys().collect::<Vec<_>>()))
}

/// Where the answers go: the file descriptor SIC_DRIVER_OUT names (stdout is then the
/// project's, for its logs), or stdout.
fn answers() -> Box<dyn Write> {
    #[cfg(unix)]
    if let Some(fd) = std::env::var("SIC_DRIVER_OUT").ok().and_then(|s| s.parse::<i32>().ok()).filter(|fd| *fd > 2) {
        use std::os::fd::FromRawFd;
        // sic opened it for this process, and nothing else uses it
        return Box::new(unsafe { std::fs::File::from_raw_fd(fd) });
    }
    Box::new(std::io::stdout())
}

/// Reads the requests on stdin, answers on stdout (or SIC_DRIVER_OUT), in order; stops the
/// service at the end.
pub fn drive(service: Service, target: &str, serve: Option<Serve>) {
    drive_with(service, target, serve, None)
}

/// As drive, with the project's session hook.
pub fn drive_with(service: Service, target: &str, serve: Option<Serve>, session: Option<SessionHook>) {
    let mut out = answers();
    let mut write = |v: Value| {
        let _ = writeln!(out, "{v}");
        let _ = out.flush();
    };
    write(serde_json::json!({ "ready": "sic-driver@0.1", "target": target }));
    for line in std::io::stdin().lock().lines() {
        let Ok(line) = line else { break };
        if line.trim().is_empty() {
            continue;
        }
        let answer = match serde_json::from_str::<Value>(&line) {
            Ok(Value::Object(m)) => one(&service, &m, serve, session),
            Ok(_) => wrong("invalid_input", "the line is not an object"),
            Err(_) => wrong("invalid_input", "the line is not JSON"),
        };
        write(answer_json(answer));
    }
    service.stop();
}
