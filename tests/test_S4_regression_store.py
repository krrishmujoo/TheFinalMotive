"""S4 Release-demo: the regression suite covers the snippet, events, analytics and dashboard API."""

from scripts import regression_store
from scripts.regression_suite import add_check


def run():
    results = []
    regression_store.run_store_checks(add_check, results)
    return results


def test_store_checks_cover_every_area_and_pass():
    results = run()
    scenarios = {r.scenario for r in results}
    assert scenarios == {"Snippet", "Events", "Analytics", "Dashboard API"}
    failed = [f"{r.scenario}: {r.check} ({r.detail})" for r in results if not r.passed]
    assert not failed, failed


def test_store_checks_do_not_write_received_events():
    import api.events as events_api

    before = events_api.event_store
    run()
    assert events_api.event_store is before


def test_a_broken_endpoint_fails_a_check(monkeypatch):
    import api.snippet as snippet_api

    monkeypatch.setattr(snippet_api, "snippet_recommendations",
                        lambda *a, **k: {"recommendations": [{"itemid": -1, "rank": 1, "explanation": ""}], "products": {}})
    failed = [r for r in run() if not r.passed and r.scenario == "Snippet"]
    assert failed
