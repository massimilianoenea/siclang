// The browser side of the screens' gate (tools/sic_ui_gate.py): it reads one scenario per
// line on stdin, plays it in Chromium with Playwright and answers one line of JSON.
//
// The UI is project code, written in any stack. The runner knows it only through the
// marks of the contract ui@0.1 (docs/screens.md):
//   data-sic-op="Op"        what runs an operation: a form (its submit button) or a button;
//                           a form may run several ("Save Submit"), each by the submit
//                           button marked data-sic-submit="Op"
//   data-sic-input="name"   inside it, the control of an input: a native input, select or
//                           textarea; an ARIA textbox, checkbox, switch, combobox or
//                           listbox; or a group of check boxes or radio buttons, native or
//                           ARIA. Options and boxes stand for the wire values (an enum's
//                           value, a record's id) by data-sic-value, value or data-value
//   data-sic-unit="minutes" on the control of a duration (minutes, hours, days)
//   data-sic-format="dd/MM/yyyy HH:mm"  on a control of an instant or a duration: how it
//                           writes the value (yyyy MM dd HH mm; for a duration d H m, the
//                           largest the total, the others what is left). Several controls
//                           of one input, each with its format, take a part each (the day
//                           and the time; the hours and the minutes). A control that opens
//                           an ARIA grid of days (aria-haspopup) is used as a person would:
//                           PageDown and PageUp to the month, then the day, whose cell
//                           carries the day in data-sic-value (yyyy-MM-dd)
//   data-sic-for="Op"       on a data-sic-input outside the op's element: a field of that
//                           op all the same (the boxes of a list's entries that pick them)
//   data-sic-record="id"    an element that shows a record: an op inside it takes that
//                           record for the input the fields do not give
//   data-sic-select         in an entry, what shows that record's detail on the same
//                           screen (a list beside its detail)
//   data-sic-query="Q"      the element that lists the records of a query, in order
//   data-sic-opens="Op"     a button that shows the hidden form of an operation
//   data-sic-confirm        in an alertdialog, the button that confirms
//   data-sic-error="code"   a visible element that shows an error the API answered
//   data-sic="name"         any element, named for the canvas
// and through ARIA: a <main>, aria-busy="true" while loading, aria-invalid="true" on
// the fields an error speaks of, the roles of the controls. axe's violations and a page
// wider than the window are reported (warnings of tools/sic_ui_gate.py), not failures.
//
// A scenario: {base, url, viewport, locale, timezone, axe, shots?: {before, confirm?, after?}, steps}
//   timezone: the project's (project.yaml); a person writes dates and times in it
//   {do: "op", op, inputs: {name: {kind, value, given}}}
//       kind: text int dec bool time dur enum ref, or [kind] for a list; given: false for
//       a value the example does not set (filled only if its field is on screen, never
//       waited for). The fields are filled in the page's order, one at a time: a field
//       that shows after an earlier choice (the note of «Other») is waited for.
//   A value the screen does not offer (an option, a box) is "not offered", as a missing
//   button: the screen does not let the actor do it.
//   {do: "error", op, code, fields}        the error is shown, its fields marked invalid
//   {do: "rows", query, ids}               the query's list shows these records, in order
// The answer: {ok, error?, at?, offered?, nomatch?, log, violations?, overflow?, shots}
import { createInterface } from "node:readline";
import { chromium } from "playwright";
import AxeBuilder from "@axe-core/playwright";

const browser = await chromium.launch();
const SETTLE = 10_000;

async function settled(page) {
  await page.waitForFunction(() => !document.querySelector('[aria-busy="true"]'), null, { timeout: SETTLE });
}

class NotOffered extends Error {}
class NoMatch extends Error {}

let shots = [];
let log = [];

