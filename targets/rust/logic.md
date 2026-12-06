The rust@0.1 contract for a free-logic fragment.

The file is `src/logic/<name>.rs`, a module of the application crate (edition 2021,
stable Rust, no dependencies beyond std). It starts with

    use crate::model::*;
    use crate::runtime::*;

and defines one function, with exactly the signature given below:

    pub fn implementation(store: &dyn Store, input: <Name>Input) -> Res<...>

- `input` holds the logic's input, already validated, as the `<Name>Input` struct below:
  records are ids (`ItemId(pub i64)`, Copy), lists are `Vec`, optional values `Option`,
  Timestamp and Duration are i64 milliseconds.
- `store.item(id)?` reads a record (one method per entity, in snake case:
  `store.shopping_list(id)?`), giving the entity's struct below; it returns
  `Res<Item>`, an error if the record does not exist.
- Return `Ok(output)`: ids for records, `Vec` for lists. `Res<T>` is
  `Result<T, SpecError>`.

Text: the specification's types map to `String`, or to `CiText` where the type is
case-insensitive. `CiText` implements `Ord`, `Eq` and `Hash` without case, in code point
order (`.as_str()` gives the text as written): compare it with `cmp` and `==`, never
after `to_lowercase()` by hand. `String` compares in code point order already.

Do not panic: no `unwrap()` on values that may be absent, no indexing that may be out of
range. Unused imports are fine; unused variables should start with `_`.
