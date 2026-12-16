"""The commit hook leaves out the `slow` tests (tests/conftest.py); CI runs them."""

from pathlib import Path

from tests.conftest import SLOW_MODULES


def test_every_slow_module_exists_so_a_rename_does_not_quietly_make_it_fast() -> None:
    here = Path(__file__).parent
    assert all((here / f"{name}.py").is_file() for name in SLOW_MODULES)
