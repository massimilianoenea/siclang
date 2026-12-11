"""Break the shopping-list UI in ways its type checker cannot see, and check that the
screens' gate (sic test --screens) notices: each change compiles, but a person using the
screen would get something other than what the examples say. What axe finds and a screen
wider than a phone are the project's quality, not the spec's: the gate reports them as
warnings and passes. And a control that is not native (an ARIA combobox in place of the
meeting rooms' floor select) is filled as a person would, and passes.

The screens are served by each example's own backend (project.yaml, backend:), through
its first driver: the shopping list's TypeScript one, the meeting rooms' Python one. A
few cases change the backend instead of the UI: a login that refuses requests without a
session, with and without the project's session hook, and a driver with no transport.

Usage: uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official \\
         python tests/check_screens_gate.py      (needs node, npm and Chromium for Playwright)
"""
from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# gate runs at once: each is a dev server, a service and a browser
WORKERS = int(os.environ.get("SIC_GATE_WORKERS", max(1, min(4, (os.cpu_count() or 2) // 2))))
LIST = "src/screens/ShoppingList.tsx"
HOME = "src/screens/Home.tsx"
SERVE = "../native/typescript/serve.ts"
# a login that stops a request before the service: the transport answers 401 without its header
LOCKED = (SERVE, '      const name = c.req.param("name");\n',
          '      const name = c.req.param("name");\n'
          '      if (c.req.header("x-sic-session") !== "granted") return Response.json({ error: "unauthenticated" }, { status: 401 });\n')
# the project's session hook, which its driver answers `session` with when the file exists
SESSION = ("../native/typescript/session.ts", "", """import type { Service } from "./runtime.ts";

export async function session(_service: Service, _user: Record<string, unknown> | null) {
  return { headers: { "x-sic-session": "granted" } };
}
""")

# (what breaks, [(file, old, new)], text expected in the gate's answer, outcome):
# fail (the gate fails, with the text), warn (it passes, with the text), pass
M = [
    ("anyone sees the form, and nothing says why adding fails", [
        (LIST, "{canAdd.data?.allowed && (", "{(canAdd.isSuccess || true) && ("),
        (LIST, '              <Problem code={codeOf(add.error)} messages={MESSAGES} />\n', ""),
        (LIST, '      <Problem code={listError} messages={MESSAGES} />\n', ""),
    ], "the error forbidden is not on the screen", "fail"),
    ("the quantity field is shown but a fixed quantity is sent", [
        (LIST, 'quantity: quantity === "" ? null : Number(quantity)', "quantity: 1"),
    ], "the data after the screen differ", "fail"),
    ("the list is in another order than the query's", [
        (HOME, "{items.map((list) => (", "{items.slice().reverse().map((list) => ("),
    ], "the list of MyLists shows the records", "fail"),
    ("a badge that does not wrap, wider than a phone", [
        (LIST, "× {item.quantity}", "× {item.quantity} packs to buy at the supermarket just around the corner from home"),
    ], "wider than the window", "warn"),
    ("a field without its label", [
        (LIST, '{(p) => <Input {...p} data-sic-input="quantity"', '{() => <Input data-sic-input="quantity"'),
    ], "axe: label", "warn"),
    ('the form behind a "New item" button: the gate opens it', [
        (LIST, "export function ShoppingList({ list }: { list: number }) {",
         "export function ShoppingList({ list }: { list: number }) {\n  const [open, setOpen] = useState(false);"),
        (LIST, "{canAdd.data?.allowed && (", '{canAdd.data?.allowed && !open && <Button data-sic-opens="AddItem" onClick={() => setOpen(true)}>New item</Button>}\n      {canAdd.data?.allowed && open && ('),
    ], "0 failed", "pass"),
    ("a button marked as opening the form, which opens nothing", [
        (LIST, "export function ShoppingList({ list }: { list: number }) {",
         "export function ShoppingList({ list }: { list: number }) {\n  const [open, setOpen] = useState(false);"),
        (LIST, "{canAdd.data?.allowed && (", '{canAdd.data?.allowed && !open && <Button data-sic-opens="AddItem" onClick={() => setOpen(false)}>New item</Button>}\n      {canAdd.data?.allowed && open && ('),
    ], "does not offer AddItem to the actor, and the call succeeds", "fail"),
    ("the quantity shows only once a name is written: the gate fills the name first, then waits for it", [
        (LIST, '                <Field label="Quantity">\n                  {(p) => <Input {...p} data-sic-input="quantity" type="number" min={1} value={quantity} onChange={(e) => setQuantity(e.target.value)} />}\n                </Field>', '                {name && (<Field label="Quantity">\n                  {(p) => <Input {...p} data-sic-input="quantity" type="number" min={1} value={quantity} onChange={(e) => setQuantity(e.target.value)} />}\n                </Field>)}'),
    ], "6 passed through the screens", "pass"),
    ("the quantity field hidden for good: the gate names the field", [
        (LIST, '                <Field label="Quantity">\n                  {(p) => <Input {...p} data-sic-input="quantity" type="number" min={1} value={quantity} onChange={(e) => setQuantity(e.target.value)} />}\n                </Field>', '                <div hidden><Field label="Quantity">\n                  {(p) => <Input {...p} data-sic-input="quantity" type="number" min={1} value={quantity} onChange={(e) => setQuantity(e.target.value)} />}\n                </Field></div>'),
    ], "the field of AddItem.quantity stays hidden", "fail"),
    ("a second submit button for another action, each marked data-sic-submit", [
        (LIST, '                <Button type="submit" disabled={add.isPending}>Add</Button>', '                <Button type="submit" data-sic-submit="AddItem" disabled={add.isPending}>Add</Button>\n                <Button type="submit" data-sic-submit="RemoveItem" variant="outline" onClick={(e) => e.preventDefault()}>Clear</Button>'),
    ], "6 passed through the screens", "pass"),
    ("two submit buttons and nothing says which one adds", [
        (LIST, '                <Button type="submit" disabled={add.isPending}>Add</Button>', '                <Button type="submit" disabled={add.isPending}>Add</Button>\n                <Button type="submit" variant="outline">Add and close</Button>'),
    ], "2 submit buttons, one expected", "fail"),
    ("the project's login answers 401 without a session, and the project has no session hook", [LOCKED],
     "spec/lists.md", "fail"),
    ("the same login, with the project's session hook: the gate is the actor", [LOCKED, SESSION],
     "0 failed", "pass"),
    ("an unlinkable Item: its random ids, new at every run, paired through the interpreter's", [
        ("../spec/lists.md", "entity: Item\nfields:", "entity: Item\nunlinkable: true\nfields:"),
    ], "0 failed", "pass"),
]

ROOMS_HOME = "src/screens/Home.tsx"
ROOM = "src/screens/Room.tsx"
# the floor of a new room in an ARIA combobox of the project's own, not a native select
COMBOBOX = """
function FloorPicker({ value, onPick, ...p }: { value: string; onPick: (v: string) => void; id: string; "aria-describedby"?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative">
      <button type="button" role="combobox" aria-expanded={open} aria-controls={`${p.id}-list`} {...p} data-sic-input="floor"
        className="h-9 rounded-md border px-3 text-sm" onClick={() => setOpen(!open)}>
        {value ? FLOORS[value as keyof typeof FLOORS] : "—"}
      </button>
      {open && (
        <ul role="listbox" id={`${p.id}-list`} className="absolute z-10 rounded-md border bg-background">
          {Object.entries(FLOORS).map(([v, l]) => (
            <li key={v} role="option" aria-selected={v === value} data-value={v} className="px-3 py-1 text-sm"
              onClick={() => { onPick(v); setOpen(false); }}>{l}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
"""
# a date written as Italian text, and back to the form's datetime-local value
IT_DATES = """const itText = (v: string) => {
  const m = /^(\\d{4})-(\\d\\d)-(\\d\\d)T(\\d\\d):(\\d\\d)$/.exec(v);
  return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}:${m[5]}` : v;
};
const fromIt = (t: string) => {
  const m = /^(\\d\\d)\\/(\\d\\d)\\/(\\d{4}) (\\d\\d):(\\d\\d)$/.exec(t);
  return m ? `${m[3]}-${m[2]}-${m[1]}T${m[4]}:${m[5]}` : t;
};

"""
R = [
    ("the floor in an ARIA combobox instead of a native select: the gate fills it", [
        (ROOMS_HOME, "const MESSAGES: Messages = {", COMBOBOX + "\nconst MESSAGES: Messages = {"),
        (ROOMS_HOME, """                <NativeSelect {...p} data-sic-input="floor" required value={form.floor} onChange={set("floor")}>
                  <NativeSelectOption value="">—</NativeSelectOption>
                  {Object.entries(FLOORS).map(([v, l]) => <NativeSelectOption key={v} value={v}>{l}</NativeSelectOption>)}
                </NativeSelect>""", """                <FloorPicker {...p} value={form.floor} onPick={(v) => set("floor")({ target: { value: v } })} />"""),
    ], "0 failed", "pass"),
    ("«Conferma» in the detail beside the list: the gate opens the entry's detail (data-sic-select)", [
        (ROOM, 'export function Room({ room }: { room: number }) {', 'export function Room({ room }: { room: number }) {\n  const [selected, setSelected] = useState<number | null>(null);'),
        (ROOM, '                <Button variant="outline" size="sm" data-sic-op="ConfirmBooking" onClick={() => confirm.mutate(b.id)}>Conferma</Button>', '                <Button variant="outline" size="sm" data-sic-select onClick={() => setSelected(b.id)}>Apri</Button>'),
        (ROOM, '          ))}\n        </ul>\n      </section>', '          ))}\n        </ul>\n        {selected !== null && (\n          <div data-sic-record={selected} className="rounded-lg border p-3">\n            <Button variant="outline" size="sm" data-sic-op="ConfirmBooking" onClick={() => confirm.mutate(selected)}>Conferma</Button>\n          </div>\n        )}\n      </section>'),
    ], "ok   spec/bookings.md:300", "pass"),
    ("the select does not offer the ground floor: the room is not offered, as a missing button", [
        (ROOMS_HOME, '                  {Object.entries(FLOORS).map(([v, l]) => <NativeSelectOption key={v} value={v}>{l}</NativeSelectOption>)}\n                </NativeSelect>', '                  {Object.entries(FLOORS).filter(([v]) => v !== "ground").map(([v, l]) => <NativeSelectOption key={v} value={v}>{l}</NativeSelectOption>)}\n                </NativeSelect>'),
    ], "not offered to the actor (CreateRoom answers conflict)", "pass"),
    ("the start written as Italian text (data-sic-format): the gate writes it so", [
        (ROOM, 'export function Room({ room }: { room: number }) {', IT_DATES + 'export function Room({ room }: { room: number }) {'),
        (ROOM, '<Input {...p} data-sic-input="starts_at" type="datetime-local" required aria-invalid={bad("starts_at")} value={form.starts} onChange={(e) => setForm({ ...form, starts: e.target.value })} />',
         '<Input {...p} data-sic-input="starts_at" data-sic-format="dd/MM/yyyy HH:mm" required aria-invalid={bad("starts_at")} value={itText(form.starts)} onChange={(e) => setForm({ ...form, starts: fromIt(e.target.value) })} />'),
    ], "0 failed", "pass"),
    ("the extension in hours and minutes, two fields of one input (data-sic-format H and mm)", [
        (ROOM, '{(p) => <Input {...p} data-sic-input="by" data-sic-unit="minutes" type="number" min={1} required aria-invalid={bad("by")} value={minutes} onChange={(e) => setMinutes(e.target.value)} />}',
         '{(p) => <div className="flex gap-2"><Input {...p} data-sic-input="by" data-sic-format="H" aria-label="Ore" aria-invalid={bad("by")} type="number" min={0} value={String(Math.floor(Number(minutes || 0) / 60))} onChange={(e) => setMinutes(String(Number(e.target.value) * 60 + (Number(minutes || 0) % 60)))} />'
         '<Input data-sic-input="by" data-sic-format="mm" aria-label="Minuti" aria-invalid={bad("by")} type="number" min={0} max={59} value={String(Number(minutes || 0) % 60).padStart(2, "0")} onChange={(e) => setMinutes(String(Math.floor(Number(minutes || 0) / 60) * 60 + Number(e.target.value)))} /></div>}'),
    ], "0 failed", "pass"),
    ("«Attiva» as two buttons, Sì and No (aria-pressed): the gate presses the right one", [
        (ROOMS_HOME, '            <label className="flex h-9 items-center gap-2 text-sm">\n              <input type="checkbox" data-sic-input="active" className="size-4 accent-primary" checked={form.active} onChange={set("active")} />\n              Attiva\n            </label>', '            <div role="group" aria-label="Attiva" data-sic-input="active" className="flex h-9 items-center gap-1 text-sm">\n              <button type="button" aria-pressed={form.active} data-sic-value="true" onClick={() => setForm({ ...form, active: true })}>Sì</button>\n              <button type="button" aria-pressed={!form.active} data-sic-value="false" onClick={() => setForm({ ...form, active: false })}>No</button>\n            </div>'),
    ], "Home / (shows conflict)", "pass"),
    ("the backend's driver does not start the transport: the gate says the backend has none", [
        ("../native/python/driver.py", '{"serve": serve, "session": session}', '{"session": session}'),
    ], "the backend has no transport", "fail"),
]


def gate(project: Path) -> str:
    r = subprocess.run(["uv", "run", "--no-project", "--with", "ruamel.yaml", "--with", "jsonschema", "--with",
                        "cel-python", "--with", "gherkin-official", "python", str(ROOT / "tools/sic.py"), "test", str(project), "--screens"],
                       capture_output=True, text=True)
    return r.stdout + r.stderr


def main() -> int:
    work = Path(tempfile.mkdtemp())
    missed = total = 0
    for name, cases in (("shopping-list", M), ("meeting-rooms", R)):
        m = run(work, name, cases)
        if m is None:
            return 1
        missed += m
        total += len(cases)
    shutil.rmtree(work, ignore_errors=True)
    print(f"\n{total - missed} of {total} as expected")
    return 1 if missed else 0


def copy(work: Path, name: str, tag: str, modules: Path | None) -> Path:
    """A copy of the example to break. Its node_modules are the same packages, linked one by
    one, with Vite's caches of its own: two dev servers never write the same cache."""
    project = work / f"{name}-{tag}"
    shutil.copytree(ROOT / "examples" / name, project, ignore=shutil.ignore_patterns("node_modules", ".sic"))
    if modules is not None and modules.exists():
        mine = project / "ui" / "node_modules"
        mine.mkdir()
        for entry in modules.iterdir():
            if entry.name not in (".vite", ".vite-temp"):
                (mine / entry.name).symlink_to(entry.resolve())
    return project


def case(project: Path, what: str, changes: list, expected: str, outcome: str) -> tuple[bool, str]:
    """One change through the gate, in its own copy: whether the gate saw it, and the line."""
    originals: dict[Path, str | None] = {}
    for rel, old, new in changes:
        f = project / "ui" / rel
        if old == "" and not f.exists():  # a file of the project's, new
            originals.setdefault(f, None)
            f.write_text(new, encoding="utf-8")
            continue
        originals.setdefault(f, f.read_text(encoding="utf-8"))
        assert old in f.read_text(encoding="utf-8"), (what, old)
        f.write_text(f.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")
    out = gate(project)
    for f, text in originals.items():
        f.unlink() if text is None else f.write_text(text, encoding="utf-8")
    fails = [l.strip() for l in out.splitlines() if l.startswith(("     ", "FAIL", "warn"))]
    passed = "0 failed" in out
    hit = expected in out and (passed if outcome in ("warn", "pass") else not passed)
    line = ("OK  " if hit else "MISS") + f" {what} | " + " ".join(f for f in fails if "not reachable" not in f)[:300]
    if not hit and not fails:  # nothing the gate said: what it printed instead
        line += "\n     " + out.strip()[-1500:].replace("\n", "\n     ")
    return hit, line


def run(work: Path, name: str, cases: list) -> int | None:
    """The example as it is must pass; then each change, WORKERS at a time, each worker with
    its own copy of the example (a gate run is a dev server, a service and a browser)."""
    base = copy(work, name, "base", ROOT / "examples" / name / "ui" / "node_modules")
    out = gate(base)  # installs the UI's packages if the example has none yet
    if "0 failed" not in out:
        print(f"the UI of {name} as it is does not pass the gate:\n" + out)
        return None
    modules = base / "ui" / "node_modules"
    copies: queue.Queue[Path] = queue.Queue()
    for i in range(min(WORKERS, len(cases))):
        copies.put(copy(work, name, str(i), modules))

    def one(c: tuple) -> tuple[bool, str]:
        project = copies.get()
        try:
            return case(project, *c)
        finally:
            copies.put(project)

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(one, cases))
    for _, line in results:
        print(line)
    return sum(not hit for hit, _ in results)


if __name__ == "__main__":
    sys.exit(main())
