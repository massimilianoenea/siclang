# Writing the screens

Full reference: the screens page of the site (`docs/screens.md`, contract `ui@0.1`).

## What SicLang asks of the UI

The UI is project code in `ui/`, in the stack the project chose. SicLang asks only:

- **the map**, `ui/screens.yaml`: how to install and start the UI (`install`, `dev` with
  `{port}`, `check`), and each screen with its `path`, `params`, the operations it `offers`
  and the queries it `shows`;
- **the marks** the screens gate follows: `data-sic-op` on the form or button that runs an
  operation, `data-sic-input` on its fields, `data-sic-query` on a list, `data-sic-record` on
  each entry, `data-sic-error` where an error is shown, and `data-sic="name"` on anything the
  person may want to point at;
- a `<main>`, `aria-busy` while loading, `aria-invalid` on the fields an error is about.

Everything else (pages, layout, components, styles) is free. Use real, accessible controls:
the gate fills fields through their role, as a person would.

## The design loop

A change to the screens asked in words:

```bash
sic design <project> "move the bookings under the room's details"
# change the files in ui/
sic design <project> --check --canvas
sic design <project> --accept      # only after the person said yes
sic design <project> --discard     # to give up
```

- The brief is in `.sic/design/brief.md`: read it, it includes the contract and what the UI
  can use (operations, queries, inputs, permissions, errors).
- Never edit the files the map marks `generated`.
- If the request needs something the specification does not have (a field, a query, an
  order, a rule), change nothing: tell the person what the specification would need, then
  `--discard`. A request only partly possible is answered the same way.
- `--check` runs the map's checks, the UI's `check` and the gate, and says which examples are
  reachable before and after. Fix and run it again until it passes.
- `--canvas` writes `.sic/design/canvas.html`, before and after for each example: send it to
  the person, and `--accept` only when they say yes.

## Talking about screens

The person points at things by the names the canvas shows (`RequestBooking`,
`RequestBooking.title`, `RoomBookings`, or a `data-sic` name). Use the same names back. Show
the canvas (`sic canvas <project>`) instead of describing a screen.

`sic test <project> --screens` runs every example through the screens in a browser, on the
project's backend: run it after any change to the UI or to the transport.
