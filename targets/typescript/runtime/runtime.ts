// SPDX-License-Identifier: 0BSD
// Copied into a project's build: the project's to use as it likes (LICENSE-0BSD).
// SicLang runtime for the typescript@0.1 target pack.
// Written by hand and versioned with the pack: the generated code imports it, and it
// never depends on a project. Only erasable TypeScript syntax, so Node runs it as is.

import { AsyncLocalStorage } from "node:async_hooks";
import { run } from "./observe.ts";
import type { Observe, Progress, Unit } from "./observe.ts";

export type Id<E extends string> = number & { readonly __entity: E };
export type Timestamp = number; // milliseconds since 1970-01-01T00:00:00Z
export type Duration = number; // milliseconds

export const MINUTE = 60_000;
export const HOUR = 60 * MINUTE;
export const DAY = 24 * HOUR;
/** The range of Timestamp: years 1 to 9999, UTC; a Duration is at most that long. */
export const MIN_TIME = -62_135_596_800_000;
export const MAX_TIME = 253_402_300_799_999;
const MAX_SPAN = MAX_TIME - MIN_TIME;

/** n units of time, or invalid_input past the range of a span. */
export function span(n: number, unit: number, name: string, at: string | null): Duration {
  if (Math.abs(n) > Math.floor(MAX_SPAN / unit)) {
    throw new SpecError("invalid_input", `${name}(${n}) is longer than any span of time`, at);
  }
  return n * unit;
}

/** An instant or a span computed by + or -, or invalid_input past the range. */
export function inRange(v: number, instant: boolean, at: string | null): number {
  if (instant ? v < MIN_TIME || v > MAX_TIME : Math.abs(v) > MAX_SPAN) {
    throw new SpecError("invalid_input", "a time out of the range of years 1 to 9999", at);
  }
  return v;
}

export class SpecError extends Error {
  readonly code: string;
  readonly detail: string;
  /** The spec line of the rule that rejected (docs/observability.md), when there is one. */
  at: string | null;
  constructor(code: string, detail = "", at: string | null = null) {
    super(detail ? `${code}: ${detail}` : code);
    this.code = code;
    this.detail = detail;
    this.at = at;
  }
}

/** f(), with `at` as the rule of a SpecError that has none yet. */
export async function located<T>(at: string, f: () => Promise<T> | T): Promise<T> {
  try {
    return await f();
  } catch (e) {
    if (e instanceof SpecError && e.at === null) e.at = at;
    throw e;
  }
}

/** f() checks a value an operation returns or emits: a value that does not fit its type is
 * the specification's fault, not the caller's, so invalid_input becomes invalid_output (D51). */
export async function outgoing<T>(at: string, f: () => Promise<T> | T): Promise<T> {
  try {
    return await f();
  } catch (e) {
    if (e instanceof SpecError && e.code === "invalid_input") throw new SpecError("invalid_output", e.detail, e.at ?? at);
    throw e;
  }
}

export function timestamp(text: string): Timestamp {
  const t = Date.parse(text);
  if (Number.isNaN(t)) throw new SpecError("invalid_input", `${text} is not a timestamp`);
  return t;
}

// Equality and order. `ci` compares text without case (case: insensitive).

function lower(s: string): string {
  return s.toLowerCase();
}

/** Code point order, the same in every target (JavaScript's < uses UTF-16 units). */
export function compareText(a: string, b: string, ci = false): number {
  const x = ci ? lower(a) : a;
  const y = ci ? lower(b) : b;
  const ia = x[Symbol.iterator]();
  const ib = y[Symbol.iterator]();
  for (;;) {
    const ca = ia.next();
    const cb = ib.next();
    if (ca.done || cb.done) return ca.done && cb.done ? 0 : ca.done ? -1 : 1;
    const d = (ca.value.codePointAt(0) ?? 0) - (cb.value.codePointAt(0) ?? 0);
    if (d !== 0) return d < 0 ? -1 : 1;
  }
}

