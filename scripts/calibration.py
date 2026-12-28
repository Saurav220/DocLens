"""Replay the saved single-chunk development rankings without generation."""

import json
from pathlib import Path
from statistics import mean
from typing import Any

REPORTS = Path("evaluations/reports")


def scores(rows: list[dict[str, Any]], threshold: float) -> tuple[float, int]:
    recalled = []
    declined = 0
    for row in rows:
        names = [
            candidate["name"]
            for candidate in row["sources"]
            if candidate["similarity"] >= threshold
        ][:5]
        if row["expected_refusal"]:
            declined += int(not names)
        else:
            recalled.append(mean(name in names for name in row["expected_sources"]))
    return mean(recalled), declined


def main() -> None:
    print("threshold   V1 recall / empty    V4 recall / empty")
    reports = [
        json.loads((REPORTS / f"development-v{v}.json").read_text(encoding="utf8")) for v in (1, 4)
    ]
    for report in reports:
        index = report["index"]
        if report["split"] != "development" or index["documents"] != index["chunks"]:
            raise SystemExit("Requires the development corpus with one chunk per document.")
    for minimum in (0.50, 0.58, 0.60, 0.65, 0.70, 0.75):
        values = [scores(report["cases"], minimum) for report in reports]
        print(
            f"{minimum:>9.2f}",
            "  ".join(f"{recall:>10.1%} / {empty:>2}" for recall, empty in values),
        )


if __name__ == "__main__":
    main()
