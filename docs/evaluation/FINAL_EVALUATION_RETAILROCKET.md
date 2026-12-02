# Final evaluation on the untouched September 2015 data (S4-03)

The full Motive system, as shipped, run on the September 2015 Retailrocket
events that no part of it was built from. Every number below applies only to
the population named above its table. None of them is a single accuracy figure
for the whole system.

Reproduce with `python -m scripts.evaluate_heldout --max-users-per-segment 300`
(needs the raw `events.csv` in `data/`). Raw results, including every interval:
[`retailrocket_heldout.json`](retailrocket_heldout.json).

## What was run

| | |
|---|---|
| Held-out period | 2015-09-01 00:00 to 2015-09-18 02:59 UTC (end of the dataset) |
| Held-out events | 303,658 (after dropping exact duplicates) |
| Shoppers with a September event | 173,728 |
| System | `Recommender()` with the shipped artifacts, `recommend(visitorid, k=10)`, no request text |
| Baseline | Weighted-popularity top 10 (view 1, add-to-cart 3, purchase 5), the same list for every shopper |
| Metrics | HitRate, Precision, Recall, MRR and NDCG at 10, binary relevance, averaged over shoppers |
| Intervals | 95%: Wilson for hit rates, normal approximation for the other means |
| Sampling | Every new shopper is scored. Each known segment of each population is a seeded random sample of 300 shoppers (seed 42), 1,712 known shoppers in all |

Request text (intent) is not evaluated: September has no ground truth for what
a shopper would have asked for.

## The data was untouched

Before scoring, the run rebuilt what it could from the pre-September events
and compared it with the shipped artifacts. All checks passed:

| Check | Result |
|---|---|
| Split dates in order | reranker history before 2015-08-01, reranker labels before 2015-09-01, artifacts before 2015-09-01 |
| Clean split | 2,451,983 events before 2015-09-01, 303,658 from it on |
| Shopper histories | all 1,905,695 shopper-item rows rebuilt exactly from pre-September events |
| Popularity | all 222,982 item scores rebuilt exactly from pre-September events |
| Co-visitation | all 96,460 linked items were seen before 2015-08-01 |

Disclosures:

- **Popularity tie order.** The shipped popularity ranking breaks ties between
  equal scores in a different order from a rebuild today (for example ranks 37
  and 38). Scores and items are identical; the check compares scores, not order.
- **Content-neighbour cache.** When the artifacts were built, the items whose
  neighbours were pre-computed were chosen from a sample of September
  visitors. The cache is keyed on 20 neighbours and the system asks for 50, so
  it is never read during recommendation and cannot change a result; it only
  existed to save time.
- **Catalog properties** come from the dataset's single snapshot, which
  overlaps September (README limitation 3). Behaviour features do not.
- **Speed.** The evaluator hands SciPy the item matrix's transpose converted
  once instead of on every call. Recommendations were checked to be identical,
  item for item and score for score.

## Who the shoppers are

| Segment (history items before September) | Shoppers in September | Share |
|---|---|---|
| new_user (0) | 156,724 | 90.2% |
| low_history (1-2) | 12,523 | 7.2% |
| established (3+) | 4,481 | 2.6% |

Nine in ten September shoppers had never been seen before, so they get the
popularity list whatever the model does.

## Results

### all_held_out_items

**Population:** Shoppers with at least one event in the held-out period. Relevant items: every item they viewed, added to cart or bought in it.

| Segment | Shoppers scored / in segment | System HitRate@10 | Popularity HitRate@10 | System NDCG@10 | Popularity NDCG@10 | System Precision@10 | System Recall@10 | System MRR@10 |
|---|---|---|---|---|---|---|---|---|
| new_user (0 history items) | 156,724 / 156,724 | 0.0094 [0.0089, 0.0099] | 0.0094 [0.0089, 0.0099] | 0.0048 | 0.0048 | 0.0009 | 0.0082 | 0.0041 |
| low_history (1-2) | 300 / 12,523 | 0.0467 [0.0280, 0.0768] | 0.0067 [0.0018, 0.0240] | 0.0192 | 0.0026 | 0.0047 | 0.0323 | 0.0210 |
| established (3+) | 300 / 4,481 | 0.0300 [0.0159, 0.0560] | 0.0133 [0.0052, 0.0338] | 0.0097 | 0.0061 | 0.0040 | 0.0127 | 0.0130 |
| All shoppers (segment-weighted) | estimate for 173,728 | 0.0126 [0.0108, 0.0145] | 0.0093 [0.0084, 0.0102] | 0.0060 | 0.0047 | 0.0013 | 0.0100 | 0.0056 |

| Known segment | Candidate pool held a relevant item | System HitRate@10 when it did | System NDCG@10 when it did |
|---|---|---|---|
| low_history | 28 / 300 = 0.0933 [0.0654, 0.1316] | 0.5000 | 0.2061 |
| established | 44 / 300 = 0.1467 [0.1111, 0.1912] | 0.2045 | 0.0664 |

