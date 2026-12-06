// The semantics of SicLang for this backend: a small runtime, written for this project
// and knowing nothing about shopping lists. Everything it checks comes from the IR that
// sic writes (SIC_IR, else <project>/.sic/ir.json): the types and their constraints, the
// line of every rule (`at`), the transitions, the `unique` keys, the steps' lines. The
// application (app.ts) writes only what each operation does.
//
// What it gives the application:
//   - the values of the language: Integer within ±(2^53 - 1), checked when written; text
//     with trim, length (in code points) and case-insensitive comparison and order (code
//     points of the lower-case text); Email; Date; Timestamp (milliseconds, years 1 to
//     9999); Duration; enums; structs; references; lists and many<...> sets;
//   - the error model: SpecError(code, at), every `at` read from the IR, never written by
//     hand; the order of the checks: the time, the user, the name, the input (its shape,
//     then its constraints and records in the order of the input), the permission;
//   - transactions: every call works on an overlay of the store, checks `unique` keys and
//     invariants that read what it wrote, and commits at once or not at all; deletes
//     follow on_delete; reactions run after the commit, each in its own transaction;
//   - ordering (missing values last, ties by creation order) and pages by cursor;
//   - integrations with on_failure, free logic with its requires and guarantees;
//   - the service: call, allowed, seed, dump, schedule, logic, pin, by name with JSON.
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const MAX_INT = 2 ** 53 - 1;
const DAY = 86_400_000;
const MIN_TS = utc(1, 1, 1); // 0001-01-01T00:00:00.000Z
const MAX_TS = utc(9999, 12, 31, 23, 59, 59, 999);
const MAX_DURATION = MAX_TS - MIN_TS;

// ------------------------------------------------------------------------------ errors

/** An error of the specification: its code and the line of the rule that rejected. */
export class SpecError extends Error {
  code: string;
  at: string | null;
  detail: string;
  constructor(code: string, at: string | null = null, detail?: string) {
    super(detail ? `${code}: ${detail}` : code);
    this.code = code;
    this.at = at ?? null;
    this.detail = detail ?? (at ? `at ${at}` : code);
  }
}

const bad = (at: string | null | undefined, what: string) => new SpecError("invalid_input", at ?? null, what);

/** A declaration by name: only the object's own keys (a name may be "constructor"). */
export const own = (table: Record<string, any> | undefined, name: unknown): any =>
  table && typeof name === "string" && Object.hasOwn(table, name) ? table[name] : undefined;

// ------------------------------------------------------------------------------ text

// The white space Python's str.strip() removes: the interpreter's `trim`.
const SPACE = "\\t\\n\\v\\f\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const TRIM = new RegExp(`^[${SPACE}]+|[${SPACE}]+$`, "g");

export const trim = (s: string) => s.replace(TRIM, "");
export const length = (s: string) => { let n = 0; for (const _ of s) n++; return n; };
export const fold = (s: string) => s.toLowerCase();

/** Code point order (JavaScript's < compares UTF-16 units). */
export function compareText(a: string, b: string): number {
  if (a === b) return 0;
  const x = a[Symbol.iterator](), y = b[Symbol.iterator]();
  for (;;) {
    const p = x.next(), q = y.next();
    if (p.done) return q.done ? 0 : -1;
    if (q.done) return 1;
    const c = p.value.codePointAt(0)!, d = q.value.codePointAt(0)!;
    if (c !== d) return c < d ? -1 : 1;
  }
}

// ------------------------------------------------------------------------------ time

const TS = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(\.\d{1,3})?Z$/;
const DATE = /^(\d{4})-(\d{2})-(\d{2})$/;
const EMAIL = /^[^@\s]+@[^@\s]+$/;

const daysIn = (y: number, m: number) => [31, y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0) ? 29 : 28,
  31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1];

function utc(y: number, mo: number, d: number, h = 0, mi = 0, s = 0, ms = 0): number {
  const t = new Date(0);
  t.setUTCFullYear(y, mo - 1, d);
  t.setUTCHours(h, mi, s, ms);
  return t.getTime();
}

/** An instant written YYYY-MM-DDTHH:MM:SS[.sss]Z: its milliseconds, or null. */
export function parseInstant(s: unknown): number | null {
  const m = typeof s === "string" ? TS.exec(s) : null;
  if (!m) return null;
  const [y, mo, d, h, mi, se] = m.slice(1, 7).map(Number);
  if (y < 1 || mo < 1 || mo > 12 || d < 1 || d > daysIn(y, mo) || h > 23 || mi > 59 || se > 59) return null;
  return utc(y, mo, d, h, mi, se, m[7] ? Math.round(Number(m[7]) * 1000) : 0);
}

export const formatInstant = (ms: number) => new Date(ms).toISOString();

function isDate(s: unknown): boolean {
  const m = typeof s === "string" ? DATE.exec(s) : null;
  if (!m) return false;
  const [y, mo, d] = m.slice(1).map(Number);
  return y >= 1 && mo >= 1 && mo <= 12 && d >= 1 && d <= daysIn(y, mo);
}

export function instant(ms: number, at: string | null): number {
  if (!(ms >= MIN_TS && ms <= MAX_TS)) throw bad(at, "the instant is out of range");
  return ms;
}

export function duration(ms: number, at: string | null): number {
  if (!(Math.abs(ms) <= MAX_DURATION)) throw bad(at, "the duration is out of range");
  return ms;
}

export const days = (n: number, at: string | null) => duration(n * DAY, at);
export const hours = (n: number, at: string | null) => duration(n * 3_600_000, at);
export const minutes = (n: number, at: string | null) => duration(n * 60_000, at);

/** date(t): the day of the instant in the project's time zone. */
export function dateOf(ms: number, timeZone: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" })
    .format(new Date(ms));
}

// ------------------------------------------------------------------------------ the IR

export type TypeRef = { kind: string; name?: string; of?: TypeRef; many?: boolean; optional?: boolean };
export type Constraints = { length?: { min?: number; max?: number }; min?: number; max?: number; trim?: boolean; case?: string };
export type Rec = { id: number; [field: string]: any };
// deno-lint-ignore no-explicit-any
type Json = any;

/** The IR, with the lookups that give every rule its line. */
export class Spec {
  ir: Json;
  timezone: string;
  constructor(ir: Json) {
    this.ir = ir;
    this.timezone = ir.project?.timezone ?? "UTC";
  }