async function shot(page, file, view) {
  if (!file) return;
  await page.waitForTimeout(150);
  await settled(page).catch(() => {});
  // the page's column, not the empty margins around it on a wide window; with view, only
  // what is on screen (a dialog over the page, as the person sees it)
  const area = await page.evaluate((view) => {
    const m = document.querySelector("main")?.getBoundingClientRect();
    const width = document.documentElement.scrollWidth;
    const x = m ? Math.max(0, Math.floor(m.x + scrollX)) : 0;
    return { x, y: view ? scrollY : 0, width: m ? Math.min(width - x, Math.ceil(m.width)) : width,
      height: view ? innerHeight : document.documentElement.scrollHeight };
  }, !!view);
  await page.screenshot({ path: file, fullPage: true, clip: area, type: "jpeg", quality: 72, animations: "disabled" });
  shots.push({
    file, width: area.width, height: area.height,
    boxes: await page.evaluate(([x0, y0, h]) => {
      const name = (e) => {
        if (e.hasAttribute("data-sic")) return e.getAttribute("data-sic");
        if (e.hasAttribute("data-sic-op")) return e.getAttribute("data-sic-op");
        if (!e.hasAttribute("data-sic-input")) return e.getAttribute("data-sic-query");
        const op = e.parentElement?.closest("[data-sic-op]");
        return `${op ? op.getAttribute("data-sic-op") + "." : ""}${e.getAttribute("data-sic-input")}`;
      };
      return [...document.querySelectorAll("[data-sic], [data-sic-op], [data-sic-query], [data-sic-input]")].map((e) => {
        const r = e.getBoundingClientRect();
        return { name: name(e), x: r.x + scrollX - x0, y: r.y + scrollY - y0, w: r.width, h: r.height };
      }).filter((b) => b.w > 0 && b.h > 0 && b.y + b.h > 0 && b.y < h);
    }, [area.x, area.y, area.height]),
  });
}

// ---- in the page ---------------------------------------------------------------------

// Tags the elements a step works on with data-sic-gate, so that Playwright can find them.
const PAGE = `
window.__sic = {
  n: 0,
  tag(e) { if (!e.dataset.sicGate) e.dataset.sicGate = String(++this.n); return e.dataset.sicGate; },
  visible(e) { return e.checkVisibility ? e.checkVisibility({ visibilityProperty: true }) : !!e.offsetParent; },
  owner(e, attr) { return e.parentElement ? e.parentElement.closest("[" + attr + "]") : null; },
  entry(e) { const r = e.closest("[data-sic-record]"); return r ? Number(r.getAttribute("data-sic-record")) : null; },
  name(e) {
    if (!e) return "";
    const by = e.getAttribute("aria-labelledby");
    if (by) return by.split(/\\s+/).map((id) => document.getElementById(id)?.innerText ?? "").join(" ").trim();
    if (e.getAttribute("aria-label")) return e.getAttribute("aria-label");
    if (e.labels && e.labels[0]) return e.labels[0].innerText.trim();
    const legend = e.querySelector(":scope > legend");
    if (legend) return legend.innerText.trim();
    return (e.innerText || e.value || "").trim().split("\\n")[0];
  },
  ops(e) { return (e.getAttribute("data-sic-op") || "").split(/\\s+/).filter(Boolean); },
  // the fields of an op's element, and those elsewhere marked data-sic-for one of its ops
  fields(op) {
    const own = [...op.querySelectorAll("[data-sic-input]")].filter((f) => f.parentElement.closest("[data-sic-op]") === op);
    const names = this.ops(op);
    const far = [...document.querySelectorAll("[data-sic-input][data-sic-for]")]
      .filter((f) => !op.contains(f) && f.getAttribute("data-sic-for").split(/\\s+/).some((n) => names.includes(n)));
    return own.concat(far);
  },
  // the fields by input, in the page's order: [{name, tags, visible}]
  scan(op, names) {
    const by = new Map();
    for (const f of this.fields(op)) {
      const n = f.getAttribute("data-sic-input");
      if (!names.includes(n)) continue;
      if (!by.has(n)) by.set(n, []);
      by.get(n).push(f);
    }
    const out = [...by].map(([name, fs]) => ({ name, first: fs[0], tags: fs.map((f) => this.tag(f)),
      visible: fs.some((f) => this.visible(f)) }));
    out.sort((a, b) => (a.first.compareDocumentPosition(b.first) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    return out.map(({ name, tags, visible }) => ({ name, tags, visible }));
  },
};`;

async function inPage(page) {
  if (!(await page.evaluate(() => !!window.__sic))) await page.evaluate(PAGE);
}

