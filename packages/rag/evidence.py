"""Conservative context narrowing for repeated names, quantities and list fields."""

import re
from typing import Any

Row = dict[str, Any]


def focus(query: str, items: list[Row]) -> list[Row]:
    names = re.findall(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)*\b", query)
    if not names:
        return items
    subjects = [
        re.sub(
            r"^(For|When|Which|Does|Did|Where|Give|What|Do|List|How|Is|Are|According|Compare|Find|Show|Who|Can|The)\b *",
            "",
            n,
        ).lower()
        for n in names
    ]
    matches = [
        r
        for r in items
        if any(
            n
            and re.search(
                r"\b" + re.escape(n) + r"\b",
                (r["content"] + " " + r["filename"].replace("-", " ")).lower(),
            )
            for n in subjects
        )
    ]
    return matches or items


def narrow(query: str, options: list[Row]) -> tuple[list[Row], bool]:
    if re.search(
        r"\b(agree|disagree|conflict|contradict|inconsistent|compare|deadlines)\b",
        query,
        re.IGNORECASE,
    ):
        amounts: dict[str, list[tuple[str, Row]]] = {}
        for item in options:
            for quantity, unit in re.findall(
                r"\b(\d+(?:\.\d+)?)\s+([a-z]+)\b", item["quote"].lower()
            ):
                amounts.setdefault(unit.rstrip("s"), []).append((quantity, item))
        for group in amounts.values():
            if len({q for q, _ in group}) > 1 and len({r["document_id"] for _, r in group}) > 1:
                rows = [r for _, r in group]
                terms = {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", query.lower())}
                if all(
                    terms.intersection(
                        w.rstrip("s") for w in re.findall(r"[a-z]{4,}", r["quote"].lower())
                    )
                    for r in rows
                ):
                    return rows, True
    if re.search(r"\b(list|each|every|all)\b", query, re.IGNORECASE):
        words = re.findall(r"[a-z]+", query.lower())
        for length in (4, 3):
            for i in range(len(words) - length + 1):
                phrase = " ".join(words[i : i + length]).rstrip("s")
                group_rows = [r for r in options if phrase in r["quote"].lower()]
                if len({r["document_id"] for r in group_rows}) >= 3:
                    return group_rows, False
    return options, False