export function eq(a: unknown, b: unknown, ci = false): boolean {
  if (a === null || b === null || a === undefined || b === undefined) return (a ?? null) === (b ?? null);
  if (typeof a === "string" && typeof b === "string") return ci ? lower(a) === lower(b) : a === b;
  if (Array.isArray(a) && Array.isArray(b)) {
    return a.length === b.length && a.every((x, i) => eq(x, b[i], ci));
  }
  if (typeof a === "object" && typeof b === "object") {
    const ka = Object.keys(a as object).sort();
    const kb = Object.keys(b as object).sort();
    return eq(ka, kb) && ka.every((k) => eq((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k], ci));
  }
  return a === b;
}

/** Order for order_by: missing values last. */
export function cmp(a: unknown, b: unknown, ci = false): number {
  if (a === null && b === null) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  if (typeof a === "string" && typeof b === "string") return compareText(a, b, ci);
  return (a as number) < (b as number) ? -1 : (a as number) > (b as number) ? 1 : 0;
}

/** me.<field> (D39): the caller's record, or forbidden when the caller has none. */
export function mine<T>(id: T | null, entity: string, at: string | null = null): T {
  if (id === null) throw new SpecError("forbidden", `the caller has no ${entity}`, at);
  return id;
}

/** A permission's answer: false where it reads me.<field> of a caller without the record. */
export async function permitted(f: () => Promise<boolean>): Promise<boolean> {
  try {
    return await f();
  } catch (e) {
    if (e instanceof SpecError && e.code === "forbidden") return false;
    throw e;
  }
}

/** date(t) of the spec: the day of an instant (ms) in the project's time zone, YYYY-MM-DD. */
export function dateOf(t: number, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" })
    .formatToParts(new Date(t));
  const part = (type: string) => parts.find((p) => p.type === type)!.value;
  return `${part("year")}-${part("month")}-${part("day")}`;
}

/** startsWith, endsWith and contains of the spec (CEL's); `ci` without case, as eq. */
export function textHas(how: "startsWith" | "endsWith" | "contains", a: string, b: string, ci = false): boolean {
  const x = ci ? lower(a) : a;
  const y = ci ? lower(b) : b;
  return how === "contains" ? x.includes(y) : x[how](y);
}

export function includes(list: readonly unknown[], x: unknown, ci = false): boolean {
  return list.some((v) => eq(v, x, ci));
}

export function sameElements(a: readonly unknown[], b: readonly unknown[], ci = false): boolean {
  if (a.length !== b.length) return false;
  const rest = [...b];
  for (const x of a) {
    const i = rest.findIndex((y) => eq(x, y, ci));
    if (i < 0) return false;
    rest.splice(i, 1);
  }
  return true;
}

export function allDistinct(a: readonly unknown[], ci = false): boolean {
  return a.every((x, i) => a.slice(i + 1).every((y) => !eq(x, y, ci)));
}

export function consecutive<T>(xs: readonly T[]): { a: T; b: T }[] {
  const out: { a: T; b: T }[] = [];
  for (let i = 0; i + 1 < xs.length; i++) out.push({ a: xs[i], b: xs[i + 1] });
  return out;
}

export function idiv(a: number, b: number): number {
  if (b === 0) throw new Error("division by zero");
  return Math.trunc(a / b);
}

// CEL macros, async because a field of a record may need a read.

export async function every<T>(xs: readonly T[], f: (x: T) => Promise<boolean>): Promise<boolean> {
  for (const x of xs) if (!(await f(x))) return false;
  return true;
}

export async function some<T>(xs: readonly T[], f: (x: T) => Promise<boolean>): Promise<boolean> {
  for (const x of xs) if (await f(x)) return true;
  return false;
}

export async function exactlyOne<T>(xs: readonly T[], f: (x: T) => Promise<boolean>): Promise<boolean> {
  let n = 0;
  for (const x of xs) if (await f(x)) n++;
  return n === 1;
}

export async function map<T, U>(xs: readonly T[], f: (x: T) => Promise<U>): Promise<U[]> {
  const out: U[] = [];
  for (const x of xs) out.push(await f(x));
  return out;
}

export async function filter<T>(xs: readonly T[], f: (x: T) => Promise<boolean>): Promise<T[]> {
  const out: T[] = [];
  for (const x of xs) if (await f(x)) out.push(x);
  return out;
}

// Values entering a field or an input.

export interface Constraints {
  min?: number;
  max?: number;
  length?: { min?: number; max?: number };
  trim?: boolean;
  case?: "sensitive" | "insensitive";
}

