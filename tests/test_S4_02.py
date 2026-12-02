"""Task tests for S4-02: record when recommendations are shown and clicked,
and report impressions, clicks and click-through rate."""

import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api.events as events_api
import api.main as api_main
import api.recs_performance as recs_api
from src.events import EventStore
from src.recs_tracking import RECS_FILE, RecsEventStore, recs_performance

ROOT = Path(__file__).resolve().parents[1]
SNIPPET = ROOT / "snippet" / "snippet.js"
HARNESS = ROOT / "tests" / "snippet_recs_harness.mjs"
NODE = shutil.which("node")

SHOPPER = 939872
PAGE_ITEM = 461686  # the product page the cards are shown on
FIRST, SECOND, THIRD = 285154, 267491, 291325  # mock catalog products
T = 1_790_000_000_000  # a timestamp in milliseconds

RESPONSE = {
    "visitorid": SHOPPER,
    "segment": "established",
    "recommendations": [
        {"itemid": FIRST, "rank": 1, "explanation": "Often viewed with Bowl"},
        {"itemid": 999999, "rank": 2, "explanation": "Not in the catalog response"},  # skipped
        {"itemid": SECOND, "rank": 3, "explanation": "Similar to Kettle"},
        {"itemid": THIRD, "rank": 4, "explanation": ""},  # no reason: skipped
    ],
    "products": {
        str(FIRST): {"name": "Kettle", "price": 20, "image": "images/a.svg", "url": "#/p/a"},
        str(SECOND): {"name": "Bowl", "price": 9, "image": "images/b.svg", "url": "#/p/b"},
        str(THIRD): {"name": "Pan", "price": 30, "image": "images/c.svg", "url": "#/p/c"},
    },
}


