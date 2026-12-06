"""The `sic` command of an installed toolchain (pyproject.toml): the tools import each
other by their file names, as they do when run from a checkout."""
import sys
from pathlib import Path


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import sic

    sys.exit(sic.main(sys.argv))
