// OrderForShopping (spec/ordering.md): the serpentine path through the store. The spec
// describes it with guarantees; this is the project's implementation, and app.ts checks
// its requires and its guarantees on every result.
import { compareText, fold } from "./runtime.ts";
import type { Rec } from "./runtime.ts";

type Location = { aisle: number; shelf: number } | null;

/**
 * - items with a location come before items without one;
 * - aisles in ascending order;
 * - odd aisles are walked by ascending shelf, even aisles by descending shelf;
 * - items at the same location (or both without one) go in name order, without case,
 *   as ItemName is case-insensitive.
 */
export function orderForShopping(input: { items: Rec[] }): Rec[] {
  return [...input.items].sort(compareForShopping);
}

function compareForShopping(a: Rec, b: Rec): number {
  const la: Location = a.location, lb: Location = b.location;
  if (la === null && lb !== null) return 1;
  if (la !== null && lb === null) return -1;
  if (la !== null && lb !== null) {
    if (la.aisle !== lb.aisle) return la.aisle - lb.aisle;
    if (la.shelf !== lb.shelf) return la.aisle % 2 === 1 ? la.shelf - lb.shelf : lb.shelf - la.shelf;
  }
  return compareText(fold(a.name), fold(b.name)) || compareText(a.name, b.name);
}
