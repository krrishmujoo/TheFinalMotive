# Hosting Motive on Render

`render.yaml` defines three services:

| Service | What | URL |
| --- | --- | --- |
| `motive-api` | FastAPI backend: `snippet.js`, `/events`, `/analytics`, `/stores` | https://motive-api-9awe.onrender.com |
| `motive-store` | the mock store, loading the snippet from `motive-api` | https://motive-store.onrender.com |
| `motive-dashboard` | the owner dashboard | https://motive-dashboard.onrender.com |

## First deploy

1. **Issue the mock store's key** on your own machine:
   ```bash
   python -m scripts.issue_store_key --store mock
   ```
   Copy the printed `mk_…` key; it isn't shown again. This also writes
   `data/store_keys.json` (gitignored), which holds only the key's hash.
2. In Render, choose **New → Blueprint** and connect this GitHub repository.
   Render reads `render.yaml` and proposes the three services.
3. When Render asks for the values marked `sync: false`:
   - `motive-store` → `MOTIVE_STORE_KEY`: the `mk_…` key from step 1.
   - `motive-api` → `ANTHROPIC_API_KEY`: optional. Without it, requests are
     parsed by the rule-based parser (Stores-and-hosting fallback).
4. In `motive-api` → **Environment → Secret Files**, add a file named
   `store_keys.json` with the contents of your local `data/store_keys.json`.
   Render mounts it at `/etc/secrets/store_keys.json`, which
   `MOTIVE_STORE_KEYS_FILE` points to. With it, only issued keys are accepted.
5. Deploy. The API is ready when `https://motive-api-9awe.onrender.com/health`
   returns `{"status": "healthy"}`. Loading the models takes about 30 seconds.

If Render added a suffix to any service name, edit the three URLs marked
`URL` in `render.yaml` (or the same variables in Render's dashboard) and
redeploy.

## Checks

- **Model files:** the build runs `python -m scripts.check_artifacts`. If the
  `artifacts/` files arrived as Git LFS pointers instead of models, the build
  stops and lists them.
- **Snippet on the store:** open the store site, then a product page. The
  "Recommended for you" box should fill in, and the browser's network tab
  should show `/snippet/recommendations` and `/events` calls to `motive-api`
  carrying an `X-Motive-Key` header.
- **Dashboard:** sign in with the same `mk_…` key.

## Things to know

- **Free plan sleeps.** After about 15 idle minutes the API stops. The next
  request waits for it to start again, which takes about a minute with the
  model load. Open `/health` a minute before a demo.
- **Received events don't survive a restart.** `POST /events` writes to
  `data/received/`, and the free plan's disk is reset on every deploy or
  restart. A persistent disk (paid plan) mounted at `data/received` keeps them.
- **Memory.** The free plan has 512 MB. The API starts at about 150 MB because
  the Retailrocket model loads only on the first `/recommend` or
  `/recommend/intelligent` call (the original shopper page). That call takes it
  to about 900 MB, which the free plan can't hold; the store, snippet and
  dashboard never make it. To serve the original shopper page too, move
  `motive-api` to a plan with at least 1 GB.
- **Store keys are visible in store pages.** The snippet's key sits in the
  store's HTML, like any embed key. The dashboard currently signs in with the
  same key, so anyone who reads a store's page source can open its dashboard.
  Fine for the demo, but a separate owner secret is needed before real use.
- **Rotating a key:** run `python -m scripts.issue_store_key --store mock --revoke`,
  issue a new key, upload the new `store_keys.json` secret file, update
  `MOTIVE_STORE_KEY` on `motive-store`, and redeploy both.
