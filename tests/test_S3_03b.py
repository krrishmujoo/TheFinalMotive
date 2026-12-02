"""Task tests for S3-03b: the owner dashboard's product table.

The dashboard's logic is tested with Node's built-in test runner
(dashboard/tests/lib.test.js, criteria 2-6); this file runs those tests so
CI covers them, and checks the site itself (criteria 1, 7 and 8).
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "dashboard"
SRC = DASHBOARD / "src"


def read(relative):
    return (DASHBOARD / relative).read_text()


def source_files():
    return sorted(p for p in SRC.rglob("*") if p.suffix in {".js", ".jsx"})


# Criterion 1 ----------------------------------------------------------------

def test_S3_03b_dashboard_is_its_own_site():
    for name in ("package.json", "package-lock.json", "index.html", "vite.config.js", "src/main.jsx"):
        assert (DASHBOARD / name).is_file(), name
    config = read("vite.config.js")
    assert "port: 5175" in config
    assert '"/analytics": backend()' in config
    assert "target: MOTIVE_API_URL" in config
    assert 'process.env.MOTIVE_API_URL || "http://127.0.0.1:8000"' in config
    assert '<div id="root"></div>' in read("index.html")


def test_S3_03b_uses_only_the_store_dependencies():
    dashboard = json.loads(read("package.json"))
    store = json.loads((ROOT / "store" / "package.json").read_text())
    assert dashboard["dependencies"] == store["dependencies"]
    assert dashboard["devDependencies"] == store["devDependencies"]


def test_S3_03b_npm_ci_and_build_succeed(tmp_path):
    npm = shutil.which("npm")
    if npm is None:
        pytest.skip("npm is not installed")
    work = tmp_path / "dashboard"
    shutil.copytree(DASHBOARD, work, ignore=shutil.ignore_patterns("node_modules", "dist"))
    for args in (["ci", "--no-audit", "--no-fund"], ["run", "build"]):
        result = subprocess.run([npm, *args], cwd=work, capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, result.stdout + result.stderr
    assert (work / "dist" / "index.html").is_file()
    assert list((work / "dist" / "assets").glob("*.js"))


# Criteria 2-6 (logic, run with Node's test runner) ---------------------------

def test_S3_03b_logic_tests_pass():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, "--test", "tests/lib.test.js"], cwd=DASHBOARD, capture_output=True, text=True, timeout=120
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    for criterion in ("AC2", "AC3", "AC4", "AC5", "AC6"):
        assert criterion in output, f"no {criterion} tests ran"
    assert re.search(r"fail 0", output), output


# Criterion 7 ----------------------------------------------------------------

def declared_routes():
    source = (ROOT / "api" / "funnel.py").read_text()
    prefix = re.search(r'APIRouter\(prefix="([^"]+)"', source).group(1)
    return {
        (method.upper(), prefix + path)
        for method, path in re.findall(r'@router\.(get|post|put|patch|delete)\("([^"]+)"', source)
    }


def test_S3_03b_backend_paths_are_the_two_analytics_get_routes():
    query = read("src/lib/query.js")
    paths = set(re.findall(r'_PATH = "([^"]+)"', query))
    assert paths == {"/analytics/products/funnel", "/analytics/products/trends"}
    routes = declared_routes()
    for path in paths:
        assert ("GET", path) in routes, path


def test_S3_03b_only_api_js_calls_fetch_and_only_with_get():
    callers = [p.relative_to(DASHBOARD).as_posix() for p in source_files() if "fetch" in p.read_text()]
    # api.js for analytics; session.js for the S3-03 store-key check.
    assert callers == ["src/lib/api.js", "src/lib/session.js"]
    api = read("src/lib/api.js")
    assert 'method: "GET"' in api
    assert not re.search(r'method:\s*"(POST|PUT|PATCH|DELETE)"', api)
    for path in source_files():
        text = path.read_text()
        assert "XMLHttpRequest" not in text and "sendBeacon" not in text, path


def test_S3_03b_dashboard_adds_no_product_claims():
    for path in source_files():
        text = path.read_text().lower()
        for word in ("price", "brand"):
            assert word not in text, f"{path.name} mentions {word}"


# Criterion 8 ----------------------------------------------------------------

def test_S3_03b_app_renders_both_panels():
    app = read("src/App.jsx")
    for component in ("ProductTable", "TrendsPanel"):
        assert re.search(rf"^import {component} from ", app, re.M)
        assert f"<{component}" in app


def test_S3_03b_panels_have_loading_error_and_empty_states():
    states = read("src/components/LoadState.jsx")
    assert 'role="status"' in states and "Loading" in states
    assert 'role="alert"' in states and "Try again" in states
    for panel in ("ProductTable.jsx", "TrendsPanel.jsx"):
        text = read(f"src/components/{panel}")
        assert "<Loading />" in text
        assert "<LoadError error={error} onRetry={retry} />" in text
        assert "<Empty>" in text
    assert "No products have events in this date range." in read("src/components/ProductTable.jsx")
    assert "No products are ${direction} this week." in read("src/components/TrendsPanel.jsx")
    assert "role=\"alert\"" in read("src/components/ProductTable.jsx")  # invalid date range
