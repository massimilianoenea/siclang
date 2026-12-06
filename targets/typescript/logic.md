The typescript@0.1 contract for a free-logic fragment.

The file is `logic/<Name>.ts`, an ES module run by Node 24 with type stripping and
checked by `tsc --strict`: only erasable TypeScript (no enums, no namespaces, no
parameter properties), `import type` for types.

It exports one function, with exactly the signature given below:

    export async function implementation(input: { ... }, load: Load): Promise<...>

- `input` holds the logic's input, already validated: records are ids (`Id<"Item">`,
  a number), lists are arrays, optional values are `null` when absent, Timestamp and
  Duration are numbers of milliseconds.
- `load(entity, id)` reads a record: `await load("Item", id)` gives the `Item`
  interface below (its fields, plus `id`). Declare the type in the file:

      type Load = <K extends keyof Tables>(entity: K, id: number | null) => Promise<Tables[K]>;

  with `import type { Tables } from "../model.ts";`.
- Return the output: ids for records, arrays for lists.

You may import, from "../runtime.ts":

    compareText(a, b, ci = false): number   code point order; ci compares without case
    eq(a, b, ci = false): boolean           deep equality; ci for text without case
    includes(list, x, ci = false), sameElements(a, b, ci = false), allDistinct(list, ci = false)
    idiv(a, b)                              integer division, truncating
    MINUTE, HOUR, DAY                       milliseconds
    type Id, type Timestamp, type Duration

and types from "../model.ts" (the declarations below). Do not compare text with `<` or
`localeCompare`: JavaScript compares UTF-16 units and locales, the specification code
points. Use compareText.
