// The binding of the integrations the spec declares. ProductLocator asks the store's
// catalogue service where a product is shelved: PRODUCT_LOCATOR_URL. This project waits
// 2s; the spec says what happens when it fails (on_failure: absent).
import type { Integrations } from "./runtime.ts";

type ShelfLocation = { aisle: number; shelf: number };

export function productLocator(base: string, fetcher: typeof fetch = fetch) {
  return {
    async locate(name: string): Promise<ShelfLocation | null> {
      const url = new URL("locations", base);
      url.searchParams.set("product", name);
      const response = await fetcher(url, { signal: AbortSignal.timeout(2000) });
      if (response.status === 404) return null;
      if (!response.ok) throw new Error(`ProductLocator: ${response.status}`);
      const body = (await response.json()) as { aisle?: unknown; shelf?: unknown };
      if (!Number.isInteger(body.aisle) || !Number.isInteger(body.shelf)) throw new Error("ProductLocator: not a location");
      return { aisle: body.aisle as number, shelf: body.shelf as number };
    },
  };
}

export const integrations: Integrations = {
  ProductLocator: productLocator(process.env.PRODUCT_LOCATOR_URL ?? "http://localhost:9090/"),
};
