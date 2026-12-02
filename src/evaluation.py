"""Held-out evaluation of the full recommender (S4-03).

Runs the shipped system (src/recommender.py, no request text) for shoppers
seen after a store's split date and scores each top-k list against what that
shopper did after the split. The split is config.train_end: for Retailrocket,
2015-09-01, so the held-out period is September 2015, which no artifact was
built from (check_untouched() verifies this before anything is scored).

Every number comes with the population it applies to:

- populations: what counts as a relevant item
    "all_held_out_items"   any item the shopper viewed, added or bought
    "new_items"             the same, minus items in the shopper's history
                            before the split (the system never recommends those)
    "cart_or_purchase"      items the shopper added to cart or bought
- segments: new_user, low_history (1-2 history items), established (3+),
  by the shipped router, plus a segment-weighted estimate for all shoppers.
- systems: the full system, and the popularity-only baseline (the same
  weighted-popularity top k for every shopper).
- for known shoppers, retrieval coverage (share whose candidate pool holds a
  relevant item) and the metrics for just those shoppers, which are the
  population the earlier reranker table described.

New shoppers are all scored. Known shoppers take about half a second each, so
each known segment is a seeded random sample, and every mean has a 95%
interval.
"""

from __future__ import annotations

import math
import random
import time
from typing import Callable, Iterable, Mapping, Optional, Sequence

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

K = 10
SEGMENTS = ("new_user", "low_history", "established")
KNOWN_SEGMENTS = ("low_history", "established")
METRICS = ("hit_rate", "precision", "recall", "mrr", "ndcg")
CART_EVENTS = ("addtocart", "transaction")

POPULATIONS = {
    "all_held_out_items": (
        "Shoppers with at least one event in the held-out period. Relevant "
        "items: every item they viewed, added to cart or bought in it."
    ),
    "new_items": (
        "Shoppers with at least one held-out item that is not in their "
        "history before the split. Relevant items: those new items only."
    ),
    "cart_or_purchase": (
        "Shoppers who added to cart or bought in the held-out period. "
        "Relevant items: the items they added to cart or bought."
    ),
}

METRIC_NOTES = {
    "hit_rate": "share of shoppers with at least one relevant item in the top k",
    "precision": "relevant items in the top k divided by k, averaged over shoppers",
    "recall": "relevant items in the top k divided by the shopper's relevant items, averaged",
    "mrr": "1 / rank of the first relevant item in the top k (0 if none), averaged",
    "ndcg": "binary-relevance NDCG at k, averaged",
}


# ------------------------------------------------------------------
# Split and relevant items
# ------------------------------------------------------------------

def split_events(events: pd.DataFrame, split: str):
    """(before, after): events strictly before the split date, and from it on."""
    if "datetime" not in events:
        events = events.assign(datetime=pd.to_datetime(events["timestamp"], unit="ms"))
    before = events[events["datetime"] < split]
    after = events[events["datetime"] >= split]
    return before, after


def relevant_items(after: pd.DataFrame, events: Optional[Sequence[str]] = None) -> dict:
    """{visitorid: set of itemids} from the held-out events (optionally only some event types)."""
    frame = after if events is None else after[after["event"].isin(events)]
    grouped = frame.groupby("visitorid")["itemid"].agg(lambda s: set(int(i) for i in s))
    return {int(v): items for v, items in grouped.items()}


def history_items(user_item_strength: pd.DataFrame) -> dict:
    grouped = user_item_strength.groupby("visitorid")["itemid"].agg(lambda s: set(int(i) for i in s))
    return {int(v): items for v, items in grouped.items()}


def build_populations(after: pd.DataFrame, history: Mapping[int, set]) -> dict:
    """{population: {visitorid: relevant items}} for the three populations."""
    everything = relevant_items(after)
    new_items = {}
    for visitor, items in everything.items():
        unseen = items - history.get(visitor, set())
        if unseen:
            new_items[visitor] = unseen
    return {
        "all_held_out_items": everything,
        "new_items": new_items,
        "cart_or_purchase": relevant_items(after, CART_EVENTS),
    }


