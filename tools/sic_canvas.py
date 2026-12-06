"""sic canvas <project>: the screens to look at, in the states of the spec's examples.

The canvas is for reviewing, not for editing: people never change a screen by hand, they
ask the AI, which changes the UI (sic design). It plays every example the screens reach, as the screens' gate
does (tools/sic_ui_gate.py), and photographs the screen before the example's action and
after it, at desktop and phone widths. The elements the contract marks carry their name
on the photos (the operation of a form, `RequestBooking`, a field, `RequestBooking.title`,
the query of a list, `RoomBookings`, or a name the UI gives with data-sic): hovering or
tapping one shows the name, to point at that element when asking for a change.

The result is one HTML file with the pictures inside, to open anywhere, a phone
included. sic design --check --canvas writes one for a change, with the screens as they
were next to the changed ones.
"""
from __future__ import annotations

import base64
import html
import shutil
import tempfile
import time
from pathlib import Path

import sic_ui
import sic_ui_gate

WORDS = {
    "it": {
        "title": "Schermate di {p}", "proposal": "Proposta per {p}", "request": "Richiesta",
        "made": "Fatto il {d} da sic canvas, sugli esempi della specifica.",
        "gate": "{ok} esempi passano attraverso le schermate, {fail} falliscono, {nr} non si possono fare da nessuna schermata.",
        "unreached": "Esempi che nessuna schermata permette di fare", "noshots": "Schermate che nessun esempio apre",
        "names": "Mostra i nomi", "hint": "Tocca o passa sopra un elemento per vederne il nome, da usare quando chiedi una modifica.",
        "actor": "chi agisce", "nobody": "nessun utente", "before": "Prima", "after": "Dopo", "dialog": "La conferma", "phone": "Al telefono", "desktop": "Al computer",
        "now": "Ora", "new": "Proposta", "changed": "cambia", "same": "non cambia",
        "fill": "«{l}»: {v}", "press": "preme «{n}»", "row": "nella voce «{t}»", "confirm": "conferma con «{n}»",
        "yes": "sì", "no": "no", "empty": "vuoto", "query": "apre la schermata",
        "ok": "Come nell'esempio", "shows": "Come nell'esempio: la schermata mostra l'errore {c}",
        "notoffered": "Come nell'esempio: l'azione non è offerta a chi non può farla", "fail": "Non va",
        "element": "Elemento", "none": "—",
    },
    "en": {
        "title": "Screens of {p}", "proposal": "Proposal for {p}", "request": "Request",
        "made": "Made on {d} by sic canvas, from the spec's examples.",
        "gate": "{ok} examples pass through the screens, {fail} fail, {nr} cannot be done from any screen.",
        "unreached": "Examples no screen can do", "noshots": "Screens no example opens",
        "names": "Show the names", "hint": "Tap or hover an element to see its name, to use when you ask for a change.",
        "actor": "actor", "nobody": "no user", "before": "Before", "after": "After", "dialog": "The confirmation", "phone": "On a phone", "desktop": "On a computer",
        "now": "Now", "new": "Proposed", "changed": "changes", "same": "does not change",
        "fill": "«{l}»: {v}", "press": "presses «{n}»", "row": "in the entry «{t}»", "confirm": "confirms with «{n}»",
        "yes": "yes", "no": "no", "empty": "empty", "query": "opens the screen",
        "ok": "As in the example", "shows": "As in the example: the screen shows the error {c}",
        "notoffered": "As in the example: the action is not offered to who may not do it", "fail": "Fails",
        "element": "Element", "none": "—",
    },
}


def run(project: Path, ir: dict, ui: sic_ui.UI, out=print, driver: str | None = None) -> tuple[list[dict], list[tuple]]:
    """Play the examples through the UI, served by the project's backend (driver: which
    of its drivers, default the first): (states, results), with each state's photos
    read into it as data URLs."""
    shots = Path(tempfile.mkdtemp(prefix="sic-canvas-"))
    states: list[dict] = []
    results: list[tuple] = []
    try:
        sic_ui_gate.run_gate(project, ir, ui, out=out, results=results, shots=shots, states=states, driver=driver)
        for st in states:
            for vp, taken in st["shots"].items():
                for shot in taken:
                    f = Path(shot["file"])
                    shot["phase"] = f.stem.rsplit("-", 1)[1]
                    shot["src"] = "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode()
                    del shot["file"]
    finally:
        shutil.rmtree(shots, ignore_errors=True)
    return states, results


