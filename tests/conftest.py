import os
from collections.abc import Generator, Iterator
from pathlib import Path

import pytest

from bankintel.core.config import get_settings

DATABASE_SKIPPED = pytest.StashKey[bool]()


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--database", action="store_true", help="run disposable PostgreSQL tests")
    parser.addoption(
        "--require-database", action="store_true", help="fail if PostgreSQL tests skip"
    )
    parser.addoption(
        "--database-service", action="store_true", help="use the disposable Compose db"
    )


def pytest_configure(config: pytest.Config) -> None:
    if not config.getoption("--database") and (
        config.getoption("--require-database") or config.getoption("--database-service")
    ):
        raise pytest.UsageError("--require-database and --database-service require --database")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item,
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if report.skipped and item.get_closest_marker("database") is not None:
        item.config.stash[DATABASE_SKIPPED] = True
    return report


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if session.config.getoption("--require-database") and exitstatus == pytest.ExitCode.OK:
        if session.config.stash.get(DATABASE_SKIPPED, False) or not any(
            item.get_closest_marker("database") for item in session.items
        ):
            reporter = session.config.pluginmanager.get_plugin("terminalreporter")
            if reporter is not None:
                reporter.write_line("Required PostgreSQL tests were skipped or not selected.")
            session.exitstatus = pytest.ExitCode.TESTS_FAILED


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
