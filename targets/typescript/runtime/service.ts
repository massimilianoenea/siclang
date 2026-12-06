// SPDX-License-Identifier: 0BSD
// Copied into a project's build: the project's to use as it likes (LICENSE-0BSD).
// The application as a service, without a transport (targets/driver/contract.py): calls
// that take and give JSON values. Written by hand; the generated calls.ts gives it the
// operations, their wire types and the records. How the service is reached from outside
// (HTTP, WebSocket, a queue) is the project's code (docs/native.md); sic reaches it
// through the driver (drive.ts).
import { AsyncLocalStorage } from "node:async_hooks";
import { SpecError, inCall, transaction } from "./runtime.ts";
import type { CallScope, Engine, Store, Timestamp } from "./runtime.ts";
import type { Observe } from "./observe.ts";

/** A wire type: how a value travels as JSON (see the contract). */
export type Wire =
  | { k: "text" | "int" | "dec" | "bool" | "time" | "dur"; opt?: boolean; default?: boolean }
  | { k: "enum"; values: string[]; opt?: boolean; default?: boolean }
  | { k: "ref" | "record"; entity: string; opt?: boolean; default?: boolean }
  | { k: "list"; of: Wire; opt?: boolean; default?: boolean }
  | { k: "struct"; name: string; fields: Record<string, Wire>; opt?: boolean; default?: boolean };

export interface Ctx<A> {
  app: A;
  me: number | null;
  now: Timestamp;
}

/** An operation or a query: what calls.ts gives the Service. */
export interface Call<A> {
  name: string;
  kind: "operation" | "query";
  input: Record<string, Wire>;
  output: Wire | null;
  /** The errors it may answer with (the IR's errors). */
  errors: string[];
  /** It creates records of an unlinkable entity (D40): its incident carries neither the caller nor the records. */
  unlinkable?: boolean;
  run(ctx: Ctx<A>, raw: Record<string, unknown>, view: (out: unknown) => Promise<unknown>): Promise<unknown>;
}

/** An operation's permission alone (the contract's `allowed`). */
export interface AllowedCall<A> {
  name: string;
  input: Record<string, Wire>;
  run(ctx: Ctx<A>, raw: Record<string, unknown>): Promise<boolean>;
}

export interface EntityWire {
  fields: Record<string, Wire>;
  states: string[] | null;
}

/** What the generated calls.ts gives the Service. */
export interface Calls<A extends Engine> {
  calls: Call<A>[];
  allowed: AllowedCall<A>[];
  entities: Record<string, EntityWire>;
  schedules: Record<string, (ctx: Ctx<A>) => Promise<void>>;
  seed(app: A, entity: string, values: Record<string, unknown>, state?: string): Promise<number>;
}

/** A schedule of the spec, for the project's scheduler. */
export interface Schedule {
  name: string;
  /** when it runs: minute hour day month weekday */
  cron: string;
  /** the time zone of the cron expression: the manifest's timezone, UTC without one */
  timeZone: string;
}

/**
 * Who makes a call, and when. user: nobody (null), the id of a User, or the email a login
 * library verified (the User with that email). now: the clock if absent.
 */
export interface Who {
  user?: number | { email: string } | null;
  now?: Timestamp | null;
}

/** The answer to a call: its value (null without output), or the error. */
export type Answer =
  | { ok: true; value: unknown }
  | { ok: false; error: string; detail: string; at: string | null };

export interface Options {
  /**
   * Gets the incident of each call that ends in an unexpected error (sic-incident/0.1,
   * for sic fix: docs/autofix.md) and keeps it where the project chooses. Without it no
   * incident is made. It holds the users' data.
   */
  report?: (incident: Incident) => void | Promise<void>;
  /** Called around every unit of the spec that runs (observe.ts). */
  observe?: Observe;
  /**
   * When the reactions of a call run: it gets those of each transaction, in the
   * order of their events, as one function to call once, and calls it when the project
   * decides (a queue, a worker, setImmediate). Without it they run before the call
   * answers. The driver never gives one: sic verify compares the data after each
   * request. A reaction that fails unexpectedly still makes its incident.
   */
  dispatch?: (run: () => Promise<void>) => void;
}