# ------------------------------------------------------------------
# Metrics
# ------------------------------------------------------------------

def ranking_metrics(ranked: Sequence[int], relevant: set, k: int = K) -> dict:
    """Hit, precision, recall, reciprocal rank and NDCG for one top-k list."""
    top = [int(i) for i in list(ranked)[:k]]
    gains = [1.0 if item in relevant else 0.0 for item in top]
    hits = sum(gains)
    first = next((rank for rank, g in enumerate(gains, start=1) if g), None)
    dcg = sum(g / math.log2(rank + 1) for rank, g in enumerate(gains, start=1))
    ideal = sum(1.0 / math.log2(rank + 1) for rank in range(1, min(len(relevant), k) + 1))
    return {
        "hit_rate": 1.0 if hits else 0.0,
        "precision": hits / k,
        "recall": hits / len(relevant) if relevant else 0.0,
        "mrr": 1.0 / first if first else 0.0,
        "ndcg": dcg / ideal if ideal else 0.0,
    }


def wilson_interval(successes: float, n: int, z: float = 1.96) -> list:
    """95% Wilson interval for a proportion."""
    if n == 0:
        return [None, None]
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return [max(0.0, centre - half), min(1.0, centre + half)]


def summarize(rows: Sequence[dict]) -> dict:
    """Means of each metric over shoppers, with 95% intervals and standard errors."""
    n = len(rows)
    summary = {"users": n}
    for metric in METRICS:
        values = np.array([row[metric] for row in rows], dtype=float)
        if n == 0:
            summary[metric] = {"mean": None, "ci95": [None, None], "se": None}
            continue
        mean = float(values.mean())
        se = float(values.std(ddof=1) / math.sqrt(n)) if n > 1 else 0.0
        if metric == "hit_rate":
            interval = wilson_interval(values.sum(), n)
        else:
            interval = [max(0.0, mean - 1.96 * se), mean + 1.96 * se]
        summary[metric] = {"mean": mean, "ci95": interval, "se": se}
    return summary


def weighted_summary(by_segment: Mapping[str, dict], weights: Mapping[str, int]) -> dict:
    """Segment-weighted estimate for the whole population (stratified mean)."""
    total = sum(weights[s] for s in by_segment if by_segment[s]["users"])
    result = {"users_in_population": total}
    for metric in METRICS:
        mean = 0.0
        variance = 0.0
        for segment, summary in by_segment.items():
            if not summary["users"]:
                continue
            w = weights[segment] / total
            mean += w * summary[metric]["mean"]
            variance += (w * summary[metric]["se"]) ** 2
        se = math.sqrt(variance)
        result[metric] = {"mean": mean, "ci95": [max(0.0, mean - 1.96 * se), mean + 1.96 * se], "se": se}
    return result


# ------------------------------------------------------------------
# The artifacts never saw the held-out period
# ------------------------------------------------------------------

