# Screens — contract ui@0.1

This page is the contract between `sic` and a project's user interface: what the UI must
provide so that the gate can run the specification's examples through it. It is for the AI
that writes the screens and for whoever reviews them. It is complete on its own: `sic
design` gives the whole page to the AI as part of its brief.

A project's user interface is **project code**: the AI writes it, in the stack and with
the libraries chosen for that project (React or Angular, shadcn/ui or Material, ...), in a
folder next to `spec/`. SicLang draws nothing and has no components of its own: it gives
the structure (see the principle in [`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md)). It asks the UI
for only two things, which together make the `ui@0.1` contract:

- a **map**, `ui/screens.yaml`: how the UI starts, its screens with their address and
  parameters, the operations each one offers and the queries it shows;
- a few **marks in the page** (`data-sic-op`, `data-sic-input`, ...): the ones the gate
  follows to run the specification's examples through the screens.

The rest is free. The boundary with the specification stays the usual one: if a choice
changes what an example says, it is specification.

## The map

`project.yaml` names the UI folder:

```yaml
ui: ui
```

and the folder has its map, `ui/screens.yaml`:

```yaml
contract: ui@0.1
install: npm install --no-audit --no-fund --silent
dev: npx vite --port {port} --strictPort --host 127.0.0.1
check: npx tsc -p .
screens:
  Home:
    path: /
    home: true
    shows: [MyLists]
  ShoppingList:
    path: /lists/:list
    params: {list: ShoppingList}
    shows: [GetShoppingList, ItemsToBuy]
    offers: [AddItem, MarkBought, RemoveItem]
```

| Key | What |
| --- | --- |
| `contract` | the contract version, `ui@0.1` |
| `dev` | the command that starts the UI in development, with `{port}` where the port goes; it receives the API address in `SIC_API`: the one the project's `serve` hook returns (with its scheme and its path, `https://…/api` for example) |
| `url` | where the UI answers, with `{port}` (optional; if missing, `http://127.0.0.1:{port}`): `http://localhost:{port}/app` for a UI on `localhost` with a base path. It is ready at the first HTTP response, even an error, within 90 seconds |
| `install` | the command that installs the dependencies, if `node_modules` is not there (optional) |
| `check` | the UI's check, such as the type checker (optional) |
| `generated` | the UI files that a tool writes (the description of the project's API, the typed client built from it): `sic design` rejects a hand change to them (optional) |
| `ignore` | the UI folders and files that are not sources (builds, caches: `dist`, `.next`, `.angular`), in addition to `node_modules` and what git ignores: `sic design` does not compare them (optional) |
| `screens` | the screens, by name (PascalCase) |
| `path` | the address, with a `:param` for each parameter |
| `params` | the parameters: name and entity; the address holds the record's id |
| `offers` | the operations the screen lets the user run; an entry can say which input a parameter feeds: `{ MoveToTheme: { theme: none } }` (the page's theme is not the destination theme), `{ DeleteRoom: { room: record } }` |
| `shows` | the queries the screen shows |
| `home` | `true` for the start screen |

## The marks in the page

| Mark | Where | What |
| --- | --- | --- |
| `data-sic-op="Op"` | a `<form>` or a `<button>` | what runs the operation: the form with its single submit button, or the button. A form can run more than one on the same fields (`data-sic-op="SaveProposal SubmitToFounders"`) |
| `data-sic-submit="Op"` | a submit button | in a form with more than one submit button, the one that runs `Op` |
| `data-sic-input="name"` | inside an operation's element | the field of an input |
| `data-sic-for="Op"` | on a `data-sic-input` outside the operation's element | a field of that operation all the same: the checkboxes in the entries of a list with which the records of a `many<...>` input are chosen |
| `data-sic-unit="minutes"` | on the field of a duration | the unit it is written in: `minutes`, `hours`, `days` |
| `data-sic-format="dd/MM/yyyy HH:mm"` | on the field of an instant or a duration | how the field writes it: for an instant `yyyy`, `MM`, `dd`, `HH`, `mm` in the project's time zone; for a duration `d`, `H`, `m` (the largest takes the total, the others what remains; `mm` with a leading zero). It also applies to the values of the options of a choice. Several fields with the same `data-sic-input`, each with its own format, take one part each: the day and the time, the hours and the minutes |
| `data-sic-record="id"` | an element that shows a record (the entry of a list) | an operation inside it takes that record for the input the fields do not give |
| `data-sic-query="Q"` | the element that shows a query | its records, in order, are the `data-sic-record` inside it |
| `data-sic-opens="Op"` | a button | opens the hidden form of an operation ("Modifica la sala") |
| `data-sic-select` | a button or a link in an entry | shows the entry's record next to the list, on the same screen: the detail carries the `data-sic-record` of the record shown, and the operations inside it take it |
| `data-sic-confirm` | a button in an `alertdialog` | the button that confirms |
| `data-sic-error="code"` | a visible element | shows an error the API answered with |
| `data-sic="name"` | any element | a name to point the AI to in the canvas |

And three ARIA things, which screen reader users need anyway: a `<main>`,
`aria-busy="true"` while something is loading, `aria-invalid="true"` on the fields an
error is about (the specification says which: `error_fields` in the IR, which the `sic
design` brief reports as "errors tied to inputs").

The gate fills in the fields as a person would, through their role: native controls and
the ARIA widgets of component libraries (Radix, React Aria, Material...) work, and so do
those written by the project. An option or a checkbox says which API value it represents
with `data-sic-value`, `value` or `data-value` (the value of an enum, the id of a record):

| Type | Control |
| --- | --- |
| text, number | `<input>`, `<textarea>`, an ARIA `textbox` or `spinbutton`, a `contenteditable` element |
| `Boolean` | `<input type="checkbox">`, an ARIA `checkbox` or `switch` (`aria-checked`), an `aria-pressed` button; or a group of two radios or two `aria-pressed` buttons with the values `true` and `false` (a "Yes / No") |
| `Timestamp` | `<input type="datetime-local">` (or `date`, `time`), written as a person writes it in the project's time zone (`timezone` in `project.yaml`); a text field with `data-sic-format`; a button or a `combobox` that opens an ARIA grid of days (`aria-haspopup`, `role="grid"`), with the day in `data-sic-value` (`yyyy-MM-dd`) on each cell: the gate reaches the month with PageDown and PageUp, as in the date picker of the ARIA Authoring Practices |
| `Duration` | `<input type="number" data-sic-unit="minutes">`; one field, or several fields, with `data-sic-format` (`H` and `mm`: hours and minutes); a choice between durations, with the values in the field's unit or format |
| enum, record | `<select>`; a `combobox` that opens a `listbox` of `option` (with `aria-controls`, or the `listbox` visible); a `listbox`; a group of radios, native or ARIA |
| list of enums or of records | `<select multiple>`; a `listbox` with several `option` selected; a group (`<fieldset>`) of checkboxes, native or ARIA |

These are the controls the gate knows how to use, not the ones the UI must use: the
shape of the screens (how many pages, which control, where a form goes, which addresses)
is the project's choice. An example, not a rule: a decision made of questions ("Is it
happening? By when?") is written in the specification with the answers as inputs
(`Boolean`, enum, dates) and the rules that tie them together; the screen can show it as
it prefers, one question at a time with its "Yes / No", and the gate fills it in in the
order in which the questions appear.

## The project's API

The UI talks to the project's transport, the one the AI wrote in `native/`
([`native.md`](native.md)), at the address it receives in `SIC_API`. Who is acting is
said by the project's login, which the AI connects with a library; the description of the
API for a typed client (in the examples `ui/openapi.json`, from which openapi-typescript
writes the types) also belongs to the project, because it describes its transport.

The gate starts the transport through one of the backend's drivers (`serve`,
[`driver.md`](driver.md)): the first the manifest names, or the one `--driver NAME`
names. It pins the actor and the time of each example (`pin`), so every call the screen
makes runs as the example says. If the project's login stops
requests before they reach the service, the project's `session` hook
([`native.md`](native.md)) gives the gate the actor's headers, cookies or `localStorage`
entries, which the gate puts in the browser.

## The checks

`sic check` checks the map against the specification ([`tools/sic_ui.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_ui.py)):

| Code | What |
| --- | --- |
| E0600 | the map is missing, is not YAML or is not an object |
| E0601 | a key the map does not have, a command that is missing or has no `{port}`, a `url` that is not an http(s) address with `{port}`, a screen name not in PascalCase |
| E0602 | an address that does not start with `/`, an undeclared `:param` or a parameter that is not in the address, two screens with the same address |
| E0603 | a parameter that is not an entity of the specification |
| E0604 | in `offers`, a name that is not an operation of the specification |
| E0605 | in `shows`, a name that is not a query of the specification |
| E0606 | a contract that does not exist |
| E0607 | in `offers`, a binding that does not hold: a parameter the screen does not have, an input the operation does not have or one of another entity |

The UI code is checked by its `check` (the type checker, with the API types).
[`tests/check_screens.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_screens.py) breaks the shopping list's map
one error at a time and checks that each one has its code.

## The gate

`sic test <project> --screens [--driver NAME]` runs the specification's examples through the UI
([`tools/sic_ui_gate.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_ui_gate.py), with
[`tools/gate/runner.mjs`](https://github.com/massimilianoenea/siclang/blob/main/tools/gate/runner.mjs) in Chromium). The transport and
the UI run on any two free ports; where the machine allows only some of them (a
firewall, several projects at once) `SIC_PORTS=40000-40099` says which to choose from.
For each example that calls an operation, the gate:

1. takes the screens that offer it, according to the map;
2. opens the screen as the example's actor, with its records as parameters: a parameter
   gives the input the map names in `offers`, otherwise the one with the same name, or
   the only input of its entity (the room of `Room` is the `record` of `DeleteRoom`); for
   the others it tries the entity's records, first those tied to the example;
3. looks for the operation's element: the one in the entry of the example's record, if
   the operation takes a record of a list, and with a field for every other input of the
   example. If the record opens next to the list, it presses its `data-sic-select`; if
   the form is hidden, it presses the button that opens it;
4. fills in the fields in page order, one at a time, as a person would: it waits for a
   field that appears only after a choice (the note for "Other"). It fills in only the
   inputs the example gives; it brings the ones it does not give to the specification's
   value (the default, or nothing) only if the field is already on the page, without
   waiting for it. A field that stays hidden is an error that names it;
5. presses, confirms if a confirmation opens, and waits for the API's responses and the
   page that shows them.

A value the screen does not offer (an option the dropdown does not have, a missing
checkbox) counts as a missing button: the screen does not let the actor do it.

The example runs twice, on fresh data: on the reference interpreter, like `sic test`,
and with the screen, on the project's server.

For the second run, the gate runs the backend's build once (with `SIC_IR`), then for each
run starts a fresh driver, asks it to `serve` the
project's transport, writes the example's records (`seed`), pins the actor and the time
(`pin`), asks for the actor's `session` if the project has one, and opens the UI on that
server. A driver that answers `no_such_call` to `serve` has no transport, and the gate
says so: the screens reach the backend only through the project's transport.

The data after the two runs (`dump`) must be the same, up to the numbering of the ids.
Each start of the server can number the records its own way
(those of an `unlinkable` entity have random ids): the gate matches them with the
interpreter's, like `sic verify`, and opens each start with its own.

If the API answers with an error, the screen must show it (`data-sic-error`, and
`aria-invalid` on the fields it is about), or not offer the operation to that user.
An example that calls a query checks the element that shows it: the same records, in
the same order; if the list is in a hidden form, the gate presses the `data-sic-opens`
buttons outside the entries until the list appears.

Every screen visited also goes through axe, at desktop width, and the gate checks
whether it overflows the screen, on desktop and on phone. These are the quality of the
UI, which the project chooses, not the specification: the gate reports them as warnings
(`warn`) and does not fail on them.

An example that no screen can perform is "not reachable": it is not an error, because
not every operation has a screen.
[`tests/check_screens_gate.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_screens_gate.py) breaks the UI in
ways the type checker does not see and checks that the gate notices.

## Changes in words

The screens are changed by the AI working on the project, as a person asks; `sic` never
calls a model. `sic design` gives the work a beginning and an end
([`tools/sic_design.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_design.py)):

1. `sic design <project> "<request>"` sets aside the UI as it is
   (`.sic/design/base`) and writes the brief for the AI (`.sic/design/brief.md`): the
   contract of the work `screens@0.4` ([`tools/prompts/screens.md`](https://github.com/massimilianoenea/siclang/blob/main/tools/prompts/screens.md)),
   the request, this document and a summary of what the UI can use (entities,
   operations and queries with inputs, permissions and errors);
2. the AI changes the files of `ui/` where they are: never the ones the map marks
   `generated` (in the examples the API description, `openapi.json`, and the typed
   client, `src/openapi.d.ts`), which follow the project's transport and not the
   screens; it can add a dependency, with the exact version, and the lockfile changes
   with it. If the request touches the specification (a piece of data, a query, an
   ordering, a rule that is not there), it changes nothing, not even the part that could
   be done: it tells the person what the specification would need;
3. `sic design <project> --check` tests the change on a copy: the map, the UI's
   `check` and the gate. It also says which examples the gate reached before and not
   after, because a request can remove a button on purpose, and which it reaches now. If
   something does not pass, the AI fixes it and tries again;
4. `--accept` keeps the change, only if the last `--check` passed on the files as they
   are; `--discard` puts the UI back as it was.

## The canvas

Whoever asks for a change does not read the code: they look at the screens.
`sic canvas <project> [-o file.html] [--driver NAME]` ([`tools/sic_canvas.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_canvas.py))
runs the gate on the examples and writes a single HTML page, with no dependencies, with
screenshots of each example: before, at the moment of confirmation and after, on desktop
and on phone. Next to the screenshots are the example's steps as the gate performed
them, who acts, the outcome, and the examples that no screen allows.

The marked elements carry their name on the screenshots: the operation of a form
(`RequestBooking`), a field (`RequestBooking.title`), the query of a list
(`RoomBookings`), or the name the UI gives with `data-sic`. Hovering over or touching an
element shows its name, and a touch copies it: it is the way to point the AI to what you
are talking about ("move `AddItem` below `ItemsToBuy`").

`sic design <project> --check --canvas` also takes screenshots of the screens before and
after, in `.sic/design/canvas.html`: for each example the new version and the previous
one, swapped with a touch, so the person can look at it before saying yes (`--accept`).

## The examples

The UIs of the two examples, `examples/*/ui`, were written by the AI with React, Vite,
shadcn/ui and Tailwind, TanStack Query, openapi-fetch with the types from
openapi-typescript, and wouter. They are choices of those projects, not of SicLang:
another project makes others.

```bash
sic.py ir examples/shopping-list
cd examples/shopping-list && npm ci --prefix native/typescript && PORT=8091 node native/typescript/main.ts
cd examples/shopping-list/ui && npm install && npx vite --port 5174
```

The example's server requires a real login (`AUTH_JWKS_URL`): to look at the screens
without one, `sic canvas` takes screenshots of them through the gate.

## Limits

- The gate does not reach a page after the first, nor an example of a query with inputs
  that the screen does not receive as parameters (a search): those examples stay not
  reachable.
- The gate checks the queries that answer with records, not those that answer with a
  number or a yes/no.
- A `data-sic-opens` button inside the entry of a list opens only the form of that entry.
- Vite and Next.js do not start two development servers in the same folder: the gate
  does not start if a `vite` or a `next dev` is already running on the UI.