  /** SIC_IR, else the IR `sic ir` writes in the project (<project>/.sic/ir.json). */
  static load(path?: string): Spec {
    const here = dirname(fileURLToPath(import.meta.url));
    const file = path ?? process.env.SIC_IR ?? resolve(here, "../../.sic/ir.json");
    return new Spec(JSON.parse(readFileSync(file, "utf8")));
  }

  get entities(): Record<string, Json> { return this.ir.entities; }
  get operations(): Record<string, Json> { return this.ir.operations; }

  unit(name: string): Json {
    return this.ir.operations[name] ?? this.ir.reactions[name] ?? this.ir.schedules[name];
  }

  /** A type without aliases, with the constraints of the aliases and of its place. */
  resolve(t: TypeRef, cons?: Constraints): { t: TypeRef; cons: Constraints } {
    let c: Constraints = {};
    while (t.kind === "alias") {
      const d = this.ir.types[t.name!];
      c = { ...d.constraints, ...c };
      t = { ...d.base, optional: t.optional };
    }
    return { t, cons: { ...c, ...cons } };
  }

  insensitive(t: TypeRef, cons?: Constraints): boolean {
    return this.resolve(t, cons).cons.case === "insensitive";
  }

  field(entity: string, name: string): Json {
    return this.ir.entities[entity].fields[name];
  }

  enumValues(name: string): string[] {
    if (name.endsWith(".state")) return this.ir.entities[name.slice(0, -6)].states.values;
    return this.ir.types[name].values;
  }

  /** Every step of a unit, depth first. */
  steps(unit: string): Json[] {
    const out: Json[] = [];
    const walk = (steps: Json[] | undefined) => {
      for (const s of steps ?? []) { out.push(s); walk(s.then); walk(s.else); }
    };
    walk(this.unit(unit).steps);
    return out;
  }

  /** The line of the nth step of `unit` with this op and these fields (a require by its error). */
  atStep(unit: string, op: string, match: Record<string, unknown> = {}, nth = 0): string | null {
    const found = this.steps(unit).filter((s) => s.op === op && Object.entries(match).every(([k, v]) => s[k] === v));
    if (found.length <= nth) throw new Error(`${unit}: no step ${op} ${JSON.stringify(match)} in the IR`);
    return found[nth].at ?? null;
  }

  /** The line of the nth expression node of `unit` with these fields (k, op, fn). */
  atNode(unit: string, match: Record<string, unknown>, nth = 0): string | null {
    const found: string[] = [];
    const walk = (x: Json) => {
      if (Array.isArray(x)) x.forEach(walk);
      else if (x && typeof x === "object") {
        if (x.k && x.at && Object.entries(match).every(([k, v]) => x[k] === v)) found.push(x.at);
        Object.values(x).forEach(walk);
      }
    };
    walk(this.unit(unit).steps);
    if (found.length <= nth) throw new Error(`${unit}: no node ${JSON.stringify(match)} in the IR`);
    return found[nth];
  }

  /** The inputs the permission of an operation reads, in the order of the input. */
  permissionInputs(name: string): Set<string> {
    const op = this.ir.operations[name], seen = new Set<string>();
    const walk = (x: Json) => {
      if (Array.isArray(x)) x.forEach(walk);
      else if (x && typeof x === "object") {
        if (x.k === "field" && x.of?.k === "var" && x.of.name === "input") seen.add(x.name);
        Object.values(x).forEach(walk);
      }
    };
    if (op.permission.kind === "expr") walk(op.permission.expr.ast);
    return seen;
  }

  // ---------------------------------------------------------------------------- values

  /**
   * A value entering an input, a field or a record, checked against its type. Phase 1 is
   * its shape (JSON types, required values, integer range): wire values become internal
   * ones (an instant becomes milliseconds). Phase 2 is its constraints (trim, length, min,
   * max, the form of an email) and its records (`exists`, else not_found). The caller
   * gives each phase its line: the shape of an input comes from no rule (null).
   */
  check(v: unknown, type: TypeRef, cons: Constraints | undefined, at: string | null,
    o: { phase: 1 | 2 | 3; wire?: boolean; exists?: (entity: string, id: number) => boolean }): unknown {
    const { t, cons: c } = this.resolve(type, cons);
    if (v === null || v === undefined) {
      if (t.optional) return null;
      throw bad(at, "a required value is missing");
    }
    if (o.phase & 1) v = this.shape(v, t, at, !!o.wire, o);
    if (o.phase & 2) v = this.constrain(v, t, c, at, o);
    return v;
  }

  private shape(v: unknown, t: TypeRef, at: string | null, wire: boolean, o: Json): unknown {
    switch (t.kind) {
      case "scalar":
        return scalar(v, t.name!, at, wire);
      case "enum":
        if (typeof v !== "string" || !this.enumValues(t.name!).includes(v)) throw bad(at, `not a value of ${t.name}`);
        return v;
      case "entity":
        if (typeof v !== "number" || !Number.isInteger(v) || Math.abs(v) > MAX_INT) throw bad(at, `not a reference to ${t.name}`);
        return v;
      case "struct": {
        const fields = this.ir.types[t.name!].fields;
        if (!v || typeof v !== "object" || Array.isArray(v)) throw bad(at, `not a ${t.name}`);
        for (const k of Object.keys(v)) if (!Object.hasOwn(fields, k)) throw bad(at, `${t.name} has no field ${k}`);
        const out: Record<string, unknown> = {};
        for (const [f, d] of Object.entries<Json>(fields)) {
          out[f] = this.check((v as Json)[f], d.type, d.constraints, at, { ...o, phase: 1 });
        }
        return out;
      }
      case "list": {
        if (!Array.isArray(v)) throw bad(at, "not a list");
        const items = v.map((x) => this.check(x, { ...t.of!, optional: false }, undefined, at, { ...o, phase: 1 }));
        return t.many ? [...new Set(items)] : items;
      }
    }
    throw new Error(`no values of kind ${t.kind}`);
  }

