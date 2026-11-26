import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from bankintel.core.config import get_settings


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--database", action="store_true", help="run disposable PostgreSQL tests")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--database"):
        return
    skip = pytest.mark.skip(reason="requires --database to run PostgreSQL integration tests")
    for item in items:
        if item.get_closest_marker("database") is not None:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def isolated_settings_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[None]:
    monkeypatch.chdir(tmp_path)
    for name in os.environ:
        if name.upper().startswith("BANKINTEL_"):
            monkeypatch.delenv(name)
    get_settings.cache_clear()
    try:
        yield
    finally:
        get_settings.cache_clear()
