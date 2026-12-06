"""Where a pack comes from (docs/distribution.md).

A target pack is found, in order:

1. in the project, when its manifest gives it a folder (`packs: {mine: packs/mine}`): a
   pack of that project only;
2. in a checkout of SicLang (targets/<name>/), where the packs are developed;
3. in the cache, fetched by uv from the index: the distribution sic-pack-<name>, or the
   one the manifest names for it (`packs: {kotlin: acme-sic-kotlin}`, a third-party
   pack), at the version the manifest names.

SicLang has no registry of its own: the index is the one uv uses (PyPI, a private index,
UV_INDEX_URL, UV_FIND_LINKS, uv.toml), uv downloads and checks, and its cache is shared
between projects. What sic adds is the lock: the first time a project needs its packs,
`uv pip compile --generate-hashes` pins every distribution, dependencies included, in
sic.lock/packs.txt; from then on uv installs exactly those, hash checked, into a folder of
the cache named by the lock's hash. A manifest that names other versions locks again.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

__version__ = "0.1.0"  # the toolchain's version: pyproject.toml reads it from here

ROOT = Path(__file__).resolve().parent.parent
OFFICIAL = {"typescript": "ts", "rust": "rs"}   # the official target packs, with the extension of their logic
LOCK = Path("sic.lock") / "packs.txt"
HEADER = "# sic: the packs of this project, pinned with their hashes; written by sic, read by uv"


class PackError(SystemExit):
    pass


def cache() -> Path:
    if os.environ.get("SIC_CACHE"):
        return Path(os.environ["SIC_CACHE"])
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "sic" / "packs"


def manifest(project: Path | None) -> dict:
    if project is None or not (project / "project.yaml").exists():
        return {}
    from ruamel.yaml import YAML

    from ruamel.yaml.error import YAMLError

    try:
        m = YAML(typ="safe").load((project / "project.yaml").read_text(encoding="utf-8"))
    except YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        raise PackError(f"{project / 'project.yaml'}:{mark.line + 1 if mark else 1}: error: E0270 project.yaml is not "
                        f"YAML: {getattr(e, 'problem', None) or e}") from None
    return m if isinstance(m, dict) else {}


def declared(project: Path | None) -> dict[str, str]:
    """The manifest's packs: name -> a folder (a pack of the project) or a distribution."""
    packs = manifest(project).get("packs") or {}
    if not isinstance(packs, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in packs.items()):
        raise PackError("project.yaml: packs maps a pack's name to a folder of the project or to a distribution")
    return packs


def is_folder(where: str) -> bool:
    return where.startswith((".", "/")) or "/" in where


def targets(project: Path | None, ir: dict | None = None) -> dict[str, str | None]:
    """The target packs a project names, with the version it names (None: the latest)."""
    named = (ir["project"].get("targets") if ir else manifest(project).get("targets")) or {}
    known = set(OFFICIAL) | set(declared(project))
    out: dict[str, str | None] = {}
    for v in named.values():
        if isinstance(v, str):
            name, _, version = v.partition("@")
            if name in known:
                out.setdefault(name, version or None)
    return out


def toolchain_version() -> str:
    return __version__


def check_toolchain(project: Path) -> None:
    """The manifest's `toolchain: sic@X.Y.Z` asks for this sic's X.Y (0.x: a minor
    version may change the language)."""
    named = manifest(project).get("toolchain")
    if not isinstance(named, str) or not named.startswith("sic@"):
        return
    wanted, have = named[4:], toolchain_version()
    if wanted.split(".")[:2] != have.split(".")[:2]:
        raise PackError(f"project.yaml asks for sic@{wanted}, this is sic {have}: "
                        f"uv tool install siclang=={'.'.join(wanted.split('.')[:2])}.*")


def distribution(name: str, project: Path | None) -> str:
    where = declared(project).get(name)
    return where if where and not is_folder(where) else f"sic-pack-{name}"


def uv() -> str:
    found = os.environ.get("UV") or shutil.which("uv")
    if not found:
        raise PackError("sic needs uv to fetch the packs: https://docs.astral.sh/uv/")
    return found


def requirement(dist: str, version: str | None) -> str:
    return f"{dist}=={version}.*" if version else dist


