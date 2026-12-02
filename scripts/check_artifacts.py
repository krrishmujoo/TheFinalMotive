"""Fail fast when the runtime artifacts are Git LFS pointers, not model files.

    python -m scripts.check_artifacts

A clone without Git LFS gets small text files starting with
"version https://git-lfs.github.com/spec/v1" instead of the models. The API
would then crash on its first request; this stops the build with a clear
message instead (used by render.yaml).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "artifacts"
LFS_POINTER = b"version https://git-lfs.github.com/spec/v1"
SUFFIXES = {".pkl", ".npz", ".npy"}


def pointer_files(root: Path = ROOT) -> list[Path]:
    found = []
    for path in sorted(root.rglob("*")):
        if path.suffix in SUFFIXES and path.is_file():
            with path.open("rb") as handle:
                if handle.read(len(LFS_POINTER)) == LFS_POINTER:
                    found.append(path)
    return found


def main() -> int:
    files = [p for p in ROOT.rglob("*") if p.suffix in SUFFIXES]
    if not files:
        print(f"No model files in {ROOT}.")
        return 1
    pointers = pointer_files()
    if pointers:
        print("These artifacts are Git LFS pointers, not model files:")
        for path in pointers:
            print(f"  {path.relative_to(ROOT.parent)}")
        print("Fetch them with `git lfs pull` (see docs/HOSTING.md).")
        return 1
    print(f"{len(files)} model files present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
