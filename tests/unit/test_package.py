from importlib.metadata import distribution

import bankintel


def test_package_import_and_installed_metadata() -> None:
    metadata = distribution("bankintel-ai").metadata

    assert bankintel.__name__ == "bankintel"
    assert metadata["Name"] == "bankintel-ai"
    assert metadata["Version"] == "1.0.0"