// ---- the steps -----------------------------------------------------------------------

// A UTC instant as a person in the project's time zone writes it in a native control:
// midnight of 15 January in Rome is 2026-01-14T23:00Z, and the date field says 15 January.
function local(iso, type, tz) {
  if (iso === null || iso === undefined) return "";
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: tz || "UTC", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso)).map((p) => [p.type, p.value]));
  const day = `${parts.year}-${parts.month}-${parts.day}`;
  const time = `${parts.hour}:${parts.minute}`;
  if (type === "date") return day;
  if (type === "time") return time;
  if (type === "datetime-local") return `${day}T${time}`;
  return iso;
}

const UNITS = { minutes: 60_000, hours: 3_600_000, days: 86_400_000 };

// An instant as the format writes it, in the project's time zone (data-sic-format).
function formatTime(iso, fmt, tz) {
  if (iso === null || iso === undefined) return "";
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: tz || "UTC", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  const at = { yyyy: p.year, MM: p.month, dd: p.day, HH: p.hour, mm: p.minute };
  return fmt.replace(/yyyy|MM|dd|HH|mm/g, (t) => at[t]);
}

// A duration as the format writes it: of the units the input's formats name (all), the
// largest takes the total and each smaller one what is left.
function formatDur(ms, fmt, all) {
  if (ms === null || ms === undefined) return "";
  const sizes = [["d", 86_400_000], ["H", 3_600_000], ["m", 60_000]].filter(([t]) => all.includes(t));
  let rest = ms;
  const n = {};
  for (const [t, size] of sizes) {
    n[t] = Math.floor(rest / size);
    rest -= n[t] * size;
  }
  return fmt.replace(/d+|H+|m+/g, (t) => String(n[t[0]] ?? 0).padStart(t.length, "0"));
}

// The value an option or a box stands for: data-sic-value, else value, else data-value.
const VALUE = (e) => e.getAttribute("data-sic-value") ?? e.getAttribute("value") ?? e.getAttribute("data-value");