export function required<T>(v: T | null | undefined, where: string): T {
  if (v === null || v === undefined) throw new SpecError("invalid_input", `${where} is required`);
  return v;
}

export function text(v: unknown, where: string, c: Constraints = {}): string {
  if (typeof v !== "string") throw new SpecError("invalid_input", `${where} is not text`);
  const s = c.trim ? v.trim() : v;
  const n = [...s].length;
  if (c.length?.min !== undefined && n < c.length.min) throw new SpecError("invalid_input", `${where} is shorter than ${c.length.min}`);
  if (c.length?.max !== undefined && n > c.length.max) throw new SpecError("invalid_input", `${where} is longer than ${c.length.max}`);
  return s;
}

export function email(v: unknown, where: string, c: Constraints = {}): string {
  const s = text(v, where, c);
  if (!/^[^@\s]+@[^@\s]+$/.test(s)) throw new SpecError("invalid_input", `${where} is not an email`);
  return s;
}

/** A Date: text written YYYY-MM-DD, a day that exists. */
export function day(v: unknown, where: string, c: Constraints = {}): string {
  const s = text(v, where, c);
  const d = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  const t = d ? new Date(Date.UTC(+d[1], +d[2] - 1, +d[3])) : null;
  if (!d || +d[1] < 1 || t!.getUTCFullYear() !== +d[1] || t!.getUTCMonth() !== +d[2] - 1 || t!.getUTCDate() !== +d[3]) {
    throw new SpecError("invalid_input", `${where} is not a date (YYYY-MM-DD)`);
  }
  return s;
}

export function integer(v: unknown, where: string, c: Constraints = {}): number {
  // the range of Integer: what JSON numbers and JavaScript hold exactly
  if (typeof v !== "number" || !Number.isInteger(v) || Math.abs(v) > Number.MAX_SAFE_INTEGER) {
    throw new SpecError("invalid_input", `${where} is not an integer`);
  }
  return number(v, where, c);
}

export function number(v: unknown, where: string, c: Constraints = {}): number {
  if (typeof v !== "number" || Number.isNaN(v)) throw new SpecError("invalid_input", `${where} is not a number`);
  if (c.min !== undefined && v < c.min) throw new SpecError("invalid_input", `${where} is below ${c.min}`);
  if (c.max !== undefined && v > c.max) throw new SpecError("invalid_input", `${where} is above ${c.max}`);
  return v;
}

export function boolean(v: unknown, where: string): boolean {
  if (typeof v !== "boolean") throw new SpecError("invalid_input", `${where} is not a boolean`);
  return v;
}

export function time(v: unknown, where: string): Timestamp {
  if (typeof v === "string") return timestamp(v);
  if (typeof v !== "number") throw new SpecError("invalid_input", `${where} is not a timestamp`);
  return v;
}

export function oneOf<T extends string>(v: unknown, values: readonly T[], where: string): T {
  if (!values.includes(v as T)) throw new SpecError("invalid_input", `${where}: ${String(v)} is not one of ${values.join(", ")}`);
  return v as T;
}

export async function list<T>(
  v: unknown,
  where: string,
  item: (x: unknown, where: string) => Promise<T>,
  unique = false,
): Promise<T[]> {
  if (!Array.isArray(v)) throw new SpecError("invalid_input", `${where} is not a list`);
  const out: T[] = [];
  for (let i = 0; i < v.length; i++) out.push(await item(v[i], `${where}[${i}]`));
  if (!unique) return out;
  // ids, numbers and text: a set keeps the first of each (eq is === on them)
  if (out.every((x) => typeof x === "number" || typeof x === "string" || typeof x === "boolean")) return [...new Set(out)];
  return out.filter((x, i) => out.findIndex((y) => eq(x, y)) === i);
}

/** The records a list from outside names, loaded in one query when the store can. */
export async function prefetched(store: Store, entity: string, v: unknown): Promise<void> {
  if (!store.prefetch || !Array.isArray(v)) return;
  const ids = v.filter((x): x is number => typeof x === "number" && Number.isInteger(x));
  if (ids.length > 1) await store.prefetch(entity, ids);
}

