"""Interactive terminal review of semantic_layer/draft/*.yaml against live.
The same review is also available in the web UI's Profiling & Review tab —
this script and that page both call semantic_layer/write.py's
list_pending()/approve()/decline(), so they can't drift apart.

Usage:
    python scripts/review_draft.py
"""

import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from semantic_layer.write import approve, decline, list_pending  # noqa: E402


def _prompt(category: str, key: str, old: object, new: object) -> str:
    print(f"\n--- {category}: {key} ---")
    if old is not None:
        print("current (live):")
        print(yaml.safe_dump({key: old}, sort_keys=True))
    print("draft:")
    print(yaml.safe_dump({key: new}, sort_keys=True))
    while True:
        choice = input("Approve and merge into live? [y/N/s=skip] ").strip().lower()
        if choice in ("y", "n", "s", ""):
            return choice or "n"
        print("Please answer y, n, or s.")


def main() -> None:
    pending = list_pending()
    if not pending:
        print("Nothing to review — draft is empty or already matches live.")
        return

    for category, entries in pending.items():
        for key, diff in entries.items():
            choice = _prompt(category, key, diff["live"], diff["draft"])
            if choice == "y":
                approve(category, key)
                print(f"Merged '{key}' into live {category}.yaml.")
            elif choice == "n":
                decline(category, key)
                print(f"Declined '{key}' — removed from draft, live unchanged.")
            else:
                print(f"Skipped '{key}' — will ask again next run.")

    print("\nDone reviewing.")


if __name__ == "__main__":
    main()