async function fill(page, field, input, tz, formats = null) {
  const { kind, value } = input;
  const many = (await field.count()) > 1;  // boxes in the entries of a list, marked data-sic-for
  if (many && (kind === "time" || kind === "dur")) {  // one input in several controls, a part each
    const parts = await field.evaluateAll((es) => es.map((e) => e.getAttribute("data-sic-format")));
    if (parts.every(Boolean)) {
      for (let i = 0; i < parts.length; i++) await fill(page, field.nth(i), input, tz, parts.join(" "));
      return;
    }
  }
  const info = await field.first().evaluate((e) => ({
    tag: e.tagName.toLowerCase(), type: (e.getAttribute("type") || "").toLowerCase(), multiple: !!e.multiple,
    unit: e.getAttribute("data-sic-unit"), format: e.getAttribute("data-sic-format"),
    popup: e.getAttribute("aria-haspopup"), label: window.__sic.name(e), role: e.getAttribute("role") || "",
    editable: e.isContentEditable, pressed: e.getAttribute("aria-pressed"),
    options: e.tagName === "SELECT" ? [...e.options].map((o) => o.value) : null,
  }));
  const list = Array.isArray(kind);
  // a value as the control writes it: an instant or a duration in its format or unit, the rest as on the wire
  const wire = (v) => {
    if (v === null || v === undefined) return "";
    if (kind === "time" && info.format) return formatTime(v, info.format, tz);
    if (kind === "dur" && info.format) return formatDur(v, info.format, formats ?? info.format);
    if (kind === "dur" && UNITS[info.unit]) return String(v / UNITS[info.unit]);
    return String(v);
  };
  const want = new Set((list ? value ?? [] : value === null || value === undefined ? [] : [value]).map(wire));
  let shown;
  if (many) {
    shown = await boxes(field, want, info.label);
  } else if (kind === "time" && /^(grid|dialog|true)$/.test(info.popup ?? "")) {
    shown = await days(page, field, value === null || value === undefined ? null : formatTime(value, "yyyy-MM-dd", tz), info.label);
  } else if (info.tag === "select") {
    const values = list ? (value ?? []).map(wire) : wire(value);
    const missing = [].concat(values).filter((v) => v !== "" && !info.options.includes(v));
    if (missing.length) throw new NotOffered(`the field ${info.label} does not offer ${missing.join(", ")}`);
    await field.selectOption(values);
    shown = await field.evaluate((e) => [...e.selectedOptions].map((o) => o.text.trim()).join(", "));
  } else if (info.tag === "input" && info.type === "checkbox") {
    await field.setChecked(!!value);
    shown = !!value;
  } else if (info.role === "checkbox" || info.role === "switch" || (info.pressed !== null && kind === "bool")) {
    // an ARIA check box or switch, or one toggle button (aria-pressed)
    const attr = info.pressed !== null && info.role !== "checkbox" && info.role !== "switch" ? "aria-pressed" : "aria-checked";
    if (((await field.getAttribute(attr)) === "true") !== !!value) await field.click();
    shown = !!value;
  } else if (info.tag === "input" || info.tag === "textarea" || info.editable || info.role === "textbox" || info.role === "spinbutton") {
    let text;
    if (kind === "time" && !info.format) text = local(value, info.type, tz);
    else if (kind === "dur" && !info.format && !UNITS[info.unit]) {
      throw new Error(`the field ${info.label} of a duration has no data-sic-unit (minutes, hours, days) or data-sic-format`);
    } else text = wire(value);
    await field.fill(text);
    shown = text;
  } else if (info.role === "combobox" || info.role === "listbox") {
    shown = await pick(page, field, info, want);
  } else {  // a group of check boxes, radio buttons or toggle buttons, native or ARIA, by their values
    const inside = field.locator('input[type="checkbox"], input[type="radio"], [role="checkbox"], [role="radio"], '
      + '[role="switch"], button[aria-pressed], [role="button"][aria-pressed]');
    if ((await inside.count()) === 0) {
      throw new Error(`the field ${info.label} is not a control the gate knows: a text field, a check box, a select, `
        + "a combobox or listbox with options, or a group of check boxes, radio buttons or toggle buttons");
    }
    shown = await boxes(inside, want, info.label);
  }
  log.push({ do: "fill", label: info.label, value: shown });
}

// A control that opens an ARIA grid of days: the month by PageDown and PageUp from a day of
// the grid (the APG date picker's keys), then the day, by its data-sic-value.
async function days(page, field, day, label) {
  if (day === null) return "";
  await field.click();
  const grid = page.locator('[role="grid"]').filter({ visible: true }).last();
  await grid.waitFor({ timeout: SETTLE });
  for (let turn = 0; turn < 60; turn++) {
    const cell = grid.locator(`[data-sic-value="${day}"]`);
    if (await cell.count()) {
      await cell.first().click();
      return day;
    }
    const shown = (await grid.locator("[data-sic-value]").evaluateAll((es) => es.map((e) => e.getAttribute("data-sic-value"))))
      .filter(Boolean).sort();
    if (!shown.length) throw new Error(`the grid of days of ${label} has no day with data-sic-value`);
    const focus = grid.locator('[tabindex="0"]');
    await ((await focus.count()) ? focus.first() : grid.locator("[data-sic-value]").first()).focus();
    await page.keyboard.press(day > shown[shown.length - 1] ? "PageDown" : "PageUp");
    await page.waitForTimeout(50);
  }
  throw new NotOffered(`the grid of days of ${label} does not offer ${day}`);
}