# ---- the page ------------------------------------------------------------------------------

def describe(step: dict, w: dict) -> str | None:
    """A line of what the gate did, as the runner logged it (tools/gate/runner.mjs)."""
    d = step["do"]
    if d == "fill":
        v = step["value"]
        if isinstance(v, bool):
            v = w["yes"] if v else w["no"]
        elif v in (None, ""):
            v = w["empty"]
        return w["fill"].format(l=step["label"], v=v)
    if d == "press":
        row = step.get("row")
        return w["press"].format(n=step["name"]) + (" " + w["row"].format(t=row) if row else "")
    if d == "confirm":
        return w["confirm"].format(n=step["name"])
    return None


def outcome(st: dict, w: dict) -> tuple[str, str]:
    if st["mark"] != "ok":
        return "fail", f"{w['fail']}: {st['msg']}"
    if "not offered" in st["msg"]:
        return "ok", w["notoffered"]
    if "(shows " in st["msg"]:
        return "ok", w["shows"].format(c=st["msg"].rsplit("(shows ", 1)[1].rstrip(")"))
    return "ok", w["ok"]


def photo(shot: dict | None, w: dict, alt: str) -> str:
    if not shot:
        return f'<div class="missing">{w["none"]}</div>'
    boxes = sorted(shot["boxes"], key=lambda b: -(b["w"] * b["h"]))  # the small ones on top
    W, H = max(shot["width"], 1), max(shot["height"], 1)
    spans = "".join(
        f'<span class="box" data-name="{html.escape(b["name"])}" style="left:{100 * b["x"] / W:.3f}%;'
        f'top:{100 * b["y"] / H:.3f}%;width:{100 * b["w"] / W:.3f}%;height:{100 * b["h"] / H:.3f}%"></span>'
        for b in boxes)
    return f'<div class="shot"><img src="{shot["src"]}" alt="{html.escape(alt)}" loading="lazy">{spans}</div>'


def pick(st: dict | None, vp: str, phase: str) -> dict | None:
    if not st:
        return None
    return next((s for s in st["shots"].get(vp, []) if s["phase"] == phase), None)


def pair(st: dict, base: dict | None, vp: str, phase: str, w: dict, proposal: bool, label: str) -> str:
    """One photo; in a proposal, the proposed screen with the current one behind a toggle."""
    new = photo(pick(st, vp, phase), w, label)
    if not proposal:
        return f"<figure><figcaption>{label}</figcaption>{new}</figure>"
    old = photo(pick(base, vp, phase), w, label)
    return (f'<figure class="flip"><figcaption>{label} <span class="seg"><button class="on" data-v="new">{w["new"]}</button>'
            f'<button data-v="now">{w["now"]}</button></span></figcaption><div class="v new">{new}</div>'
            f'<div class="v now" hidden>{old}</div></figure>')


def state_html(st: dict, base: dict | None, w: dict, proposal: bool, changed: bool) -> str:
    steps = [x for x in (describe(s, w) for s in st["log"]) if x] or [w["query"]]
    cls, text = outcome(st, w)
    actor = st.get("actor") or w["nobody"]
    phases = [p for p in ("before", "confirm", "after") if pick(st, "desktop", p) or pick(base, "desktop", p)]
    labels = {"before": w["before"], "confirm": w["dialog"], "after": w["after"]}
    desk = "".join(pair(st, base, "desktop", p, w, proposal and changed, labels[p]) for p in phases)
    phone = "".join(pair(st, base, "phone", p, w, proposal and changed, labels[p]) for p in phases)
    tag = f' <span class="tag">{w["changed"] if changed else w["same"]}</span>' if proposal else ""
    return f"""<article class="state">
<h3>{html.escape(st['name'])}{tag}</h3>
<p class="meta"><code>{html.escape(st['at'])}</code> · {w['actor']}: {html.escape(str(actor))}</p>
<ol class="steps">{''.join(f'<li>{html.escape(s)}</li>' for s in steps)}</ol>
<p class="result {cls}">{html.escape(text)}</p>
<details class="desk" open><summary>{w['desktop']}</summary><div class="row">{desk}</div></details>
<details class="tel"><summary>{w['phone']}</summary><div class="row phone">{phone}</div></details>
</article>"""