export async function optional<T>(v: unknown, f: (x: unknown) => Promise<T>): Promise<T | null> {
  return v === null || v === undefined ? null : f(v);
}

/** A reference coming from outside: it must exist (not_found otherwise). */
export async function ref<E extends string>(store: Store, entity: E, v: unknown, where: string): Promise<Id<E>> {
  if (typeof v !== "number" || !Number.isInteger(v)) throw new SpecError("invalid_input", `${where} is not a ${entity}`);
  if (!(await store.has(entity, v))) throw new SpecError("not_found", `${entity}#${v} does not exist`);
  return v as Id<E>;
}

/** A call to an integration; on failure, `on_failure` decides. */
export async function callIntegration<T>(f: () => Promise<T>, onFailure: "absent" | { error: string }, at: string): Promise<T | null> {
  try {
    return await f();
  } catch {
    if (onFailure === "absent") return null;
    throw new SpecError(onFailure.error, "integration failed", at);
  }
}

// The store.

/**
 * What one call gathers while it runs, whatever other calls run at the same time: the
 * records it read, for its incident (docs/autofix.md), and the reactions that failed
 * unexpectedly after its commit.
 */
export interface CallScope {
  reads: string[];
  failures: { reaction: string; at: string | null; error: unknown }[];
}

const scope = new AsyncLocalStorage<CallScope>();

/** Runs f as one call, with a scope of its own. */
export function inCall<T>(f: (call: CallScope) => Promise<T>): Promise<T> {
  const call: CallScope = { reads: [], failures: [] };
  return scope.run(call, () => f(call));
}

/**
 * The records a call reads: the stores note what they give, a read forgets what it
 * looked at for a candidate it did not keep. Outside a call nothing is noted.
 */
export class Reads {
  note(entity: string, id: number): void {
    scope.getStore()?.reads.push(`${entity}#${id}`);
  }
  mark(): number {
    return scope.getStore()?.reads.length ?? 0;
  }
  forget(mark: number): void {
    const call = scope.getStore();
    if (call) call.reads.length = mark;
  }
}

/** One transaction at a time: what a store without a database of its own needs. */
export class Lock {
  private last: Promise<unknown> = Promise.resolve();
  run<T>(f: () => Promise<T>): Promise<T> {
    const next = this.last.then(f, f);
    this.last = next.catch(() => undefined);
    return next;
  }
}

const writing = new AsyncLocalStorage<Set<string>>();

/**
 * The stores note each entity the current transaction writes (a record inserted,
 * updated or removed, and the entities pointing to a removed one): at its end only the
 * constraints that read one of them are checked, the others still hold.
 */
export function wrote(entity: string): void {
  writing.getStore()?.add(entity);
}

export interface Reference {
  from: string;
  field: string;
  to: string;
  many: boolean;
  onDelete: "cascade" | "clear" | "restrict";
  /** The spec line of the field. */
  at: string | null;
}

/**
 * Where the records live. The memory store, or a store on a database written with a
 * library (Drizzle: drizzle.ts). The generated code never sees the library through
 * this interface: reads and constraints written with it arrive as functions of the
 * library's handle, which only `query` calls.
 */
export interface Store {
  /** True when `query` runs: the store has a database the reads can query. */
  readonly db: boolean;
  /** What the current request read (get, has, update, remove): for its incident. */
  readonly reads: Reads;
  get(entity: string, id: number | null): Promise<Record<string, unknown> & { id: number }>;
  has(entity: string, id: number): Promise<boolean>;
  /** Every id of an entity, ascending. */
  ids(entity: string): Promise<number[]>;
  /**
   * A read is about to look at these records: a store on a database may load them in one
   * query, for the rest of the transaction. Optional.
   */
  prefetch?(entity: string, ids: readonly number[]): Promise<void>;
  /** The User with this email (unique in the spec), or null: who a login names. */
  userByEmail(email: string): Promise<number | null>;
  /** Runs a query written with the store's library, in the current transaction. */
  query<T>(run: (db: never) => PromiseLike<T>): Promise<T>;
  insert(entity: string, values: Record<string, unknown>): Promise<number>;
  update(entity: string, id: number, patch: Record<string, unknown>): Promise<void>;
  remove(entity: string, id: number): Promise<void>;
  /**
   * Runs body in one transaction: all of it or nothing, as if the transactions of all
   * calls ran one after another (serializable on a database). readOnly: the body only
   * reads (a query, a permission). A database that refuses the transaction for a
   * conflict with another one throws SpecError("retry"): running it again is the
   * project's choice (docs/driver.md).
   */
  transaction<T>(body: () => Promise<T>, readOnly?: boolean): Promise<T>;
  close(): Promise<void>;
}

