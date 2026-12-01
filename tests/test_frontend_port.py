"""S1-05 (Port-frontend): checks for the React shopper page and README.

Each test is named after the acceptance criterion in
docs/tasks/sprint-1/S1-05.md that it covers.
"""

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
MANIFEST = json.loads(
    (Path(__file__).parent / "frontend_port_manifest.json").read_text()
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tracked_files(prefix):
    """Files git tracks under prefix, or None outside a git checkout."""
    try:
        out = subprocess.run(
            ["git", "ls-files", "--", prefix],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return set(out.split())


# AC1 -----------------------------------------------------------------------

def test_ac1_frontend_files_present_and_identical():
    expected = {p: h for p, h in MANIFEST.items() if p.startswith("frontend/")}
    assert len(expected) == 37
    for rel, digest in expected.items():
        path = ROOT / rel
        assert path.is_file(), f"missing {rel}"
        assert sha256(path) == digest, f"{rel} differs from the recorded copy"


def test_ac1_no_extra_tracked_frontend_files():
    tracked = tracked_files("frontend")
    if tracked is None:
        pytest.skip("not a git checkout")
    expected = {p for p in MANIFEST if p.startswith("frontend/")}
    assert tracked - expected == set()


# AC2 -----------------------------------------------------------------------

def test_ac2_readme_identical():
    readme = ROOT / "README.md"
    assert readme.is_file()
    assert sha256(readme) == MANIFEST["README.md"]


# AC3 -----------------------------------------------------------------------

def test_ac3_node_modules_and_dist_not_tracked():
    tracked = tracked_files("frontend")
    if tracked is None:
        pytest.skip("not a git checkout")
    assert not [p for p in tracked if p.startswith("frontend/node_modules/")]
    assert not [p for p in tracked if p.startswith("frontend/dist/")]


def test_ac3_gitignore_lists_node_modules_and_dist():
    lines = (ROOT / ".gitignore").read_text().splitlines()
    assert "frontend/node_modules/" in lines
    assert "frontend/dist/" in lines


# AC4 -----------------------------------------------------------------------

def test_ac4_npm_ci_and_build_succeed(tmp_path):
    npm = shutil.which("npm")
    if npm is None:
        pytest.skip("npm is not installed")
    work = tmp_path / "frontend"
    shutil.copytree(
        FRONTEND, work, ignore=shutil.ignore_patterns("node_modules", "dist")
    )
    for args in (["ci", "--no-audit", "--no-fund"], ["run", "build"]):
        result = subprocess.run(
            [npm, *args], cwd=work, capture_output=True, text=True, timeout=600
        )
        assert result.returncode == 0, result.stdout + result.stderr
    assert (work / "dist" / "index.html").is_file()
    assert list((work / "dist" / "assets").glob("*.js"))


# AC5 -----------------------------------------------------------------------

def test_ac5_app_renders_the_four_pages():
    app = (FRONTEND / "src" / "App.jsx").read_text()
    for component in ("DiscoverWorkspace", "SystemPage", "IntentPage", "TrustPage"):
        assert re.search(rf"^import {component} from ", app, re.M), component
        assert f"<{component}" in app, component


def frontend_calls():
    """(method, path) for every fetch() in api.js."""
    source = (FRONTEND / "src" / "services" / "api.js").read_text()
    calls = []
    for match in re.finditer(r'fetch\("([^"]+)"\s*(?:,\s*\{(.*?)\})?\s*\)', source, re.S):
        options = match.group(2) or ""
        method = re.search(r'method:\s*"(\w+)"', options)
        calls.append(((method.group(1) if method else "GET").upper(), match.group(1)))
    return calls


def api_routes():
    """(method, path) for every route decorator in api/main.py."""
    source = (ROOT / "api" / "main.py").read_text()
    return {
        (m.group(1).upper(), m.group(2))
        for m in re.finditer(r'@app\.(get|post|put|patch|delete)\(\s*"([^"]+)"', source)
    }


def test_ac5_every_frontend_call_is_an_api_route():
    calls = frontend_calls()
    assert ("GET", "/health") in calls
    assert ("POST", "/recommend/intelligent") in calls
    routes = api_routes()
    for call in calls:
        assert call in routes, f"{call} is not declared in api/main.py"


def test_ac5_api_serves_the_built_frontend():
    source = (ROOT / "api" / "main.py").read_text()
    assert 'FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"' in source