// Boxes that stand for values (data-sic-value, value or data-value): check boxes, radio
// buttons, switches, toggle buttons (aria-pressed; two of them make a yes/no). The wanted
// ones are turned on first, then the others still on are turned off: pressing «Sì» of a
// pair may already turn «No» off.
async function boxes(all, want, label) {
  const state = (box) => box.evaluate((e) => ({
    native: e.tagName === "INPUT", radio: e.getAttribute("type") === "radio" || e.getAttribute("role") === "radio",
    on: e.tagName === "INPUT" ? e.checked : (e.getAttribute("aria-checked") ?? e.getAttribute("aria-pressed")) === "true",
    v: e.getAttribute("data-sic-value") ?? e.getAttribute("value") ?? e.getAttribute("data-value"),
  }));
  const n = await all.count();
  const seen = new Set();
  for (let i = 0; i < n; i++) {
    const box = all.nth(i);
    const b = await state(box);
    seen.add(b.v);
    if (want.has(b.v) && !b.on) {
      if (b.native) await box.setChecked(true);
      else await box.click();
    }
  }
  const missing = [...want].filter((v) => !seen.has(v));
  if (missing.length) throw new NotOffered(`the field ${label} does not offer ${missing.join(", ")}`);
  for (let i = 0; i < n; i++) {
    const box = all.nth(i);
    const b = await state(box);
    if (!want.has(b.v) && b.on && !b.radio) {
      if (b.native) await box.setChecked(false);
      else await box.click();
    }
  }
  const names = [];
  for (let i = 0; i < n; i++) {
    const b = await state(all.nth(i));
    if (b.on) names.push(await all.nth(i).evaluate((e) => window.__sic.name(e)));
  }
  return names.join(", ");
}

// A combobox (it opens a listbox) or a listbox: the options with the wanted values are
// chosen, the others left out, by pressing them as a person would.
async function pick(page, field, info, want) {
  const options = async () => {
    if (info.role === "listbox") return field.locator('[role="option"]');
    const id = await field.getAttribute("aria-controls");
    const box = id ? page.locator(`[id="${id}"]`) : page.locator('[role="listbox"]').filter({ visible: true }).last();
    return box.locator('[role="option"]');
  };
  const open = async () => {
    if (info.role === "combobox" && (await field.getAttribute("aria-expanded")) !== "true") {
      await field.click();
      await page.waitForTimeout(50);
    }
  };
  const chosen = [];
  const seen = new Set();
  for (const v of want) {
    await open();
    const all = await options();
    const n = await all.count();
    let hit = null;
    for (let i = 0; i < n; i++) {
      const o = all.nth(i);
      const ov = await o.evaluate(VALUE);
      seen.add(ov);
      if (ov === v) hit = o;
    }
    if (!hit) {
      if (info.role === "combobox" && (await field.getAttribute("aria-expanded")) === "true") await page.keyboard.press("Escape");
      throw new NotOffered(`the field ${info.label} does not offer ${v}${n ? "" : " (no options appeared)"}`);
    }
    chosen.push(((await hit.innerText()) || v).trim());  // before the press: the list may close and go
    if ((await hit.getAttribute("aria-selected")) !== "true" || info.role === "combobox") await hit.click();
  }
  if (info.role === "listbox") {  // a multiple listbox: what is not wanted goes
    const all = await options();
    for (let i = 0; i < (await all.count()); i++) {
      const o = all.nth(i);
      if (!want.has(await o.evaluate(VALUE)) && (await o.getAttribute("aria-selected")) === "true") await o.click();
    }
  }
  if (info.role === "combobox" && (await field.getAttribute("aria-expanded")) === "true") await page.keyboard.press("Escape");
  return chosen.join(", ");
}

// The requests the page has in flight: after a press, the gate waits for the answers and
// for the page to show them, whether or not the UI marks itself aria-busy.
function track(page) {
  page.__inflight = 0;
  page.on("request", () => { page.__inflight++; });
  const done = () => { page.__inflight = Math.max(0, page.__inflight - 1); };
  page.on("requestfinished", done);
  page.on("requestfailed", done);
}

async function quiet(page) {
  const end = Date.now() + SETTLE;
  let calm = 0;
  while (Date.now() < end) {
    if (page.__inflight === 0) { if (++calm >= 3) break; } else calm = 0;
    await page.waitForTimeout(50);
  }
  await settled(page);
}

