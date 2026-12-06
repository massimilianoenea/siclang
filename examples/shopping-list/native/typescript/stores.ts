// The two stores this project chose: memory (the tests, a demo) and SQLite through
// node:sqlite (a file, or memory with ":memory:"). The runtime asks a store only for
// records by id, records by equal fields, new ids and an atomic batch of writes
// (runtime.ts, Store): another project could keep them in Postgres, a key-value store or
// files.
import { DatabaseSync, type StatementSync } from "node:sqlite";
import type { Rec, Spec, Store } from "./runtime.ts";
import { equal } from "./runtime.ts";

/** Records in maps, one per entity. */
export class MemoryStore implements Store {
  private tables = new Map<string, Map<number, Rec>>();
  private last = 0;

  constructor(spec: Spec) {
    for (const e of Object.keys(spec.entities)) this.tables.set(e, new Map());
  }

  get(entity: string, id: number): Rec | undefined {
    return this.tables.get(entity)?.get(id);
  }

  select(entity: string, eq: Record<string, unknown>): Rec[] {
    const keys = Object.entries(eq);
    return [...(this.tables.get(entity)?.values() ?? [])]
      .filter((r) => keys.every(([k, v]) => equal(r[k], v)))
      .sort((a, b) => a.id - b.id);
  }

  lastId(): number {
    return this.last;
  }

  commit(changes: Map<string, Map<number, Rec | null>>, lastId: number): void {
    this.last = Math.max(this.last, lastId);
    for (const [entity, rows] of changes) {
      const table = this.tables.get(entity)!;
      for (const [id, r] of rows) {
        if (r === null) table.delete(id);
        else table.set(id, structuredClone(r));
      }
    }
  }
}

type Column = { name: string; kind: "text" | "int" | "real" | "bool" | "json" };

/**
 * A table per entity, a column per field: texts, dates and enums as TEXT, integers,
 * instants (milliseconds) and references as INTEGER, decimals as REAL, booleans as 0/1,
 * structs and lists as JSON. The `unique` keys and on_delete are the runtime's, checked at
 * the end of the transaction as the language says: SQLite would check a unique index
 * after every statement and compare text with its own case folding.
 */
export class SqliteStore implements Store {
  private db: DatabaseSync;
  private columns = new Map<string, Column[]>();
  private last = 0;
  private statements = new Map<string, StatementSync>();

  constructor(spec: Spec, path = ":memory:") {
    this.db = new DatabaseSync(path);
    this.db.exec("PRAGMA journal_mode = WAL");
    this.db.exec(`CREATE TABLE IF NOT EXISTS "sic_ids" ("one" INTEGER PRIMARY KEY CHECK ("one" = 1), "last" INTEGER NOT NULL)`);
    this.db.exec(`INSERT OR IGNORE INTO "sic_ids" VALUES (1, 0)`);
    for (const [entity, e] of Object.entries<any>(spec.entities)) {
      const cols: Column[] = Object.entries<any>(e.fields).map(([name, f]) => ({ name, kind: kind(spec, f.type) }));
      if (e.states) cols.push({ name: "state", kind: "text" });
      this.columns.set(entity, cols);
      const sql = cols.map((c) => `${q(c.name)} ${c.kind === "int" || c.kind === "bool" ? "INTEGER" : c.kind === "real" ? "REAL" : "TEXT"}`);
      this.db.exec(`CREATE TABLE IF NOT EXISTS ${q(entity)} ("id" INTEGER PRIMARY KEY, ${sql.join(", ")})`);
    }
    this.last = (this.db.prepare(`SELECT "last" FROM "sic_ids"`).get() as { last: number }).last;
  }

  private statement(sql: string): StatementSync {
    let s = this.statements.get(sql);
    if (!s) this.statements.set(sql, (s = this.db.prepare(sql)));
    return s;
  }

  private decode(entity: string, row: any): Rec {
    const r: Rec = { id: row.id };
    for (const c of this.columns.get(entity)!) {
      const v = row[c.name];
      r[c.name] = v === null ? null : c.kind === "json" ? JSON.parse(v) : c.kind === "bool" ? v === 1 : v;
    }
    return r;
  }

  private encode(c: Column, v: unknown): string | number | null {
    if (v === null || v === undefined) return null;
    if (c.kind === "json") return JSON.stringify(v);
    if (c.kind === "bool") return v ? 1 : 0;
    return v as string | number;
  }

  get(entity: string, id: number): Rec | undefined {
    const row = this.statement(`SELECT * FROM ${q(entity)} WHERE "id" = ?`).get(id);
    return row ? this.decode(entity, row) : undefined;
  }

  select(entity: string, eq: Record<string, unknown>): Rec[] {
    const cols = this.columns.get(entity)!;
    const where: string[] = [], args: (string | number | null)[] = [];
    for (const [k, v] of Object.entries(eq)) {
      const c = k === "id" ? { name: "id", kind: "int" as const } : cols.find((x) => x.name === k)!;
      if (v === null) where.push(`${q(k)} IS NULL`);
      else { where.push(`${q(k)} = ?`); args.push(this.encode(c, v)); }
    }
    const sql = `SELECT * FROM ${q(entity)}${where.length ? ` WHERE ${where.join(" AND ")}` : ""} ORDER BY "id"`;
    return this.statement(sql).all(...args).map((row) => this.decode(entity, row));
  }

  lastId(): number {
    return this.last;
  }

  commit(changes: Map<string, Map<number, Rec | null>>, lastId: number): void {
    this.db.exec("BEGIN IMMEDIATE");
    try {
      for (const [entity, rows] of changes) {
        const cols = this.columns.get(entity)!;
        const insert = this.statement(`INSERT OR REPLACE INTO ${q(entity)} ("id", ${cols.map((c) => q(c.name)).join(", ")})
          VALUES (?${", ?".repeat(cols.length)})`);
        const remove = this.statement(`DELETE FROM ${q(entity)} WHERE "id" = ?`);
        for (const [id, r] of rows) {
          if (r === null) remove.run(id);
          else insert.run(id, ...cols.map((c) => this.encode(c, r[c.name])));
        }
      }
      this.statement(`UPDATE "sic_ids" SET "last" = max("last", ?)`).run(lastId);
      this.db.exec("COMMIT");
      this.last = Math.max(this.last, lastId);
    } catch (e) {
      this.db.exec("ROLLBACK");
      throw e;
    }
  }

  close(): void {
    this.db.close();
  }
}

const q = (name: string) => `"${name.replaceAll('"', '""')}"`;

function kind(spec: Spec, type: any): Column["kind"] {
  const { t } = spec.resolve(type);
  if (t.kind === "entity") return "int";
  if (t.kind !== "scalar") return t.kind === "enum" ? "text" : "json";
  return ({ Integer: "int", Timestamp: "int", Duration: "int", Decimal: "real", Boolean: "bool" } as const)[t.name as "Integer"] ?? "text";
}

/** The store a name chooses: memory, or sqlite (DATABASE_PATH, else in memory). */
export function openStore(spec: Spec, name: string, path?: string): Store {
  if (name === "memory") return new MemoryStore(spec);
  if (name === "sqlite") return new SqliteStore(spec, path ?? ":memory:");
  throw new Error(`no store ${name}: memory or sqlite`);
}
