"""Issue or revoke a store's API key.

    python -m scripts.issue_store_key --store mock
    python -m scripts.issue_store_key --store mock --revoke

The key is printed once and only its hash is saved (src/stores.py). Give the
key to the store owner: it goes in the snippet's data-motive-store attribute
and is the dashboard sign-in key. Once any key is issued, store names stop
working as keys.
"""

from __future__ import annotations

import argparse

from src.store_data import STORE_DIRS
from src.stores import issue_key, keys_file, revoke_keys


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", required=True, choices=sorted(STORE_DIRS))
    parser.add_argument("--revoke", action="store_true", help="remove every key of this store")
    args = parser.parse_args(argv)

    if args.revoke:
        removed = revoke_keys(args.store)
        print(f"Removed {removed} key(s) for {args.store} from {keys_file()}")
        return

    key = issue_key(args.store)
    print(f"New key for {args.store} (shown once, store it safely):\n{key}")
    print(f"Its hash is saved in {keys_file()}")


if __name__ == "__main__":
    main()