  private constrain(v: unknown, t: TypeRef, c: Constraints, at: string | null, o: Json): unknown {
    if (v === null) return v;
    if (t.kind === "scalar" && typeof v === "string") {
      if (t.name === "Email" && !EMAIL.test(v)) throw bad(at, "not an email");
      if (c.trim) v = trim(v as string);
      if (c.length) {
        const n = length(v as string);
        if ((c.length.min !== undefined && n < c.length.min) || (c.length.max !== undefined && n > c.length.max)) {
          throw bad(at, `${n} characters, outside ${c.length.min ?? ""}..${c.length.max ?? ""}`);
        }
      }
    }
    if (t.kind === "scalar" && typeof v === "number") {
      if (c.min !== undefined && v < c.min) throw bad(at, `${v} is less than ${c.min}`);
      if (c.max !== undefined && v > c.max) throw bad(at, `${v} is more than ${c.max}`);
    }
    if (t.kind === "entity" && o.exists && !o.exists(t.name!, v as number)) {
      throw new SpecError("not_found", at, `no ${t.name} ${v}`);
    }
    if (t.kind === "struct") {
      const fields = this.ir.types[t.name!].fields, out: Record<string, unknown> = {};
      for (const [f, d] of Object.entries<Json>(fields)) out[f] = this.check((v as Json)[f], d.type, d.constraints, at, { ...o, phase: 2 });
      return out;
    }
    if (t.kind === "list") return (v as unknown[]).map((x) => this.check(x, { ...t.of!, optional: false }, undefined, at, { ...o, phase: 2 }));
    return v;
  }

  /** An internal value as JSON: instants as text with milliseconds. */
  wire(v: unknown, type: TypeRef): unknown {
    if (v === null || v === undefined) return null;
    const { t } = this.resolve(type);
    if (t.kind === "scalar" && t.name === "Timestamp") return formatInstant(v as number);
    if (t.kind === "struct") {
      const out: Record<string, unknown> = {};
      for (const [f, d] of Object.entries<Json>(this.ir.types[t.name!].fields)) out[f] = this.wire((v as Json)[f], d.type);
      return out;
    }
    if (t.kind === "list") return (v as unknown[]).map((x) => this.wire(x, t.of!));
    return v;
  }

  /** A whole record as JSON: its id, its fields, its state. */
  record(entity: string, r: Rec): Json {
    const e = this.ir.entities[entity], out: Json = { id: r.id };
    for (const [f, d] of Object.entries<Json>(e.fields)) out[f] = this.wire(r[f], d.type);
    if (e.states) out.state = r.state;
    return out;
  }

  /** Whether two values of this field are equal (a case-insensitive text without case). */
  same(entity: string, field: string, a: unknown, b: unknown): boolean {
    const f = this.field(entity, field);
    if (typeof a === "string" && typeof b === "string" && this.insensitive(f.type, f.constraints)) return fold(a) === fold(b);
    return equal(a, b);
  }
}

function scalar(v: unknown, name: string, at: string | null, wire: boolean): unknown {
  switch (name) {
    case "Text":
    case "Email":
      if (typeof v !== "string") throw bad(at, "not a text");
      return v;
    case "Integer":
      if (typeof v !== "number" || !Number.isInteger(v) || Math.abs(v) > MAX_INT) throw bad(at, "not an integer in ±(2^53 - 1)");
      return v === 0 ? 0 : v;
    case "Decimal":
      if (typeof v !== "number" || !Number.isFinite(v)) throw bad(at, "not a number");
      return v;
    case "Boolean":
      if (typeof v !== "boolean") throw bad(at, "not true or false");
      return v;
    case "Date":
      if (!isDate(v)) throw bad(at, "not a day written YYYY-MM-DD");
      return v;
    case "Timestamp": {
      const ms = wire ? parseInstant(v) : typeof v === "number" ? v : null;
      if (ms === null) throw bad(at, "not an instant");
      return instant(ms, at);
    }
    case "Duration":
      // milliseconds within the range of Integer, as the interpreter reads them: only a span
      // the spec computes (days(n), a sum) must fit in years 1 to 9999
      if (typeof v !== "number" || !Number.isInteger(v) || Math.abs(v) > MAX_INT) throw bad(at, "not a duration in milliseconds within ±(2^53 - 1)");
      return v === 0 ? 0 : v;
  }
  throw new Error(`no scalar ${name}`);
}

export function equal(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (a === null || b === null || typeof a !== "object" || typeof b !== "object") return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a as object), kb = Object.keys(b as object);
  return ka.length === kb.length && ka.every((k) => equal((a as Json)[k], (b as Json)[k]));
}

// ------------------------------------------------------------------------------ the store

/** Where the records live: memory, SQLite, anything that commits a batch atomically. */
export interface Store {
  /** A record, or undefined. The runtime never changes what it gets. */
  get(entity: string, id: number): Rec | undefined;
  /** The records whose fields equal these values (all if none), by id. */
  select(entity: string, eq: Record<string, unknown>): Rec[];
  /** The last id given, to a record of any entity (one counter: ids are never reused). */
  lastId(): number;
  /** Writes (a record) and deletes (null) at once, with the new last id, or nothing. */
  commit(changes: Map<string, Map<number, Rec | null>>, lastId: number): void;
  close?(): void;
}

// ------------------------------------------------------------------------------ the application

export type Handler = (tx: Tx, input: Json) => unknown | Promise<unknown>;
export type Logic = {
  requires: Record<string, (input: Json) => boolean>;
  run: (input: Json) => unknown;
  guarantees: Record<string, (input: Json, output: Json) => boolean>;
};
/** What the project writes: a function for every unit the IR declares. */
export type App = {
  operations: Record<string, Handler>;
  /** The `permission` of every operation whose permission is an expression. */
  permissions: Record<string, (tx: Tx, input: Json) => boolean>;
  reactions: Record<string, Handler>;
  schedules: Record<string, (tx: Tx) => unknown | Promise<unknown>>;
  logic: Record<string, Logic>;
};
export type Integrations = Record<string, Record<string, (...args: Json[]) => Promise<unknown>>>;

/** What the IR declares and the application does not write. */
export function missing(spec: Spec, app: App): string[] {
  const ir = spec.ir, out: string[] = [];
  for (const [n, op] of Object.entries<Json>(ir.operations)) {
    if (!app.operations[n]) out.push(`operation ${n}`);
    if (op.permission.kind === "expr" && !app.permissions[n]) out.push(`permission ${n}`);
  }
  for (const n of Object.keys(ir.reactions)) if (!app.reactions[n]) out.push(`reaction ${n}`);
  for (const n of Object.keys(ir.schedules)) if (!app.schedules[n]) out.push(`schedule ${n}`);
  for (const [n, l] of Object.entries<Json>(ir.logic)) {
    const impl = app.logic[n];
    if (!impl) { out.push(`logic ${n}`); continue; }
    for (const r of Object.keys(l.requires ?? {})) if (!impl.requires[r]) out.push(`logic ${n} requires ${r}`);
    for (const g of Object.keys(l.guarantees ?? {})) if (!impl.guarantees[g]) out.push(`logic ${n} guarantee ${g}`);
  }
  return out;
}

