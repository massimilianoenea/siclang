// SPDX-License-Identifier: 0BSD
// Copied into a project's build: the project's to use as it likes (LICENSE-0BSD).
// SicLang runtime for the drizzle@0.1 pack: the store on Postgres through Drizzle, and
// the few SQL forms Drizzle has no helper for. Written by hand and versioned with the
// pack. The tables come from schema.ts, generated next to this file; the reads come
// from the generated code, written with Drizzle's query builder.

import { AsyncLocalStorage } from "node:async_hooks";
import { arrayContains, asc, eq, getTableColumns, inArray, sql } from "drizzle-orm";
import type { SQL, SQLWrapper } from "drizzle-orm";
import { drizzle } from "drizzle-orm/node-postgres";
import { customType } from "drizzle-orm/pg-core";
import type { PgColumn, PgDatabase, PgQueryResultHKT, PgTable } from "drizzle-orm/pg-core";
import pg from "pg";
import { Reads, SpecError, wrote } from "./runtime.ts";
import type { Reference, Store } from "./runtime.ts";

/**
 * What a read or a constraint receives: the database, or the call's transaction. Any
 * Drizzle database on Postgres: node-postgres, postgres.js, Neon, PGlite, as the project
 * chose (docs/native.md).
 */
export type Db = PgDatabase<PgQueryResultHKT, Record<string, never>>;

/** A table of schema.ts: every one has a bigint id. */
export type Table = PgTable & { id: PgColumn };

type Row = Record<string, unknown> & { id: number };

// Columns.

/** Timestamp: milliseconds since 1970 in the app, timestamptz in Postgres. */
export const millis = customType<{ data: number; driverData: string }>({
  dataType() {
    return "timestamp with time zone";
  },
  toDriver(v) {
    return new Date(v).toISOString();
  },
  fromDriver(v) {
    // A driver that parses times gives a Date; else Postgres writes ISO in UTC, as each
    // transaction asks: "2026-01-01 10:00:00.123+00", which Date.parse wants with "T"
    // and "+00:00".
    if ((v as unknown) instanceof Date) return (v as unknown as Date).getTime();
    return Date.parse(String(v).replace(" ", "T").replace(/([+-]\d\d)$/, "$1:00"));
  },
});

// SQL forms with no Drizzle helper. The plans are in targets/postgres/plan.py.

/** The kinds of parameters: see targets/postgres/plan.py. */
export type Kind = "int" | "float" | "text" | "bool" | "time" | "ints" | "json";

const CAST: Record<Kind, (p: SQL) => SQL> = {
  int: (p) => sql`${p}::text::bigint`,
  float: (p) => sql`${p}::text::double precision`,
  text: (p) => sql`${p}::text`,
  bool: (p) => sql`${p}::text::boolean`,
  time: (p) => sql`to_timestamp(${p}::text::bigint / 1000.0)`,
  ints: (p) => sql`${p}::text::bigint[]`,
  json: (p) => sql`${p}::text::jsonb`,
};

/** A value of the app as a parameter of a given kind, where no column gives its type. */
export function bind(v: unknown, kind: Kind): SQL {
  let text: string | null;
  if (v === null || v === undefined) text = null;
  else if (kind === "json") text = JSON.stringify(v);
  else if (kind === "ints") text = `{${(v as number[]).join(",")}}`;
  else text = String(v);
  return CAST[kind](sql`${text}`);
}

/** Lowered by Unicode's rule, whatever the database's LC_CTYPE: as in memory. */
export const lower = (x: SQLWrapper): SQL => sql`lower((${x}) COLLATE "und-x-icu")`;
/** Text in code point order, as in every target. */
export const codePoints = (x: SQLWrapper): SQL => sql`${x} COLLATE "C"`;
/** date(t) of the spec: the day of an instant in the project's time zone, YYYY-MM-DD. */
export const dateOf = (t: SQLWrapper, zone: string): SQL =>
  sql`to_char(${t} AT TIME ZONE ${sql.raw(quote(zone))}, 'YYYY-MM-DD')`;
