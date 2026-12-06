"""The project's own code next to the generated one (docs/native.md).

native/<target>/ holds what the AI writes for a project and the specification does not
say: how the service is reached (HTTP, WebSocket, a queue), who makes a request, the
bindings of the integrations, the scheduler, the incidents, what to observe, how the
process starts, with the libraries chosen for it. sic build copies it into the build, at
the same paths, and never writes into native/. One file is bound by name when it exists,
the project's transport, which the generated driver starts for the screens' gate:

  typescript   serve.ts       export function serve(service, { port }): Promise<string>
  rust         src/serve.rs   pub fn serve(service: Service, port: u16) -> Result<String, String>

A native file may not have the path of a generated one: the generated code is the
specification's, and changes only with it. The two manifests are the exception: what
native/typescript/package.json and native/rust/Cargo.toml add (dependencies, scripts,
features, profiles, binaries) goes into the generated ones; a version the pack pins may
be changed by the project, with a warning, and the gates decide.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

# never copied: the dependencies and builds of the tools, git's own folder, the local
# secrets; the rest of what the project ignores, git says (ignored())
SKIP = {"node_modules", "target", ".git", ".DS_Store"}
MANIFESTS = {"package.json", "Cargo.toml"}


class NativeError(SystemExit):
    pass


def read(project: Path | None, target: str) -> dict[str, str | bytes]:
    """The project's files for a target: path in the build -> text, or bytes for a file
    that is not text (an image, a font)."""
    if project is None:
        return {}
    base = project / "native" / target
    if not base.is_dir():
        return {}
    candidates = [f for f in sorted(base.rglob("*")) if f.is_file()
                  and not any(part in SKIP or part.startswith(".env") for part in f.relative_to(base).parts)]
    skipped = ignored(base, candidates)
    out = {}
    for f in candidates:
        rel = f.relative_to(base)
        if f not in skipped:
            data = f.read_bytes()
            try:
                out[rel.as_posix()] = data.decode("utf-8")
            except UnicodeDecodeError:
                out[rel.as_posix()] = data
    return out


def ignored(base: Path, paths: list[Path]) -> set[Path]:
    """The files git ignores (.gitignore, the project's excludes), when the project is in a
    git repository and git is installed; none otherwise."""
    git = shutil.which("git")
    if not git or not paths:
        return set()
    r = subprocess.run([git, "check-ignore", "--no-index", "-z", "--stdin"], cwd=base, capture_output=True,
                       input=b"\0".join(str(p.relative_to(base)).encode() for p in paths) + b"\0")
    if r.returncode not in (0, 1):  # 128: not a repository
        return set()
    return {base / p.decode() for p in r.stdout.split(b"\0") if p}


def write(path: Path, content: str | bytes) -> None:
    """A file of the build, text or bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def hooks(native: dict[str, str]) -> frozenset[str]:
    """What the generator is told: the native paths, without the manifests."""
    return frozenset(p for p in native if p not in MANIFESTS)


def merge(files: dict[str, str], native: dict[str, str], target: str) -> dict[str, str]:
    """The build: the generated files and the project's own, or NativeError. Warnings
    (a version the pack pins, changed by the project) go to stderr."""
    problems = [f"native/{target}/{p}: error: E0510 a generated file has this path; the generated "
                f"code changes only with the spec" for p in native if p in files and p not in MANIFESTS]
    warnings: list[str] = []
    out = dict(files)
    for p, text in native.items():
        if p == "package.json" and p in files:
            out[p], more = merge_package(files[p], text, target, warnings)
            problems += more
        elif p == "Cargo.toml" and p in files:
            out[p], more = merge_cargo(files[p], text, target, warnings)
            problems += more
        elif p not in files:
            out[p] = text
    for w in warnings:
        print(w, file=sys.stderr)
    if problems:
        raise NativeError("\n".join(problems))
    return out


def merge_package(generated: str, native: str, target: str, warnings: list[str]) -> tuple[str, list[str]]:
    """The project's package.json on the pack's: its dependencies and scripts are added (a
    version or a script of the pack it changes is a warning: the gates decide); any key
    the pack does not write is added; name, type and the like stay the pack's."""
    gen, problems = json.loads(generated), []
    try:
        mine = json.loads(native)
    except json.JSONDecodeError as e:
        return generated, [f"native/{target}/package.json: error: E0511 not JSON: {e}"]
    if not isinstance(mine, dict):
        return generated, [f"native/{target}/package.json: error: E0511 not a JSON object"]
    for key in ("dependencies", "devDependencies"):
        for name, version in (mine.get(key) or {}).items():
            pinned = gen.get("dependencies", {}).get(name) or gen.get("devDependencies", {}).get(name)
            if pinned is not None and pinned != version:
                warnings.append(f"native/{target}/package.json: warning: E0511 {name} {version}: the pack "
                                f"pins {pinned}; the project's version is used, and the gates decide")
                for k in ("dependencies", "devDependencies"):
                    if name in gen.get(k, {}):
                        gen[k][name] = version
            elif pinned is None:
                gen.setdefault(key, {})[name] = version
    for name, command in (mine.get("scripts") or {}).items():
        if gen.get("scripts", {}).get(name) not in (None, command):
            warnings.append(f"native/{target}/package.json: warning: E0511 the script {name} of the pack "
                            f"becomes the project's: {command}")
        gen.setdefault("scripts", {})[name] = command
    for key, value in mine.items():
        if key in ("dependencies", "devDependencies", "scripts"):
            continue
        if key in gen:
            problems.append(f"native/{target}/package.json: error: E0511 {key} is the pack's")
        else:
            gen[key] = value
    return json.dumps(gen, indent=2) + "\n", problems


def merge_cargo(generated: str, native: str, target: str, warnings: list[str]) -> tuple[str, list[str]]:
    """The project's Cargo.toml on the pack's: dependencies of every kind are added (a
    crate the pack pins, written again, is the project's: a warning, and the gates
    decide); features with new names are added; any other table the pack does not write
    ([profile.*], [[bin]], [patch.*], [target.*]...) is added as written. [package] and
    the pack's features stay the pack's. In [package] the project may write any key but
    name (edition, rust-version, description, license...): its line replaces the pack's."""
    import tomllib

    try:
        mine = tomllib.loads(native)
    except tomllib.TOMLDecodeError as e:
        return generated, [f"native/{target}/Cargo.toml: error: E0511 not TOML: {e}"]
    del mine
    problems: list[str] = []
    pinned = tomllib.loads(generated)
    out = generated
    for header, lines in blocks(native):
        entries = [l for l in lines if l.strip() and not l.strip().startswith("#")]
        name = header.strip("[]").strip()
        if header == "":
            if entries:
                problems.append(f"native/{target}/Cargo.toml: error: E0511 keys outside a table")
            continue
        if name == "package":
            for line in entries:
                key = line.split("=", 1)[0].strip()
                if key == "name":
                    problems.append(f"native/{target}/Cargo.toml: error: E0511 the name of the package is the pack's")
                elif re.search(rf"^{re.escape(key)}\s*=.*$", out.split("\n[dependencies]")[0], flags=re.M):
                    out = re.sub(rf"^{re.escape(key)}\s*=.*$", lambda m, line=line: line, out, count=1, flags=re.M)
                else:
                    out = re.sub(r"^\[package\]\n", lambda m, line=line: m.group(0) + line + "\n", out, count=1, flags=re.M)
        elif name in ("dependencies", "dev-dependencies", "build-dependencies", "features") and not header.startswith("[["):
            mine_table = pinned.get(name, {})
            add = []
            for line in entries:
                key = line.split("=", 1)[0].strip()
                if key not in mine_table:
                    add.append(line)
                elif name == "features":
                    problems.append(f"native/{target}/Cargo.toml: error: E0511 the feature {key} is the pack's")
                else:
                    warnings.append(f"native/{target}/Cargo.toml: warning: E0511 {key}: the pack pins it; the "
                                    f"project's line is used, and the gates decide")
                    out = re.sub(rf"^{re.escape(key)}\s*=.*$", lambda m, line=line: line, out, count=1, flags=re.M)
            if add:
                if re.search(rf"^\[{re.escape(name)}\]\s*$", out, flags=re.M):
                    out = re.sub(rf"^\[{re.escape(name)}\]\n", lambda m, add=add: m.group(0) + "\n".join(add) + "\n", out,
                                 count=1, flags=re.M)
                else:
                    out = out.rstrip("\n") + f"\n\n[{name}]\n" + "\n".join(add) + "\n"
        elif not header.startswith("[[") and re.search(rf"^\[{re.escape(name)}\]\s*$", out, flags=re.M):
            problems.append(f"native/{target}/Cargo.toml: error: E0511 [{name}] is the pack's")
        else:
            out = out.rstrip("\n") + "\n\n" + header + "\n" + "\n".join(lines).rstrip("\n") + "\n"
    return out, problems


def blocks(text: str) -> list[tuple[str, list[str]]]:
    """The tables of a TOML file as written: (header, its lines), the first with header ""."""
    out: list[tuple[str, list[str]]] = [("", [])]
    for line in text.splitlines():
        if re.match(r"^\s*\[\[?[^\[\]]+\]\]?\s*(#.*)?$", line):
            out.append((line.split("#", 1)[0].strip(), []))
        else:
            out[-1][1].append(line)
    return out


def files(project: Path | None, ir: dict, target: str, mod, fragments: dict[str, str]) -> dict[str, str]:
    """A target's build: the pack's files (with the source map) and the project's own,
    given the project's migrations (migrations/, docs/migrations.md) when the pack takes them."""
    import inspect

    import sic_map

    import sic_migrate

    native = read(project, target)
    migrations = sic_migrate.read(project)
    takes = inspect.signature(mod.generate).parameters
    more = {}
    if native and "native" in takes:
        more["native"] = hooks(native)
    if migrations and "migrations" in takes:
        more["migrations"] = migrations
    return merge(sic_map.with_map(mod.generate(ir, fragments, **more)), native, target)