// ------------------------------------------------------------------------------ transactions

type Event = [string, Record<string, unknown>];

/** One call: an overlay of the store, `me`, `now`, the events it emits. */
export class Tx {
  spec: Spec;
  me: number | null;
  now: number;
  unit: string;
  service: Service;
  writes = new Map<string, Map<number, Rec | null>>();
  written = new Set<string>();
  events: Event[] = [];
  /** The records given to the code, for an incident. */
  read = new Map<string, Set<number>>();
  /** The last id this transaction gave: the store's counter moves only if it commits. */
  lastId: number;

  constructor(service: Service, me: number | null, now: number, unit: string) {
    this.service = service;
    this.spec = service.spec;
    this.me = me;
    this.now = now;
    this.unit = unit;
    this.lastId = service.store.lastId();
  }

  private store() { return this.service.store; }

  /** Writes what the transaction did, at once. */
  commit(): void {
    this.store().commit(this.writes, this.lastId);
  }

  private note(entity: string, id: number) {
    let s = this.read.get(entity);
    if (!s) this.read.set(entity, (s = new Set()));
    s.add(id);
  }

  // -- reads

  find(entity: string, id: number): Rec | null {
    const over = this.writes.get(entity);
    const r = over?.has(id) ? over.get(id) : this.store().get(entity, id);
    if (!r) return null;
    this.note(entity, id);
    return structuredClone(r);
  }

  get(entity: string, ref: number | Rec): Rec {
    const id = typeof ref === "number" ? ref : ref.id;
    const r = this.find(entity, id);
    if (!r) throw new SpecError("not_found", null, `no ${entity} ${id}`);
    return r;
  }

  exists = (entity: string, id: number): boolean => {
    const over = this.writes.get(entity);
    return over?.has(id) ? over.get(id) !== null : this.store().get(entity, id) !== undefined;
  };

  /** An `all` read: the records whose fields equal `eq` and that pass `where`, in creation order. */
  all(entity: string, eq: Record<string, unknown> = {}, where?: (r: Rec) => boolean): Rec[] {
    const over = this.writes.get(entity);
    const rows = this.store().select(entity, eq).filter((r) => !over?.has(r.id));
    for (const r of over?.values() ?? []) {
      if (r && Object.entries(eq).every(([k, v]) => equal(r[k], v))) rows.push(r);
    }
    rows.sort((a, b) => a.id - b.id);
    const out = rows.map((r) => structuredClone(r)).filter((r) => !where || where(r));
    for (const r of out) this.note(entity, r.id);
    return out;
  }

  /** A `one` read: the record, or null. */
  one(entity: string, eq: Record<string, unknown>, where?: (r: Rec) => boolean): Rec | null {
    return this.all(entity, eq, where)[0] ?? null;
  }

  /** Whether two values of a field are equal, with the field's case. */
  same(entity: string, field: string, a: unknown, b: unknown): boolean {
    return this.spec.same(entity, field, a, b);
  }

  /** `order_by`: field names, or { field | get, desc }. Missing values last, ties by creation. */
  order(entity: string, rows: Rec[], keys: OrderKey[]): Rec[] {
    const cmp = comparator(this.spec, entity, keys);
    return [...rows].sort(cmp);
  }

  /** A page cut from an ordered read: after `after` (wherever it falls), at most `limit`. */
  page(entity: string, rows: Rec[], keys: OrderKey[], after: number | null, limit: number) {
    const cmp = comparator(this.spec, entity, keys);
    let sorted = [...rows].sort(cmp);
    if (after !== null) {
      const a = this.get(entity, after);
      sorted = sorted.filter((r) => cmp(a, r) < 0);
    }
    const items = sorted.slice(0, limit);
    return { items, next: sorted.length > limit ? items[items.length - 1] : null };
  }

  // -- writes

  private put(entity: string, r: Rec | null, id: number) {
    let over = this.writes.get(entity);
    if (!over) this.writes.set(entity, (over = new Map()));
    over.set(id, r);
    this.written.add(entity);
    this.note(entity, id);
  }

  private value(entity: string, field: string, v: unknown): unknown {
    const f = this.spec.field(entity, field);
    if (!f) throw new Error(`${entity} has no field ${field}`);
    return this.spec.check(v, f.type, f.constraints, f.at ?? null, { phase: 3, exists: this.exists });
  }

  create(entity: string, values: Record<string, unknown>, state?: string): Rec {
    const e = this.spec.entities[entity];
    for (const k of Object.keys(values)) if (!Object.hasOwn(e.fields, k)) throw new Error(`${entity} has no field ${k}`);
    const r: Rec = { id: ++this.lastId };
    for (const [f, d] of Object.entries<Json>(e.fields)) {
      r[f] = this.value(entity, f, values[f] ?? d.default ?? null);
    }
    if (e.states) r.state = state ?? e.states.initial;
    this.put(entity, r, r.id);
    return structuredClone(r);
  }

  update(entity: string, ref: number | Rec, set: Record<string, unknown>, clear: string[] = []): Rec {
    const r = this.get(entity, ref);
    for (const [f, v] of Object.entries(set)) r[f] = this.value(entity, f, v);
    for (const f of clear) r[f] = null;
    this.put(entity, r, r.id);
    return structuredClone(r);
  }

  /** `apply`: the transition from one of its states, with its `set` and `clear`. */
  apply(entity: string, transition: string, ref: number | Rec): Rec {
    const e = this.spec.entities[entity], tr = e.states.transitions[transition];
    const r = this.get(entity, ref);
    if (!tr.from.includes(r.state)) throw new SpecError("invalid_transition", tr.at ?? null, `${transition} from ${r.state}`);
    const env = { now: this.now, me: this.me, [e.row]: r };
    const set: Record<string, unknown> = {};
    for (const [f, ex] of Object.entries<Json>(tr.set ?? {})) set[f] = evaluate(this, ex.ast, env);
    const out = this.update(entity, r, set, tr.clear ?? []);
    out.state = tr.to;
    this.put(entity, structuredClone(out), out.id);
    return out;
  }