def compile_lock(wanted: list[str]) -> str:
    """The pinned set, with hashes, for these requirements (uv resolves on the index)."""
    r = subprocess.run([uv(), "pip", "compile", "-", "--generate-hashes", "--no-header", "--quiet",
                        "--python", sys.executable],
                       input="\n".join(wanted) + "\n", capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise PackError("the packs cannot be resolved on the index:\n" + (r.stderr or r.stdout).strip())
    return f"{HEADER}\n# wants: {', '.join(wanted)}\n{r.stdout}"


def wants(text: str) -> list[str]:
    line = next((l for l in text.splitlines() if l.startswith("# wants: ")), "")
    return [w.strip() for w in line[len("# wants: "):].split(",") if w.strip()]


def install(lock: str) -> Path:
    """The folder of the cache with exactly the distributions of the lock, hash checked."""
    key = hashlib.sha256(lock.encode()).hexdigest()[:16]
    folder = cache() / key
    if (folder / ".complete").exists():
        return folder
    tmp = folder.with_name(key + ".partial")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    (tmp / "packs.txt").write_text(lock, encoding="utf-8")
    r = subprocess.run([uv(), "pip", "install", "--quiet", "--target", str(tmp), "--require-hashes", "--no-deps",
                        "--python", sys.executable, "-r", str(tmp / "packs.txt")], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        raise PackError("the packs of the lock cannot be installed:\n" + (r.stderr or r.stdout).strip())
    (tmp / ".complete").write_text("", encoding="utf-8")
    shutil.rmtree(folder, ignore_errors=True)
    tmp.rename(folder)
    return folder


def fetched(project: Path | None, name: str, version: str | None, *, lock: bool = True) -> Path:
    """The cache folder holding the pack `name` at `version`, with the project's other
    target packs: from the project's lock when it wants the same, else resolved again
    (and written to the lock, unless lock is False: a version only tried, by sic upgrade)."""
    named = targets(project) if project is not None else {}
    if name not in named or (version and named[name] != version):
        named = {**named, name: version}
        lock = False
    wanted = sorted(requirement(distribution(n, project), v) for n, v in named.items()
                    if not is_folder(declared(project).get(n, "")) and not checkout(n))
    path = project / LOCK if project is not None else None
    text = path.read_text(encoding="utf-8") if path is not None and path.exists() else ""
    if not text or wants(text) != wanted:
        if os.environ.get("SIC_LOCKED"):
            raise PackError(f"{LOCK} does not lock the packs project.yaml names ({', '.join(wanted) or 'none'}): "
                            f"run sic without --locked to lock them again, and commit the lock")
        text = compile_lock(wanted)
        if lock and path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    return install(text)


def checkout(name: str) -> Path | None:
    folder = ROOT / "targets" / name
    return folder if (folder / "generate.py").exists() else None


def database(project: Path | None, ir: dict) -> Path | None:
    """The folder of the database pack the manifest names (targets.database), found as the
    target packs are: a folder of the project, a checkout of SicLang, or the cache, where
    it comes with the target packs that depend on it. None without a database."""
    named = ((ir["project"].get("targets") or {}).get("database") or "")
    if not named:
        return None
    name = named.split("@")[0]
    where = declared(project).get(name)
    if where and is_folder(where):
        return (project / where).resolve()
    if (ROOT / "targets" / name).is_dir():
        return ROOT / "targets" / name
    for app, version in targets(project, ir).items():
        if app in OFFICIAL:
            folder = locate(app, version, project).parent / name
            if folder.is_dir():
                return folder
    raise PackError(f"project.yaml: the database pack {named} is in no folder of the project, no checkout and "
                    f"no distribution of its target packs: name its folder under packs")


def database_pack(project: Path | None, ir: dict):
    """What the database pack the manifest names offers sic, read from its pack.py: NAME,
    URLS, SEQUENCE, MIGRATE and notes(ir) (docs/targets.md). None without a database. Its
    folder goes on sys.path, for its own modules, and is the module's FOLDER."""
    import importlib.util

    folder = database(project, ir)
    if folder is None:
        return None
    named = ir["project"]["targets"]["database"]
    path = folder / "pack.py"
    if not path.exists():
        raise PackError(f"project.yaml: the database pack {named} has no pack.py, which says what it offers sic "
                        f"(docs/targets.md)")
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    key = "sic_database_" + hashlib.sha256(str(folder).encode()).hexdigest()[:12]
    if key not in sys.modules:
        spec = importlib.util.spec_from_file_location(key, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.FOLDER = folder
        mod.NAME = getattr(mod, "NAME", named.split("@")[0])
        sys.modules[key] = mod
    return sys.modules[key]


def locate(name: str, version: str | None, project: Path | None, *, lock: bool = True) -> Path:
    """The folder with the pack's generate.py."""
    where = declared(project).get(name)
    if where and is_folder(where):
        folder = (project / where).resolve()
        if not (folder / "generate.py").exists():
            raise PackError(f"project.yaml: the pack {name} is the folder {where}, which has no generate.py")
        return folder
    if where is None and checkout(name):
        return checkout(name)
    if where is None and name not in OFFICIAL:
        raise PackError(f"unknown pack {name}: name its distribution or folder under packs in project.yaml")
    folder = fetched(project, name, version, lock=lock) / name
    if not (folder / "generate.py").exists():
        raise PackError(f"the distribution {distribution(name, project)} has no {name}/generate.py: not a SicLang pack")
    return folder