type Tables = Map<string, Map<number, Record<string, unknown>>>;

/** The in-memory store: what the examples run on by default. */
export class MemoryStore implements Store {
  readonly db = false;
  readonly reads = new Reads();
  private tables: Tables = new Map();
  private nextId = 1;
  private readonly references: readonly Reference[];
  private readonly unlinkable: ReadonlySet<string>;

  /** unlinkable: the entities whose ids must not follow the order of creation (D40). */
  constructor(references: readonly Reference[], unlinkable: readonly string[] = []) {
    this.references = references;
    this.unlinkable = new Set(unlinkable);
  }

  /** The memory store is for tests: its transactions run one at a time. */
  private readonly lock = new Lock();

  transaction<T>(body: () => Promise<T>): Promise<T> {
    return this.lock.run(async () => {
      const saved = { tables: structuredClone(this.tables), nextId: this.nextId };
      try {
        return await body();
      } catch (e) {
        this.tables = saved.tables;
        this.nextId = saved.nextId;
        throw e;
      }
    });
  }

  async close(): Promise<void> {}

  private table(entity: string): Map<number, Record<string, unknown>> {
    let t = this.tables.get(entity);
    if (!t) this.tables.set(entity, (t = new Map()));
    return t;
  }

  async get(entity: string, id: number | null): Promise<Record<string, unknown> & { id: number }> {
    const row = id === null ? undefined : this.table(entity).get(id);
    if (!row) throw new SpecError("not_found", `${entity}#${id} does not exist`);
    this.reads.note(entity, id as number);
    return structuredClone({ ...row, id: id as number });
  }

  async has(entity: string, id: number): Promise<boolean> {
    const found = this.table(entity).has(id);
    if (found) this.reads.note(entity, id);
    return found;
  }

  async ids(entity: string): Promise<number[]> {
    return [...this.table(entity).keys()].sort((a, b) => a - b);
  }

  async userByEmail(email: string): Promise<number | null> {
    for (const [id, row] of this.table("User")) if (row.email === email) return id;
    return null;
  }

  async query<T>(): Promise<T> {
    throw new Error("the memory store has no database to query");
  }

  async insert(entity: string, values: Record<string, unknown>): Promise<number> {
    const id = this.unlinkable.has(entity) ? this.randomId(entity) : this.nextId++;
    wrote(entity);
    this.table(entity).set(id, structuredClone(values));
    return id;
  }

  /** 52 random bits, a number JSON holds exactly, not taken yet. */
  private randomId(entity: string): number {
    for (;;) {
      const [hi, lo] = crypto.getRandomValues(new Uint32Array(2));
      const id = (hi >>> 12) * 2 ** 32 + lo + 1;
      if (!this.table(entity).has(id)) return id;
    }
  }

  async update(entity: string, id: number, patch: Record<string, unknown>): Promise<void> {
    const row = this.table(entity).get(id);
    if (!row) throw new SpecError("not_found", `${entity}#${id} does not exist`);
    this.reads.note(entity, id);
    wrote(entity);
    Object.assign(row, structuredClone(patch));
  }

  async remove(entity: string, id: number): Promise<void> {
    if (!this.table(entity).has(id)) return;
    this.reads.note(entity, id);
    wrote(entity);
    for (const ref of this.references) {
      if (ref.to !== entity) continue;
      wrote(ref.from);
      for (const [otherId, row] of [...this.table(ref.from)]) {
        if (ref.many) {
          const xs = row[ref.field] as number[] | null;
          if (xs?.includes(id)) row[ref.field] = xs.filter((x) => x !== id);
        } else if (row[ref.field] === id) {
          if (ref.onDelete === "cascade") await this.remove(ref.from, otherId);
          else if (ref.onDelete === "clear") row[ref.field] = null;
          else throw new SpecError("restricted", `${ref.from}#${otherId} still points to ${entity}#${id}`, ref.at);
        }
      }
    }
    this.table(entity).delete(id);
  }
}

