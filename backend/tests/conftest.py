"""Shared pytest fixtures for the golden dataset."""

import json
import pathlib

import pytest

GOLDEN = pathlib.Path(__file__).parents[2] / "golden_dataset"


def load_golden(name: str) -> dict:
    """Load one golden dataset JSON file by name."""
    return json.loads((GOLDEN / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def golden_path() -> pathlib.Path:
    """Return the golden dataset directory path."""
    return GOLDEN


@pytest.fixture(scope="session")
def golden_loader():
    """Return the golden dataset JSON loader function."""
    return load_golden