/** startsWith, endsWith and contains of the spec, as SQL. */
export function textHas(how: string, a: SQLWrapper, b: SQLWrapper): SQL {
  if (how === "startsWith") return sql`starts_with(${a}, ${b})`;
  if (how === "endsWith") return sql`(right(${a}, char_length(${b})) = ${b})`;
  return sql`(strpos(${a}, ${b}) > 0)`;
}
/** Equality where NULL equals NULL. */
export const same = (a: SQLWrapper, b: SQLWrapper): SQL => sql`(${a} IS NOT DISTINCT FROM ${b})`;
export const differs = (a: SQLWrapper, b: SQLWrapper): SQL => sql`(${a} IS DISTINCT FROM ${b})`;
/** item is one of the ids in list (a bigint[] column or expression). */
export const anyOf = (item: SQLWrapper, list: SQLWrapper): SQL => sql`(${item} = ANY ((${list})::bigint[]))`;
/** A field of a struct (jsonb). */
export const jsonField = (x: SQLWrapper, name: string): SQL => sql`(${x} -> ${sql.raw(quote(name))})`;
/** A field of a struct as text, then cast. */
export function jsonValue(x: SQLWrapper, name: string, as: string): SQL {
  const text = sql`(${x} ->> ${sql.raw(quote(name))})`;
  if (as === "int" || as === "id") return sql`${text}::bigint`;
  if (as === "float") return sql`${text}::double precision`;
  if (as === "bool") return sql`${text}::boolean`;
  if (as === "time") return sql`to_timestamp(${text}::bigint / 1000.0)`;
  return text;
}
export const arith = (a: SQLWrapper, op: "+" | "-" | "*" | "/" | "%", b: SQLWrapper): SQL => sql`(${a} ${sql.raw(op)} ${b})`;
export const neg = (x: SQLWrapper): SQL => sql`-(${x})`;
export const when = (c: SQLWrapper, a: SQLWrapper, b: SQLWrapper): SQL => sql`(CASE WHEN ${c} THEN ${a} ELSE ${b} END)`;
/** A timestamp plus or minus milliseconds. */
/** The range of Timestamp: past it the query fails, and the store answers invalid_input. */
const OUT_OF_RANGE = "sic-out-of-range ";
export const shift = (t: SQLWrapper, op: "+" | "-", ms: SQLWrapper, at: string | null = null): SQL => {
  const v = sql`(${t} ${sql.raw(op)} (${ms}) * interval '1 millisecond')`;
  return sql`(CASE WHEN ${v} BETWEEN '0001-01-01T00:00:00Z'::timestamptz AND '9999-12-31T23:59:59.999Z'::timestamptz THEN ${v} ELSE (${sql.raw(`'${(OUT_OF_RANGE + (at ?? "")).replaceAll("'", "''")} '`)} || (${v})::text)::timestamptz END)`;
};

/**
 * A transaction the database refused for a conflict with another one (serialization
 * failure, deadlock): SpecError("retry"), whatever wrapped it. Running it again is the
 * project's choice.
 */
function conflict(e: unknown): SpecError | null {
  for (let x = e, depth = 0; x !== null && typeof x === "object" && depth < 6; x = (x as { cause?: unknown }).cause, depth++) {
    const code = (x as { code?: unknown }).code;
    if (code === "40001" || code === "40P01") {
      return new SpecError("retry", "the database refused the transaction for a conflict with another one");
    }
  }
  return null;
}

/** A query's error: invalid_input when a time left its range in the database. */
function outOfRange(e: unknown): unknown {
  const message = e instanceof Error ? `${e.message} ${String((e as { cause?: unknown }).cause ?? "")}` : String(e);
  const i = message.indexOf(OUT_OF_RANGE);
  if (i < 0) return e;
  const at = message.slice(i + OUT_OF_RANGE.length).split(/\s/)[0] || null;
  return new SpecError("invalid_input", "a time out of the range of years 1 to 9999", at);
}
/** Milliseconds from b to a. */
export const since = (a: SQLWrapper, b: SQLWrapper): SQL => sql`(extract(epoch FROM (${a} - ${b})) * 1000)::bigint`;
export const concat = (a: SQLWrapper, b: SQLWrapper): SQL => sql`(${a} || ${b})`;
export const times = (x: SQLWrapper, unit: number): SQL => sql`((${x}) * ${sql.raw(String(unit))})`;
export function size(x: SQLWrapper, how: "ids" | "json" | "text"): SQL {
  if (how === "ids") return sql`cardinality(${x})`;
  if (how === "json") return sql`jsonb_array_length(${x})`;
  return sql`char_length(${x})`;
}
/** A constant of the spec, written in the SQL. */
export function literal(v: string | number | boolean | null): SQL {
  if (v === null) return sql`NULL`;
  if (typeof v === "boolean") return sql.raw(v ? "TRUE" : "FALSE");
  if (typeof v === "number") return sql.raw(String(v));
  return sql.raw(quote(v));
}
/** A scalar subquery: (SELECT ...). */
export const scalar = (q: SQLWrapper): SQL => sql`(${q})`;
/** Rows where an invariant does not hold: false, or unknown because of a NULL. */
export const notTrue = (c: SQLWrapper): SQL => sql`(${c}) IS NOT TRUE`;