  /** `delete`, following on_delete (cascade, clear, restrict) and leaving many<...> sets. */
  delete(entity: string, ref: number | Rec, seen = new Set<string>()): void {
    const id = typeof ref === "number" ? ref : ref.id;
    if (seen.has(`${entity}:${id}`) || !this.exists(entity, id)) return;
    seen.add(`${entity}:${id}`);
    for (const [en, ed] of Object.entries<Json>(this.spec.entities)) {
      for (const [f, fd] of Object.entries<Json>(ed.fields)) {
        const { t } = this.spec.resolve(fd.type);
        if (t.kind === "entity" && t.name === entity) {
          for (const r of this.all(en, { [f]: id })) {
            if (seen.has(`${en}:${r.id}`)) continue;
            const mode = fd.on_delete ?? "restrict";
            if (mode === "cascade") this.delete(en, r, seen);
            else if (mode === "clear") this.update(en, r, {}, [f]);
            else throw new SpecError("restricted", fd.at ?? null, `${en} ${r.id} points to ${entity} ${id}`);
          }
        } else if (t.kind === "list" && t.of?.kind === "entity" && t.of.name === entity) {
          for (const r of this.all(en, {}, (x) => (x[f] ?? []).includes(id))) {
            this.update(en, r, { [f]: r[f].filter((x: number) => x !== id) });
          }
        }
      }
    }
    this.put(entity, null, id);
  }

  emit(event: string, fields: Record<string, unknown>): void {
    const decl = this.spec.ir.events[event];
    const out: Record<string, unknown> = {};
    for (const f of Object.keys(decl.fields)) {
      const v = fields[f];
      out[f] = v && typeof v === "object" && "id" in v ? (v as Rec).id : v ?? null;
    }
    this.events.push([event, out]);
  }

  /** `require: cond else: error`, at the line of the nth require with that error in this unit. */
  require(cond: boolean, error: string, nth = 0): void {
    if (!cond) throw new SpecError(error, this.spec.atStep(this.unit, "require", { error }, nth));
  }

  /** The line of an expression node of this unit (for days(n), instant ± duration). */
  atNode(match: Record<string, unknown>, nth = 0): string | null {
    return this.spec.atNode(this.unit, match, nth);
  }

  /** An integration's action; if the project wired none, or it fails, on_failure decides. */
  async integration(name: string, action: string, args: unknown[]): Promise<unknown> {
    const decl = this.spec.ir.integrations[name];
    const call = this.service.integrations[name]?.[action];
    if (call) {
      try {
        const out = await call(...args);
        return this.spec.check(out, decl.actions[action].output, undefined, decl.at ?? null, { phase: 3, wire: true });
      } catch {
        // any failure goes to on_failure
      }
    }
    const fail = decl.on_failure ?? "absent";
    if (fail === "absent") return null;
    if (fail.error) throw new SpecError(fail.error, decl.at ?? null, `${name}.${action} failed`);
    throw new Error(`on_failure ${JSON.stringify(fail)} is not supported`);
  }

  /** A logic: its `requires` (invalid_input), the project's code, its guarantees (internal). */
  logic(name: string, input: Json): Json {
    return this.service.runLogic(name, input);
  }

  /** At the end of an operation: the `unique` keys and invariants that read what it wrote. */
  checkConstraints(): void {
    for (const [en, ed] of Object.entries<Json>(this.spec.entities)) {
      const row = ed.row ?? en.toLowerCase();
      for (const u of ed.unique ?? []) {
        if (!(u.reads ?? [en]).some((x: string) => this.written.has(x))) continue;
        const seen = new Set<string>();
        for (const r of this.all(en)) {
          if (u.where && !evaluate(this, u.where.ast, { [row]: r, now: this.now, me: this.me })) continue;
          const key = JSON.stringify(u.fields.map((f: string) => {
            const fd = ed.fields[f], v = r[f];
            return typeof v === "string" && this.spec.insensitive(fd.type, fd.constraints) ? fold(v) : v;
          }));
          if (seen.has(key)) throw new SpecError("conflict", u.at ?? null, `two ${en} with the same ${u.fields.join(", ")}`);
          seen.add(key);
        }
      }
      for (const [n, inv] of Object.entries<Json>(ed.invariants ?? {})) {
        if (!(inv.reads ?? [en]).some((x: string) => this.written.has(x))) continue;
        for (const r of this.all(en)) {
          if (!evaluate(this, inv.ast, { [row]: r, now: this.now, me: this.me })) {
            throw new SpecError("conflict", inv.at ?? null, `${en} ${r.id} breaks ${n}`);
          }
        }
      }
    }
  }
}

// ------------------------------------------------------------------------------ order

export type OrderKey = string | { field?: string; get?: (r: Rec) => unknown; insensitive?: boolean; desc?: boolean };

function comparator(spec: Spec, entity: string, keys: OrderKey[]) {
  const ks = keys.map((k) => {
    const o = typeof k === "string" ? { field: k } : k;
    let ci = !!o.insensitive;
    if (o.field) {
      const f = spec.field(entity, o.field);
      ci = ci || spec.insensitive(f.type, f.constraints);
    }
    const get = o.get ?? ((r: Rec) => r[o.field!]);
    return { get: (r: Rec) => { const v = get(r); return ci && typeof v === "string" ? fold(v) : v; }, desc: !!o.desc };
  });
  return (a: Rec, b: Rec): number => {
    for (const k of ks) {
      const x = k.get(a), y = k.get(b);
      if (x === null || x === undefined || y === null || y === undefined) {
        if ((x ?? null) === (y ?? null)) continue;
        const missingLast = x === null || x === undefined ? 1 : -1;
        return k.desc ? -missingLast : missingLast;
      }
      const c = typeof x === "string" && typeof y === "string" ? compareText(x, y) : x < y ? -1 : x > y ? 1 : 0;
      if (c !== 0) return k.desc ? -c : c;
    }
    return a.id - b.id;
  };
}

// ------------------------------------------------------------------------------ the small evaluator

/**
 * The record-local expressions the runtime enforces by itself: the `where` of `unique`
 * keys, invariants and the `set` of transitions. Every other expression is the
 * application's code.
 */
