"""S1-06 Store-data: tables, mock data, validation and matching IDs."""

import filecmp

import pandas as pd
import pytest

from src.snippet_contract import EVENT_COLUMNS
from src.store_data import (
    PRODUCT_COLUMNS,
    RATING_COLUMNS,
    REVIEW_COLUMNS,
    STORE_DIRS,
    load_store,
    load_tables,
    read_events,
    unmatched_ids,
)

MOCK_DIR = STORE_DIRS["mock"]
T0 = 1_785_740_692_213  # 2026-08-03, in milliseconds


@pytest.fixture(scope="module")
def mock():
    return load_store("mock")


@pytest.fixture(scope="module")
def personalities():
    return pd.read_csv(MOCK_DIR / "personalities.csv")


def products(*itemids):
    return pd.DataFrame(
        [(i, f"Item {i}", "Kitchen", 10.0, 5, f"images/{i}.svg") for i in itemids],
        columns=PRODUCT_COLUMNS,
    )


def events(rows):
    return pd.DataFrame(rows, columns=EVENT_COLUMNS)


def ratings(rows):
    return pd.DataFrame(rows, columns=RATING_COLUMNS)


def reviews(rows):
    return pd.DataFrame(rows, columns=REVIEW_COLUMNS)


EMPTY_EVENTS = events([])
EMPTY_RATINGS = ratings([])
EMPTY_REVIEWS = reviews([])


# 1. Tables keyed by Retailrocket item and visitor IDs -------------------

def test_1_tables_have_agreed_columns():
    assert PRODUCT_COLUMNS == ("itemid", "name", "category", "price", "stock", "image")
    assert RATING_COLUMNS == ("timestamp", "visitorid", "itemid", "stars")
    assert REVIEW_COLUMNS == ("review_id", "timestamp", "visitorid", "itemid", "stars", "text")


def test_1_mock_files_use_the_agreed_columns():
    assert tuple(pd.read_csv(MOCK_DIR / "products.csv").columns) == PRODUCT_COLUMNS
    assert tuple(pd.read_csv(MOCK_DIR / "events.csv").columns) == EVENT_COLUMNS
    assert tuple(pd.read_csv(MOCK_DIR / "ratings.csv").columns) == RATING_COLUMNS
    assert tuple(pd.read_csv(MOCK_DIR / "reviews.csv").columns) == REVIEW_COLUMNS


def test_1_extra_columns_are_refused():
    bad = products(1).assign(brand="Acme")
    with pytest.raises(ValueError, match="unexpected"):
        load_tables(bad, EMPTY_EVENTS, EMPTY_RATINGS, EMPTY_REVIEWS)


# 2. Mock catalog --------------------------------------------------------

def test_2_catalog_has_every_field(mock):
    catalog = mock.products
    assert len(catalog) == 300
    assert catalog["itemid"].is_unique
    assert catalog["category"].nunique() == 12
    assert (catalog["name"].str.len() > 0).all()
    assert (catalog["price"] >= 0).all()
    assert (catalog["stock"] >= 0).all()
    assert catalog["image"].str.match(r"images/\d+\.svg").all()


# 3. Mock behaviour with product personalities ---------------------------

def test_3_every_table_has_rows(mock):
    assert set(mock.events["event"]) == {"view", "addtocart", "transaction"}
    assert len(mock.ratings) > 0 and len(mock.reviews) > 0


def test_3_personalities_show_in_the_numbers(mock, personalities):
    counts = (
        mock.events.groupby(["itemid", "event"]).size().unstack(fill_value=0)
        .reindex(personalities["itemid"], fill_value=0)
    )
    counts["personality"] = personalities["personality"].to_numpy()
    by_kind = counts.groupby("personality").sum()
    per_item = counts.groupby("personality")["view"].mean()
    conversion = by_kind["transaction"] / by_kind["view"]

    assert per_item["popular"] > 3 * per_item["regular"]
    assert per_item["niche"] < per_item["regular"]
    assert per_item["high_view_low_buy"] > 2 * per_item["regular"]
    assert conversion["high_view_low_buy"] < conversion["regular"] / 3
    assert conversion["niche"] > conversion["regular"]