/**
 * An unexpected error of a call (sic-incident/0.1): the call, its user and time, the spec
 * line of the rule or step, and the records it read with those they point to.
 */
export interface Incident {
  incident: "sic-incident/0.1";
  target: string;
  time: string;
  at: string | null;
  error: string;
  /** The reaction that failed after the call's commit: the call itself answered. */
  reaction?: string;
  request: {
    kind: "call" | "schedule";
    name: string;
    user: number | null;
    now: string | null;
    input: unknown;
  };
  data: Record<string, unknown[]>;
}

/** What a call asked, for its incident: filled in while it runs. */
interface Asked {
  kind: "call" | "schedule";
  name: string;
  input: unknown;
  user: number | null;
  now: Timestamp | null;
  /** D40: the call creates unlinkable records, and its incident does not name the caller. */
  hidden?: boolean;
}

const MAX_INT = 2 ** 53 - 1;
/** The call whose code runs now: what a dispatched reaction's incident names. */
const calling = new AsyncLocalStorage<Asked | null>();
const TIME = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(\.\d{1,3})?Z$/;

function bad(where: string, what: string): SpecError {
  return new SpecError("invalid_input", `${where} is not ${what}`);
}

function integer(v: unknown, where: string): number {
  if (typeof v !== "number" || !Number.isInteger(v) || Math.abs(v) > MAX_INT) throw bad(where, "an integer");
  return v;
}

export function parseTime(v: unknown, where: string): Timestamp {
  const m = typeof v === "string" ? TIME.exec(v) : null;
  if (!m) throw bad(where, "a timestamp");
  const [y, mo, d, h, mi, s] = m.slice(1, 7).map(Number);
  const ms = Number((m[7] ?? ".0").slice(1).padEnd(3, "0"));
  // setUTCFullYear, unlike Date.UTC, takes years below 100 as they are. Dates roll
  // over (February 30 is March 2): the same fields must come back.
  const back = new Date(0);
  back.setUTCFullYear(y, mo - 1, d);
  back.setUTCHours(h, mi, s, ms);
  if (y < 1 || back.getUTCFullYear() !== y || back.getUTCMonth() !== mo - 1 || back.getUTCDate() !== d
      || h > 23 || mi > 59 || s > 59) {
    throw bad(where, "a timestamp");
  }
  return back.getTime();
}

export function showTime(t: Timestamp): string {
  return new Date(t).toISOString();
}

/** A JSON value -> the raw value the generated code takes. */
export function decode(w: Wire, v: unknown, where: string): unknown {
  if (v === null || v === undefined) {
    if (w.opt || w.default) return null;
    throw new SpecError("invalid_input", `${where} is required`);
  }
  switch (w.k) {
    case "text":
    case "enum":
      if (typeof v !== "string") throw bad(where, "text");
      if (w.k === "enum" && !w.values.includes(v)) throw bad(where, `one of ${w.values.join(", ")}`);
      return v;
    case "int":
    case "ref":
    case "dur":
      return integer(v, where);
    case "dec":
      if (typeof v !== "number" || !Number.isFinite(v)) throw bad(where, "a number");
      return v;
    case "bool":
      if (typeof v !== "boolean") throw bad(where, "a boolean");
      return v;
    case "time":
      return parseTime(v, where);
    case "list":
      if (!Array.isArray(v)) throw bad(where, "a list");
      return v.map((x, i) => decode(w.of, x, `${where}[${i}]`));
    case "struct": {
      const o = decodeObject(w.fields, v, where);
      for (const f of Object.keys(w.fields)) o[f] ??= null;
      return o;
    }
    case "record":
      throw new SpecError("internal", "a record is not an input");
  }
}

/** An object with only the given fields; absent values are left out. */
export function decodeObject(fields: Record<string, Wire>, v: unknown, where: string): Record<string, unknown> {
  if (typeof v !== "object" || v === null || Array.isArray(v)) throw bad(where, "an object");
  const o = v as Record<string, unknown>;
  for (const key of Object.keys(o)) {
    if (!Object.hasOwn(fields, key)) throw new SpecError("invalid_input", `${where}.${key} is not a field`);
  }
  const out: Record<string, unknown> = {};
  for (const [f, w] of Object.entries(fields)) {
    const x = decode(w, Object.hasOwn(o, f) ? o[f] : undefined, `${where}.${f}`);
    if (x !== null) out[f] = x;
  }
  return out;
}