def page(ir: dict, states: list[dict], results: list[tuple], ui: sic_ui.UI, *, baseline: list[dict] | None = None,
         changed: set[str] = frozenset(), request: str | None = None) -> str:
    lang = ir["project"].get("docs_language") or "en"
    w = WORDS.get(lang, WORDS["en"])
    name = ir["project"].get("name", "")
    proposal = baseline is not None
    title = (w["proposal"] if proposal else w["title"]).format(p=name)
    ok = sum(1 for r in results if r[2] == "ok")
    fail = sum(1 for r in results if r[2] == "FAIL")
    nr = sum(1 for r in results if r[2] == "--")
    base = {(b["at"], b["screen"]): b for b in baseline or []}
    body = []
    screens = ui.screens
    if "*" in changed:
        changed = set(screens)
    order = sorted(screens, key=lambda n: (not screens[n].home, n))
    if proposal:  # the screens that change first
        order = sorted(order, key=lambda n: n not in changed)
    for sname in order:
        mine = [s for s in states if s["screen"] == sname]
        if not mine:
            continue
        path = screens[sname].path
        tag = f' <span class="tag">{w["changed"] if sname in changed else w["same"]}</span>' if proposal else ""
        body.append(f'<section><h2>{html.escape(sname)}{tag} <code>{html.escape(str(path))}</code></h2>'
                    + "".join(state_html(s, base.get((s["at"], s["screen"])), w, proposal, sname in changed) for s in mine)
                    + "</section>")
    unreached = [r for r in results if r[2] == "--"]
    alone = [n for n in screens if not any(s["screen"] == n for s in states)]
    extra = ""
    if unreached:
        extra += (f"<details><summary>{w['unreached']} ({len(unreached)})</summary><ul>"
                  + "".join(f"<li><code>{html.escape(a)}</code> {html.escape(n)}: {html.escape(m)}</li>" for a, n, _, m in unreached)
                  + "</ul></details>")
    if alone:
        extra += f"<p>{w['noshots']}: {', '.join(html.escape(n) for n in alone)}</p>"
    req = f'<p class="request"><b>{w["request"]}:</b> {html.escape(request)}</p>' if request else ""
    return f"""<!DOCTYPE html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>{CSS}</style></head>
<body><header><h1>{html.escape(title)}</h1>{req}
<p>{w['made'].format(d=time.strftime('%Y-%m-%d %H:%M'))}</p>
<p>{w['gate'].format(ok=ok, fail=fail, nr=nr)}</p>{extra}
<p class="hint">{w['hint']}</p></header>
<div class="bar"><label><input type="checkbox" id="names"> {w['names']}</label>
<span aria-live="polite">{w['element']}: <code id="picked">{w['none']}</code></span></div>
<main>{''.join(body)}</main>
<script>{JS}</script></body></html>
"""


