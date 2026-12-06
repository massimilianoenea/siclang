// SPDX-License-Identifier: 0BSD
// Copied into a project's build: the project's to use as it likes (LICENSE-0BSD).
// The driver of sic-driver@0.1 (targets/driver/contract.py): sic talks to the service
// through it, one JSON object per line on stdin and stdout. Written by hand; the
// generated driver.ts builds the application and calls drive().
import { writeSync } from "node:fs";
import { createInterface } from "node:readline";
import { SpecError } from "./runtime.ts";
import type { Engine, Timestamp } from "./runtime.ts";
import { parseTime } from "./service.ts";
import type { Answer, Service, Who } from "./service.ts";

/** The project's serve hook (native/typescript/serve.ts): its transport, on this service. */
export type Serve<A extends Engine> = (service: Service<A>, options: { port: number }) => Promise<string>;

/** What a browser needs to be a user for the project's login: headers on every request,
 * cookies (for the screens' address unless they name theirs), localStorage entries. */
export type Session = {
  headers?: Record<string, string>;
  cookies?: { name: string; value: string; url?: string }[];
  storage?: Record<string, string>;
};

/** The project's session hook (native/typescript/session.ts): the session of a user (their
 * record, in this driver's ids; null: nobody), for the screens' gate. */
export type SessionHook<A extends Engine> = (service: Service<A>, user: Record<string, unknown> | null) => Promise<Session>;

function now(v: unknown): Timestamp | null {
  return v === null || v === undefined ? null : parseTime(v, "now");
}

function who(m: Record<string, unknown>): Who {
  return { user: (m.user ?? null) as Who["user"], now: now(m.now) };
}

function failed(e: unknown): Answer {
  if (e instanceof SpecError) return { ok: false, error: e.code, detail: e.detail, at: e.at };
  return { ok: false, error: "internal", detail: e instanceof Error ? e.message : String(e), at: null };
}

async function one<A extends Engine>(service: Service<A>, m: Record<string, unknown>, serve: Serve<A> | null,
                                     session: SessionHook<A> | null): Promise<Answer> {
  try {
    if (typeof m.call === "string") return await service.call(m.call, m.input ?? {}, who(m));
    if (typeof m.allowed === "string") return await service.allowed(m.allowed, m.input ?? {}, who(m));
    if (typeof m.seed === "string") return await service.seed(m.seed, m.values ?? {}, m.state ?? null, now(m.now));
    if ("dump" in m) return { ok: true, value: await service.dump() };
    if (typeof m.schedule === "string") return await service.schedule(m.schedule, now(m.now));
    if ("pin" in m) {
      const p = m.pin as Record<string, unknown> | null;
      if (p !== null && (typeof p !== "object" || Array.isArray(p))) throw new SpecError("invalid_input", "pin is not an object");
      if (p !== null && p.user !== null && p.user !== undefined && !Number.isInteger(p.user)) {
        throw new SpecError("invalid_input", "pin.user is not an id");
      }
      service.pin(p === null ? null : { user: (p.user ?? null) as number | null, now: now(p.now) });
      return { ok: true, value: null };
    }
    if ("serve" in m) {
      if (serve === null) throw new SpecError("no_such_call", "the project has no serve hook (native/typescript/serve.ts)");
      const port = (m.serve as { port?: unknown } | null)?.port ?? 0;
      if (!Number.isInteger(port)) throw new SpecError("invalid_input", "serve.port is not an integer");
      return { ok: true, value: await serve(service, { port: port as number }) };
    }
    if ("session" in m) {
      if (session === null) throw new SpecError("no_such_call", "the project has no session hook (native/typescript/session.ts)");
      const user = (m.session as { user?: unknown } | null)?.user ?? null;
      if (user !== null && (typeof user !== "object" || Array.isArray(user))) {
        throw new SpecError("invalid_input", "session.user is not a record");
      }
      return { ok: true, value: await session(service, user as Record<string, unknown> | null) };
    }
    throw new SpecError("no_such_call", `no request ${JSON.stringify(Object.keys(m))}`);
  } catch (e) {
    return failed(e);
  }
}

/** Where the answers go: the file descriptor SIC_DRIVER_OUT names (stdout is then the
 * project's, for its logs), or stdout. */
function answers(): (v: unknown) => void {
  const fd = Number(process.env.SIC_DRIVER_OUT);
  if (!process.env.SIC_DRIVER_OUT || !Number.isInteger(fd) || fd < 3) {
    return (v) => process.stdout.write(JSON.stringify(v) + "\n");
  }
  return (v) => {
    const bytes = Buffer.from(JSON.stringify(v) + "\n");
    for (let at = 0; at < bytes.length; ) at += writeSync(fd, bytes, at);
  };
}

/** Reads the requests on stdin, answers on stdout (or SIC_DRIVER_OUT), in order; closes
 * the service at the end. */
export async function drive<A extends Engine>(service: Service<A>, target: string, serve: Serve<A> | null = null,
                                             session: SessionHook<A> | null = null): Promise<void> {
  const write = answers();
  write({ ready: "sic-driver@0.1", target });
  const lines = createInterface({ input: process.stdin, crlfDelay: Infinity });
  for await (const line of lines) {
    if (line.trim() === "") continue;
    let m: unknown;
    try {
      m = JSON.parse(line);
    } catch {
      write({ error: "invalid_input", detail: "the line is not JSON", at: null });
      continue;
    }
    if (typeof m !== "object" || m === null || Array.isArray(m)) {
      write({ error: "invalid_input", detail: "the line is not an object", at: null });
      continue;
    }
    const a = await one(service, m as Record<string, unknown>, serve, session);
    write(a.ok ? { ok: a.value } : { error: a.error, detail: a.detail, at: a.at });
  }
  await service.close();
  process.exit(0);
}
