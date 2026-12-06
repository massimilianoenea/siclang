// SPDX-License-Identifier: 0BSD
// Copied into a project's build: the project's to use as it likes (LICENSE-0BSD).
//! SicLang runtime for the rust@0.1 target pack.
//! Written by hand and versioned with the pack: the generated code uses it, and it never
//! depends on a project. No dependencies outside std.

use std::cell::RefCell;
use std::cmp::Ordering;
use std::collections::BTreeSet;
use std::fmt;
use std::hash::{Hash, Hasher};
use std::ops::{Add, Sub};

/// An error the spec declares: forbidden, invalid_transition, a require's else...
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SpecError {
    pub code: String,
    pub detail: String,
    /// The spec line of the rule that rejected (docs/observability.md), when there is one.
    pub at: Option<String>,
    /// What went wrong underneath (the database's message, a panic's), for the incident
    /// only: never in the answer.
    pub cause: Option<String>,
}

impl SpecError {
    pub fn new(code: &str, detail: impl Into<String>) -> Self {
        SpecError { code: code.to_string(), detail: detail.into(), at: None, cause: None }
    }

    /// An error of the rule declared at `at`.
    pub fn rule(code: &str, detail: impl Into<String>, at: &str) -> Self {
        SpecError { code: code.to_string(), detail: detail.into(), at: Some(at.to_string()), cause: None }
    }

    /// The same error, with what went wrong underneath.
    pub fn caused(mut self, cause: impl Into<String>) -> Self {
        self.cause = Some(cause.into());
        self
    }

    /// The same error, with `at` as its rule if it has none yet.
    pub fn located(mut self, at: &str) -> Self {
        if self.at.is_none() {
            self.at = Some(at.to_string());
        }
        self
    }
}

impl fmt::Display for SpecError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.detail.is_empty() {
            write!(f, "{}", self.code)
        } else {
            write!(f, "{}: {}", self.code, self.detail)
        }
    }
}

impl std::error::Error for SpecError {}

pub type Res<T> = Result<T, SpecError>;

/// The message of a panic, from what catch_unwind gives.
pub fn panic_text(p: &(dyn std::any::Any + Send)) -> String {
    p.downcast_ref::<&str>().map(|s| s.to_string()).or_else(|| p.downcast_ref::<String>().cloned()).unwrap_or_default()
}

// Text compared without case (`case: insensitive`). Keeps what was written.

#[derive(Clone, Debug, Default)]
pub struct CiText(pub String);

impl CiText {
    fn key(&self) -> String {
        self.0.to_lowercase()
    }
    pub fn as_str(&self) -> &str {
        &self.0
    }
}