// Reads.

export interface OrderKey<E extends string> {
  key: (id: Id<E>) => Promise<unknown>;
  desc: boolean;
  ci: boolean;
}

/**
 * A read. On a store with a database, `query.run` asks it for the ids, with the
 * conditions and the order the database can evaluate, and the app then checks only
 * `rest`, the conditions left to it. On the memory store, or when a parameter cannot
 * be computed (a value guarded by a condition on the row), the app takes every id,
 * checks the whole `where` and sorts by `order`.
 */
export interface Read<E extends string, P> {
  query: { params: () => Promise<P>; run: (db: never, p: P) => PromiseLike<{ id: number }[]> } | null;
  ordered: boolean;
  where: ((id: Id<E>) => Promise<boolean>) | null;
  rest: ((id: Id<E>) => Promise<boolean>) | null;
  order: readonly OrderKey<E>[];
}

async function candidates<E extends string, P>(store: Store, entity: E, q: Read<E, P>): Promise<{ ids: number[]; applied: boolean }> {
  const query = q.query;
  if (!store.db || !query) return { ids: await store.ids(entity), applied: false };
  let p: P;
  try {
    p = await query.params();
  } catch {
    return { ids: await store.ids(entity), applied: false };
  }
  const rows = await store.query((db) => query.run(db, p));
  return { ids: rows.map((r) => r.id), applied: true };
}

export async function readAll<E extends string, P>(store: Store, entity: E, q: Read<E, P>): Promise<Id<E>[]> {
  const found = await candidates(store, entity, q);
  const test = found.applied ? q.rest : q.where;
  // the conditions and the order the app evaluates read the records: one query for all
  const sorts = q.order.length > 0 && !(found.applied && q.ordered);
  if (store.prefetch && (test || sorts)) await store.prefetch(entity, found.ids);
  const ids: Id<E>[] = [];
  for (const id of found.ids as Id<E>[]) {
    // a candidate left out was read only to be left out: the incident does not need it
    const mark = store.reads.mark();
    if (!test || (await test(id))) {
      store.reads.note(entity, id);
      ids.push(id);
    } else {
      store.reads.forget(mark);
    }
  }
  if (q.order.length === 0 || (found.applied && q.ordered)) return ids;
  const keyed: { id: Id<E>; keys: unknown[] }[] = [];
  for (const id of ids) keyed.push({ id, keys: await Promise.all(q.order.map((o) => o.key(id))) });
  keyed.sort((x, y) => {
    for (let i = 0; i < q.order.length; i++) {
      const c = cmp(x.keys[i], y.keys[i], q.order[i].ci);
      if (c !== 0) return q.order[i].desc ? -c : c;
    }
    return x.id - y.id;
  });
  return keyed.map((k) => k.id);
}

/** The output of a page<E> query: one page, and its last record when more follow. */
export interface Page<E extends string> {
  items: Id<E>[];
  next: Id<E> | null;
}

/**
 * The page of a page<E> query (docs/syntax.md): the records of the read after `after` in
 * its order (`after` need not match the where any more), at most `limit` of them.
 */
/** A query of the database: its parameters, computed by the app, and the query itself. */
export interface Query<P> {
  params: () => Promise<P>;
  run: (db: never, p: P) => PromiseLike<{ id: number }[]>;
}

/** The ids a query gives, or null when a parameter cannot be computed. */
async function inDatabase<Q>(store: Store, query: Query<Q>): Promise<number[] | null> {
  let p: Q;
  try {
    p = await query.params();
  } catch {
    return null;
  }
  const rows = await store.query((db) => query.run(db, p));
  return rows.map((r) => r.id);
}

/**
 * One page of a page<E> query: the records after `after` in the read's order, at most
 * `limit`. pages: the page as one query of the database (the first page, and a page
 * after a record), when the database can say the whole read; else the app cuts it.
 */