### new_items

**Population:** Shoppers with at least one held-out item that is not in their history before the split. Relevant items: those new items only.

| Segment | Shoppers scored / in segment | System HitRate@10 | Popularity HitRate@10 | System NDCG@10 | Popularity NDCG@10 | System Precision@10 | System Recall@10 | System MRR@10 |
|---|---|---|---|---|---|---|---|---|
| new_user (0 history items) | 156,724 / 156,724 | 0.0094 [0.0089, 0.0099] | 0.0094 [0.0089, 0.0099] | 0.0048 | 0.0048 | 0.0009 | 0.0082 | 0.0041 |
| low_history (1-2) | 300 / 10,624 | 0.0633 [0.0409, 0.0968] | 0.0033 [0.0006, 0.0186] | 0.0306 | 0.0013 | 0.0077 | 0.0539 | 0.0245 |
| established (3+) | 300 / 3,889 | 0.0600 [0.0383, 0.0928] | 0.0100 [0.0034, 0.0290] | 0.0193 | 0.0038 | 0.0063 | 0.0303 | 0.0214 |
| All shoppers (segment-weighted) | estimate for 171,237 | 0.0139 [0.0120, 0.0158] | 0.0090 [0.0084, 0.0097] | 0.0067 | 0.0045 | 0.0015 | 0.0115 | 0.0058 |

| Known segment | Candidate pool held a relevant item | System HitRate@10 when it did | System NDCG@10 when it did |
|---|---|---|---|
| low_history | 31 / 300 = 0.1033 [0.0738, 0.1429] | 0.6129 | 0.2965 |
| established | 54 / 300 = 0.1800 [0.1407, 0.2274] | 0.3333 | 0.1070 |

### cart_or_purchase

**Population:** Shoppers who added to cart or bought in the held-out period. Relevant items: the items they added to cart or bought.

| Segment | Shoppers scored / in segment | System HitRate@10 | Popularity HitRate@10 | System NDCG@10 | Popularity NDCG@10 | System Precision@10 | System Recall@10 | System MRR@10 |
|---|---|---|---|---|---|---|---|---|
| new_user (0 history items) | 3,882 / 3,882 | 0.0147 [0.0114, 0.0190] | 0.0147 [0.0114, 0.0190] | 0.0076 | 0.0076 | 0.0015 | 0.0107 | 0.0090 |
| low_history (1-2) | 300 / 324 | 0.0500 [0.0305, 0.0808] | 0.0133 [0.0052, 0.0338] | 0.0266 | 0.0061 | 0.0050 | 0.0433 | 0.0229 |
| established (3+) | 268 / 268 | 0.0448 [0.0258, 0.0766] | 0.0448 [0.0258, 0.0766] | 0.0118 | 0.0193 | 0.0060 | 0.0143 | 0.0194 |
| All shoppers (segment-weighted) | estimate for 4,474 | 0.0190 [0.0150, 0.0231] | 0.0164 [0.0127, 0.0201] | 0.0092 | 0.0082 | 0.0020 | 0.0133 | 0.0107 |

| Known segment | Candidate pool held a relevant item | System HitRate@10 when it did | System NDCG@10 when it did |
|---|---|---|---|
| low_history | 30 / 300 = 0.1000 [0.0709, 0.1392] | 0.5000 | 0.2660 |
| established | 56 / 268 = 0.2090 [0.1646, 0.2616] | 0.2143 | 0.0565 |

## What the numbers say

- **For shoppers with history, the system beats popularity.** On items they
  had not interacted with before September, the hit rate is 0.0633 against
  0.0033 for low-history shoppers and 0.0600 against 0.0100 for established
  shoppers; the intervals do not overlap.
- **Across all September shoppers the gain is small** (hit rate 0.0126 against
  0.0093 on all held-out items), because 90% are new shoppers, who get the
  popularity list.
- **Retrieval is still the bottleneck.** Only 9-18% of known shoppers had a
  relevant item anywhere in their roughly 200 candidates. When one was there,
  the system put it in the top 10 for 20-61% of them.
- **Add-to-cart and purchases.** For low-history shoppers the system beats
  popularity (0.0500 against 0.0133). For established shoppers the hit rate
  ties (0.0448 each) and popularity has the higher NDCG (0.0193 against
  0.0118), so on this population the model does not beat popularity.
- **Sampled segments are uncertain.** With 300 shoppers each, intervals on
  known-segment hit rates span several points; differences inside them should
  not be read as real.

## How this relates to the earlier README numbers

The earlier reranking table (HitRate@10 0.4444 for the tree reranker) covered
only 54 validation users whose candidate pool already held a positive item, in
the August label window. The closest September figures are the "when it did"
rows above (0.2045 to 0.6129 depending on segment and population), measured on
different shoppers, a different month and the full shipped system. They are
not directly comparable.
