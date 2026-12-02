"""Task tests for S4-01: one product's page on the owner dashboard.

The page's logic is tested with Node's built-in test runner
(dashboard/tests/product.test.js); this file runs those tests so CI covers
them, and checks how the page is wired into the dashboard.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "dashboard"


def read(relative):
    return (DASHBOARD / relative).read_text()


def test_S4_01_logic_tests_pass():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, "--test", "tests/product.test.js"], cwd=DASHBOARD, capture_output=True, text=True, timeout=120
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    for criterion in ("AC1", "AC2", "AC3", "AC4", "AC5", "AC6", "AC7"):
        assert criterion in output, f"no {criterion} tests ran"
    assert re.search(r"fail 0", output), output


# Criterion 1 ----------------------------------------------------------------

def test_S4_01_both_tables_link_each_product_to_its_page():
    for table in ("ProductTable.jsx", "TrendsPanel.jsx"):
        text = read(f"src/components/{table}")
        assert '<a href={productHref(p.itemid)}>Item {p.itemid}</a>' in text, table
        assert 'import { productHref } from "../lib/route.js";' in text, table


def test_S4_01_app_routes_by_hash():
    app = read("src/App.jsx")
    assert 'window.addEventListener("hashchange", update)' in app
    assert 'route.page === "overview"' in app
    assert "<ProductPage key={route.itemid} itemid={route.itemid} storeKey={session.key} />" in app


def test_S4_01_product_page_links_back():
    page = read("src/components/ProductPage.jsx")
    assert "href={OVERVIEW_HREF}" in page
    assert "Back to all products" in page


# Criteria 2-6: every section uses its request, body check and states --------

SECTIONS = {
    "FunnelSection": ("funnelUrl(itemid)", "isFunnel", "EMPTY.funnel"),
    "RatingsSection": ("ratingsUrl(itemid)", "isRatings", "EMPTY.ratings"),
    "TrendSection": ("ratingTrendUrl(itemid)", "isTrend", "EMPTY.trend"),
}


def section_source(name):
    page = read("src/components/ProductPage.jsx")
    start = page.index(f"function {name}(")
    end = page.index("\nfunction ", start + 1) if "\nfunction " in page[start + 1:] else len(page)
    nxt = page.find("\nexport default function", start)
    return page[start: min(end, nxt) if nxt != -1 else end]


@pytest.mark.parametrize("name", list(SECTIONS))
def test_S4_01_each_section_loads_on_its_own_with_all_states(name):
    url, check, empty = SECTIONS[name]
    source = section_source(name)
    assert f"useAnalytics({url}, storeKey, {check})" in source
    assert "<Loading />" in source
    assert "<SectionError error={error} onRetry={retry} onNotFound={onNotFound} />" in source
    assert f"<Empty>{{{empty}}}</Empty>" in source


def test_S4_01_not_found_and_retryable_errors():
    page = read("src/components/ProductPage.jsx")
    error = page[page.index("function SectionError("):page.index("function FunnelSection(")]
    assert "error?.status === 404" in error and "onNotFound()" in error
    assert "<LoadError error={error} onRetry={onRetry} />" in error
    # One page-level message, not one per section.
    whole = page[page.index("export default function ProductPage("):]
    assert "if (notFound) {" in whole
    assert "notFoundMessage(itemid)" in whole and 'role="alert"' in whole and "<BackLink />" in whole
    assert whole.count("onNotFound={markNotFound}") == 3


def test_S4_01_funnel_shows_bars_and_both_rates():
    funnel = section_source("FunnelSection")
    assert "funnelSteps(data)" in funnel
    assert "width: `${(step.share * 100).toFixed(1)}%`" in funnel
    assert "formatRate(data.view_to_cart_rate)" in funnel
    assert "formatRate(data.cart_to_purchase_rate)" in funnel


# Criterion 7 ----------------------------------------------------------------

def test_S4_01_rejected_key_signs_out_with_a_notice():
    app = read("src/App.jsx")
    listener = app[app.index("onKeyRejected(() => {"):]
    listener = listener[: listener.index("}),")]
    assert "clearSession();" in listener and "setSession(null);" in listener
    assert "setNotice(MESSAGES.keyRejected);" in listener
    assert "<LoginPage onSignedIn={signIn} notice={notice} />" in app
    login = read("src/components/LoginPage.jsx")
    assert re.search(r"\{notice && !error && \(\s*<p className=\"state state-error\" role=\"alert\">\s*\{notice\}", login)


def test_S4_01_build_still_succeeds(tmp_path):
    npm = shutil.which("npm")
    if npm is None:
        pytest.skip("npm is not installed")
    work = tmp_path / "dashboard"
    shutil.copytree(DASHBOARD, work, ignore=shutil.ignore_patterns("node_modules", "dist"))
    for args in (["ci", "--no-audit", "--no-fund"], ["run", "build"]):
        result = subprocess.run([npm, *args], cwd=work, capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, result.stdout + result.stderr