async function runOp(page, s, sc) {
  await inPage(page);
  const refs = Object.entries(s.inputs).filter(([, i]) => i.kind === "ref" && i.given).map(([k, i]) => [k, i.value]);
  const given = Object.entries(s.inputs).filter(([, i]) => i.given).map(([k]) => k);
  // The element of the operation: one with a field for every input the example gives
  // (the record of its entry aside), else one where some field may show only after the
  // others are filled (a note that shows for «Other»).
  const find = () => page.evaluate(([op, inputs, given, refs]) => {
    const S = window.__sic;
    const all = [...document.querySelectorAll(`[data-sic-op~="${op}"]`)];
    const shown = all.filter((e) => S.visible(e));
    const reasons = [];
    let partial = null;
    for (const e of shown) {
      const entry = S.entry(e);
      const fields = new Set(S.fields(e).map((f) => f.getAttribute("data-sic-input")));
      let fromEntry = null;
      if (entry !== null) {
        const r = refs.find(([k, v]) => v === entry && !fields.has(k));
        if (!r) { reasons.push(`the one in the entry of record ${entry}`); continue; }
        fromEntry = r[0];
      }
      const missing = given.filter((k) => k !== fromEntry && !fields.has(k));
      const out = { tag: S.tag(e), fromEntry, missing,
        entry: entry !== null ? (e.closest("[data-sic-record]").innerText || "").trim().split("\n")[0] : null,
        button: e.tagName === "BUTTON" };
      if (!missing.length) return out;
      reasons.push(`one without a field for ${missing.join(", ")}`);
      partial = partial || out;
    }
    return partial || { count: shown.length, reasons };
  }, [s.op, s.inputs, given, refs]);
  const press = async (tag, what) => {
    const b = page.locator(`[data-sic-gate="${tag}"]`);
    await b.click();
    log.push({ do: "press", name: what });
    await page.waitForTimeout(50);
    await quiet(page);
  };

  let found = await find();
  if (!found.tag || found.missing.length) {
    // the record's detail beside its list: the entry's data-sic-select shows it
    const select = await page.evaluate((ids) => {
      const S = window.__sic;
      const e = [...document.querySelectorAll("[data-sic-select]")].find((x) => S.visible(x) && ids.includes(S.entry(x)));
      return e ? { tag: S.tag(e), name: S.name(e) } : null;
    }, refs.map(([, v]) => v));
    if (select) {
      await press(select.tag, select.name);
      const again = await find();
      if (again.tag && (!found.tag || !again.missing.length)) found = again;
    }
  }
  if (!found.tag && found.count === 0) {
    // a form behind a button (Modifica): the opener in the example's entry, or one alone
    const opener = await page.evaluate(([op, ids]) => {
      const S = window.__sic;
      const all = [...document.querySelectorAll(`[data-sic-opens~="${op}"]`)].filter((e) => S.visible(e));
      const e = all.find((o) => ids.includes(S.entry(o))) ?? all.find((o) => S.entry(o) === null);
      return e ? { tag: S.tag(e), name: S.name(e) } : null;
    }, [s.op, refs.map(([, v]) => v)]);
    if (opener) {
      await press(opener.tag, opener.name);
      found = await find();
    }
  }
  if (!found.tag) {
    if (found.count === 0) throw new NotOffered();
    throw new NoMatch(`the screen offers ${s.op}, but not for the example: ${found.reasons.join("; ")}`);
  }

  // The fields in the page's order, one at a time: those of the example's inputs, waited
  // for if they show only after an earlier choice; the others only if already on screen,
  // brought to the spec's value (the default, or none).
  const names = Object.keys(s.inputs).filter((k) => k !== found.fromEntry);
  const scan = () => page.evaluate(([tag, names]) => window.__sic.scan(
    document.querySelector(`[data-sic-gate="${tag}"]`), names), [found.tag, names]);
  const done = new Set();
  for (;;) {
    let fields = await scan();
    let next = fields.find((f) => !done.has(f.name) && f.visible);
    if (!next) {
      const pending = given.filter((k) => k !== found.fromEntry && !done.has(k));
      if (!pending.length) break;
      const end = Date.now() + 2_000;
      while (!next && Date.now() < end) {
        await page.waitForTimeout(100);
        fields = await scan();
        next = fields.find((f) => !done.has(f.name) && pending.includes(f.name) && f.visible);
      }
      if (!next) {
        const hidden = pending.filter((k) => fields.some((f) => f.name === k));
        if (hidden.length) {
          throw new Error(`the field of ${s.op}.${hidden[0]} stays hidden after the fields before it were filled`);
        }
        throw new NoMatch(`the screen offers ${s.op}, but no field for ${pending.join(", ")} shows, even after the others`);
      }
    }
    const locator = page.locator(next.tags.map((t) => `[data-sic-gate="${t}"]`).join(", "));
    await fill(page, locator, s.inputs[next.name], sc.timezone);
    done.add(next.name);
    await page.waitForTimeout(30);
  }

  const op = page.locator(`[data-sic-gate="${found.tag}"]`);
  let button = op;
  if (!found.button) {
    const tag = await op.evaluate((e, name) => {
      const S = window.__sic;
      const subs = [...e.querySelectorAll('button[type="submit"], input[type="submit"], button:not([type])')]
        .filter((b) => b.closest("[data-sic-op]") === e && S.visible(b));
      const marked = subs.filter((b) => b.hasAttribute("data-sic-submit"));
      if (marked.length) {
        const mine = marked.filter((b) => b.getAttribute("data-sic-submit").split(/\s+/).includes(name));
        return mine.length === 1 ? S.tag(mine[0]) : `no submit button marked data-sic-submit="${name}"`;
      }
      if (S.ops(e).length > 1) return `the form runs ${S.ops(e).join(", ")}: mark each submit button data-sic-submit`;
      return subs.length === 1 ? S.tag(subs[0]) : `${subs.length} submit buttons, one expected`;
    }, s.op);
    if (!/^\d+$/.test(tag)) throw new Error(`the form of ${s.op}: ${tag}`);
    button = page.locator(`[data-sic-gate="${tag}"]`);
  }
  const name = await button.evaluate((e) => window.__sic.name(e));
  await button.click();
  log.push({ do: "press", name, row: found.entry });
  await page.waitForTimeout(100);
  const dialog = page.getByRole("alertdialog");
  if ((await dialog.count()) > 0 && (await dialog.first().isVisible())) {
    await shot(page, sc.shots?.confirm, true);
    const yes = dialog.first().locator("[data-sic-confirm]");
    if ((await yes.count()) !== 1) throw new Error("the confirmation dialog has no button marked data-sic-confirm");
    const label = await yes.evaluate((e) => window.__sic.name(e));
    await yes.click();
    log.push({ do: "confirm", name: label });
    await dialog.first().waitFor({ state: "hidden", timeout: SETTLE }).catch(() => {
      throw new Error("the confirmation dialog stays open after its confirming button");
    });
  }
  await quiet(page);
}

