"""The contract between a project's UI and SicLang (ui@0.1, docs/screens.md).

The UI is project code: the AI writes it, in the stack and with the libraries chosen for
the project, in the folder that project.yaml names (`ui: ui`). SicLang does not draw
anything. It asks two things of the UI:

  - a map, ui/screens.yaml: how to start the UI, its screens with their paths and
    params, and the operations each offers and the queries each shows;
  - a few marks in the page (data-sic-op, data-sic-input, ...), the ones the screens'
    gate (tools/sic_ui_gate.py) follows to play the spec's examples through the UI.

This module reads the map and checks it against the spec (E0600-E0607). The marks are
checked by the gate, in the browser.
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

CONTRACTS = ("ui@0.1",)
TOP = {"contract", "install", "dev", "url", "check", "generated", "ignore", "screens"}
URL = "http://127.0.0.1:{port}"  # where the UI answers when the map does not say
SCREEN = {"path", "params", "offers", "shows", "home"}


@dataclass
class Screen:
    name: str
    path: str
    params: dict[str, str] = field(default_factory=dict)   # param -> entity
    offers: list[str] = field(default_factory=list)
    shows: list[str] = field(default_factory=list)
    home: bool = False
    # op -> {param: the input it gives, or None for none}: what the map says when the
    # name alone would bind wrong (the theme of the page is not MoveToTheme's theme)
    binds: dict[str, dict[str, str | None]] = field(default_factory=dict)

    def url(self, values: dict) -> str:
        return re.sub(r":(\w+)", lambda m: str(values.get(m.group(1), "")), self.path)


@dataclass
class UI:
    folder: Path
    contract: str
    dev: list[str]
    install: list[str] | None
    check: list[str] | None
    screens: dict[str, Screen]
    url: str = URL  # where the dev server answers, with {port}: the screens' paths go after it
    # files of the UI a tool writes (a client typed from the project's API): never by hand
    generated: list[str] = field(default_factory=list)
    # folders and files of the UI that are not its source (builds, caches), besides
    # node_modules and what git ignores
    ignore: list[str] = field(default_factory=list)


def folder(project: Path) -> Path | None:
    """The UI's folder from project.yaml (`ui: <folder>`), or None if the project has none."""
    f = project / "project.yaml"
    manifest = YAML(typ="safe").load(f.read_text(encoding="utf-8")) if f.exists() else None
    name = manifest.get("ui") if isinstance(manifest, dict) else None
    return project / name if isinstance(name, str) and name else None