function evaluate(tx: Tx, n: Json, env: Record<string, unknown>): unknown {
  switch (n.k) {
    case "lit": return n.value;
    case "var": return env[n.name];
    case "field": {
      let of = evaluate(tx, n.of, env) as Json;
      if (of === null || of === undefined) return null;
      if (typeof of === "number") of = tx.get(n.of.type.name, of);
      return of[n.name] ?? null;
    }
    case "not": return !evaluate(tx, n.of, env);
    case "neg": return -(evaluate(tx, n.of, env) as number);
    case "list": return n.items.map((x: Json) => evaluate(tx, x, env));
    case "call":
      if (n.fn === "has") return evaluate(tx, n.args[0], env) !== null;
      if (n.fn === "days" || n.fn === "hours" || n.fn === "minutes") {
        return ({ days, hours, minutes })[n.fn as "days"](evaluate(tx, n.args[0], env) as number, n.at ?? null);
      }
      break;
    case "binary": {
      if (n.op === "&&") return !!evaluate(tx, n.left, env) && !!evaluate(tx, n.right, env);
      if (n.op === "||") return !!evaluate(tx, n.left, env) || !!evaluate(tx, n.right, env);
      let a = evaluate(tx, n.left, env) as Json, b = evaluate(tx, n.right, env) as Json;
      const ci = [n.left, n.right].some((s: Json) => s.type?.alias && tx.spec.insensitive({ kind: "alias", name: s.type.alias }));
      if (ci && typeof a === "string" && typeof b === "string") { a = fold(a); b = fold(b); }
      switch (n.op) {
        case "==": return equal(a, b);
        case "!=": return !equal(a, b);
        case "in": return (b as unknown[]).some((x) => equal(x, a));
        case "<": return order(a, b) < 0;
        case "<=": return order(a, b) <= 0;
        case ">": return order(a, b) > 0;
        case ">=": return order(a, b) >= 0;
        case "+": return n.type?.name === "Timestamp" ? instant(a + b, n.at ?? null) : a + b;
        case "-": return n.type?.name === "Timestamp" ? instant(a - b, n.at ?? null) : a - b;
      }
    }
  }
  throw new Error(`the runtime does not evaluate ${n.k} ${n.op ?? n.fn ?? ""}: write it in the application`);
}

const order = (a: Json, b: Json) => typeof a === "string" ? compareText(a, b) : a < b ? -1 : a > b ? 1 : 0;

// ------------------------------------------------------------------------------ the service

export type Who = { user?: unknown; now?: unknown };
export type Answer = { ok: true; value: unknown } | { ok: false; error: string; detail: string; at: string | null };
export type Incident = Record<string, unknown>;
export type Options = {
  /** Free text for the driver's ready line and the incidents. */
  target: string;
  integrations?: Integrations;
  /** Receives the incident of every call that fails unexpectedly (docs/autofix.md). */
  report?: (incident: Incident) => Promise<void> | void;
};

const fail = (e: SpecError): Answer => ({ ok: false, error: e.code, detail: e.detail, at: e.at });

/**
 * The application as a service without a transport: operations, queries, permissions,
 * schedules and logic, called by name with JSON values. Calls run one at a time, each in
 * its own transaction: on one process that is serializable, and the project's transport
 * decides how many requests it takes.
 */
export class Service {
  spec: Spec;
  app: App;
  store: Store;
  target: string;
  integrations: Integrations;
  report?: Options["report"];
  pinned: Who | null = null;
  private queue: Promise<unknown> = Promise.resolve();

  constructor(spec: Spec, app: App, store: Store, options: Options) {
    const gaps = missing(spec, app);
    if (gaps.length) throw new Error(`the application does not write: ${gaps.join(", ")}`);
    this.spec = spec;
    this.app = app;
    this.store = store;
    this.target = options.target;
    this.integrations = options.integrations ?? {};
    this.report = options.report;
  }

  /** The operations and queries, by name. */
  get calls(): { name: string; kind: string }[] {
    return Object.entries<Json>(this.spec.operations).map(([name, op]) => ({ name, kind: op.kind }));
  }

  /** The schedules: when each runs (cron, minute hour day month weekday, in the manifest's zone). */
  get schedules(): { name: string; cron: string; timeZone: string }[] {
    return Object.entries<Json>(this.spec.ir.schedules).map(([name, s]) => ({ name, cron: s.cron, timeZone: this.spec.timezone }));
  }

  private exclusive<T>(run: () => Promise<T>): Promise<T> {
    const next = this.queue.then(run, run);
    this.queue = next.catch(() => undefined);
    return next;
  }

  // -- who and when

  instant(now: unknown): number {
    if (now === null || now === undefined) return Date.now();
    const ms = parseInstant(now);
    if (ms === null) throw bad(null, "now is not an instant");
    return instant(ms, null);
  }

  user(u: unknown): number | null {
    if (u === null || u === undefined) return null;
    if (typeof u === "object" && !Array.isArray(u)) {
      const keys = Object.keys(u);
      const email = (u as Json).email;
      if (keys.length !== 1 || typeof email !== "string") throw new SpecError("unauthenticated", null, "not a user");
      const found = this.store.select("User", { email })[0];
      if (!found) throw new SpecError("unauthenticated", null, "no User with that email");
      return found.id;
    }
    if (typeof u !== "number" || !Number.isInteger(u) || Math.abs(u) > MAX_INT || !this.store.get("User", u)) {
      throw new SpecError("unauthenticated", null, "not a User");
    }
    return u;
  }

  private who(who: Who): { me: number | null; now: number } {
    const w = this.pinned ?? who;
    const now = this.instant(w.now);
    return { me: this.user(w.user), now };
  }

  pin(who: Who | null): void {
    if (who !== null) {
      this.instant(who.now);
      this.user(who.user);
    }
    this.pinned = who;
  }

  // -- inputs

  private input(name: string, raw: unknown, only?: Set<string>): Json {
    const decl = this.spec.operations[name].input;
    if (raw === null || raw === undefined) raw = {};
    if (typeof raw !== "object" || Array.isArray(raw)) throw bad(null, "the input is not an object");
    for (const k of Object.keys(raw as object)) if (!Object.hasOwn(decl, k)) throw bad(null, `${name} has no input ${k}`);
    const exists = (e: string, id: number) => this.store.get(e, id) !== undefined;
    const out: Json = {};
    for (const [n, d] of Object.entries<Json>(decl)) { // 1: shape, JSON types, required values
      let v = (raw as Json)[n] ?? null;
      if (v === null && "default" in d) v = d.default;
      if (only && !only.has(n) && v === null) continue;
      out[n] = this.spec.check(v, d.type, d.constraints, null, { phase: 1, wire: true });
    }
    for (const [n, d] of Object.entries<Json>(decl)) { // 2: constraints and records, in order
      if (only && !only.has(n)) continue;
      out[n] = this.spec.check(out[n], d.type, d.constraints, d.at ?? null, { phase: 2, exists });
    }
    return out;
  }

  // -- requests

