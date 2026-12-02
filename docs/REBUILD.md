# Rebuild and Verify

From the project root, run:

```bash
python -m scripts.rebuild
```

The command defaults to the mock store. It builds the store artifacts, trains
the reranker, runs pytest, and runs the regression suite. It stops at the first
failed step. CI runs the same command.

Use `python -m scripts.rebuild --store retailrocket` only when the raw
Retailrocket CSV files are present in `data/`.
