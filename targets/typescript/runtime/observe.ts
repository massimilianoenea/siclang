// SPDX-License-Identifier: 0BSD
// Copied into a project's build: the project's to use as it likes (LICENSE-0BSD).
// What the application lets a project watch, for the typescript@0.1 target pack
// (docs/observability.md). Written by hand and versioned with the pack.
//
// Every operation, query, reaction and schedule of the spec that runs is a unit, named as
// in the spec, with the spec line it comes from. The project may give an observer (the
// Service's `observe` option): it is called around every unit, and does what the project
// chooses with it (spans with the tracing library it picked, metrics, logs), or nothing.
// SicLang itself depends on no telemetry library.
import { SpecError } from "./runtime.ts";

/** A declaration of the spec that runs. */
export interface Unit {
  kind: "operation" | "query" | "reaction" | "schedule";
  name: string;
  /** The declaration's spec line. */
  at: string;
  module: string | null;
  /** It creates records of an unlinkable entity (D40): the observer is not told who runs it. */
  unlinkable?: boolean;
}

/** Where a unit has got to: the generated code writes the spec line of each step. */
export interface Progress {
  me: number | null;
  step?: string | null;
}

/** A unit as the observer sees it: with the user it runs for. */
export interface Observed extends Unit {
  user: number | null;
}

/**
 * The project's observer: called around each unit, it must call run once and give back
 * what run gives (or throw what it throws). An error thrown by run says what went wrong:
 * failure(e) gives its code and spec line.
 */
export type Observe = <T>(unit: Observed, run: () => Promise<T>) => Promise<T>;

/**
 * The code of an error and where in the spec it comes from: the rule that rejected, or
 * the step that was running for an unexpected error.
 */
export function failure(e: unknown): { code: string; at: string | null; detail: string } {
  if (e instanceof SpecError) return { code: e.code, at: e.at ?? stepOf(e), detail: e.detail };
  return { code: "internal", at: stepOf(e), detail: e instanceof Error ? (e.stack ?? e.message) : String(e) };
}

function stepOf(e: unknown): string | null {
  return e !== null && typeof e === "object" ? ((e as { sicAt?: string }).sicAt ?? null) : null;
}

/** Runs f as the unit: an unexpected error keeps the step it came from. */
export async function run<T>(unit: Unit, progress: Progress, f: () => Promise<T>, observe: Observe | null = null): Promise<T> {
  const go = async () => {
    try {
      return await f();
    } catch (e) {
      // an unexpected error keeps the step it came from, for its incident (service.ts)
      if (!(e instanceof SpecError && e.code !== "internal") && e !== null && typeof e === "object") {
        (e as { sicAt?: string }).sicAt ??= progress.step ?? unit.at;
      }
      throw e;
    }
  };
  return observe === null ? go() : observe({ ...unit, user: unit.unlinkable ? null : progress.me }, go);
}