  call(name: string, raw: unknown, who: Who = {}): Promise<Answer> {
    return this.exclusive(async () => {
      let tx: Tx | undefined;
      const request = { kind: "call", name, input: raw, user: (this.pinned ?? who).user ?? null, now: (this.pinned ?? who).now ?? null };
      try {
        const { me, now } = this.who(who);
        const op = own(this.spec.operations, name);
        if (!op) throw new SpecError("no_such_call", null, `no operation or query ${name}`);
        const input = this.input(name, raw);
        tx = new Tx(this, me, now, name);
        if (op.allow.kind !== "anyone" && me === null) throw new SpecError("forbidden", op.allow.at ?? null, "nobody is signed in");
        if (op.allow.kind === "expr" && !this.app.permissions[name](tx, input)) throw new SpecError("forbidden", op.allow.at ?? null);
        const result = await this.app.operations[name](tx, input);
        if (op.kind === "query") return { ok: true, value: this.output(tx, op.output, result) };
        tx.checkConstraints();
        const value = this.output(tx, op.output, result);
        tx.commit();
        await this.react(tx, request);
        return { ok: true, value };
      } catch (e) {
        return this.failed(e, request, tx, own(this.spec.operations, name)?.at ?? null);
      }
    });
  }

  allowed(name: string, raw: unknown, who: Who = {}): Promise<Answer> {
    return this.exclusive(async () => {
      try {
        const { me, now } = this.who(who);
        const op = own(this.spec.operations, name);
        if (!op) throw new SpecError("no_such_call", null, `no operation or query ${name}`);
        const input = this.input(name, raw, this.spec.permissionInputs(name));
        if (me === null) return { ok: true, value: false };
        if (op.permission.kind !== "expr") return { ok: true, value: true };
        try {
          return { ok: true, value: !!this.app.permissions[name](new Tx(this, me, now, name), input) };
        } catch (e) {
          if (e instanceof SpecError) return { ok: true, value: false };
          throw e;
        }
      } catch (e) {
        return this.failed(e);
      }
    });
  }

  schedule(name: string, now?: unknown): Promise<Answer> {
    return this.exclusive(async () => {
      let tx: Tx | undefined;
      const request = { kind: "schedule", name, input: null, user: null, now: (this.pinned ?? { now }).now ?? null };
      try {
        const t = this.instant((this.pinned ?? { now }).now);
        if (!own(this.spec.ir.schedules, name)) throw new SpecError("no_such_call", null, `no schedule ${name}`);
        tx = new Tx(this, null, t, name);
        await this.app.schedules[name](tx);
        tx.checkConstraints();
        tx.commit();
        await this.react(tx, request);
        return { ok: true, value: null };
      } catch (e) {
        return this.failed(e, request, tx, own(this.spec.ir.schedules, name)?.at ?? null);
      }
    });
  }

  /** A record written directly, as `given` writes it: its id. */
  seed(entity: string, values: unknown, state?: unknown, now?: unknown): Promise<Answer> {
    return this.exclusive(async () => {
      try {
        this.instant((this.pinned ?? { now }).now);
        const e = own(this.spec.entities, entity);
        if (!e) throw new SpecError("no_such_call", null, `no entity ${entity}`);
        if (values === undefined) values = {};
        if (!values || typeof values !== "object" || Array.isArray(values)) throw bad(null, "values is not an object");
        for (const k of Object.keys(values as object)) if (!Object.hasOwn(e.fields, k)) throw bad(null, `${entity} has no field ${k}`);
        if (state !== null && state !== undefined && (!e.states || !e.states.values.includes(state))) {
          throw bad(null, `${JSON.stringify(state)} is not a state of ${entity}`);
        }
        const tx = new Tx(this, null, Date.now(), "");
        const v: Json = {};
        for (const [f, d] of Object.entries<Json>(e.fields)) {
          let x = (values as Json)[f] ?? null;
          if (x === null && "default" in d) x = d.default;
          v[f] = this.spec.check(x, d.type, d.constraints, null, { phase: 1, wire: true });
        }
        for (const [f, d] of Object.entries<Json>(e.fields)) {
          v[f] = this.spec.check(v[f], d.type, d.constraints, d.at ?? null, { phase: 2, exists: tx.exists });
        }
        const r = tx.create(entity, v, (state as string) ?? undefined);
        tx.checkConstraints();
        tx.commit();
        return { ok: true, value: r.id };
      } catch (e) {
        return this.failed(e);
      }
    });
  }

  dump(): Promise<Answer> {
    return this.exclusive(async () => {
      const out: Json = {};
      for (const entity of Object.keys(this.spec.entities)) {
        out[entity] = this.store.select(entity, {}).map((r) => this.spec.record(entity, r));
      }
      return { ok: true, value: out };
    });
  }

  /** A logic run on its own, on records given whole: its output, records whole. */
  logic(name: string, raw: unknown): Promise<Answer> {
    return this.exclusive(async () => {
      try {
        const decl = own(this.spec.ir.logic, name);
        if (!decl) throw new SpecError("no_such_call", null, `no logic ${name}`);
        if (raw === null || raw === undefined) raw = {};
        if (typeof raw !== "object" || Array.isArray(raw)) throw bad(null, "the input is not an object");
        for (const k of Object.keys(raw as object)) if (!Object.hasOwn(decl.input, k)) throw bad(null, `${name} has no input ${k}`);
        const input: Json = {};
        for (const [n, d] of Object.entries<Json>(decl.input)) input[n] = this.given((raw as Json)[n], d.type, d.constraints, d.at ?? null);
        const output = this.runLogic(name, input);
        return { ok: true, value: this.recordsOut(decl.output, output) };
      } catch (e) {
        return this.failed(e, { kind: "logic", name, input: raw, user: null, now: null }, undefined, own(this.spec.ir.logic, name)?.at ?? null);
      }
    });
  }

  runLogic(name: string, input: Json): Json {
    const decl = this.spec.ir.logic[name], impl = this.app.logic[name];
    for (const [r, holds] of Object.entries(impl.requires)) {
      if (!holds(input)) throw new SpecError("invalid_input", decl.requires[r].at ?? null, `${name} requires ${r}`);
    }
    let output: Json;
    try {
      output = impl.run(input);
    } catch (e) {
      if (e instanceof SpecError) throw e;
      throw Object.assign(new SpecError("internal", decl.at ?? null, `${name} failed: ${(e as Error)?.stack ?? e}`), { cause: e });
    }
    for (const [g, holds] of Object.entries(impl.guarantees)) {
      if (!holds(input, output)) throw new SpecError("internal", decl.guarantees[g].at ?? null, `${name} broke its guarantee ${g}`);
    }
    return output;
  }