function quote(s: string): string {
  return `'${s.replaceAll("'", "''")}'`;
}

// The store.

let scratchCount = 0;

/** The store on Postgres, through Drizzle. */
export class DrizzleStore implements Store {
  readonly db = true;
  readonly reads = new Reads();
  private readonly root: Db;
  /**
   * The transaction of each call (calls run at the same time, each in its own), with the
   * rows it has read: a record read again in the same transaction is not asked again.
   */
  private readonly tx = new AsyncLocalStorage<{ db: Db; rows: Map<string, Map<number, Row>> }>();
  private readonly tables: Record<string, Table>;
  private readonly references: readonly Reference[];
  private readonly onClose: () => Promise<void>;

  /** db: the project's Drizzle database on Postgres, with the pool and settings it chose. */
  constructor(db: Db, tables: Record<string, Table>, references: readonly Reference[], onClose = async () => {}) {
    this.root = db;
    this.tables = tables;
    this.references = references;
    this.onClose = onClose;
  }

  /** The call's transaction, or the database outside one. */
  private get current(): Db {
    return this.tx.getStore()?.db ?? this.root;
  }

  /** The rows of an entity the current transaction has read, if it is in one. */
  private cached(entity: string): Map<number, Row> | null {
    const rows = this.tx.getStore()?.rows;
    if (!rows) return null;
    let m = rows.get(entity);
    if (!m) rows.set(entity, (m = new Map()));
    return m;
  }

  /**
   * A database whose schema is already there (the project's migrations, or drizzle-kit
   * push), through a node-postgres pool: from a URL with the defaults, or a pool the
   * project configured (size, timeouts, TLS). A connection the pool loses is dropped
   * from it, not fatal: the next transaction takes another one, and the error goes to
   * onError (the project's: its log, its observer), to stderr if it gives none. A pool
   * that already listens for errors keeps its own listener. Another Drizzle database
   * (postgres.js, Neon, PGlite) goes to the constructor.
   */
  static connect(url: string | pg.Pool, tables: Record<string, Table>, references: readonly Reference[],
                 onError: (e: Error) => void = (e) => console.error(`the database pool lost a connection: ${e.message}`)): DrizzleStore {
    const pool = typeof url === "string" ? new pg.Pool({ connectionString: url }) : url;
    if (pool.listenerCount("error") === 0) pool.on("error", onError);
    return new DrizzleStore(drizzle(pool) as unknown as Db, tables, references, () => pool.end());
  }

  /**
   * A new Postgres schema with the tables of schema.ts, dropped by close(): one per
   * test. The DDL is sic's (schema.ts's DDL), the one its migrations write: what is
   * tested is what a deploy gets.
   */
  static async scratch(url: string, schema: { DDL: string }, tables: Record<string, Table>,
                       references: readonly Reference[]): Promise<DrizzleStore> {
    const name = `sic_${process.pid}_${Date.now()}_${scratchCount++}`;
    const admin = new pg.Client({ connectionString: url });
    await admin.connect();
    try {
      await admin.query(`CREATE SCHEMA "${name}"; SET search_path TO "${name}"`);
      await admin.query(schema.DDL);
    } catch (e) {
      await admin.query(`DROP SCHEMA IF EXISTS "${name}" CASCADE`);
      throw e;
    } finally {
      await admin.end();
    }
    const pool = new pg.Pool({ connectionString: url, options: `-c search_path=${name}` });
    return new DrizzleStore(drizzle(pool) as unknown as Db, tables, references, async () => {
      await pool.end();
      const admin = new pg.Client({ connectionString: url });
      await admin.connect();
      await admin.query(`DROP SCHEMA "${name}" CASCADE`);
      await admin.end();
    });
  }

  private table(entity: string): Table {
    const t = this.tables[entity];
    if (!t) throw new Error(`unknown entity ${entity}`);
    return t;
  }

  private column(entity: string, field: string): PgColumn {
    return getTableColumns(this.table(entity))[field] as PgColumn;
  }

  async transaction<T>(body: () => Promise<T>, readOnly = false): Promise<T> {
    try {
      return await this.root.transaction(async (tx) => {
        // times in ISO and UTC, whatever the role or the database say (millis reads them)
        // one statement each: a driver on the extended protocol (postgres.js) takes no more
        await tx.execute(sql.raw("SET LOCAL datestyle TO 'ISO, YMD'"));
        await tx.execute(sql.raw("SET LOCAL timezone TO 'UTC'"));
        return this.tx.run({ db: tx as unknown as Db, rows: new Map() }, body);
      }, { isolationLevel: "serializable", accessMode: readOnly ? "read only" : "read write" });
    } catch (e) {
      throw conflict(e) ?? e;
    }
  }