impl PartialEq for CiText {
    fn eq(&self, other: &Self) -> bool {
        self.key() == other.key()
    }
}
impl Eq for CiText {}
impl Hash for CiText {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.key().hash(state)
    }
}
impl PartialOrd for CiText {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}
/// Code point order of the lowercase text: the same in every target.
impl Ord for CiText {
    fn cmp(&self, other: &Self) -> Ordering {
        self.key().cmp(&other.key())
    }
}
impl PartialEq<&str> for CiText {
    fn eq(&self, other: &&str) -> bool {
        self.key() == other.to_lowercase()
    }
}
impl PartialEq<str> for CiText {
    fn eq(&self, other: &str) -> bool {
        self.key() == other.to_lowercase()
    }
}
impl From<&str> for CiText {
    fn from(s: &str) -> Self {
        CiText(s.to_string())
    }
}
impl From<String> for CiText {
    fn from(s: String) -> Self {
        CiText(s)
    }
}
impl From<CiText> for String {
    fn from(s: CiText) -> Self {
        s.0
    }
}
impl fmt::Display for CiText {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

// Time: milliseconds since 1970-01-01T00:00:00Z.

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Timestamp(pub i64);

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Duration(pub i64);

impl Duration {
    pub fn minutes(n: i64) -> Self {
        Duration(n.saturating_mul(60_000))
    }
    pub fn hours(n: i64) -> Self {
        Duration(n.saturating_mul(3_600_000))
    }
    pub fn days(n: i64) -> Self {
        Duration(n.saturating_mul(86_400_000))
    }
}

/// The range of Timestamp: years 1 to 9999, UTC; a Duration is at most that long.
pub const MIN_TIME: i64 = -62_135_596_800_000;
pub const MAX_TIME: i64 = 253_402_300_799_999;
const MAX_SPAN: i64 = MAX_TIME - MIN_TIME;

/// n units of time (days(n), hours(n), minutes(n)), or invalid_input past any span.
pub fn span(n: i64, unit: i64, name: &str, at: &str) -> Res<Duration> {
    if n.unsigned_abs() > (MAX_SPAN / unit) as u64 {
        return Err(SpecError::rule("invalid_input", format!("{name}({n}) is longer than any span of time"), at));
    }
    Ok(Duration(n * unit))
}

fn out_of_range(at: &str) -> SpecError {
    SpecError::rule("invalid_input", "a time out of the range of years 1 to 9999", at)
}

/// An instant computed by + or -, or invalid_input past the range.
pub fn in_time(t: Timestamp, at: &str) -> Res<Timestamp> {
    if t.0 < MIN_TIME || t.0 > MAX_TIME { Err(out_of_range(at)) } else { Ok(t) }
}

/// A span computed by + or -, or invalid_input past the range.
pub fn in_span(d: Duration, at: &str) -> Res<Duration> {
    if d.0.unsigned_abs() > MAX_SPAN as u64 { Err(out_of_range(at)) } else { Ok(d) }
}

impl Add<Duration> for Duration {
    type Output = Duration;
    fn add(self, d: Duration) -> Duration {
        Duration(self.0.saturating_add(d.0))
    }
}
impl Sub<Duration> for Duration {
    type Output = Duration;
    fn sub(self, d: Duration) -> Duration {
        Duration(self.0.saturating_sub(d.0))
    }
}

impl Add<Duration> for Timestamp {
    type Output = Timestamp;
    fn add(self, d: Duration) -> Timestamp {
        Timestamp(self.0.saturating_add(d.0))
    }
}
impl Sub<Duration> for Timestamp {
    type Output = Timestamp;
    fn sub(self, d: Duration) -> Timestamp {
        Timestamp(self.0.saturating_sub(d.0))
    }
}
impl Sub<Timestamp> for Timestamp {
    type Output = Duration;
    fn sub(self, t: Timestamp) -> Duration {
        Duration(self.0.saturating_sub(t.0))
    }
}

fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let mp = (m + 9) % 12;
    let doy = (153 * mp + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146_097 + doe - 719_468
}

impl Timestamp {
    /// "2026-12-09T03:00:00Z", "2026-12-09T03:00Z" or "2026-12-09T03:00:00.250Z".
    pub fn parse(text: &str) -> Res<Timestamp> {
        let bad = || SpecError::new("invalid_input", format!("{text} is not a timestamp"));
        let t = text.strip_suffix('Z').ok_or_else(bad)?;
        let (t, millis) = match t.split_once('.') {
            Some((t, f)) if !f.is_empty() && f.len() <= 3 && f.bytes().all(|b| b.is_ascii_digit()) => {
                (t, format!("{f:0<3}")[..3].parse::<i64>().map_err(|_| bad())?)
            }
            Some(_) => return Err(bad()),
            None => (t, 0),
        };
        let (date, time) = t.split_once('T').ok_or_else(bad)?;
        let d: Vec<i64> = date.split('-').map(|p| p.parse().map_err(|_| bad())).collect::<Res<_>>()?;
        let h: Vec<i64> = time.split(':').map(|p| p.parse().map_err(|_| bad())).collect::<Res<_>>()?;
        if d.len() != 3 || h.len() < 2 || h.len() > 3 {
            return Err(bad());
        }
        let days = days_from_civil(d[0], d[1], d[2]);
        let secs = h[0] * 3600 + h[1] * 60 + h.get(2).copied().unwrap_or(0);
        Ok(Timestamp((days * 86_400 + secs) * 1000 + millis))
    }
}

// Values entering a field or an input.

#[derive(Clone, Copy, Debug, Default)]
pub struct Constraints {
    pub min: Option<f64>,
    pub max: Option<f64>,
    pub len_min: Option<usize>,
    pub len_max: Option<usize>,
    pub trim: bool,
}

impl Constraints {
    pub const NONE: Constraints = Constraints { min: None, max: None, len_min: None, len_max: None, trim: false };
}

pub fn text(v: impl Into<String>, at: &str, c: &Constraints) -> Res<String> {
    let s: String = v.into();
    let s = if c.trim { s.trim().to_string() } else { s };
    let n = s.chars().count();
    if let Some(min) = c.len_min {
        if n < min {
            return Err(SpecError::new("invalid_input", format!("{at} is shorter than {min}")));
        }
    }
    if let Some(max) = c.len_max {
        if n > max {
            return Err(SpecError::new("invalid_input", format!("{at} is longer than {max}")));
        }
    }
    Ok(s)
}

pub fn ci_text(v: impl Into<String>, at: &str, c: &Constraints) -> Res<CiText> {
    text(v, at, c).map(CiText)
}

/// A Date: text written YYYY-MM-DD, a day that exists.
pub fn day(v: impl Into<String>, at: &str, c: &Constraints) -> Res<String> {
    let s = text(v, at, c)?;
    let b = s.as_bytes();
    let digits = |r: std::ops::Range<usize>| r.clone().all(|i| b[i].is_ascii_digit());
    let ok = b.len() == 10 && b[4] == b'-' && b[7] == b'-' && digits(0..4) && digits(5..7) && digits(8..10) && {
        let (y, m, d): (i64, i64, i64) = (s[0..4].parse().unwrap(), s[5..7].parse().unwrap(), s[8..10].parse().unwrap());
        let leap = y % 4 == 0 && (y % 100 != 0 || y % 400 == 0);
        let days = [31, if leap { 29 } else { 28 }, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
        y >= 1 && (1..=12).contains(&m) && d >= 1 && d <= days[(m - 1) as usize]
    };
    if !ok {
        return Err(SpecError::new("invalid_input", format!("{at} is not a date (YYYY-MM-DD)")));
    }
    Ok(s)
}

pub fn email(v: impl Into<String>, at: &str, c: &Constraints) -> Res<String> {
    let s = text(v, at, c)?;
    let ok = match s.split_once('@') {
        Some((a, b)) => !a.is_empty() && !b.is_empty() && !b.contains('@') && !s.contains(char::is_whitespace),
        None => false,
    };
    if !ok {
        return Err(SpecError::new("invalid_input", format!("{at} is not an email")));
    }
    Ok(s)
}

/// The range of Integer: what JSON numbers and JavaScript hold exactly.
pub const MAX_INT: i64 = (1 << 53) - 1;

pub fn integer(v: i64, at: &str, c: &Constraints) -> Res<i64> {
    if v.unsigned_abs() > MAX_INT as u64 {
        return Err(SpecError::new("invalid_input", format!("{at} is not an integer")));
    }
    number(v as f64, at, c)?;
    Ok(v)
}

/// A Decimal written where an Integer goes (D50): its value, if it is whole.
pub fn whole(v: f64) -> Res<i64> {
    if !v.is_finite() || v.fract() != 0.0 || v.abs() > MAX_INT as f64 {
        return Err(SpecError::new("invalid_input", format!("{v} is not an integer")));
    }
    Ok(v as i64)
}

/// The check of a value an operation returns or emits (D51): a value that does not fit
/// its type is the specification's fault, not the caller's, so invalid_input becomes
/// invalid_output, at `at`.
pub fn outgoing<T>(at: &str, r: Res<T>) -> Res<T> {
    r.map_err(|e| if e.code == "invalid_input" { SpecError { code: "invalid_output".to_string(), ..e }.located(at) } else { e })
}

pub fn number(v: f64, at: &str, c: &Constraints) -> Res<f64> {
    if let Some(min) = c.min {
        if v < min {
            return Err(SpecError::new("invalid_input", format!("{at} is below {min}")));
        }
    }
    if let Some(max) = c.max {
        if v > max {
            return Err(SpecError::new("invalid_input", format!("{at} is above {max}")));
        }
    }
    Ok(v)
}

/// `many<...>`: no duplicates, first occurrence kept.
pub fn distinct<T: PartialEq>(v: Vec<T>) -> Vec<T> {
    let mut out: Vec<T> = Vec::new();
    for x in v {
        if !out.contains(&x) {
            out.push(x);
        }
    }
    out
}

/// distinct for a list of records from outside, which may be long: a set, not a
/// comparison of each with all.
pub fn distinct_ids<T: std::hash::Hash + Eq + Copy>(v: Vec<T>) -> Vec<T> {
    let mut seen = std::collections::HashSet::with_capacity(v.len());
    v.into_iter().filter(|x| seen.insert(*x)).collect()
}

// SicLang functions.

#[derive(Clone, Debug, PartialEq)]
pub struct Pair<T> {
    pub a: T,
    pub b: T,
}

pub fn consecutive<T: Clone>(xs: &[T]) -> Vec<Pair<T>> {
    xs.windows(2).map(|w| Pair { a: w[0].clone(), b: w[1].clone() }).collect()
}

/// The id of a record of an unlinkable entity (D40): 52 random bits, not taken yet, so
/// that the ids do not tell the order the records came in. The standard library's
/// randomly keyed hasher is the source: no dependency.
pub fn random_id(taken: impl Fn(i64) -> bool) -> i64 {
    use std::hash::{BuildHasher, Hasher};
    loop {
        let mut h = std::collections::hash_map::RandomState::new().build_hasher();
        h.write_u64(0);
        let id = (h.finish() >> 12) as i64 + 1;
        if !taken(id) {
            return id;
        }
    }
}

/// me.<field> (D39): the caller's record, or forbidden when the caller has none.
pub fn mine<T>(id: Option<T>, entity: &str, at: &str) -> Res<T> {
    id.ok_or_else(|| SpecError::rule("forbidden", format!("the caller has no {entity}"), at))
}

/// A text of the spec: a String, or a CiText compared without case.
pub trait SpecText {
    fn text(&self) -> &str;
    fn without_case(&self) -> bool {
        false
    }
}
impl SpecText for String {
    fn text(&self) -> &str {
        self
    }
}
impl SpecText for CiText {
    fn text(&self) -> &str {
        &self.0
    }
    fn without_case(&self) -> bool {
        true
    }
}

/// startsWith, endsWith and contains of the spec (CEL's): without case when either side
/// is a CiText, as ==.
pub fn text_has<A: SpecText, B: SpecText>(how: &str, a: &A, b: &B) -> bool {
    let ci = a.without_case() || b.without_case();
    let (x, y) = if ci { (a.text().to_lowercase(), b.text().to_lowercase()) } else { (a.text().to_string(), b.text().to_string()) };
    match how {
        "startsWith" => x.starts_with(&y),
        "endsWith" => x.ends_with(&y),
        _ => x.contains(&y),
    }
}

pub fn same_elements<T: PartialEq>(a: &[T], b: &[T]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut used = vec![false; b.len()];
    'outer: for x in a {
        for (i, y) in b.iter().enumerate() {
            if !used[i] && x == y {
                used[i] = true;
                continue 'outer;
            }
        }
        return false;
    }
    true
}

pub fn all_distinct<T: PartialEq>(a: &[T]) -> bool {
    a.iter().enumerate().all(|(i, x)| a[i + 1..].iter().all(|y| x != y))
}

/// The output of a page<E> query: one page, and its last record when more follow.
#[derive(Clone, Debug, PartialEq)]
pub struct Page<T> {
    pub items: Vec<T>,
    pub next: Option<T>,
}

/// Order for order_by: missing values last.
pub fn order<T: PartialOrd>(a: &Option<T>, b: &Option<T>) -> Ordering {
    match (a, b) {
        (None, None) => Ordering::Equal,
        (None, Some(_)) => Ordering::Greater,
        (Some(_), None) => Ordering::Less,
        (Some(x), Some(y)) => x.partial_cmp(y).unwrap_or(Ordering::Equal),
    }
}

// Reads. The memory store gives every id and the app checks the whole condition; a store
// with SQL runs `sql` with `params` and the app checks only what SQL could not express.

/// A read: `params` is None when the app could not compute them (a parameter guarded by
/// a condition on the row); the store then gives every id, as the memory store does.
pub struct Query {
    pub sql: &'static str,
    pub params: Option<Vec<Option<String>>>,
}

pub struct Selected {
    pub ids: Vec<i64>,
    /// True when the SQL ran: WHERE and ORDER BY are done.
    pub applied: bool,
}

/// The records a request read, for its incident (docs/autofix.md): the stores note what
/// they give, a read forgets what it looked at for a candidate it did not keep. One
/// request at a time, so one log per store.
#[derive(Debug, Default)]
pub struct Reads(RefCell<Option<Vec<(&'static str, i64)>>>);

impl Reads {
    pub fn start(&self) {
        *self.0.borrow_mut() = Some(Vec::new());
    }
    /// What was read since start; the log stops.
    pub fn stop(&self) -> BTreeSet<(&'static str, i64)> {
        self.0.borrow_mut().take().unwrap_or_default().into_iter().collect()
    }
    pub fn note(&self, entity: &'static str, id: i64) {
        if let Some(log) = self.0.borrow_mut().as_mut() {
            log.push((entity, id));
        }
    }
    pub fn mark(&self) -> usize {
        self.0.borrow().as_ref().map_or(0, |log| log.len())
    }
    pub fn forget(&self, mark: usize) {
        if let Some(log) = self.0.borrow_mut().as_mut() {
            log.truncate(mark);
        }
    }
}

// JSON, for structs and lists stored as jsonb. Numbers keep their text.

#[derive(Clone, Debug, PartialEq)]
pub enum Json {
    Null,
    Bool(bool),
    Num(String),
    Str(String),
    Arr(Vec<Json>),
    Obj(Vec<(String, Json)>),
}

static JSON_NULL: Json = Json::Null;

impl Json {
    pub fn get(&self, key: &str) -> &Json {
        match self {
            Json::Obj(fields) => fields.iter().find(|(k, _)| k == key).map(|(_, v)| v).unwrap_or(&JSON_NULL),
            _ => &JSON_NULL,
        }
    }

    pub fn parse(text: &str) -> Res<Json> {
        let mut p = JsonParser { s: text.as_bytes(), i: 0 };
        let v = p.value()?;
        p.ws();
        if p.i != p.s.len() {
            return Err(p.err());
        }
        Ok(v)
    }

    fn write(&self, out: &mut String) {
        match self {
            Json::Null => out.push_str("null"),
            Json::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
            Json::Num(n) => out.push_str(n),
            Json::Str(s) => {
                out.push('"');
                for c in s.chars() {
                    match c {
                        '"' => out.push_str("\\\""),
                        '\\' => out.push_str("\\\\"),
                        '\n' => out.push_str("\\n"),
                        '\r' => out.push_str("\\r"),
                        '\t' => out.push_str("\\t"),
                        c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
                        c => out.push(c),
                    }
                }
                out.push('"');
            }
            Json::Arr(xs) => {
                out.push('[');
                for (i, x) in xs.iter().enumerate() {
                    if i > 0 {
                        out.push(',');
                    }
                    x.write(out);
                }
                out.push(']');
            }
            Json::Obj(fields) => {
                out.push('{');
                for (i, (k, v)) in fields.iter().enumerate() {
                    if i > 0 {
                        out.push(',');
                    }
                    Json::Str(k.clone()).write(out);
                    out.push(':');
                    v.write(out);
                }
                out.push('}');
            }
        }
    }
}

impl fmt::Display for Json {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let mut s = String::new();
        self.write(&mut s);
        f.write_str(&s)
    }
}

struct JsonParser<'a> {
    s: &'a [u8],
    i: usize,
}

impl JsonParser<'_> {
    fn err(&self) -> SpecError {
        SpecError::new("internal", format!("bad JSON at byte {}", self.i))
    }
    fn ws(&mut self) {
        while self.i < self.s.len() && (self.s[self.i] as char).is_ascii_whitespace() {
            self.i += 1;
        }
    }
    fn eat(&mut self, word: &str) -> Res<()> {
        if self.s[self.i..].starts_with(word.as_bytes()) {
            self.i += word.len();
            Ok(())
        } else {
            Err(self.err())
        }
    }
    fn value(&mut self) -> Res<Json> {
        self.ws();
        match self.s.get(self.i).copied() {
            Some(b'n') => self.eat("null").map(|_| Json::Null),
            Some(b't') => self.eat("true").map(|_| Json::Bool(true)),
            Some(b'f') => self.eat("false").map(|_| Json::Bool(false)),
            Some(b'"') => self.string().map(Json::Str),
            Some(b'[') => {
                self.i += 1;
                let mut xs = Vec::new();
                self.ws();
                if self.s.get(self.i) == Some(&b']') {
                    self.i += 1;
                    return Ok(Json::Arr(xs));
                }
                loop {
                    xs.push(self.value()?);
                    self.ws();
                    match self.s.get(self.i) {
                        Some(b',') => self.i += 1,
                        Some(b']') => {
                            self.i += 1;
                            return Ok(Json::Arr(xs));
                        }
                        _ => return Err(self.err()),
                    }
                }
            }
            Some(b'{') => {
                self.i += 1;
                let mut fields = Vec::new();
                self.ws();
                if self.s.get(self.i) == Some(&b'}') {
                    self.i += 1;
                    return Ok(Json::Obj(fields));
                }
                loop {
                    self.ws();
                    let k = self.string()?;
                    self.ws();
                    self.eat(":")?;
                    let v = self.value()?;
                    fields.push((k, v));
                    self.ws();
                    match self.s.get(self.i) {
                        Some(b',') => self.i += 1,
                        Some(b'}') => {
                            self.i += 1;
                            return Ok(Json::Obj(fields));
                        }
                        _ => return Err(self.err()),
                    }
                }
            }
            Some(c) if c == b'-' || c.is_ascii_digit() => {
                let start = self.i;
                while self.i < self.s.len() && matches!(self.s[self.i], b'-' | b'+' | b'.' | b'e' | b'E' | b'0'..=b'9') {
                    self.i += 1;
                }
                Ok(Json::Num(String::from_utf8_lossy(&self.s[start..self.i]).into_owned()))
            }
            _ => Err(self.err()),
        }
    }
    fn string(&mut self) -> Res<String> {
        self.eat("\"")?;
        let mut out: Vec<u8> = Vec::new();
        loop {
            match self.s.get(self.i).copied() {
                None => return Err(self.err()),
                Some(b'"') => {
                    self.i += 1;
                    return String::from_utf8(out).map_err(|_| self.err());
                }
                Some(b'\\') => {
                    let c = self.s.get(self.i + 1).copied().ok_or_else(|| self.err())?;
                    self.i += 2;
                    let ch = match c {
                        b'"' => '"',
                        b'\\' => '\\',
                        b'/' => '/',
                        b'b' => '\u{8}',
                        b'f' => '\u{c}',
                        b'n' => '\n',
                        b'r' => '\r',
                        b't' => '\t',
                        b'u' => {
                            let hex = |p: &Self, at: usize| -> Res<u32> {
                                let h = p.s.get(at..at + 4).ok_or_else(|| p.err())?;
                                u32::from_str_radix(std::str::from_utf8(h).map_err(|_| p.err())?, 16).map_err(|_| p.err())
                            };
                            let mut code = hex(self, self.i)?;
                            self.i += 4;
                            if (0xD800..0xDC00).contains(&code) && self.s[self.i..].starts_with(b"\\u") {
                                let low = hex(self, self.i + 2)?;
                                self.i += 6;
                                code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00);
                            }
                            char::from_u32(code).ok_or_else(|| self.err())?
                        }
                        _ => return Err(self.err()),
                    };
                    let mut buf = [0u8; 4];
                    out.extend_from_slice(ch.encode_utf8(&mut buf).as_bytes());
                }
                Some(c) => {
                    out.push(c);
                    self.i += 1;
                }
            }
        }
    }
}

