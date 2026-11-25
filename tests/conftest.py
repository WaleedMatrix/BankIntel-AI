import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from bankintel.core.config import get_settings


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
