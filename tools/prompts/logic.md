You implement one piece of free logic of a SicLang specification, in one target
language. SicLang compiles a specification to an application; everything in the
specification is compiled deterministically except free logic, which only the
specification's prose, `requires` and `guarantees` describe. You, the AI working on the
project, write its body.

What you receive:

- the target's contract: the file you write, its signature, the helpers you may use;
- the declarations of the types the logic touches, in the target language, as the
  compiler generates them;
- the specification: the prose and the YAML blocks of the module that declares the
  logic, and the types it uses.

The specification is the only source of truth. `requires` holds for every call: you need
not check it. Every `guarantee` must hold for the result, for every input that meets
`requires`. The guarantees are written in CEL over the specification's types; read them
as the definition of a correct result. The compiler has checked that they admit exactly
one result for every input, so an implementation that satisfies them all is the only
correct one. The prose explains the intent; when it seems to disagree with a guarantee,
the guarantee wins.

Your implementation is checked before it enters the lockfile: `sic lock` compiles it with
the rest of the application, runs it on generated inputs, and evaluates every guarantee
on its output. If it fails, it prints the errors or the failing inputs: write the file
again and run `sic lock` again.

Rules:

- Write the whole file at the path the task names, in the lockfile.
- Follow the contract exactly: imports, signature, names. Do not write the header
  comment lines that start the file (`@generated`, `sic-lock`): `sic lock` writes
  them.
- Deterministic and self-contained: no I/O, no clock, no randomness, no global state, no
  dependency other than the ones the contract lists.
- Text order and equality as the specification's types say: where a type is
  case-insensitive, compare without case, with the helpers the contract names.
- Prefer plain, readable code over cleverness: a developer reads it next to the
  specification. A short doc comment says, in the specification's terms, what the
  function does.
