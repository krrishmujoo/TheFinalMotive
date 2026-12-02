"""Rebuild a store's artifacts, run pytest, then run the Motive regression suite.

Run the mock-store pipeline with:

    python -m scripts.rebuild

The default store is ``mock`` so the same command works in local development
and CI without the raw Retailrocket exports.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from src.config import CONFIGS, STORE_ENV_VAR

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STORE = "mock"


def commands_for(store: str) -> list[tuple[str, list[str]]]:
    """Return ordered steps for a complete rebuild and verification run."""
    return [
        (
            "Build artifacts and retrain reranker",
            [
                sys.executable,
                "-m",
                "scripts.build_artifacts",
                "--store",
                store,
                "--with-reranker",
            ],
        ),
        ("Run pytest", [sys.executable, "-m", "pytest", "-q"]),
        ("Run regression suite", [sys.executable, "-m", "scripts.regression_suite"]),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Rebuild Motive artifacts, then run all automated checks."
    )
    parser.add_argument(
        "--store",
        choices=sorted(CONFIGS),
        default=DEFAULT_STORE,
        help=f"store to rebuild (default: {DEFAULT_STORE})",
    )
    args = parser.parse_args(argv)

    env = os.environ.copy()
    env[STORE_ENV_VAR] = args.store

    for label, command in commands_for(args.store):
        print(f"\n==> {label}", flush=True)
        try:
            subprocess.run(command, cwd=PROJECT_ROOT, env=env, check=True)
        except subprocess.CalledProcessError as exc:
            print(f"\nFAILED: {label} (exit code {exc.returncode})", flush=True)
            return exc.returncode or 1

    print("\nAll rebuild and verification steps passed.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