def test_3_rising_and_falling_products_trend(mock, personalities):
    views = mock.events[mock.events["event"] == "view"]
    kinds = personalities.set_index("itemid")["personality"]
    views = views.assign(kind=views["itemid"].map(kinds))
    middle = views["timestamp"].median()
    early = views[views["timestamp"] < middle]["kind"].value_counts()
    late = views[views["timestamp"] >= middle]["kind"].value_counts()
    assert late["rising"] > 1.5 * early["rising"]
    assert early["falling"] > 1.5 * late["falling"]


def test_3_only_buyers_rate(mock):
    bought = set(
        map(tuple, mock.events.loc[mock.events["event"] == "transaction",
                                   ["visitorid", "itemid"]].to_numpy())
    )
    rated = set(map(tuple, mock.ratings[["visitorid", "itemid"]].to_numpy()))
    assert rated <= bought


def test_3_generator_is_deterministic_and_matches_committed_data(tmp_path):
    from scripts.generate_mock_store_data import generate

    generate(tmp_path)
    for path in MOCK_DIR.glob("*.csv"):
        assert filecmp.cmp(path, tmp_path / path.name, shallow=False), path.name


# 4. Load and validate ---------------------------------------------------

def test_4_unknown_products_are_rejected():
    data = load_tables(
        products(1),
        events([(T0, 7, "view", 1, None), (T0, 7, "view", 2, None)]),
        ratings([(T0, 7, 2, 4)]),
        reviews([(1, T0, 7, 2, 4, "Good")]),
    )
    assert list(data.events["itemid"]) == [1]
    assert data.ratings.empty and data.reviews.empty
    reasons = {(r.table, r.reason) for r in data.rejected}
    assert reasons == {
        ("events", "unknown product 2"),
        ("ratings", "unknown product 2"),
        ("reviews", "unknown product 2"),
    }


