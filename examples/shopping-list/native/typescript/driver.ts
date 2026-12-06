// node driver.ts [--store memory|sqlite]: this backend behind sic-driver@0.1
// (docs/driver.md), the program sic verify, the screens gate and sic fix talk to. One
// JSON request per line on stdin, one answer per line on SIC_DRIVER_OUT (else stdout),
// on a new store; the integrations are not wired, so every call fails and on_failure
// decides, as in the interpreter. It is never the project's server: main.ts is.
import { existsSync, writeSync } from "node:fs";
import { parseArgs } from "node:util";
import { Service, Spec, SpecError } from "./runtime.ts";
import type { Answer } from "./runtime.ts";
import { app } from "./app.ts";
import { openStore } from "./stores.ts";

const { values: args } = parseArgs({ options: { store: { type: "string", default: "memory" } } });
const spec = Spec.load();
const service = new Service(spec, app, openStore(spec, args.store!), { target: `shopping-list/typescript (${args.store})` });

const out = process.env.SIC_DRIVER_OUT ? Number(process.env.SIC_DRIVER_OUT) : 1;
function send(value: unknown): void {
  const bytes = Buffer.from(JSON.stringify(value) + "\n");
  for (let done = 0; done < bytes.length;) {
    try {
      done += writeSync(out, bytes, done);
    } catch (e) {
      if ((e as NodeJS.ErrnoException).code !== "EAGAIN") throw e;
    }
  }
}

const wire = (a: Answer) => (a.ok ? { ok: a.value } : { error: a.error, detail: a.detail, at: a.at });
const error = (e: SpecError) => ({ error: e.code, detail: e.detail, at: e.at });
const NAMED = ["call", "allowed", "seed", "schedule", "logic"];

async function answer(req: any): Promise<unknown> {
  if (!req || typeof req !== "object" || Array.isArray(req)) return error(new SpecError("invalid_input", null, "the request is not an object"));
  const kind = NAMED.find((k) => Object.hasOwn(req, k));
  if (kind && typeof req[kind] !== "string") return error(new SpecError("no_such_call", null, `no ${kind} ${JSON.stringify(req[kind])}`));
  const who = { user: req.user, now: req.now };
  if (kind === "call") return wire(await service.call(req.call, req.input, who));
  if (kind === "allowed") return wire(await service.allowed(req.allowed, req.input, who));
  if (kind === "seed") return wire(await service.seed(req.seed, req.values, req.state, req.now));
  if (kind === "schedule") return wire(await service.schedule(req.schedule, req.now));
  if (kind === "logic") return wire(await service.logic(req.logic, req.input));
  if (Object.hasOwn(req, "dump")) return wire(await service.dump());
  if (Object.hasOwn(req, "together")) {
    // each a call in its own transaction, at the same time; this service runs them one after the other
    if (!Array.isArray(req.together)) return error(new SpecError("invalid_input", null, "together is not a list"));
    return { ok: await Promise.all(req.together.map((r: any) =>
      r && typeof r === "object" && !Array.isArray(r) && typeof r.call === "string"
        ? service.call(r.call, r.input, { user: r.user, now: r.now }).then(wire)
        : error(new SpecError("no_such_call", null, "together takes calls")))) };
  }
  if (Object.hasOwn(req, "pin")) {
    const p = req.pin;
    if (p !== null && (typeof p !== "object" || Array.isArray(p))) return error(new SpecError("invalid_input", null, "pin is not an object"));
    try {
      service.pin(p === null ? null : { user: p.user, now: p.now });
    } catch (e) {
      if (e instanceof SpecError) return error(e);
      throw e;
    }
    return { ok: null };
  }
  if (Object.hasOwn(req, "serve")) {
    const { serve } = await import("./serve.ts");
    return { ok: await serve(service, { port: Number(req.serve?.port ?? 0) }) };
  }
  if (Object.hasOwn(req, "session")) {
    // the project's session hook, if it has one (docs/native.md): this one's login needs none under the gate
    if (!existsSync(new URL("./session.ts", import.meta.url))) return error(new SpecError("no_such_call", null, "this project has no session hook"));
    const { session } = await import(new URL("./session.ts", import.meta.url).href);
    return { ok: await session(service, req.session?.user ?? null) };
  }
  return error(new SpecError("no_such_call", null, `no request ${Object.keys(req).join(", ")}`));
}

/** The lines of stdin, split on "\n" only: node:readline also ends a line at U+2028 and
 * U+2029, which JSON writes unescaped inside a string. */
async function* lines(input: NodeJS.ReadableStream): AsyncGenerator<string> {
  let buffer = "";
  input.setEncoding("utf8"); // decodes a character cut between two chunks whole
  for await (const chunk of input) {
    buffer += chunk;
    for (let i = buffer.indexOf("\n"); i >= 0; i = buffer.indexOf("\n")) {
      yield buffer.slice(0, i);
      buffer = buffer.slice(i + 1);
    }
  }
  if (buffer) yield buffer;
}

send({ ready: "sic-driver@0.1", target: service.target });
for await (const line of lines(process.stdin)) {
  if (!line.trim()) continue;
  let req: unknown;
  try {
    req = JSON.parse(line);
  } catch {
    send(error(new SpecError("invalid_input", null, "the line is not JSON")));
    continue;
  }
  try {
    send(await answer(req));
  } catch (e) {
    console.error(e);
    send({ error: "internal", detail: String((e as Error)?.message ?? e), at: null });
  }
}
service.close();
process.exit(0);