/// A value inside a JSON column.
pub trait JsonValue: Sized {
    fn to_json(&self) -> Json;
    fn from_json(j: &Json) -> Res<Self>;
}

fn json_err(what: &str, j: &Json) -> SpecError {
    SpecError::new("internal", format!("{j} is not {what}"))
}

impl JsonValue for i64 {
    fn to_json(&self) -> Json {
        Json::Num(self.to_string())
    }
    fn from_json(j: &Json) -> Res<Self> {
        match j {
            Json::Num(n) => n.parse().map_err(|_| json_err("an integer", j)),
            _ => Err(json_err("an integer", j)),
        }
    }
}
impl JsonValue for f64 {
    fn to_json(&self) -> Json {
        Json::Num(format!("{self:?}"))
    }
    fn from_json(j: &Json) -> Res<Self> {
        match j {
            Json::Num(n) => n.parse().map_err(|_| json_err("a number", j)),
            _ => Err(json_err("a number", j)),
        }
    }
}
impl JsonValue for bool {
    fn to_json(&self) -> Json {
        Json::Bool(*self)
    }
    fn from_json(j: &Json) -> Res<Self> {
        match j {
            Json::Bool(b) => Ok(*b),
            _ => Err(json_err("a boolean", j)),
        }
    }
}
impl JsonValue for String {
    fn to_json(&self) -> Json {
        Json::Str(self.clone())
    }
    fn from_json(j: &Json) -> Res<Self> {
        match j {
            Json::Str(s) => Ok(s.clone()),
            _ => Err(json_err("text", j)),
        }
    }
}
impl JsonValue for CiText {
    fn to_json(&self) -> Json {
        Json::Str(self.0.clone())
    }
    fn from_json(j: &Json) -> Res<Self> {
        String::from_json(j).map(CiText)
    }
}
impl JsonValue for Timestamp {
    fn to_json(&self) -> Json {
        self.0.to_json()
    }
    fn from_json(j: &Json) -> Res<Self> {
        i64::from_json(j).map(Timestamp)
    }
}
impl JsonValue for Duration {
    fn to_json(&self) -> Json {
        self.0.to_json()
    }
    fn from_json(j: &Json) -> Res<Self> {
        i64::from_json(j).map(Duration)
    }
}
impl<T: JsonValue> JsonValue for Option<T> {
    fn to_json(&self) -> Json {
        self.as_ref().map(|x| x.to_json()).unwrap_or(Json::Null)
    }
    fn from_json(j: &Json) -> Res<Self> {
        if *j == Json::Null {
            Ok(None)
        } else {
            T::from_json(j).map(Some)
        }
    }
}
impl<T: JsonValue> JsonValue for Vec<T> {
    fn to_json(&self) -> Json {
        Json::Arr(self.iter().map(|x| x.to_json()).collect())
    }
    fn from_json(j: &Json) -> Res<Self> {
        match j {
            Json::Arr(xs) => xs.iter().map(T::from_json).collect(),
            _ => Err(json_err("a list", j)),
        }
    }
}

