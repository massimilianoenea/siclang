// The transport of this project: HTTP with Hono, on the service (runtime.ts). The spec
// says what each call does; how the screens reach it is this project's choice (another
// project could speak WebSocket, gRPC or a queue). The UI is typed from ui/openapi.json,
// which describes these routes.
//
//   POST /operations/<Name>, POST /queries/<Name>   the input as the JSON body: 200 with
//                                                   the output, 204 when there is none
//   POST /allowed/<Name>                            the permission alone:
//                                                   {"allowed": true|false}
//
// An error is {"error": code, "detail": text}, with a status by its code. Who makes a
// request: authenticate.ts. The driver calls serve() for the screens' gate, which pins
// the example's actor and time on the service (docs/driver.md).
import { Hono } from "hono";
import { serve as listen } from "@hono/node-server";
import type { Answer, Service, Who } from "./runtime.ts";
import { authenticate } from "./authenticate.ts";

const STATUS: Record<string, number> = {
  invalid_input: 400,
  unauthenticated: 401,
  forbidden: 403,
  not_found: 404,
  no_such_call: 404,
  conflict: 409,
  invalid_transition: 409,
  restricted: 409,
  internal: 500,
  // the operation built a value its output or event does not allow (D51)
  invalid_output: 500,
  // given up for a call that ran at the same time: nothing was written, the client may try again
  retry: 503,
};

/** The status of an error: those the spec declares are 422; forbidden with nobody, 401. */
export function status(code: string, someone: boolean): number {
  if (code === "forbidden" && !someone) return 401;
  return STATUS[code] ?? 422;
}

function reply(answer: Answer, someone: boolean, empty = false): Response {
  if (!answer.ok) {
    const body = { error: answer.error, detail: answer.error === "internal" ? "see the server's log" : answer.detail };
    return Response.json(body, { status: status(answer.error, someone) });
  }
  return empty ? new Response(null, { status: 204 }) : Response.json(answer.value);
}

export function routes(service: Service): Hono {
  const kinds = new Map(service.calls.map((c) => [c.name, c.kind]));
  const hono = new Hono();
  const input = async (request: Request): Promise<unknown> => {
    const text = await request.text();
    return text.trim() === "" ? {} : JSON.parse(text);
  };
  const handle = (prefix: "operations" | "queries" | "allowed") =>
    hono.post(`/${prefix}/:name`, async (c) => {
      const name = c.req.param("name");
      const kind = kinds.get(name);
      const fits = prefix === "allowed" ? kind !== undefined : kind === (prefix === "queries" ? "query" : "operation");
      if (!fits) return Response.json({ error: "no_such_call", detail: `no ${prefix} ${name}` }, { status: 404 });
      let who: Who;
      try {
        who = { user: await authenticate(c.req.raw) };
      } catch (e) {
        console.error(e);
        return Response.json({ error: "internal", detail: "see the server's log" }, { status: 500 });
      }
      let body: unknown;
      try {
        body = await input(c.req.raw);
      } catch {
        return Response.json({ error: "invalid_input", detail: "the body is not JSON" }, { status: 400 });
      }
      const someone = ((service.pinned ?? who).user ?? null) !== null; // the gate pins the example's actor
      if (prefix === "allowed") {
        const a = await service.allowed(name, body, who);
        return a.ok ? Response.json({ allowed: a.value }) : reply(a, someone);
      }
      const a = await service.call(name, body, who);
      return reply(a, someone, a.ok && a.value === null);
    });
  handle("operations");
  handle("queries");
  handle("allowed");
  return hono;
}

/** Listens on port (0: any free one); the address. */
export function serve(service: Service, { port }: { port: number }): Promise<string> {
  return new Promise((resolve) => {
    listen({ fetch: routes(service).fetch, port, hostname: process.env.HOST ?? "127.0.0.1" },
      (info) => resolve(`http://${info.address}:${info.port}`));
  });
}