/** A value of the generated code -> JSON; records are read from the store. */
export async function encode(api: { entities: Record<string, EntityWire> }, store: Store, w: Wire, v: unknown): Promise<unknown> {
  if (v === null || v === undefined) return null;
  switch (w.k) {
    case "record":
      return record(api, store, w.entity, v as number);
    case "list": {
      const out: unknown[] = [];
      for (const x of v as unknown[]) out.push(await encode(api, store, w.of, x));
      return out;
    }
    case "struct": {
      const o = v as Record<string, unknown>;
      const out: Record<string, unknown> = {};
      for (const [f, fw] of Object.entries(w.fields)) out[f] = await encode(api, store, fw, o[f]);
      return out;
    }
    case "time":
      return showTime(v as number);
    default:
      return v;
  }
}

export async function record(api: { entities: Record<string, EntityWire> }, store: Store, entity: string, id: number): Promise<Record<string, unknown>> {
  const row = await store.get(entity, id);
  const e = api.entities[entity];
  const out: Record<string, unknown> = { id };
  for (const [f, w] of Object.entries(e.fields)) out[f] = await encode(api, store, w, row[f]);
  if (e.states) out.state = row.state;
  return out;
}

/** What an unexpected error says, with what it wrapped: for the incident, never the answer. */
function describe(e: unknown): string {
  const parts: string[] = [];
  for (let x = e, depth = 0; x !== undefined && x !== null && depth < 6; x = (x as { cause?: unknown }).cause, depth++) {
    parts.push(x instanceof Error ? (x.stack ?? x.message) : String(x));
    if (typeof x !== "object") break;
  }
  return parts.join("\ncaused by: ");
}

/** The application as a service: the calls of the spec, with JSON values. */
export class Service<A extends Engine> {
  /** The operations and queries, for a transport to expose. */
  readonly calls: readonly { name: string; kind: "operation" | "query"; errors: readonly string[] }[];
  /** The spec's schedules, for the project's scheduler. */
  readonly schedules: readonly Schedule[];
  readonly app: A;
  private readonly api: Calls<A>;
  private readonly options: Options;
  /** The calls running now: close() waits for them. */
  private readonly running = new Set<Promise<unknown>>();
  private pinned: { user: number | null; now: Timestamp | null } | null = null;

  constructor(app: A, api: Calls<A>, schedules: Schedule[], options: Options = {}) {
    this.app = app;
    this.api = api;
    this.options = options;
    this.calls = api.calls.map((c) => ({ name: c.name, kind: c.kind, errors: c.errors }));
    this.schedules = schedules;
    app.observe = options.observe ?? null;
    const dispatch = options.dispatch;
    app.dispatch = dispatch ? (run) => {
      const asked = calling.getStore() ?? null;
      dispatch(() => this.later(asked, run));
    } : null;
  }

  /** Reactions the project's dispatch runs after their call: their failures make incidents. */
  private later(asked: Asked | null, run: () => Promise<void>): Promise<void> {
    const done = inCall((call) => calling.run(asked, async () => {
      try {
        await run();
      } catch {
        // reacting keeps every failure of a reaction in the scope
      }
      for (const failed of call.failures) await this.incident(asked, failed.error, call, failed.at, failed.reaction);
    }));
    this.running.add(done);
    void done.finally(() => this.running.delete(done));
    return done;
  }

  /** Runs an operation or a query. */
  call(name: string, input: unknown = {}, who: Who = {}): Promise<Answer> {
    const asked: Asked = { kind: "call", name, input, user: null, now: null };
    return this.answer(who, asked, async (me, now) => {
      const c = this.api.calls.find((x) => x.name === name);
      if (c === undefined) throw new SpecError("no_such_call", `no operation or query ${name}`);
      if (c.unlinkable) asked.hidden = true;
      const raw = decodeObject(c.input, input, "input");
      const view = async (out: unknown) => (c.output ? encode(this.api, this.app.store, c.output, out) : null);
      const result = await c.run({ app: this.app, me, now }, raw, view);
      return c.output ? result : null;
    });
  }

