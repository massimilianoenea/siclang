// The tracing of this project: a span for every operation, query, reaction and schedule
// the service runs, with the OpenTelemetry API, named as in the spec, with its spec line
// (sic.at) and, for an error, the rule that rejected or the step that was running
// (sic.error.at). The SDK and the exporter are the deploy's to start (none: every call
// here is a no-op). Another project could log, count, or watch nothing.
import { SpanKind, SpanStatusCode, trace } from "@opentelemetry/api";
import type { Attributes } from "@opentelemetry/api";
import { failure } from "./observe.ts";
import type { Observe } from "./observe.ts";

export const observe: Observe = (unit, run) => {
  const attributes: Attributes = { "sic.kind": unit.kind, "sic.at": unit.at };
  if (unit.module) attributes["sic.module"] = unit.module;
  if (unit.user !== null) attributes["enduser.id"] = String(unit.user);
  return trace.getTracer("shopping-list").startActiveSpan(unit.name, { kind: SpanKind.INTERNAL, attributes }, async (span) => {
    try {
      return await run();
    } catch (e) {
      const { code, at, detail } = failure(e);
      span.setAttributes({ "error.type": code, "sic.error.at": at ?? unit.at });
      span.setStatus({ code: SpanStatusCode.ERROR, message: code === "internal" ? code : `${code}: ${detail}` });
      if (code === "internal") span.recordException(e instanceof Error ? e : String(e));
      throw e;
    } finally {
      span.end();
    }
  });
};
