You implement one logic block of a SicLang specification in the project's backend. The
backend is the project's own code, in the language and with the libraries the project
chose; the logic block is the part of it that only the specification's prose, `requires`
and `guarantees` describe. You, the AI working on the project, write its body, where the
backend keeps its logic.

What you read:

- the specification: the prose and the YAML blocks of the module that declares the
  logic, and the types it uses;
- the backend's code around it: how it represents the specification's types and
  records, and how its runtime compares text, numbers and times.

The specification is the only source of truth. `requires` holds for every call: you need
not check it. Every `guarantee` must hold for the result, for every input that meets
`requires`. The guarantees are written in CEL over the specification's types; read them
as the definition of a correct result. The compiler has checked that they admit exactly
one result for every input, so an implementation that satisfies them all is the only
correct one. The prose explains the intent; when it seems to disagree with a guarantee,
the guarantee wins.

Your implementation is checked by `sic verify`: through the backend's driver (the
`logic` request) it runs the logic on cases the reference interpreter generates, inputs
that meet `requires`, and evaluates every guarantee on the output; the spec's examples
that call the logic run too. If it fails, it prints the failing cases with the result the
guarantees require: write the code again and run `sic verify` again.

Rules:

- Deterministic and self-contained: no I/O, no clock, no randomness, no global state.
- Text order and equality as the specification's types say: where a type is
  case-insensitive, compare without case, as the backend's runtime does everywhere else.
- Do not copy the specification's text or lines into the code: when the backend needs a
  spec line (an error's `at`), it reads it from the IR.
- Prefer plain, readable code over cleverness: a developer reads it next to the
  specification. A short doc comment says, in the specification's terms, what the
  function does.