def check_untouched(recommender, before: pd.DataFrame, after: pd.DataFrame, config,
                    covisitation_map: Optional[Mapping] = None) -> dict:
    """Checks that every behaviour artifact was built from pre-split events only.

    Rebuilds the shopper histories and the popularity ranking from the events
    before the split and compares them with the loaded artifacts, and checks
    that co-visitation only links items seen before reranker_history_end.
    Returns {check: {"passed": bool, "detail": str}}.
    """
    from scripts.build_artifacts import build_user_item_strength, build_weighted_popularity

    checks = {}

    def record(name, passed, detail):
        checks[name] = {"passed": bool(passed), "detail": detail}

    record(
        "split_dates_in_order",
        config.reranker_history_end <= config.reranker_label_end <= config.train_end,
        f"reranker history < {config.reranker_history_end}, labels < "
        f"{config.reranker_label_end}, artifacts < {config.train_end}",
    )
    record(
        "split_is_clean",
        len(before) == 0 or len(after) == 0
        or before["datetime"].max() < pd.Timestamp(config.train_end) <= after["datetime"].min(),
        f"{len(before):,} events before {config.train_end}, {len(after):,} from it on",
    )

    expected = (
        build_user_item_strength(before, config.interaction_weights)
        .sort_values(["visitorid", "itemid"], kind="stable")
        .reset_index(drop=True)
    )
    actual = (
        recommender.user_item_strength[["visitorid", "itemid", "weight"]]
        .sort_values(["visitorid", "itemid"], kind="stable")
        .reset_index(drop=True)
    )
    same_history = (
        len(expected) == len(actual)
        and (expected["visitorid"].to_numpy() == actual["visitorid"].to_numpy()).all()
        and (expected["itemid"].to_numpy() == actual["itemid"].to_numpy()).all()
        and np.allclose(expected["weight"].to_numpy(), actual["weight"].to_numpy())
    )
    record(
        "shopper_history_from_pre_split_events",
        same_history,
        f"rebuilt {len(expected):,} shopper-item rows, artifact has {len(actual):,}",
    )

    popularity = recommender.popularity_model.weighted_popularity
    rebuilt = build_weighted_popularity(before, config.interaction_weights)
    # Every item's score must match. Order is not compared: the original
    # Retailrocket build broke score ties in a machine-dependent order.
    same_popularity = (
        len(popularity) == len(rebuilt)
        and set(popularity.index) == set(rebuilt.index)
        and np.allclose(popularity.sort_index().to_numpy(dtype=float),
                        rebuilt.sort_index().to_numpy(dtype=float))
    )
    record(
        "popularity_from_pre_split_events",
        same_popularity,
        f"all {len(rebuilt):,} item scores rebuilt from pre-split events",
    )

    if covisitation_map is not None:
        seen = set(before.loc[before["datetime"] < config.reranker_history_end, "itemid"].astype(int))
        linked = set(int(i) for i in covisitation_map)
        for neighbours in covisitation_map.values():
            linked.update(int(i) for i in _neighbour_ids(neighbours))
        outside = linked - seen
        record(
            "covisitation_from_pre_history_end_events",
            not outside,
            f"{len(linked):,} linked items, {len(outside):,} not seen before {config.reranker_history_end}",
        )

    return checks


def _neighbour_ids(neighbours) -> Iterable[int]:
    if isinstance(neighbours, pd.DataFrame):
        return neighbours["itemid"].tolist()
    if isinstance(neighbours, Mapping):
        return list(neighbours.keys())
    return [n[0] if isinstance(n, (tuple, list)) else n for n in neighbours]


# ------------------------------------------------------------------
# Running the system
# ------------------------------------------------------------------

def sample_users(users: Iterable[int], n: Optional[int], seed: int) -> list:
    """A seeded random sample (all of them when n is None or 0 or covers them)."""
    users = sorted(int(u) for u in users)
    if not n or n >= len(users):
        return users
    return sorted(random.Random(seed).sample(users, n))


class _CandidateRecorder:
    """Keeps the candidate pool the recommender generated for the last shopper."""

    def __init__(self, recommender):
        self.generator = recommender.candidate_generator
        self.original = self.generator.generate
        self.last = None

    def __enter__(self):
        def recording(*args, **kwargs):
            self.last = self.original(*args, **kwargs)
            return self.last
        self.generator.generate = recording
        return self

    def __exit__(self, *exc):
        self.generator.generate = self.original


class _PreTransposed(csr_matrix):
    """The item matrix with its transpose converted to CSR once.

    ContentRecommender computes `matrix[row] @ matrix.T`, and SciPy converts
    the transpose to CSR on every call (about 0.24 s on Retailrocket, most of
    a shopper's time). This hands SciPy that same converted matrix, so the
    similarities are identical; only the repeated conversion is skipped.
    """

    def transpose(self, axes=None, copy=False):
        if axes is None and not copy and getattr(self, "_transposed", None) is not None:
            return self._transposed
        return csr_matrix(self).transpose(axes=axes, copy=copy)


class _FasterContent:
    """Swaps in _PreTransposed for the duration of an evaluation."""

    def __init__(self, recommender):
        self.content = recommender.content_model
        self.original = self.content.normalized_item_matrix

    def __enter__(self):
        if isinstance(self.original, csr_matrix):
            fast = _PreTransposed(self.original)
            fast._transposed = self.original.T.tocsr()
            self.content.normalized_item_matrix = fast
        return self

    def __exit__(self, *exc):
        self.content.normalized_item_matrix = self.original


