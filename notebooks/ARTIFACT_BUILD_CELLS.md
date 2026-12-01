# Notebook 02: cells that build the runtime artifacts

Story: Port-retrieval (Sprint 1). These cells now live in `scripts/build_artifacts.py` (S2-01):
`python -m scripts.build_artifacts --store mock`.

This file marks which cells of `notebooks/02_data_exploration.ipynb` produce the
files in `artifacts/`. The notebook itself is copied unchanged (Sprint 1 is copy-only).
Cell numbers are **0-based cell indexes** (as `json.load(nb)["cells"][i]`), counting
markdown cells too. Most cells were never executed in order (`execution_count` is empty),
so this list follows data dependencies, not run history.

Inputs: `data/events.csv`, `data/item_properties_part1.csv`, `data/item_properties_part2.csv`
(raw Retailrocket CSVs, never committed).

## Summary: artifact → save cell → build chain

| Artifact | Saved in | Variable | Build chain (cells, in order) |
| --- | --- | --- | --- |
| `normalized_item_matrix.npz` | 312 | `normalized_item_matrix` | 87 → 88 → 90 → 95 → 96 → 97 → 102 → 103 → 107 → 108 → 112 → 113 → **295** |
| `item_ids.npy` | 312 | `item_ids_full` | 87 → … → 108 → **112** |
| `item_to_index.pkl` | 313 | `item_to_index` | 112 → **293** |
| `weighted_popularity.pkl` | 314 | `weighted_popularity` | 2 → 5 → 7 → 9 → 130 → **272** |
| `user_history_count.pkl` | 315 | `user_history_count` | 2 → 5 → 7 → 9 → 130 → 131 → 133 → 254 → **255** |
| `content_neighbors.pkl` | 316 | `content_neighbor_cache` | see "Content neighbour cache" below |
| `user_item_strength.pkl` | 322 | `user_item_strength` | **320 → 321** (self-contained rebuild) |
| `reranker_covisitation.pkl` | — | — | not in the notebook: `python -m scripts.build_reranker_covisitation` |
| `reranker_tree.pkl` | — | — | not in the notebook: `scripts/build_reranker_dataset.py` → `scripts/train_reranker.py` (Port-ranking) |

Cell 311 sets `ARTIFACT_DIR = <project root>/artifacts` and creates it; every save cell needs it.
Cell 317 writes `user_item_strength.parquet`, which nothing at runtime loads (`src/artifacts.py`
reads the `.pkl`). It is not a runtime artifact.

## Build cells in detail

### Events and train split (shared by popularity, history counts, cache)
- **2** read `data/events.csv`
- **5** `events_clean = events.drop_duplicates()`
- **7** add `datetime` from millisecond `timestamp`
- **9** `train_data` = before 2015-09-01, `test_data` = from 2015-09-01
- **130** `interaction_weights = {view: 1, addtocart: 3, transaction: 5}`
- **131** `train_cf` = train events with `weight`
- **133** `user_item_strength` = sum of weights per (visitorid, itemid)

### Content similarity (catalog properties)
- **87** read both item-property CSVs
- **88** concat → `item_props_full`
- **90** keep latest value per (itemid, property) → `item_props_latest`
- **95–97** split values into tokens, `feature_token = property + "_" + token`
- **102** distinct (itemid, feature_token) pairs
- **103, 107** keep tokens on ≥ 5 items (`useful_features`)
- **108** `filtered_pairs`
- **112** `pd.factorize` → `item_codes`, `item_ids_full`, `feature_codes`, `feature_names`
- **113** binary CSR `full_item_feature_matrix` (items × tokens)
- **293** `item_to_index = {itemid: row}`
- **295** `normalized_item_matrix` = L2-normalised float32 copy

### Popularity and routing
- **272** `weighted_popularity` = sum of `interaction_weights` per item over `train_data`, sorted
  descending. (Uses the event weights from cell 130.)
- **254** `user_history_size` = distinct items per visitor in `user_item_strength`
- **255** `user_history_count = user_history_size.to_dict()`
  (Checked: the shipped artifact equals this groupby on the shipped `user_item_strength.pkl`.)

### Content neighbour cache (`content_neighbors.pkl`)
The cache is a dict `{(itemid, 20): DataFrame[itemid, similarity]}`, only for k = 20.
The shipped file has 3,849 entries.

- **266** `routing_segments_df`: each test-period visitor labelled new / low_history / established
  from `user_history_count`
- **280** `final_segment_samples`: 500 visitors per segment, `random_state=42`
- **284** `content_neighbor_cache = {}` and `get_content_neighbors()`
- **294** `recommend_similar_items()` (cosine on `full_item_feature_matrix`, used on cache misses)
- **296** clear the cache
- **299** look up item 460429 (adds key `(460429, 20)`, present in the shipped file)
- **302–306** `validation_source_items` = all history items of the low-history sample +
  top-20 items of the established sample, kept if in `item_to_index`
- **307** `warm_content_cache()` (batched dot products on `normalized_item_matrix`)
- **308** warm the cache for `validation_source_items`
- **310** full segment evaluation; can add entries for any item still missing
- **316** save

Note for the rebuild: the cache depends on which users are sampled (cells 280 and 302–306),
so it is a cache warmed for the evaluation sample, not a precomputed table for every item.
At runtime, `src/content.py` computes neighbours for items outside the cache.

### User–item strength (`user_item_strength.pkl`)
- **320** reload events, drop duplicates, rebuild `datetime` and `train_data` (before 2015-09-01)
- **321** same weights and groupby as cells 130–133
- **322** `to_pickle`

## Cells that are exploration only
Everything else (for example 19–86 sample-based features and MultiLabelBinarizer, 116–129 and
134–253 CF, hybrid and evaluation experiments, 256–271 and 273–292 routing evaluation and timing,
323–324 file-size checks) does not affect the runtime artifacts and can be left out of
`scripts/build_artifacts.py`.