async function step(page, s, sc) {
  switch (s.do) {
    case "op":
      return runOp(page, s, sc);
    case "error": {
      await inPage(page);
      await quiet(page);
      const r = await page.evaluate(([op, code, fields]) => {
        const S = window.__sic;
        const shown = [...document.querySelectorAll(`[data-sic-error="${code}"]`)].some((e) => S.visible(e) && e.innerText.trim());
        const form = [...document.querySelectorAll(`[data-sic-op~="${op}"]`)].find((e) => S.visible(e));
        const valid = form ? fields.filter((f) => {
          const el = S.fields(form).find((x) => x.getAttribute("data-sic-input") === f);
          return el && el.getAttribute("aria-invalid") !== "true";
        }) : [];
        return { shown, valid };
      }, [s.op, s.code, s.fields]);
      if (!r.shown) throw new Error(`the error ${s.code} is not on the screen (data-sic-error="${s.code}")`);
      if (r.valid.length) throw new Error(`the error ${s.code} speaks of ${r.valid.join(", ")}, not marked aria-invalid`);
      return;
    }
    case "rows": {
      await inPage(page);
      await quiet(page);
      // a list inside a hidden form (the attendees of a booking): the openers outside the
      // entries, one at a time, until the list shows
      const count = () => page.evaluate((q) => [...document.querySelectorAll(`[data-sic-query="${q}"]`)]
        .filter((e) => window.__sic.visible(e)).length, s.query);
      if ((await count()) === 0) {
        const openers = await page.evaluate(() => [...document.querySelectorAll("[data-sic-opens]")]
          .filter((e) => window.__sic.visible(e) && window.__sic.entry(e) === null)
          .map((e) => ({ tag: window.__sic.tag(e), name: window.__sic.name(e) })));
        for (const o of openers) {
          const b = page.locator(`[data-sic-gate="${o.tag}"]`);
          if (!(await b.isVisible())) continue;
          await b.click();
          log.push({ do: "press", name: o.name });
          await page.waitForTimeout(50);
          await settled(page);
          if ((await count()) > 0) break;
        }
      }
      const r = await page.evaluate((q) => {
        const S = window.__sic;
        const lists = [...document.querySelectorAll(`[data-sic-query="${q}"]`)].filter((e) => S.visible(e));
        if (lists.length !== 1) return { error: `${lists.length} lists of ${q} on the screen, one expected` };
        const ids = [...lists[0].querySelectorAll("[data-sic-record]")]
          .filter((e) => S.owner(e, "data-sic-record") === null || !lists[0].contains(S.owner(e, "data-sic-record")))
          .filter((e) => S.owner(e, "data-sic-query") === lists[0])
          .map((e) => Number(e.getAttribute("data-sic-record")));
        return { ids };
      }, s.query);
      if (r.error) throw new Error(r.error);
      if (JSON.stringify(r.ids) !== JSON.stringify(s.ids)) {
        throw new Error(`the list of ${s.query} shows the records ${JSON.stringify(r.ids)}, expected ${JSON.stringify(s.ids)}`);
      }
      return;
    }
    default:
      throw new Error(`unknown step ${s.do}`);
  }
}

