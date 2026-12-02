# Snippet contract

How a store talks to Motive. The mock store (Sprint 2), the snippet and
`POST /events` build against this contract, and a real store would use it
the same way. The parts code can check are pinned in
`src/snippet_contract.py` and tested in `tests/test_S1_07.py`.

## 1. Snippet as the only link

A store adds exactly two things to its pages.

The script tag, once per page:

```html
<script src="{MOTIVE_HOST}/snippet.js" data-motive-store="{STORE_KEY}" async></script>
```

An empty placeholder where recommendations should appear:

```html
<div id="motive-recommendations"></div>
```

Add-to-cart and purchase call one snippet function:

```js
window.Motive.track(event, itemid)
```

where `event` is `"addtocart"` or `"transaction"`. The snippet sends page
views itself.

The store's own code never calls the backend. Every request to Motive goes
through the snippet, so a store can't send events in a different format or
skip the shopper ID.

### Product context

A product page puts its item ID on the placeholder:

```html
<div id="motive-recommendations" data-motive-itemid="461686"></div>
```

The placeholder stays otherwise empty; the snippet fills it.

## 2. Shopper ID

| Shopper | Where the ID comes from |
| --- | --- |
| Logged in | `data-motive-visitorid` on `<body>`, set by the store |
| Guest, seen before | the `motive_vid` cookie |
| Guest, first visit | a new guest ID, which the snippet stores in `motive_vid` |

Rules:

- The page attribute wins over the cookie.
- IDs are non-negative integers. A value that isn't one is ignored.
- Guest IDs are integers from 10,000,000 up, above every Retailrocket visitor
  ID, so a guest is never mistaken for a shopper the pipeline was trained on.
  A cookie value below 10,000,000 is ignored and replaced.
- Logged-in shoppers in the mock store use the same Retailrocket visitor IDs
  the pipeline trains on.

`resolve_visitorid()` is the reference version of these rules; the snippet
does the same in JavaScript.

## 3. Standard events

Every view, add-to-cart and purchase is one JSON object:

```json
{
  "timestamp": 1442004589439,
  "visitorid": 257597,
  "event": "view",
  "itemid": 355908
}
```

| Field | Type | Rule |
| --- | --- | --- |
| `timestamp` | integer | milliseconds since the Unix epoch |
| `visitorid` | integer | the shopper ID from section 2 |
| `event` | string | `view`, `addtocart` or `transaction` |
| `itemid` | integer | a Retailrocket item ID in the store's catalog |
| `transactionid` | integer, optional | only on `transaction` events |

These are the column names and event values of the event data the pipeline
already reads (`timestamp,visitorid,event,itemid,transactionid`), so live
events and the mock data read the same. An event with a missing field, an
extra field, another event name, a non-integer ID, a timestamp in seconds, or
a `transactionid` on a non-transaction event is rejected (`parse_event()`
raises `ValueError`; `POST /events` will answer 400).

The mock data from Store-data must use these same columns. If they change,
they change here and in the mock data together.

## 4. Recommendation response

The snippet receives:

```json
{
  "visitorid": 257597,
  "segment": "established",
  "recommendations": [
    {
      "itemid": 355908,
      "rank": 1,
      "explanation": "Item 355908 is most similar to item 461686 from your history with a catalog-property similarity of 0.82."
    }
  ]
}
```

- `rank` starts at 1 and follows Motive's ranking.
- `explanation` is the text the explanation generator built from the
  evidence recorded for that item. An item without one is left out; the
  snippet never shows generic text.
- No other item fields are sent. Motive never claims a brand, price or use
  case the catalog can't verify. The store already has product names, images
  and prices and shows them from its own catalog by `itemid`.

`build_snippet_response()` builds this from the response that
`POST /recommend/intelligent` returns today.

## 5. Fallbacks

- A shopper with no history gets popular items, ranked and explained the
  same way.
- If Motive can't be reached or returns an error, the snippet leaves the
  placeholder empty and the page works as before.

## 6. Store keys (Stores-and-hosting)

Every request the snippet or the dashboard sends carries the store's key in
an `X-Motive-Key` header: `POST /events`, `/snippet/recommendations`, every
`/analytics/...` endpoint and `/stores/current`. The store comes from the key
only; there is no `store` parameter, so a request can only read or write the
data of the store its key belongs to. A missing or unknown key gets `401`.

The key is the value of `data-motive-store` on the script tag. Keys are
issued with `python -m scripts.issue_store_key --store <store>`; only their
hashes are kept, in the gitignored `data/store_keys.json`. In development,
while no keys file exists, a store's name (`mock`) works as its key.