/// A value as Postgres reads and writes it: text, or NULL (see targets/postgres/sql.py).
pub trait SqlText: Sized {
    fn to_sql(&self) -> Option<String>;
    fn from_sql(s: Option<String>) -> Res<Self>;
}

/// How a list is stored: records as a Postgres array, the rest as JSON.
pub trait SqlList: Sized {
    fn list_to_sql(xs: &[Self]) -> String;
    fn list_from_sql(s: &str) -> Res<Vec<Self>>;
}

pub fn need(s: Option<String>) -> Res<String> {
    s.ok_or_else(|| SpecError::new("internal", "NULL in a required column"))
}

fn parsed<T: std::str::FromStr>(s: Option<String>, what: &str) -> Res<T> {
    let s = need(s)?;
    s.parse().map_err(|_| SpecError::new("internal", format!("{s} is not {what}")))
}

pub fn json_list_to_sql<T: JsonValue>(xs: &[T]) -> String {
    Json::Arr(xs.iter().map(|x| x.to_json()).collect()).to_string()
}

pub fn json_list_from_sql<T: JsonValue>(s: &str) -> Res<Vec<T>> {
    Vec::<T>::from_json(&Json::parse(s)?)
}

/// `{1,2,3}`, a Postgres array of ids.
pub fn array_to_sql(xs: &[i64]) -> String {
    format!("{{{}}}", xs.iter().map(|x| x.to_string()).collect::<Vec<_>>().join(","))
}