// The actor's session for the project's login, from its session hook (docs/native.md):
// headers on every request, cookies, localStorage entries before the page's scripts run.
async function signIn(context, sc) {
  const s = sc.session;
  if (!s) return;
  if (s.headers) await context.setExtraHTTPHeaders(s.headers);
  if (s.cookies?.length) {
    await context.addCookies(s.cookies.map((c) => ({ name: c.name, value: c.value, url: c.url ?? sc.base })));
  }
  if (s.storage) {
    await context.addInitScript((entries) => {
      for (const [k, v] of Object.entries(entries)) window.localStorage.setItem(k, v);
    }, s.storage);
  }
}

async function play(sc) {
  // ignoreHTTPSErrors: a dev server on https has a certificate of its own
  const context = await browser.newContext({ baseURL: sc.base, viewport: sc.viewport, timezoneId: sc.timezone || "UTC",
    locale: sc.locale, ignoreHTTPSErrors: true });
  await signIn(context, sc);
  const page = await context.newPage();
  track(page);
  const errors = [];
  shots = [];
  log = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  try {
    await page.goto(sc.url);
    await page.waitForSelector("main", { timeout: SETTLE });
    await quiet(page);
    await shot(page, sc.shots?.before);
    const out = { ok: true, shots, log };
    for (const [i, s] of sc.steps.entries()) {
      try {
        await step(page, s, sc);
      } catch (e) {
        if (e instanceof NotOffered) {  // what the actor sees is still checked
          out.offered = false;
          if (e.message) log.push({ do: "not offered", name: e.message });
          break;
        }
        if (e instanceof NoMatch) return { ok: true, nomatch: e.message, shots, log };
        return { ok: false, at: i, error: String(e.message ?? e).split("\n")[0], shots, log };
      }
    }
    if (errors.length) return { ok: false, error: `the page threw: ${errors[0]}`, shots, log };
    await shot(page, sc.shots?.after);
    out.overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    if (sc.axe) {
      const r = await new AxeBuilder({ page }).analyze();
      out.violations = r.violations.map((v) => `${v.id} (${v.impact}): ${v.help}: ${v.nodes.slice(0, 3)
        .map((n) => `${n.target.join(" ")} ${JSON.stringify((n.html ?? "").slice(0, 80))}`).join(", ")}`);
    }
    return out;
  } catch (e) {
    return { ok: false, error: String(e.message ?? e).split("\n")[0], shots, log };
  } finally {
    await context.close();
  }
}

const lines = createInterface({ input: process.stdin });
process.stdout.write(JSON.stringify({ ready: true }) + "\n");
for await (const line of lines) {
  if (!line.trim()) continue;
  process.stdout.write(JSON.stringify(await play(JSON.parse(line))) + "\n");
}
await browser.close();
