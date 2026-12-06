"""Kept only until tools/sic_verify.py imports tools/sic_cases.py directly: `sic lock`
and its lockfile are gone (D52), the cases of a logic block are in sic_cases."""

from sic_cases import cases  # noqa: F401
