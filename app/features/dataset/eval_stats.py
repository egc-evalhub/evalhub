"""Statistics of the cases stored in the JSONL files of EvalHub datasets."""

import json
import os
from collections import Counter
from functools import lru_cache

UNSPECIFIED = "unspecified"
DIFFICULTIES = ("easy", "medium", "hard")


def compute_eval_stats(files: list[tuple[str, str]]) -> dict:
    """Totals over ``(name, path)`` JSONL files. Files that cannot be read are listed, not counted."""
    categories, difficulties, unavailable = Counter(), Counter(), []
    for name, path in files:
        try:
            status = os.stat(path)
            file_categories, file_difficulties = _count_file(path, status.st_mtime_ns, status.st_size)
        except OSError:
            unavailable.append(name)
            continue
        categories.update(file_categories)
        difficulties.update(file_difficulties)
    return {
        "total_cases": sum(categories.values()),
        # Most frequent categories first; difficulties from easy to hard. The unspecified bucket goes last.
        "by_category": _ordered(categories, lambda label: (-categories[label], label)),
        "by_difficulty": _ordered(
            difficulties,
            lambda label: (DIFFICULTIES.index(label) if label in DIFFICULTIES else len(DIFFICULTIES), label),
        ),
        "unavailable_files": unavailable,
    }


def _ordered(counts: Counter, key) -> dict:
    return {label: counts[label] for label in sorted(counts, key=lambda label: (label == UNSPECIFIED, key(label)))}


@lru_cache(maxsize=256)
def _count_file(path: str, mtime_ns: int, size: int) -> tuple[Counter, Counter]:
    """Category and difficulty counts of one file, read line by line.

    ``mtime_ns`` and ``size`` are only part of the cache key, so a file that changes is read again.
    Callers must not modify the returned counters.
    """
    categories, difficulties = Counter(), Counter()
    with open(path, "rb") as file:
        for line in file:
            try:
                case = json.loads(line.decode("utf-8-sig"))
            except (ValueError, RecursionError):
                continue
            if isinstance(case, dict):
                categories[_label(case.get("category"))] += 1
                difficulties[_label(case.get("difficulty")).lower()] += 1
    return categories, difficulties


def _label(value) -> str:
    return value.strip() or UNSPECIFIED if isinstance(value, str) else UNSPECIFIED
