import csv
import pathlib

import pytest

GOLDEN = pathlib.Path(__file__).parent / "golden_parcels.csv"


def load_golden() -> list[dict]:
    with GOLDEN.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="session")
def golden() -> list[dict]:
    return load_golden()
