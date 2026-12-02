"""Task tests for S3-03: owner sign-in to the dashboard with a store key.

Criteria 1-2 test the backend. The dashboard's sign-in logic (criteria 3-5)
is tested with Node's built-in test runner in dashboard/tests/session.test.js,
run from here; criteria 6-7 check the sign-in screens.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.stores import router
from src.store_data import STORE_DIRS
from src.stores import KEY_HEADER, store_for_key


@pytest.fixture(scope="module")
def stores_client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


# Criterion 1 ----------------------------------------------------------------

def test_S3_03_valid_key_returns_the_store(stores_client):
    response = stores_client.get("/stores/current", headers={KEY_HEADER: "mock"})
    assert response.status_code == 200
    assert response.json() == {"store": "mock"}


@pytest.mark.parametrize("headers", [{}, {KEY_HEADER: ""}, {KEY_HEADER: "not-a-store"}, {KEY_HEADER: "MOCK"}])
def test_S3_03_missing_empty_or_unknown_key_is_401(stores_client, headers):
    response = stores_client.get("/stores/current", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"detail": "Unknown store key."}


def test_S3_03_key_header_name():
    assert KEY_HEADER == "X-Motive-Key"


def test_S3_03_main_app_serves_stores_not_the_frontend():
    import api.main as api_main

    assert "stores" in api_main.API_PATH_PREFIXES
    client = TestClient(api_main.app)
    assert client.get("/stores/current", headers={KEY_HEADER: "mock"}).json() == {"store": "mock"}
    assert client.get("/stores/current").status_code == 401


# Criterion 2 ----------------------------------------------------------------

def test_S3_03_every_store_key_maps_to_its_store():
    assert STORE_DIRS, "no stores configured"
    for store in STORE_DIRS:
        assert store_for_key(store) == store


@pytest.mark.parametrize("key", [None, "", " mock", "mock ", "unknown", 123, "../mock"])
def test_S3_03_anything_else_is_not_a_store(key):
    assert store_for_key(key) is None


def test_S3_03_store_for_key_is_the_only_key_check():
    import api.stores as api_stores

    source = (api_stores.__file__ and open(api_stores.__file__).read())
    assert "store_for_key(" in source
    assert "STORE_DIRS" not in source


# Criteria 3-5 (logic, run with Node's test runner) ---------------------------

DASHBOARD = Path(__file__).resolve().parents[1] / "dashboard"
SRC = DASHBOARD / "src"


def read(relative):
    return (DASHBOARD / relative).read_text()


def test_S3_03_session_logic_tests_pass():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, "--test", "tests/session.test.js"], cwd=DASHBOARD, capture_output=True, text=True, timeout=120
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    for criterion in ("AC3", "AC4", "AC5"):
        assert criterion in output, f"no {criterion} tests ran"
    assert re.search(r"fail 0", output), output


def test_S3_03_key_never_goes_to_local_storage_cookies_or_urls():
    for path in sorted(p for p in SRC.rglob("*") if p.suffix in {".js", ".jsx"}):
        text = path.read_text()
        assert "localStorage" not in text, path.name
        assert "document.cookie" not in text, path.name
    session = read("src/lib/session.js")
    assert "sessionStorage" in session
    assert "?key=" not in session and "key=${" not in session


def test_S3_03_dev_server_forwards_stores():
    assert '"/stores": backend()' in read("vite.config.js")


def test_S3_03_panels_pass_the_key_to_every_analytics_request():
    assert "getJson(url, { signal: controller.signal, key: storeKey" in read("src/components/useAnalytics.js")
    assert "useAnalytics(url, storeKey)" in read("src/components/ProductTable.jsx")
    assert "storeKey)" in read("src/components/TrendsPanel.jsx")


# Criterion 6 ----------------------------------------------------------------

def test_S3_03_app_shows_login_until_signed_in_then_the_dashboard():
    app = read("src/App.jsx")
    assert "{!checking && !session && <LoginPage onSignedIn={signIn}" in app
    # The panels (and so every analytics request) only render with a session.
    # (S4-01 adds the product page, which also renders only with a session.)
    assert re.search(r"\{!checking && session && route.page === \"overview\" && \(\s*<>\s*<ProductTable storeKey=\{session.key\} />\s*<TrendsPanel storeKey=\{session.key\} />", app)
    assert re.search(r"\{!checking && session && route.page === \"product\" && \(\s*<ProductPage", app)
    assert "Store: {session.store}" in app
    assert "Sign out" in app


def test_S3_03_sign_out_clears_the_session():
    app = read("src/App.jsx")
    sign_out = app[app.index("function signOut()"):]
    sign_out = sign_out[: sign_out.index("}") + 1]
    assert "clearSession();" in sign_out and "setSession(null);" in sign_out


def test_S3_03_saved_session_is_rechecked_and_cleared_when_rejected():
    app = read("src/App.jsx")
    assert "checkKey(saved.key" in app
    rejected = app[app.index("if (err?.status === 401)"):]
    rejected = rejected[: rejected.index("}") + 1]
    assert "clearSession();" in rejected and "setSession(null);" in rejected
    assert 'role="status"' in app and "Checking your store key" in app


# Criterion 7 ----------------------------------------------------------------

def test_S3_03_login_form_states():
    login = read("src/components/LoginPage.jsx")
    assert 'type="password"' in login
    assert 'autoComplete="off"' in login
    assert "disabled={pending}" in login
    assert '{pending ? "Signing in…" : "Sign in"}' in login
    assert 'role="alert"' in login
    assert "checkKey(key)" in login
