"""Release-demo: the API starts without loading the Retailrocket model, so it fits the hosted 512 MB plan."""

from fastapi.testclient import TestClient

import api.main as api_main


def test_retailrocket_model_is_not_loaded_by_store_routes():
    lazy = api_main._LazyRecommender()
    assert lazy._loaded is None

    original = api_main.recommender
    api_main.recommender = lazy
    try:
        client = TestClient(api_main.app, headers={"X-Motive-Key": "mock"})
        assert client.get("/health").status_code == 200
        assert client.get("/snippet/recommendations?visitorid=939872").status_code == 200
        assert client.get("/analytics/products/funnel").status_code == 200
        assert lazy._loaded is None
    finally:
        api_main.recommender = original


def test_retailrocket_model_loads_on_first_recommend():
    lazy = api_main._LazyRecommender()
    original = api_main.recommender
    api_main.recommender = lazy
    try:
        response = TestClient(api_main.app).get("/recommend/1150086?k=3")
        assert response.status_code == 200
        assert lazy._loaded is not None
    finally:
        api_main.recommender = original
