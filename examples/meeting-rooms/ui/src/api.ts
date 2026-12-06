// The project's HTTP API: its transport (native/, serve) and the routes ui/openapi.json
// describes; after a change to either, `npm run api` types the client again.
import createClient from "openapi-fetch";
import { QueryClient } from "@tanstack/react-query";
import type { components, paths } from "./openapi";

export type Schemas = components["schemas"];

export const api = createClient<paths>({ baseUrl: "/api" });

/** An error the API answered: code is the spec's (forbidden, not_found, room_busy...). */
export class ApiError extends Error {
  constructor(readonly code: string, detail?: string) {
    super(detail ?? code);
  }
}

/** The data of an answer, or an ApiError. */
export async function data<T>(call: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  let r: { data?: T; error?: unknown; response: Response };
  try {
    r = await call;
  } catch {
    throw new ApiError("unreachable");
  }
  if (r.error !== undefined || !r.response.ok) {
    const e = r.error as { error?: string; detail?: string } | undefined;
    throw new ApiError(e?.error ?? "internal", e?.detail);
  }
  return r.data as T;
}

export const codeOf = (e: unknown): string | null => (e instanceof ApiError ? e.code : e ? "internal" : null);

export const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false }, mutations: { retry: false } },
});
