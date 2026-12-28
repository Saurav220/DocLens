"""Generate the offline review sheet for a validated held-out run."""

import argparse
import json
from pathlib import Path

from evaluations.fixtures import load
from scripts.release import REPORTS, Row, fingerprint, read, validate

PATH = Path("docs/REVIEW.md")


def safe(value: str) -> str:
    return (
        value.replace("|", r"\|").replace("<", "&lt;").replace(">", "&gt;").replace("\n\n", "<br>")
    )


def sheet(report: Row) -> str:
    _, corpus = load()
    cases = {item["id"]: item for item in corpus}
    lines = [
        "# Held-out answer review",
        "",
        (
            "Compare each V4 response with the labeled evidence. Check whether the quotes address the question, "
            "whether a disagreement is real, whether follow-ups keep their subject and whether the assistant should have declined. "
            "The last column flags mismatches for review. It does not represent a person’s verdict."
        ),
        "",
        (
            "These are fictional organizations. The [original passages](../evaluations/v1/documents.json) "
            "and [numbered answers with exact source offsets](../evaluations/reports/heldout-v4.json) are available for every case."
        ),
        "",
    ]
    for i, row in enumerate(report["cases"], 1):
        case = cases[row["id"]]
        if i % 10 == 1:
            lines.extend(
                [
                    "## " + row["id"].rsplit("-", 1)[0].replace("-", " ").title(),
                    "",
                    "| Case and question | Returned answer | Labeled evidence | Automated comparison |",
                    "| --- | --- | --- | --- |",
                ]
            )
        question = safe(case["question"])
        if case["previous"]:
            question = "Previous question — " + safe(case["previous"]) + "<br>" + question
        expected = (
            "<br>".join(safe(e["quote"]) for e in case["evidence"])
            or "Decline. No supporting passage."
        )
        scores = row["scores"]
        if case["expected_refusal"]:
            status = "Correct refusal" if scores["correct_refusal"] else "**Unsupported answer**"
        elif not row["references"]:
            status = "**Missed answer**"
        elif scores["citation_accuracy"] < 1:
            status = "**Incorrect reference**"
        elif scores["answer_completeness"] < 1:
            status = "**Incomplete list**"
        else:
            status = "Matches"
        lines.append(
            f"| **{i:02d}** · {case['category']}<br>{question} | {safe(row['answer'])} | {expected} | {status} |"
        )
        if i % 10 == 0:
            lines.append("")
    lines.extend(
        [
            "## Recording the review",
            "",
            "After reading all 30 cases, record any errors separately. Run `uv run python -m scripts.review --record` to record acceptance of this specific result. The local review file stays outside version control. A changed report invalidates it.",
            "",
            f"Report SHA-256 `{fingerprint(report)}`",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = read(REPORTS / "heldout-v4.json")
    validate(report, "heldout", 4)
    markdown = sheet(report)
    if args.record or args.check:
        if not PATH.exists() or PATH.read_text(encoding="utf8") != markdown:
            raise SystemExit("The review sheet is stale. Run uv run python -m scripts.review")
    else:
        PATH.write_text(markdown, encoding="utf8", newline="\n")
        print("Review all 30 cases in", PATH)
    if args.record:
        if (
            input(
                "Have you reviewed all 30 cases and accepted these results, including recorded misses? [yes/no] "
            )
            .strip()
            .lower()
            != "yes"
        ):
            raise SystemExit("No approval recorded.")
        result = {
            "report_sha256": fingerprint(report),
            "approved": True,
            "reviewed_ids": [r["id"] for r in report["cases"]],
        }
        path = Path("data/review.json")
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
        print("Recorded local review in", path)


if __name__ == "__main__":
    main()