def run_snippet(**scenario):
    if NODE is None:
        pytest.skip("node is not installed")
    scenario.setdefault("placeholderItemId", str(PAGE_ITEM))
    scenario.setdefault("bodyVisitorId", str(SHOPPER))
    scenario.setdefault("response", RESPONSE)
    out = subprocess.run(
        [NODE, str(HARNESS), str(SNIPPET), json.dumps(scenario)],
        capture_output=True, text=True, timeout=30,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def rendered(placeholder):
    return bool(placeholder and placeholder.get("children"))


def event(type_="impression", itemid=FIRST, rank=1, timestamp=T, visitorid=SHOPPER, context=PAGE_ITEM):
    body = {"timestamp": timestamp, "visitorid": visitorid, "type": type_, "itemid": itemid, "rank": rank}
    if context is not None:
        body["context_itemid"] = context
    return body


@pytest.fixture
def stores(tmp_path, monkeypatch):
    recs = RecsEventStore(received_root=tmp_path)
    events = EventStore(received_root=tmp_path)
    monkeypatch.setattr(recs_api, "recs_store", recs)
    monkeypatch.setattr(events_api, "event_store", events)
    return recs, events, tmp_path


@pytest.fixture
def client(stores):
    return TestClient(api_main.app)


def post(client, body, key="mock", as_text=True, header=False):
    params = {} if header else {"key": key}
    headers = {"Content-Type": "text/plain;charset=UTF-8" if as_text else "application/json"}
    if header:
        headers["X-Motive-Key"] = key
    return client.post("/events/recommendations", params=params, headers=headers, content=json.dumps(body))


# Criterion 1 ----------------------------------------------------------------

def test_S4_02_impressions_for_each_rendered_card():
    result = run_snippet()

    [beacon] = result["beacons"]
    impressions = beacon["body"]
    assert [(e["type"], e["itemid"], e["rank"]) for e in impressions] == [
        ("impression", FIRST, 1),
        ("impression", SECOND, 3),
    ]
    for e in impressions:
        assert set(e) == {"timestamp", "visitorid", "type", "itemid", "rank", "context_itemid"}
        assert e["visitorid"] == SHOPPER
        assert e["context_itemid"] == PAGE_ITEM
        assert e["timestamp"] > 1_700_000_000_000  # milliseconds


def test_S4_02_missing_rank_uses_position_and_no_context_without_product():
    response = {
        **RESPONSE,
        "recommendations": [
            {"itemid": SECOND, "explanation": "Popular"},
            {"itemid": FIRST, "explanation": "Popular"},
        ],
    }

    # A placeholder whose item ID isn't a number: not a product page.
    result = run_snippet(response=response, placeholderItemId="not-a-number")

    [beacon] = result["beacons"]
    assert [(e["itemid"], e["rank"]) for e in beacon["body"]] == [(SECOND, 1), (FIRST, 2)]
    assert all("context_itemid" not in e for e in beacon["body"])

    # No placeholder at all: nothing rendered, nothing reported.
    assert run_snippet(response=response, placeholderItemId=None)["beacons"] == []


# Criterion 2 ----------------------------------------------------------------

def test_S4_02_click_sends_one_click_beacon():
    result = run_snippet(clicks=[SECOND])

    assert len(result["beacons"]) == 2
    [click] = result["beacons"][1]["body"]
    assert (click["type"], click["itemid"], click["rank"], click["context_itemid"]) == (
        "click", SECOND, 3, PAGE_ITEM,
    )
    assert click["visitorid"] == SHOPPER


# Criterion 3 ----------------------------------------------------------------

def test_S4_02_beacon_url_and_body():
    result = run_snippet()

    [beacon] = result["beacons"]
    url = urlparse(beacon["url"])
    assert (url.scheme, url.netloc, url.path) == ("http", "motive.test", "/events/recommendations")
    assert parse_qs(url.query) == {"key": ["mock"]}
    assert beacon["type"] == "string"  # JSON text, sent as text/plain


@pytest.mark.parametrize(
    "scenario",
    [
        {"responseOk": False},
        {"response": {**RESPONSE, "recommendations": [], "products": {}}},
    ],
)
def test_S4_02_no_beacon_when_nothing_is_rendered(scenario):
    result = run_snippet(**scenario)
    assert not rendered(result["placeholder"])
    assert result["beacons"] == []


# Criterion 4 ----------------------------------------------------------------

def test_S4_02_without_sendbeacon_cards_render_and_nothing_is_reported():
    result = run_snippet(noBeacon=True, clicks=[FIRST])

    assert rendered(result["placeholder"])
    assert result["beacons"] == []
    posts = [f for f in result["fetches"] if f["method"] == "POST"]
    assert [(f["url"], f["body"]["event"]) for f in posts] == [("http://motive.test/events", "view")]


def test_S4_02_views_still_go_to_post_events():
    result = run_snippet()

    posts = [f for f in result["fetches"] if f["method"] == "POST"]
    assert [(f["url"], f["body"]["event"], f["body"]["itemid"]) for f in posts] == [
        ("http://motive.test/events", "view", PAGE_ITEM)
    ]
    assert all("recommendations" not in f["url"] for f in posts)


# Criterion 5 ----------------------------------------------------------------

def test_S4_02_post_stores_a_batch(client, stores):
    recs, _, tmp_path = stores

    response = post(client, [event(), event("click", SECOND, 3)])

    assert response.status_code == 200
    assert response.json() == {"store": "mock", "accepted": 2, "duplicates": 0}
    stored = recs.read("mock")
    assert list(stored["type"]) == ["impression", "click"]
    assert (tmp_path / "mock" / RECS_FILE).is_file()


def test_S4_02_post_accepts_json_body_header_key_and_single_event(client, stores):
    recs, _, _ = stores

    assert post(client, event(itemid=FIRST), as_text=False, header=True).json()["accepted"] == 1
    assert post(client, event(itemid=SECOND, context=None), as_text=False).json()["accepted"] == 1
    assert len(recs.read("mock")) == 2


# Criterion 6 ----------------------------------------------------------------

@pytest.mark.parametrize(
    "bad",
    [
        {**event(), "type": "view"},
        {**event(), "price": 3},
        {**event(), "rank": 0},
        {**event(), "timestamp": 1_790_000_000},  # seconds
        {**event(), "itemid": "285154"},
        event(itemid=999999),  # not in the catalog
        event(context=999999),
    ],
)
def test_S4_02_invalid_events_rejected_and_nothing_stored(client, stores, bad):
    recs, _, _ = stores

    response = post(client, [event(), bad])

    assert response.status_code == 400
    assert response.json()["detail"]["errors"][0]["index"] == 1
    assert recs.read("mock").empty


@pytest.mark.parametrize("key", [None, "", "not-a-store"])
def test_S4_02_unknown_key_is_401(client, stores, key):
    response = client.post(
        "/events/recommendations",
        params={} if key is None else {"key": key},
        content=json.dumps([event()]),
    )
    assert response.status_code == 401
    assert stores[0].read("mock").empty


@pytest.mark.parametrize("content", ["not json", "[]", json.dumps([event(rank=r) for r in range(1, 52)])])
def test_S4_02_bad_bodies_are_400(client, stores, content):
    response = client.post("/events/recommendations", params={"key": "mock"}, content=content)
    assert response.status_code == 400
    assert stores[0].read("mock").empty


def test_S4_02_exact_duplicates_dropped(client, stores):
    first = post(client, [event(), event()])
    again = post(client, [event(), event(rank=2)])

    assert first.json() == {"store": "mock", "accepted": 1, "duplicates": 1}
    assert again.json() == {"store": "mock", "accepted": 1, "duplicates": 1}
    assert len(stores[0].read("mock")) == 2


# Criterion 7 ----------------------------------------------------------------

def test_S4_02_recs_events_stay_out_of_standard_events(client, stores):
    _, events, tmp_path = stores

    post(client, [event(), event("click")])

    assert events.read("mock").empty
    assert [p.name for p in (tmp_path / "mock").iterdir()] == [RECS_FILE]


# Criterion 8 ----------------------------------------------------------------

def frame(rows):
    return pd.DataFrame(
        [{"context_itemid": None, **row} for row in rows],
        columns=["timestamp", "visitorid", "type", "itemid", "rank", "context_itemid"],
    )


ROWS = (
    [{"timestamp": T + i, "visitorid": i, "type": "impression", "itemid": 10, "rank": 1} for i in range(4)]
    + [{"timestamp": T + 10 + i, "visitorid": i, "type": "click", "itemid": 10, "rank": 1} for i in range(1)]
    + [{"timestamp": T + 20 + i, "visitorid": i, "type": "impression", "itemid": 20, "rank": 2} for i in range(4)]
    + [{"timestamp": T + 30 + i, "visitorid": i, "type": "click", "itemid": 20, "rank": 2} for i in range(2)]
    + [{"timestamp": T + 40, "visitorid": 1, "type": "impression", "itemid": 5, "rank": 3}]
    + [{"timestamp": T + 50, "visitorid": 1, "type": "click", "itemid": 7, "rank": 1}]  # click, no impression
)


def test_S4_02_performance_totals_and_products():
    result = recs_performance(frame(ROWS))

    assert result["impressions"] == 9
    assert result["clicks"] == 4
    assert result["click_through_rate"] == pytest.approx(4 / 9)
    assert result["products"] == [
        {"itemid": 10, "impressions": 4, "clicks": 1, "click_through_rate": pytest.approx(0.25)},
        {"itemid": 20, "impressions": 4, "clicks": 2, "click_through_rate": pytest.approx(0.5)},
        {"itemid": 5, "impressions": 1, "clicks": 0, "click_through_rate": 0.0},
        {"itemid": 7, "impressions": 0, "clicks": 1, "click_through_rate": None},
    ]


def test_S4_02_performance_n_date_range_and_empty():
    assert [p["itemid"] for p in recs_performance(frame(ROWS), n=1)["products"]] == [10]

    ranged = recs_performance(frame(ROWS), start=T + 20, end=T + 40)
    assert (ranged["impressions"], ranged["clicks"]) == (4, 2)
    assert [p["itemid"] for p in ranged["products"]] == [20]

    empty = recs_performance(frame([]))
    assert empty == {"impressions": 0, "clicks": 0, "click_through_rate": None, "products": []}

    with pytest.raises(ValueError):
        recs_performance(frame(ROWS), start=T + 5, end=T + 5)


def test_S4_02_performance_endpoint(client, stores):
    post(client, [event(itemid=FIRST), event(itemid=FIRST, visitorid=2), event(itemid=SECOND, rank=2)])
    post(client, [event("click", FIRST)])

    response = client.get("/analytics/recommendations/performance", headers={"X-Motive-Key": "mock"})

    assert response.status_code == 200
    assert response.json() == {
        "impressions": 3,
        "clicks": 1,
        "click_through_rate": pytest.approx(1 / 3),
        "products": [
            {"itemid": FIRST, "impressions": 2, "clicks": 1, "click_through_rate": 0.5},
            {"itemid": SECOND, "impressions": 1, "clicks": 0, "click_through_rate": 0.0},
        ],
    }


# Criterion 9 ----------------------------------------------------------------

def test_S4_02_performance_endpoint_errors(client, stores):
    url = "/analytics/recommendations/performance"
    key = {"X-Motive-Key": "mock"}

    assert client.get(url).status_code == 401
    assert client.get(url, headers={"X-Motive-Key": "nope"}).status_code == 401
    assert client.get(url, headers=key, params={"start": "2026-09-02", "end": "2026-09-01"}).status_code == 400
    assert client.get(url, headers=key, params={"n": 0}).status_code == 422
    assert client.get(url, headers=key, params={"n": 101}).status_code == 422
    assert client.get(url, headers=key, params={"start": "not-a-date"}).status_code == 422


# Criterion 10 ---------------------------------------------------------------

def test_S4_02_snippet_beacons_are_accepted_and_counted(client, stores):
    result = run_snippet(clicks=[FIRST])
    assert len(result["beacons"]) == 2

    for beacon in result["beacons"]:
        url = urlparse(beacon["url"])
        response = client.post(
            url.path + "?" + url.query,
            headers={"Content-Type": "text/plain;charset=UTF-8"},
            content=json.dumps(beacon["body"]),
        )
        assert response.status_code == 200, response.json()

    body = client.get(
        "/analytics/recommendations/performance", headers={"X-Motive-Key": "mock"}
    ).json()
    assert (body["impressions"], body["clicks"]) == (2, 1)
    assert body["click_through_rate"] == pytest.approx(0.5)