  async close(): Promise<void> {
    await this.onClose();
  }

  async query<T>(run: (db: never) => PromiseLike<T>): Promise<T> {
    try {
      return await run(this.current as never);
    } catch (e) {
      throw outOfRange(e);
    }
  }

  async get(entity: string, id: number | null): Promise<Record<string, unknown> & { id: number }> {
    if (id === null) throw new SpecError("not_found", `${entity}#null does not exist`);
    const cache = this.cached(entity);
    let row = cache?.get(id);
    if (!row) {
      const t = this.table(entity);
      const rows = await this.current.select().from(t).where(eq(t.id, id));
      if (rows.length === 0) throw new SpecError("not_found", `${entity}#${id} does not exist`);
      row = rows[0] as Row;
      cache?.set(id, row);
    }
    this.reads.note(entity, id);
    return structuredClone(row);
  }

  /** The rows of these records in one query, for the reads of this transaction. */
  async prefetch(entity: string, ids: readonly number[]): Promise<void> {
    const cache = this.cached(entity);
    if (!cache) return;
    const missing = [...new Set(ids)].filter((id) => !cache.has(id));
    const t = this.table(entity);
    for (let i = 0; i < missing.length; i += 1000) {
      const rows = await this.current.select().from(t).where(inArray(t.id, missing.slice(i, i + 1000)));
      for (const r of rows as Row[]) cache.set(r.id, r);
    }
  }

  async has(entity: string, id: number): Promise<boolean> {
    if (this.cached(entity)?.has(id)) {
      this.reads.note(entity, id);
      return true;
    }
    const t = this.table(entity);
    const found = (await this.current.select({ id: t.id }).from(t).where(eq(t.id, id))).length > 0;
    if (found) this.reads.note(entity, id);
    return found;
  }

  async userByEmail(email: string): Promise<number | null> {
    const t = this.table("User");
    const rows = await this.current.select({ id: t.id }).from(t).where(eq(this.column("User", "email"), email));
    return rows.length ? (rows[0].id as number) : null;
  }

  async ids(entity: string): Promise<number[]> {
    const t = this.table(entity);
    return (await this.current.select({ id: t.id }).from(t).orderBy(asc(t.id))).map((r) => r.id as number);
  }

  async insert(entity: string, values: Record<string, unknown>): Promise<number> {
    const t = this.table(entity);
    wrote(entity);
    const rows = await this.current.insert(t).values(values as never).returning({ id: t.id });
    return rows[0].id as number;
  }

  async update(entity: string, id: number, patch: Record<string, unknown>): Promise<void> {
    const t = this.table(entity);
    const found = Object.keys(patch).length === 0
      ? await this.has(entity, id)
      : (await this.current.update(t).set(patch as never).where(eq(t.id, id)).returning({ id: t.id })).length > 0;
    this.cached(entity)?.delete(id);
    if (!found) throw new SpecError("not_found", `${entity}#${id} does not exist`);
    this.reads.note(entity, id);
    wrote(entity);
  }

  /**
   * Deletes a record as the memory store does: ids leave the many<...> fields, and the
   * records pointing to it follow their on_delete. The foreign keys of schema.ts say the
   * same, so the database refuses what the app would get wrong.
   */
  async remove(entity: string, id: number): Promise<void> {
    if (!(await this.has(entity, id))) return;
    wrote(entity);
    // the removal changes other rows too (cascade, clear, the lists): read them again
    this.tx.getStore()?.rows.clear();
    for (const ref of this.references) {
      if (ref.to !== entity) continue;
      wrote(ref.from);
      const from = this.table(ref.from);
      const col = this.column(ref.from, ref.field);
      if (ref.many) {
        await this.current.update(from).set({ [ref.field]: sql`array_remove(${col}, ${id})` } as never)
          .where(arrayContains(col, [id]));
        continue;
      }
      const rows = await this.current.select({ id: from.id }).from(from).where(eq(col, id)).orderBy(asc(from.id));
      for (const r of rows) {
        if (ref.onDelete === "cascade") await this.remove(ref.from, r.id as number);
        else if (ref.onDelete === "clear") await this.current.update(from).set({ [ref.field]: null } as never).where(eq(from.id, r.id));
        else throw new SpecError("restricted", `${ref.from}#${r.id} still points to ${entity}#${id}`, ref.at);
      }
    }
    const t = this.table(entity);
    await this.current.delete(t).where(eq(t.id, id));
  }
}