CSS = """
:root { color-scheme: light; font: 15px/1.45 system-ui, sans-serif; color: #18181b; }
body { margin: 0; background: #f4f4f5; }
header { padding: 16px 16px 8px; background: #fff; }
.bar { position: sticky; top: 0; z-index: 2; display: flex; flex-wrap: wrap; gap: 6px 16px; padding: 8px 16px;
  background: #fff; border-bottom: 1px solid #e4e4e7; font-size: .9rem; }
.bar code { background: #fef9c3; padding: 1px 6px; border-radius: 4px; }
header p { margin: 4px 0; } h1 { margin: 0 0 6px; font-size: 1.35rem; }
.request { background: #eff6ff; padding: 8px 10px; border-radius: 8px; }
main { padding: 16px; display: flex; flex-direction: column; gap: 28px; max-width: 1400px; margin: 0 auto; }
h2 { font-size: 1.2rem; margin: 0 0 10px; } h2 code { font-size: .85rem; color: #71717a; }
.state { background: #fff; border: 1px solid #e4e4e7; border-radius: 12px; padding: 14px; margin-bottom: 14px; }
.state h3 { margin: 0; font-size: 1.05rem; } .meta { color: #52525b; margin: 4px 0; font-size: .9rem; }
.steps { margin: 6px 0; padding-left: 22px; } .result { margin: 6px 0 10px; font-weight: 600; }
.result.ok { color: #15803d; } .result.fail { color: #b91c1c; }
.tag { font-size: .75rem; font-weight: 600; background: #e4e4e7; border-radius: 999px; padding: 2px 8px; vertical-align: middle; }
.row { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; align-items: start; }
.row.phone { grid-template-columns: repeat(auto-fit, minmax(200px, 260px)); }
figure { margin: 0; } figcaption { font-size: .85rem; font-weight: 600; margin-bottom: 4px; display: flex; gap: 8px; align-items: center; }
.shot { position: relative; border: 1px solid #d4d4d8; border-radius: 8px; overflow: hidden; background: #fff; }
.shot img { display: block; width: 100%; height: auto; }
.box { position: absolute; box-sizing: border-box; cursor: pointer; }
.names .box { outline: 1px dashed rgba(37, 99, 235, .35); }
.box:hover, .box.sel { outline: 2px solid #2563eb; background: rgba(37, 99, 235, .08); z-index: 1; }
.box:hover::after, .box.sel::after { content: attr(data-name); position: absolute; left: 0; top: -1.5em; white-space: nowrap;
  font: 11px/1.4 ui-monospace, monospace; background: #2563eb; color: #fff; padding: 0 4px; border-radius: 3px; }
.seg button { font: inherit; font-size: .8rem; border: 1px solid #d4d4d8; background: #fff; padding: 1px 8px; cursor: pointer; }
.seg button.on { background: #18181b; color: #fff; border-color: #18181b; }
.missing { padding: 24px; color: #71717a; border: 1px dashed #d4d4d8; border-radius: 8px; text-align: center; }
details { margin-top: 8px; } summary { cursor: pointer; font-weight: 600; }
"""

JS = """
// on a narrow screen, the photos at phone width first
if (matchMedia('(max-width: 700px)').matches) {
  document.querySelectorAll('details.desk').forEach((d) => { d.open = false; });
  document.querySelectorAll('details.tel').forEach((d) => { d.open = true; });
}
document.getElementById('names').addEventListener('change', (e) => document.body.classList.toggle('names', e.target.checked));
document.addEventListener('click', (e) => {
  const box = e.target.closest('.box');
  if (box) {
    document.querySelectorAll('.box.sel').forEach((b) => b.classList.remove('sel'));
    box.classList.add('sel');
    document.getElementById('picked').textContent = box.dataset.name;
    if (navigator.clipboard) navigator.clipboard.writeText(box.dataset.name).catch(() => {});
    return;
  }
  const b = e.target.closest('.seg button');
  if (b) {
    const fig = b.closest('figure');
    fig.querySelectorAll('.seg button').forEach((x) => x.classList.toggle('on', x === b));
    fig.querySelectorAll('.v').forEach((v) => { v.hidden = !v.classList.contains(b.dataset.v); });
  }
});
"""


def canvas(project: Path, ir: dict, out_file: Path, out=print, driver: str | None = None) -> int:
    import sic as cli

    ready = cli.ui_ready(project, out)
    if ready is None:
        return 1
    ui, ir = ready
    out("playing the examples through the screens...")
    states, results = run(project, ir, ui, out=lambda s: None, driver=driver)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(page(ir, states, results, ui), encoding="utf-8")
    out(f"{out_file}: {len(states)} states of {len(ui.screens)} screens "
        f"({sum(r[2] == 'FAIL' for r in results)} failing)")
    return 0