def load(project: Path) -> tuple[UI | None, list[tuple[str, str, str]]]:
    """(the map, problems): problems are (where, code, message)."""
    base = folder(project)
    if base is None:
        return None, []
    rel = f"{base.relative_to(project)}/screens.yaml"
    f = base / "screens.yaml"
    if not f.exists():
        return None, [(rel, "E0600", "the UI has no screens.yaml: the map of its screens (docs/screens.md)")]
    try:
        data = YAML().load(f.read_text(encoding="utf-8"))
    except YAMLError as e:
        return None, [(rel, "E0600", f"not YAML: {str(e).splitlines()[0]}")]
    if not isinstance(data, dict):
        return None, [(rel, "E0600", "screens.yaml must be a mapping")]

    problems: list[tuple[str, str, str]] = []

    def at(node, key) -> str:
        try:
            return f"{rel}:{node.lc.key(key)[0] + 1}"
        except Exception:
            return rel

    for k in data:
        if k not in TOP:
            problems.append((at(data, k), "E0601", f"unknown key {k} (known: {', '.join(sorted(TOP))})"))
    contract = data.get("contract", "ui@0.1")
    if contract not in CONTRACTS:
        problems.append((at(data, "contract"), "E0606", f"unknown contract {contract} (known: {', '.join(CONTRACTS)})"))

    def command(key, required=False):
        v = data.get(key)
        if v is None:
            if required:
                problems.append((rel, "E0601", f"{key} is missing: the command that starts the UI, with {{port}}"))
            return None
        if not isinstance(v, str) or not v.strip():
            problems.append((at(data, key), "E0601", f"{key} must be a command, as text"))
            return None
        return shlex.split(v)

    dev = command("dev", required=True)
    if dev is not None and not any("{port}" in a for a in dev):
        problems.append((at(data, "dev"), "E0601", "dev must say where the port goes: {port}"))
    url = data.get("url", URL)
    if not isinstance(url, str) or not re.match(r"^https?://[^/]*\{port\}", url):
        problems.append((at(data, "url"), "E0601", "url must be an http(s) address with {port}: http://localhost:{port}/app"))
        url = URL
    def paths(key) -> list[str]:
        v = data.get(key, [])
        if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() and not x.startswith("/") for x in v):
            problems.append((at(data, key), "E0601", f"{key} must be a list of paths in the UI's folder"))
            return []
        return [x.strip().rstrip("/") for x in v]

    ui = UI(base, contract, dev or [], command("install"), command("check"), {}, url.rstrip("/"),
            paths("generated"), paths("ignore"))
    raw = data.get("screens")
    if not isinstance(raw, dict) or not raw:
        problems.append((at(data, "screens") if "screens" in data else rel, "E0601", "screens must name at least one screen"))
        return ui, problems
    paths: dict[str, str] = {}
    for name, s in raw.items():
        where = at(raw, name)
        if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", str(name)):
            problems.append((where, "E0601", f"the screen {name}: a name is in PascalCase"))
        if not isinstance(s, dict):
            problems.append((where, "E0601", f"the screen {name} must be a mapping"))
            continue
        for k in s:
            if k not in SCREEN:
                problems.append((at(s, k), "E0601", f"{name}: unknown key {k} (known: {', '.join(sorted(SCREEN))})"))
        path = s.get("path")
        params = s.get("params") or {}
        lists, binds = {}, {}
        for key in ("offers", "shows"):
            v = s.get(key) or []
            if key == "offers" and isinstance(v, list):
                # an entry is a name, or { Op: { param: input or none } }
                names = []
                for x in v:
                    if isinstance(x, dict) and len(x) == 1:
                        (op, b), = x.items()
                        if isinstance(b, dict) and all(isinstance(k, str) and (isinstance(i, str) or i is None) for k, i in b.items()):
                            names.append(str(op))
                            binds[str(op)] = {str(k): (None if i in (None, "none") else str(i)) for k, i in b.items()}
                            continue
                    names.append(x)
                v = names
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                problems.append((at(s, key), "E0601", f"{name}.{key} must be a list of names"
                                 + (" or of { Operation: { param: input } }" if key == "offers" else "")))
                v = []
            lists[key] = v
        if not isinstance(params, dict):
            problems.append((at(s, "params"), "E0601", f"{name}.params must map each param to an entity"))
            params = {}
        if not isinstance(path, str) or not path.startswith("/"):
            problems.append((at(s, "path") if "path" in s else where, "E0602", f"{name}: path must start with / (got {path!r})"))
            path = "/"
        else:
            named = re.findall(r":(\w+)", path)
            for p in named:
                if p not in params:
                    problems.append((at(s, "path"), "E0602", f"{name}: the path has :{p}, which params does not declare"))
            for p in params:
                if p not in named:
                    problems.append((at(s, "params"), "E0602", f"{name}: the param {p} is not in the path {path}"))
            shape = re.sub(r":\w+", ":", path)
            if shape in paths:
                problems.append((at(s, "path"), "E0602", f"{name}: the same path as {paths[shape]}"))
            paths[shape] = name
        ui.screens[name] = Screen(str(name), path, {str(k): str(v) for k, v in params.items()},
                                  lists["offers"], lists["shows"], bool(s.get("home")), binds)
    return ui, problems


def check(ir: dict, ui: UI) -> list[tuple[str, str, str]]:
    """The map against the spec: params are entities, offers operations, shows queries."""
    problems = []
    rel = f"{ui.folder.name}/screens.yaml"
    ops = ir["operations"]
    for s in ui.screens.values():
        for p, entity in s.params.items():
            if entity not in ir["entities"]:
                problems.append((rel, "E0603", f"{s.name}: the param {p} is a {entity}, which is not an entity of the spec"))
        for name in s.offers:
            if name not in ops:
                problems.append((rel, "E0604", f"{s.name} offers {name}, which the spec does not declare"))
            elif ops[name]["kind"] == "query":
                problems.append((rel, "E0604", f"{s.name} offers {name}, a query: a screen shows a query (shows)"))
            else:
                inputs = ops[name].get("input") or {}
                for p, i in s.binds.get(name, {}).items():
                    t = (inputs.get(i) or {}).get("type") or {}
                    if p not in s.params:
                        problems.append((rel, "E0607", f"{s.name} offers {name} with the param {p}, which the screen does not have"))
                    elif i is not None and i not in inputs:
                        problems.append((rel, "E0607", f"{s.name}: {name} has no input {i} for the param {p}"))
                    elif i is not None and not (t.get("kind") == "entity" and t.get("name") == s.params[p]):
                        problems.append((rel, "E0607", f"{s.name}: the param {p} is a {s.params[p]}, the input {name}.{i} is not"))
        for name in s.shows:
            if name not in ops:
                problems.append((rel, "E0605", f"{s.name} shows {name}, which the spec does not declare"))
            elif ops[name]["kind"] != "query":
                problems.append((rel, "E0605", f"{s.name} shows {name}, an operation: a screen offers an operation (offers)"))
    return problems


def problems_text(problems) -> str:
    return "\n".join(f"{at}: error: {code} {msg}" for at, code, msg in problems)
