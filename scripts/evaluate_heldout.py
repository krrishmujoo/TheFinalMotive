"""Final evaluation of the full system on a store's held-out period (S4-03).

    python -m scripts.evaluate_heldout                     # Retailrocket, September 2015
    python -m scripts.evaluate_heldout --max-users-per-segment 0   # every known shopper (slow)
    python -m scripts.evaluate_heldout --store mock --out /tmp/mock.json

Retailrocket needs the raw events.csv in data/ (not committed). The script
first checks that the loaded artifacts were built only from events before the
split (src/evaluation.check_untouched) and stops if they were not. Then it
runs the shipped recommender with no request text, scores it and the
popularity baseline per population and segment, and writes the results as
JSON (default docs/evaluation/<store>_heldout.json).
"""

from __future__ import annotations

import argparse
import json
import pickle
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

from scripts.build_reranker_covisitation import load_events
from src.config import PROJECT_ROOT, get_config
from src.evaluation import K, check_untouched, evaluate, split_events
from src.recommender import Recommender

DEFAULT_OUT = PROJECT_ROOT / "docs" / "evaluation"


def run(store: str, k: int = K, max_users_per_segment=1000, seed: int = 42,
        out=None, verbose: bool = True) -> dict:
    log = print if verbose else (lambda *a, **kw: None)
    config = get_config(store)

    if not config.events_path.exists():
        raise SystemExit(
            f"{config.events_path} not found. Download the Retailrocket "
            "dataset and put events.csv in data/ (see README)."
        )

    log(f"loading {config.events_path}")
    events = load_events(config)
    before, after = split_events(events, config.train_end)
    log(f"{len(before):,} events before {config.train_end}, {len(after):,} held out")

    recommender = Recommender(config)
    with open(config.covisitation_path, "rb") as f:
        covisitation = pickle.load(f)

    log("checking the artifacts never saw the held-out period")
    checks = check_untouched(recommender, before, after, config, covisitation)
    for name, check in checks.items():
        log(f"  {'ok ' if check['passed'] else 'FAIL'} {name}: {check['detail']}")
    if not all(check["passed"] for check in checks.values()):
        raise SystemExit("artifacts were not built from pre-split events only; not evaluating")

    results = evaluate(recommender, before, after, k=k,
                       max_users_per_segment=max_users_per_segment or None,
                       seed=seed, progress=log)

    report = {
        "store": store,
        "split": config.train_end,
        "held_out_from": str(after["datetime"].min()) if len(after) else None,
        "held_out_to": str(after["datetime"].max()) if len(after) else None,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python": platform.python_version(),
        "untouched_checks": checks,
        **results,
    }

    out = Path(out) if out else DEFAULT_OUT / f"{store}_heldout.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    log(f"wrote {out}")
    return report


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", default="retailrocket")
    parser.add_argument("--k", type=int, default=K)
    parser.add_argument("--max-users-per-segment", type=int, default=1000,
                        help="known shoppers sampled per segment and population; 0 = all")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    run(args.store, args.k, args.max_users_per_segment, args.seed, args.out)


if __name__ == "__main__":
    sys.exit(main())
