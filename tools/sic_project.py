"""The project's manifest (project.yaml) as the commands read it, and the toolchain's
version, which `toolchain: sic@X.Y.Z` in the manifest asks for (docs/distribution.md).
"""
from __future__ import annotations

from pathlib import Path

__version__ = "0.1.0"  # the toolchain's version: pyproject.toml reads it from here


class ManifestError(SystemExit):
    pass


def manifest(project: Path | None) -> dict:
    if project is None or not (project / "project.yaml").exists():
        return {}
    from ruamel.yaml import YAML
    from ruamel.yaml.error import YAMLError

    try:
        m = YAML(typ="safe").load((project / "project.yaml").read_text(encoding="utf-8"))
    except YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        raise ManifestError(f"{project / 'project.yaml'}:{mark.line + 1 if mark else 1}: error: E0270 project.yaml "
                            f"is not YAML: {getattr(e, 'problem', None) or e}") from None
    return m if isinstance(m, dict) else {}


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
        raise ManifestError(f"project.yaml asks for sic@{wanted}, this is sic {have}: "
                            f"uv tool install siclang=={'.'.join(wanted.split('.')[:2])}.*")