  /** Whether the user may run an operation: its permission alone. It changes nothing. */
  allowed(name: string, input: unknown = {}, who: Who = {}): Promise<Answer> {
    // no incident: sic fix replays operations, and this one changes nothing
    return this.answer(who, null, async (me, now) => {
      const c = this.api.allowed.find((x) => x.name === name);
      if (c === undefined) throw new SpecError("no_such_call", `no operation ${name}`);
      return c.run({ app: this.app, me, now }, decodeObject(c.input, input, "input"));
    });
  }

  /** Runs a schedule now: the hook the project's scheduler calls. */
  schedule(name: string, now: Timestamp | null = null): Promise<Answer> {
    const asked: Asked = { kind: "schedule", name, input: null, user: null, now: null };
    return this.answer({ user: null, now }, asked, async (me, t) => {
      if (!Object.hasOwn(this.api.schedules, name)) throw new SpecError("no_such_call", `no schedule ${name}`);
      await this.api.schedules[name]({ app: this.app, me, now: t });
      return null;
    });
  }

  /** Test data: a record written directly, as `given` does; its id. */
  seed(entity: string, values: unknown = {}, state: unknown = null, now: Timestamp | null = null): Promise<Answer> {
    return this.answer({ user: null, now }, null, async (_me, t) => {
      if (!Object.hasOwn(this.api.entities, entity)) throw new SpecError("no_such_call", `no entity ${entity}`);
      const e = this.api.entities[entity];
      const decoded = decodeObject(e.fields, values ?? {}, "values");
      if (state !== null && typeof state !== "string") throw bad("state", "text");
      if (state !== null && !e.states) throw new SpecError("invalid_input", `state: ${entity} has no states`);
      if (state !== null && !e.states!.includes(state)) throw new SpecError("invalid_input", `state: ${state} is not a state of ${entity}`);
      return transaction(this.app, t, async () => this.api.seed(this.app, entity, decoded, state ?? undefined));
    }, true);
  }

  /** Every record of every entity, by id, in one transaction. */
  dump(): Promise<Record<string, unknown[]>> {
    return this.app.store.transaction(() => this.records(), true);
  }

  /**
   * From now on every call runs as this user at this time, whoever makes it: a seam for
   * the checks (the screens' gate plays an example's actor), never for production. null
   * unpins.
   */
  pin(who: { user: number | null; now: Timestamp | null } | null): void {
    this.pinned = who;
  }

  /** Waits for the calls running now, then closes the store. */
  async close(): Promise<void> {
    while (this.running.size > 0) await Promise.allSettled([...this.running]);
    await this.app.store.close();
  }

  /** The User with this email, if any. */
  private async identify(user: Who["user"]): Promise<number | null> {
    if (user === null || user === undefined) return null;
    if (typeof user === "number") {
      if (!Number.isInteger(user) || user < 0 || user > MAX_INT) throw new SpecError("unauthenticated", `user: ${user} is not an id`);
      if (!(await this.app.store.has("User", user))) throw new SpecError("unauthenticated", `no User#${user}`);
      return user;
    }
    if (typeof user === "object" && !Array.isArray(user) && Object.keys(user).length === 1 && typeof user.email === "string") {
      const id = await this.app.store.userByEmail(user.email);
      if (id === null) throw new SpecError("unauthenticated", `no User has the email ${user.email}`);
      return id;
    }
    throw new SpecError("unauthenticated", `user: ${JSON.stringify(user)} is not an id or an email`);
  }

