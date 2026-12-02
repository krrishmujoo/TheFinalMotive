# Release demo (Sprint 4)

The demo shows the full flow: an owner's store data is loaded, a shopper gets
explained recommendations on the mock store, and the owner sees the resulting
engagement on the dashboard.

## Scripted run

```bash
python -m scripts.release_demo                                   # in-process
python -m scripts.release_demo --api https://motive-api-9awe.onrender.com --key mk_...
```

It fails loudly if any step breaks: no recommendations, rejected events, or
dashboard numbers that don't move by exactly one view, cart and purchase.

## Live run (in the browser)

1. Open `https://motive-api-9awe.onrender.com/health` a minute early (the free plan sleeps).
2. **Owner:** sign in at `https://motive-dashboard.onrender.com` with the store key;
   show the product table and rising/falling products.
3. **Shopper:** open `https://motive-store.onrender.com`, pick a demo shopper,
   open a product page. Show the "Recommended for you" box and its reasons.
   Add a recommended item to the cart and buy it.
4. **Owner:** refresh the dashboard and show that product's numbers moved.

## Regression suite

`python -m scripts.regression_suite` now also checks the snippet, `POST /events`,
the analytics endpoints and the dashboard's API routes (`scripts/regression_store.py`).
