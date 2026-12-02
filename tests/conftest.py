import pytest

from src.stores import KEYS_FILE_ENV


@pytest.fixture(autouse=True)
def _no_issued_store_keys(tmp_path_factory, monkeypatch):
    """Tests run in development key mode (a store's name is its key), whatever
    keys file the machine running them has. Tests of issued keys point
    MOTIVE_STORE_KEYS_FILE at their own file."""
    missing = tmp_path_factory.mktemp("keys") / "store_keys.json"
    monkeypatch.setenv(KEYS_FILE_ENV, str(missing))