export async function readPage<E extends string, P, F, A>(store: Store, entity: E, q: Read<E, P>, after: Id<E> | null,
                                                        limit: number, pages: { first: Query<F>; after: Query<A> } | null = null): Promise<Page<E>> {
  if (store.db && pages) {
    // the keys of `after` are read as the app would: a record that is not there is not_found
    if (after !== null) await Promise.all(q.order.map((o) => o.key(after)));
    const found = after === null ? await inDatabase(store, pages.first) : await inDatabase(store, pages.after);
    if (found !== null) {
      const ids = found as Id<E>[];
      for (const id of ids) store.reads.note(entity, id);
      const items = ids.slice(0, limit);
      return { items, next: ids.length > limit ? items[items.length - 1] : null };
    }
  }
  let ids = await readAll(store, entity, q);
  if (after !== null) {
    const keys = (id: Id<E>) => Promise.all(q.order.map((o) => o.key(id)));
    const at = await keys(after);
    const rest: Id<E>[] = [];
    for (const id of ids) {
      const k = await keys(id);
      let c = 0;
      for (let i = 0; i < q.order.length && c === 0; i++) {
        c = cmp(k[i], at[i], q.order[i].ci);
        if (q.order[i].desc) c = -c;
      }
      if (c > 0 || (c === 0 && id > after)) rest.push(id);
    }
    ids = rest;
  }
  const items = ids.slice(0, limit);
  return { items, next: ids.length > limit ? items[items.length - 1] : null };
}

export async function readOne<E extends string, P>(store: Store, entity: E, q: Read<E, P>): Promise<Id<E> | null> {
  const ids = await readAll(store, entity, q);
  if (ids.length > 1) throw new Error(`one: ${entity} matched ${ids.length} records`);
  return ids.length ? ids[0] : null;
}

// Transactions and events.

export interface Event {
  type: string;
  [field: string]: unknown;
}

export interface Engine {
  store: Store;
  /** The project's observer (observe.ts), if any: given by the Service. */
  observe?: Observe | null;
  /**
   * Where the reactions of a transaction go after its commit, if the Service was given
   * the project's dispatch: otherwise they run before the call answers.
   */
  dispatch?: ((run: () => Promise<void>) => void) | null;
  /** written: the entities the transaction wrote; without it, every constraint. */
  checkConstraints(store: Store, written?: ReadonlySet<string>): Promise<void>;
  react(event: Event, now: Timestamp): Promise<void>;
}

/**
 * Runs body in a transaction; constraints at the end; reactions after commit. With a
 * unit, the whole is that unit, for the observer (observe.ts).
 */
export async function transaction<T>(
  engine: Engine,
  now: Timestamp,
  body: (emit: (e: Event) => void) => Promise<T>,
  unit: Unit | null = null,
  progress: Progress = { me: null },
  readOnly = false,
): Promise<T> {
  return unit === null ? transact(engine, now, body, readOnly)
    : run(unit, progress, () => transact(engine, now, body, readOnly), engine.observe ?? null);
}

async function transact<T>(
  engine: Engine,
  now: Timestamp,
  body: (emit: (e: Event) => void) => Promise<T>,
  readOnly: boolean,
): Promise<T> {
  const events: Event[] = [];
  const written = new Set<string>();
  const value = await engine.store.transaction(() => writing.run(written, async () => {
    events.length = 0;
    written.clear();
    const v = await body((e) => events.push(e));
    if (!readOnly) await engine.checkConstraints(engine.store, written); // a read changes no record
    return v;
  }), readOnly);
  if (events.length === 0) return value;
  // the reactions, in the order of their events, each in its own transaction
  const react = async () => {
    for (const e of events) await engine.react(e, now);
  };
  if (engine.dispatch) engine.dispatch(react);
  else await react();
  return value;
}

/**
 * One reaction, after the commit of what emitted its event. Its failure, of any kind,
 * leaves the operation alone (docs/syntax.md): a refusal of the spec is the reaction's
 * own answer; an unexpected error is kept in the call's scope, for its incident.
 */
export async function reacting(name: string, at: string | null, f: () => Promise<void>): Promise<void> {
  try {
    await f();
  } catch (e) {
    if (e instanceof SpecError && e.code !== "internal") return;
    const step = e !== null && typeof e === "object" ? (e as { sicAt?: string }).sicAt ?? null : null;
    scope.getStore()?.failures.push({ reaction: name, at: (e instanceof SpecError ? e.at : null) ?? step ?? at, error: e });
  }
}