pub fn array_from_sql(s: &str) -> Res<Vec<i64>> {
    let inner = s.trim().trim_start_matches('{').trim_end_matches('}');
    inner
        .split(',')
        .filter(|x| !x.trim().is_empty())
        .map(|x| x.trim().parse().map_err(|_| SpecError::new("internal", format!("{s} is not a list of ids"))))
        .collect()
}

impl SqlText for i64 {
    fn to_sql(&self) -> Option<String> {
        Some(self.to_string())
    }
    fn from_sql(s: Option<String>) -> Res<Self> {
        parsed(s, "an integer")
    }
}
impl SqlText for f64 {
    fn to_sql(&self) -> Option<String> {
        Some(format!("{self:?}"))
    }
    fn from_sql(s: Option<String>) -> Res<Self> {
        parsed(s, "a number")
    }
}
impl SqlText for bool {
    fn to_sql(&self) -> Option<String> {
        Some(self.to_string())
    }
    fn from_sql(s: Option<String>) -> Res<Self> {
        match need(s)?.as_str() {
            "true" | "t" => Ok(true),
            "false" | "f" => Ok(false),
            other => Err(SpecError::new("internal", format!("{other} is not a boolean"))),
        }
    }
}
impl SqlText for String {
    fn to_sql(&self) -> Option<String> {
        Some(self.clone())
    }
    fn from_sql(s: Option<String>) -> Res<Self> {
        need(s)
    }
}
impl SqlText for CiText {
    fn to_sql(&self) -> Option<String> {
        Some(self.0.clone())
    }
    fn from_sql(s: Option<String>) -> Res<Self> {
        need(s).map(CiText)
    }
}
impl SqlText for Timestamp {
    fn to_sql(&self) -> Option<String> {
        Some(self.0.to_string())
    }
    fn from_sql(s: Option<String>) -> Res<Self> {
        parsed(s, "a timestamp").map(Timestamp)
    }
}
impl SqlText for Duration {
    fn to_sql(&self) -> Option<String> {
        Some(self.0.to_string())
    }
    fn from_sql(s: Option<String>) -> Res<Self> {
        parsed(s, "a duration").map(Duration)
    }
}
impl<T: SqlText> SqlText for Option<T> {
    fn to_sql(&self) -> Option<String> {
        self.as_ref().and_then(|x| x.to_sql())
    }
    fn from_sql(s: Option<String>) -> Res<Self> {
        match s {
            None => Ok(None),
            some => T::from_sql(some).map(Some),
        }
    }
}
impl<T: SqlList> SqlText for Vec<T> {
    fn to_sql(&self) -> Option<String> {
        Some(T::list_to_sql(self))
    }
    fn from_sql(s: Option<String>) -> Res<Self> {
        T::list_from_sql(&need(s)?)
    }
}

macro_rules! json_lists {
    ($($t:ty),*) => {$(
        impl SqlList for $t {
            fn list_to_sql(xs: &[Self]) -> String {
                json_list_to_sql(xs)
            }
            fn list_from_sql(s: &str) -> Res<Vec<Self>> {
                json_list_from_sql(s)
            }
        }
    )*};
}
json_lists!(i64, f64, bool, String, CiText, Timestamp, Duration);