  /**
   * Runs f as one call, with its user and time; errors become answers. Calls run at the
   * same time, each in its own transaction: how many is the project's choice.
   */
  private answer(who: Who, asked: Asked | null, f: (me: number | null, now: Timestamp) => Promise<unknown>, test = false): Promise<Answer> {
    const done = inCall((call) => calling.run(asked, async () => {
      const pin = test ? null : this.pinned;
      try {
        const me = await this.identify(pin ? pin.user : who.user);
        const now = (pin ? pin.now : null) ?? who.now ?? Date.now();
        if (asked) Object.assign(asked, { user: me, now });
        const value = await f(me, now);
        for (const failed of call.failures) await this.incident(asked, failed.error, call, failed.at, failed.reaction);
        return { ok: true, value } as Answer;
      } catch (e) {
        const at = e instanceof SpecError ? e.at : null;
        if (e instanceof SpecError && e.code !== "internal") return { ok: false, error: e.code, detail: e.detail, at } as Answer;
        const step = e !== null && typeof e === "object" ? ((e as { sicAt?: string }).sicAt ?? null) : null;
        await this.incident(asked, e, call, at ?? step);
        // the detail of an internal error is the spec's (a guarantee), never the exception's text
        return { ok: false, error: "internal", detail: e instanceof SpecError ? e.detail : "an unexpected error", at: at ?? step } as Answer;
      }
    }));
    this.running.add(done);
    void done.finally(() => this.running.delete(done));
    return done;
  }

  private async records(): Promise<Record<string, unknown[]>> {
    const out: Record<string, unknown[]> = {};
    for (const entity of Object.keys(this.api.entities)) {
      out[entity] = [];
      for (const id of await this.app.store.ids(entity)) out[entity].push(await record(this.api, this.app.store, entity, id));
    }
    return out;
  }

  /**
   * The records of an incident: those the call read, its user, and the records they
   * point to, again and again (a read the database ran may have looked at them), as they
   * are after the failed call: only these are loaded. The replay of the call reads the same.
   */
  private async incidentData(read: string[], me: number | null): Promise<Record<string, unknown[]>> {
    const keep = new Map<string, Record<string, unknown> & { id: number }>();
    await this.app.store.transaction(async () => {
      const todo = me === null ? [...read] : [...read, `User#${me}`];
      while (todo.length > 0) {
        const key = todo.pop()!;
        if (keep.has(key)) continue;
        const entity = key.slice(0, key.indexOf("#"));
        const id = Number(key.slice(key.indexOf("#") + 1));
        if (!Object.hasOwn(this.api.entities, entity) || !(await this.app.store.has(entity, id))) continue;
        const row = (await record(this.api, this.app.store, entity, id)) as Record<string, unknown> & { id: number };
        keep.set(key, row);
        for (const [f, w] of Object.entries(this.api.entities[entity].fields)) {
          const to = w.k === "ref" ? w.entity : w.k === "list" && w.of.k === "ref" ? w.of.entity : null;
          const v = row[f];
          if (to === null || v === null || v === undefined) continue;
          for (const ref of (Array.isArray(v) ? v : [v]) as number[]) todo.push(`${to}#${ref}`);
        }
      }
    }, true);
    const out: Record<string, unknown[]> = {};
    for (const entity of Object.keys(this.api.entities)) {
      out[entity] = [...keep.entries()].filter(([k]) => k.startsWith(`${entity}#`)).map(([, r]) => r).sort((a, b) => a.id - b.id);
    }
    return out;
  }

  /**
   * The incident of a call that failed unexpectedly, or of a reaction that failed after
   * its commit, for sic fix (docs/autofix.md). Given to the project's report; an
   * incident that cannot be made is lost, never the call's answer.
   */
  private async incident(asked: Asked | null, e: unknown, call: CallScope, at: string | null, reaction?: string): Promise<void> {
    if (!this.options.report || asked === null) return;
    try {
      const doc: Incident = {
        incident: "sic-incident/0.1",
        target: "typescript@0.1",
        time: showTime(Date.now()),
        at,
        error: describe(e),
        ...(reaction ? { reaction } : {}),
        request: {
          kind: asked.kind, name: asked.name, user: asked.hidden ? null : asked.user,
          now: asked.now === null ? null : showTime(asked.now), input: asked.input ?? null,
        },
        data: asked.hidden ? {} : await this.incidentData([...call.reads], asked.user),
      };
      await this.options.report(doc);
    } catch {
      // the project's report failed, or the records could not be read: the call's answer stands
    }
  }
}
