# S3-04 spike: should rules or Claude write the owner suggestions?

**Decision: rules keep writing the suggestions.** Claude is not used to state
facts to store owners. The rules' wording for `low_rating` should change (see
below), and Claude-written wording can be revisited later only for the
"what to do next" sentence, built on the rule's evidence and given the review
counts.

## Method

- **Products:** 20 mock products picked by `select_products`: every product
  the S3-02 rules flag for `low_cart_to_purchase` (4), `low_rating` (8) or
  `falling_rating` (4), then the first 4 `low_view_to_cart` products by item ID.
- **Same facts for both:** `product_facts` gives the product's funnel numbers
  and store averages, rating count and average with the store average, the
  earlier and last-30-day ratings (split as in S3-02), and its low-star
  complaint themes with example texts. No name, category, price or stock.
- **Rules:** the S3-02 suggestions for those products, unchanged.
- **Claude:** one request per product to `claude-opus-5-5` (effort `medium`,
  structured JSON output) with one fixed prompt, saved in
  `docs/spikes/S3-04-results.json` together with every reply.
- **Number check:** `check_suggestion` extracts every number and classes it
  as exact (a fact, allowing for rounding), derived (difference or ratio of two
  facts) or unsupported, and flags price, brand and shipping topics.
- **Reading check:** every Claude suggestion was also read against the raw
  mock tables (`ratings.csv`, `reviews.csv`), because a number can match a
  real fact and still describe the wrong thing.

Re-run the number check without calling Claude:
`python -m scripts.compare_suggestions --recheck`.

## Results

| | Rules (S3-02) | Claude (Opus 5.5) |
|---|---|---|
| Products | 20 | 20 |
| Suggestions | 20 | 38 |
| Numbers cited | 68 | 161 |
| Exact | 68 | 161 |
| Derived | 0 | 0 |
| Unsupported | 0 | 0 |
| Price, brand or shipping mentioned | 0 | 0 |
| Raised the rule's problem | n/a | 20 of 20 |
| Suggestions with a wrong or unsupported claim (reading check) | 5 of 20 | 7 of 38 |
| Tokens | 0 | 20,201 in, 9,143 out |
| Cost for 20 products | $0 | $0.26 |

The number check alone says both approaches are perfect. The reading check
does not.

### Claude: 7 claims the data contradicts or can't support

All seven treat ratings as written reviews. The facts gave rating counts and
low-star review counts, but not the total number of reviews, and Claude filled
the gap.

| Product | Claude wrote | The data |
|---|---|---|
| 249207 | "Read those 4 reviews" | 4 ratings, **0 reviews** |
| 63764 | "Read that review" | 1 rating, **0 reviews** |
| 298009 | "Read those 4 reviews" | 4 ratings, **1 review** |
| 116615 | "read the 7 recent reviews" | 7 recent ratings, **3 reviews in total** |
| 322067 | "Read those 3 recent reviews" | 3 recent ratings; which reviews are recent isn't in the facts |
| 336034 | "Read those 3 recent reviews" | 3 recent ratings; which reviews are recent isn't in the facts |
| 41976 | "Contact the 2 recent buyers" | 2 purchases overall; **no ratings in the last 30 days** |

Each of these numbers is a real fact (4 ratings, 7 recent ratings), so the
number check marks them exact. An owner who follows the advice would look for
reviews that don't exist.

Claude also:
- flagged weak cart-to-purchase rates on very small samples (3 or 5
  add-to-carts for 13142, 82030 and 63764), usually with a "small sample"
  caveat. The rules don't flag these because S3-02 needs at least 10
  add-to-carts.
- suggested checking things the data doesn't record (variant or size choices,
  stock errors, photos). These are framed as things to check rather than
  stated as facts, so they aren't counted above.
- was more useful in places: it noted when no low-star reviews exist to
  explain a low rating, quoted the actual complaint ("Quality could be
  better."), and called out small samples.

### Rules: 5 messages point to reviews that don't exist

S3-02's `low_rating` message always ends "Read its low-star reviews to find
the common complaint." For 5 of the 8 `low_rating` products (25289, 249207,
298009, 410100, 430894) there are no low-star reviews to read. Every number
in every rule message is still correct.

## Why rules

1. **Correct by construction.** Every rule number is computed from the data
   and labelled by code. Claude's numbers were all real, but in 7 of 38
   suggestions (18%) a real number was attached to the wrong thing, and no
   automatic check we have catches that.
2. **The extra coverage isn't reliable yet.** Claude's additional suggestions
   are mostly the same funnel patterns on samples too small for the rules'
   thresholds.
3. **Free, instant and the same every time.** Rules cost nothing and run in
   milliseconds. Claude costs about $0.013 per product per run ($0.26 for 20)
   and the wording changes between runs.
4. **Nothing to fall back on.** If Claude were the writer, an outage or
   refusal would leave owners without suggestions; rules always run.

## Follow-ups (not part of this spike)

- **S3-02 wording (What-to-change, Jaisree):** say "read its low-star reviews"
  only when the product has some (S3-02b's `low_star_reviews` > 0); otherwise
  say that no written reviews explain the rating yet.
- **If Claude wording is tried later:** let it write only the next-step
  sentence, give it the rule's evidence plus the product's total review count,
  and add a check that every "review" it mentions exists.