def evaluate(recommender, before: pd.DataFrame, after: pd.DataFrame, k: int = K,
             max_users_per_segment: Optional[int] = 1000, seed: int = 42,
             progress: Optional[Callable[[str], None]] = None) -> dict:
    """Scores the full system and the popularity baseline on the held-out events."""
    log = progress or (lambda message: None)
    started = time.time()

    history = history_items(recommender.user_item_strength)
    populations = build_populations(after, history)
    segment_of = recommender.router.get_segment
    baseline = [int(i) for i in recommender.popularity_model.recommend(k=k)["itemid"]]

    # Which known shoppers to run: a seeded sample of each population and segment.
    chosen = {}
    for population, relevant in populations.items():
        by_segment = {s: [] for s in SEGMENTS}
        for visitor in relevant:
            by_segment[segment_of(visitor)].append(visitor)
        chosen[population] = {
            s: (users if s == "new_user" else sample_users(users, max_users_per_segment, seed))
            for s, users in by_segment.items()
        }
        chosen[population]["_sizes"] = {s: len(users) for s, users in by_segment.items()}

    to_run = sorted({v for p in chosen.values() for s in KNOWN_SEGMENTS for v in p[s]})
    log(f"running the full system for {len(to_run):,} known shoppers")

    system_lists, pools = {}, {}
    with _CandidateRecorder(recommender) as recorder, _FasterContent(recommender):
        for i, visitor in enumerate(to_run, start=1):
            recorder.last = None
            recs = recommender.recommend(visitor, k=k)
            system_lists[visitor] = [int(x) for x in recs["itemid"]]
            pool = recorder.last
            pools[visitor] = set(int(x) for x in pool["itemid"]) if pool is not None else set()
            if i % 250 == 0:
                log(f"  {i:,}/{len(to_run):,} ({time.time() - started:,.0f}s)")

    results = {}
    for population, relevant in populations.items():
        sizes = chosen[population]["_sizes"]
        system_by_segment, baseline_by_segment, retrieval = {}, {}, {}
        for segment in SEGMENTS:
            users = chosen[population][segment]
            system_rows, baseline_rows, covered_rows = [], [], []
            for visitor in users:
                items = relevant[visitor]
                ranked = baseline if segment == "new_user" else system_lists[visitor]
                row = ranking_metrics(ranked, items, k)
                system_rows.append(row)
                baseline_rows.append(ranking_metrics(baseline, items, k))
                if segment != "new_user" and pools[visitor] & items:
                    covered_rows.append(row)
            system_by_segment[segment] = summarize(system_rows)
            baseline_by_segment[segment] = summarize(baseline_rows)
            system_by_segment[segment]["users_in_segment"] = sizes[segment]
            baseline_by_segment[segment]["users_in_segment"] = sizes[segment]
            if segment != "new_user":
                retrieval[segment] = {
                    "candidate_pool_coverage": {
                        "users": len(users),
                        "covered": len(covered_rows),
                        "rate": len(covered_rows) / len(users) if users else None,
                        "ci95": wilson_interval(len(covered_rows), len(users)),
                    },
                    "system_when_covered": summarize(covered_rows),
                }
        results[population] = {
            "population": POPULATIONS[population],
            "segment_sizes": sizes,
            "system": {
                **system_by_segment,
                "all_shoppers_weighted": weighted_summary(system_by_segment, sizes),
            },
            "popularity_baseline": {
                **baseline_by_segment,
                "all_shoppers_weighted": weighted_summary(baseline_by_segment, sizes),
            },
            "retrieval": retrieval,
        }

    return {
        "k": k,
        "seed": seed,
        "max_users_per_segment": max_users_per_segment,
        "held_out_events": int(len(after)),
        "held_out_shoppers": len(populations["all_held_out_items"]),
        "known_shoppers_run": len(to_run),
        "seconds": round(time.time() - started, 1),
        "metric_definitions": METRIC_NOTES,
        "results": results,
    }