@pytest.mark.parametrize("row", [
    (T0, 7, "click", 1, None),              # unknown event type
    (T0 // 1000, 7, "view", 1, None),       # seconds, not milliseconds
    (T0, -3, "view", 1, None),              # negative visitor ID
    (T0, 7, "view", 1, 55),                 # transactionid on a view
    (T0, "abc", "view", 1, None),           # non-integer ID
])
def test_4_bad_events_are_rejected(row):
    data = load_tables(products(1), events([row]), EMPTY_RATINGS, EMPTY_REVIEWS)
    assert data.events.empty
    assert len(data.rejected) == 1 and data.rejected[0].table == "events"


@pytest.mark.parametrize("stars", [0, 6, -1])
def test_4_out_of_range_stars_are_rejected(stars):
    data = load_tables(
        products(1), EMPTY_EVENTS,
        ratings([(T0, 7, 1, stars)]),
        reviews([(1, T0, 7, 1, stars, "text")]),
    )
    assert data.ratings.empty and data.reviews.empty
    assert {r.table for r in data.rejected} == {"ratings", "reviews"}


def test_4_duplicates_are_rejected():
    data = load_tables(
        pd.concat([products(1), products(1)]),
        events([(T0, 7, "view", 1, None), (T0, 7, "view", 1, None)]),
        ratings([(T0, 7, 1, 4), (T0 + 1, 7, 1, 5)]),
        reviews([(1, T0, 7, 1, 4, "Good"), (2, T0 + 1, 7, 1, 5, "Great")]),
    )
    assert len(data.products) == len(data.events) == len(data.ratings) == len(data.reviews) == 1
    assert [(r.table, r.row, r.reason) for r in data.rejected] == [
        ("events", 1, "duplicate"),
        ("products", 1, "duplicate"),
        ("ratings", 1, "duplicate"),
        ("reviews", 1, "duplicate"),
    ]


def test_4_valid_rows_pass_unchanged():
    rows = [(T0, 7, "view", 1, None), (T0 + 5, 7, "transaction", 1, 99)]
    data = load_tables(products(1), events(rows), ratings([(T0, 7, 1, 5)]), EMPTY_REVIEWS)
    assert not data.rejected
    assert data.events["transactionid"].tolist() == [pd.NA, 99]


def test_4_mock_data_loads_with_no_rejections(mock):
    assert mock.rejected == []


def test_4_read_events_matches_the_store_loader(mock):
    pd.testing.assert_frame_equal(read_events(MOCK_DIR / "events.csv"), mock.events)


# 5. Matching IDs --------------------------------------------------------

def test_5_every_mock_id_is_one_the_pipeline_trains_on(mock):
    from src.artifacts import load_artifacts

    artifacts = load_artifacts()
    assert unmatched_ids(
        mock, artifacts["item_to_index"], artifacts["user_history_count"]
    ) == {"items": [], "visitors": []}


def test_5_unmatched_ids_are_reported():
    data = load_tables(
        products(1, 2), events([(T0, 7, "view", 2, None)]), EMPTY_RATINGS, EMPTY_REVIEWS
    )
    assert unmatched_ids(data, trained_items={1}, trained_visitors={8}) == {
        "items": [2],
        "visitors": [7],
    }


# Category tree (Retailrocket category_tree.csv format) ------------------

def _properties(*categoryids):
    return pd.DataFrame(
        [(T0, i, "categoryid", str(c)) for i, c in enumerate(categoryids)],
        columns=["timestamp", "itemid", "property", "value"],
    )


def test_category_tree_is_in_the_retailrocket_format():
    from src.store_data import CATEGORY_TREE_COLUMNS, read_category_tree

    path = MOCK_DIR / "category_tree.csv"
    assert path.read_text().splitlines()[0] == ",".join(CATEGORY_TREE_COLUMNS)
    tree = read_category_tree(path)
    roots = tree[tree["parentid"].isna()]
    leaves = tree[tree["parentid"].notna()]
    assert len(roots) == 4 and len(leaves) == 12
    # Roots are written with an empty parentid, as in Retailrocket.
    assert all(line.endswith(",") for line in path.read_text().splitlines()
               if line.split(",")[0] in {str(c) for c in roots["categoryid"]})


def test_every_mock_product_category_is_a_leaf_of_the_tree(mock):
    from src.store_data import check_category_tree, read_category_tree

    tree = read_category_tree(MOCK_DIR / "category_tree.csv")
    properties = pd.read_csv(MOCK_DIR / "item_properties.csv")
    assert check_category_tree(tree, properties) == []

    leaves = set(tree.loc[tree["parentid"].notna(), "categoryid"].astype(int))
    used = properties.loc[properties["property"] == "categoryid"]
    assert set(used["value"].astype(int)) == leaves
    # Each product's categoryid is the one its catalog category maps to.
    category_of = dict(zip(mock.products["itemid"], mock.products["category"]))
    ids_by_name = {}
    for itemid, value in zip(used["itemid"], used["value"]):
        ids_by_name.setdefault(category_of[itemid], set()).add(int(value))
    assert all(len(ids) == 1 for ids in ids_by_name.values())
    assert len(ids_by_name) == 12


@pytest.mark.parametrize("rows, problem", [
    ([(1, None), (1, None)], "more than once"),
    ([(1, 9)], "parents not in the tree"),
    ([(1, 2), (2, 1)], "cycle"),
    ([(2, None)], "product categories not in the tree"),
])
def test_category_tree_problems_are_reported(rows, problem):
    from src.store_data import check_category_tree

    tree = pd.DataFrame(rows, columns=["categoryid", "parentid"]).astype("Int64")
    problems = check_category_tree(tree, _properties(1))
    assert any(problem in p for p in problems), problems


def test_category_tree_with_wrong_columns_is_refused(tmp_path):
    from src.store_data import read_category_tree

    path = tmp_path / "category_tree.csv"
    path.write_text("id,parent\n1,\n")
    with pytest.raises(ValueError, match="columns must be"):
        read_category_tree(path)