  /** A value given whole (records with their fields), checked like an input, records not looked up. */
  private given(v: unknown, type: TypeRef, cons: Constraints | undefined, at: string | null): unknown {
    const { t } = this.spec.resolve(type, cons);
    if (v === null || v === undefined) {
      if (t.optional) return null;
      throw bad(null, "a required value is missing");
    }
    if (t.kind === "list" && t.of?.kind === "entity") {
      if (!Array.isArray(v)) throw bad(null, "not a list");
      return v.map((x) => this.given(x, { ...t.of!, optional: false }, undefined, at));
    }
    if (t.kind !== "entity") {
      return this.spec.check(this.spec.check(v, type, cons, null, { phase: 1, wire: true }), type, cons, at, { phase: 2 });
    }
    const e = this.spec.entities[t.name!];
    if (!v || typeof v !== "object" || Array.isArray(v)) throw bad(null, `not a ${t.name}`);
    for (const k of Object.keys(v)) if (k !== "id" && k !== "state" && !Object.hasOwn(e.fields, k)) throw bad(null, `${t.name} has no field ${k}`);
    const r: Rec = { id: this.spec.check((v as Json).id, { kind: "entity", name: t.name }, undefined, null, { phase: 1 }) as number };
    for (const [f, d] of Object.entries<Json>(e.fields)) {
      let x = (v as Json)[f] ?? null;
      if (x === null && "default" in d) x = d.default;
      r[f] = this.spec.check(x, d.type, d.constraints, null, { phase: 1, wire: true });
    }
    for (const [f, d] of Object.entries<Json>(e.fields)) r[f] = this.spec.check(r[f], d.type, d.constraints, d.at ?? null, { phase: 2 });
    if (e.states) {
      const s = (v as Json).state ?? e.states.initial;
      if (!e.states.values.includes(s)) throw bad(null, `${JSON.stringify(s)} is not a state of ${t.name}`);
      r.state = s;
    }
    return r;
  }

  private recordsOut(type: TypeRef, v: Json): unknown {
    const { t } = this.spec.resolve(type);
    if (v === null || v === undefined) return null;
    if (t.kind === "entity") return this.spec.record(t.name!, v);
    if (t.kind === "list" && t.of?.kind === "entity") return v.map((r: Rec) => this.spec.record(t.of!.name!, r));
    return this.spec.wire(v, type);
  }

  /** The output of a call: records whole, read inside the transaction. */
  private output(tx: Tx, type: TypeRef | null, result: Json): unknown {
    if (!type) return null;
    if (type.kind === "page") {
      const e = type.of!.name!;
      return { items: result.items.map((r: Rec) => this.spec.record(e, tx.get(e, r))), next: result.next?.id ?? null };
    }
    const { t } = this.spec.resolve(type);
    if (result === null || result === undefined) return null;
    if (t.kind === "entity") return this.spec.record(t.name!, tx.get(t.name!, result));
    if (t.kind === "list" && t.of?.kind === "entity") return result.map((r: Rec) => this.spec.record(t.of!.name!, tx.get(t.of!.name!, r)));
    return this.spec.wire(result, type);
  }

  /** The reactions to the events of a committed transaction, each in its own transaction. */
  private async react(tx: Tx, request: Json): Promise<void> {
    for (const [event, fields] of tx.events) {
      for (const [name, r] of Object.entries<Json>(this.spec.ir.reactions)) {
        if (r.on_event !== event) continue;
        const rtx = new Tx(this, null, tx.now, name);
        try {
          await this.app.reactions[name](rtx, fields);
          rtx.checkConstraints();
          rtx.commit();
        } catch (e) {
          // a failed reaction does not change the outcome of the operation
          if (!(e instanceof SpecError) || e.code === "internal") await this.incident(e, request, rtx, r.at ?? null, name);
        }
      }
    }
  }

  /** The answer of a failed request; an unexpected error is `internal`, with its incident. */
  private async failed(e: unknown, request?: Json, tx?: Tx, at: string | null = null): Promise<Answer> {
    if (e instanceof SpecError && e.code !== "internal") return fail(e);
    if (request) await this.incident(e, request, tx, at);
    if (e instanceof SpecError) return { ok: false, error: e.code, detail: e.detail.split("\n")[0], at: e.at };
    return { ok: false, error: "internal", detail: String((e as Error)?.message ?? e), at };
  }

  /** A sic-incident/0.1 (docs/autofix.md), given to the project's `report`. */
  private async incident(e: unknown, request: Json, tx: Tx | undefined, at: string | null, reaction?: string) {
    if (!this.report) return;
    try {
      const op = own(this.spec.operations, request.name);
      const unlinkable = !!op?.unlinkable;
      const error = e instanceof SpecError ? `${e.code}: ${e.detail}` : String((e as Error)?.stack ?? e);
      const incident: Incident = {
        incident: "sic-incident/0.1",
        target: this.target,
        time: new Date().toISOString(),
        at: e instanceof SpecError && e.at ? e.at : at,
        error,
        request: { ...request, user: unlinkable ? null : this.userId(request.user) },
        data: unlinkable ? {} : this.readBy(tx, request.user),
      };
      if (reaction) incident.reaction = reaction;
      await this.report(incident);
    } catch (problem) {
      console.error("the incident could not be prepared:", problem);
    }
  }

  private userId(u: unknown): number | null {
    try { return this.user(u); } catch { return null; }
  }

  /** The records a request read, its user, and what they point to, as they are now. */
  private readBy(tx: Tx | undefined, user: unknown): Json {
    const want = new Map<string, Set<number>>();
    const add = (e: string, id: number) => {
      let s = want.get(e);
      if (!s) want.set(e, (s = new Set()));
      if (s.has(id)) return;
      const r = this.store.get(e, id);
      if (!r) return;
      s.add(id);
      for (const [f, d] of Object.entries<Json>(this.spec.entities[e].fields)) {
        const { t } = this.spec.resolve(d.type);
        if (t.kind === "entity" && r[f] !== null) add(t.name!, r[f]);
        if (t.kind === "list" && t.of?.kind === "entity") for (const x of r[f] ?? []) add(t.of.name!, x);
      }
    };
    const me = this.userId(user);
    if (me !== null) add("User", me);
    for (const [e, ids] of tx?.read ?? []) for (const id of ids) add(e, id);
    const out: Json = {};
    for (const [e, ids] of want) {
      if (ids.size) out[e] = [...ids].sort((a, b) => a - b).map((id) => this.spec.record(e, this.store.get(e, id)!));
    }
    return out;
  }

  close(): void {
    this.store.close?.();
  }
}
