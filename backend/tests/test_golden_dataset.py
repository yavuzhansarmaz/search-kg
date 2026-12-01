"""Golden dataset loader smoke tests."""


def test_golden_clients_load(golden_loader) -> None:
    """The golden clients file yields five clients."""
    assert len(golden_loader("clients.json")["clients"]) == 5


def test_golden_documents_load(golden_loader) -> None:
    """The golden documents file yields eight documents."""
    assert len(golden_loader("documents.json")["documents"]) == 8


def test_golden_manifest_version(golden_loader) -> None:
    """The golden manifest reports version 1.0.0."""
    assert golden_loader("manifest.json")["version"] == "1.0.0"
